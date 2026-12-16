#!/usr/bin/env python3
"""Render a draft from DRAFTS/_work/edl.json.

Usage:
  render.py "<project>"                         next draft: DRAFTS/<name>_v<N>.mp4 (+ timeline, edl copy)
  render.py "<project>" --edl X.json --out Y.mp4   one-off render (Instagram hook variants); no new version

edl.json (word indices come from DRAFTS/_work/words.json; every field except keep is optional):
{
  "keep": [[0, 41], [57, 130]],          inclusive word ranges, played in this order (may span clips)
  "drop_words": [12, 88],                single words to remove (ums, stumbles)
  "hook": {"text": "...", "seconds": 2.5},
  "captions": true,                      default: true for short form, false for long form
  "zoom": 1.12,                          punch-in scale on cuts; 1.0 = off. default from brand.json
  "broll": [{"file": "ASSETS/ads.mp4", "from_word": 60, "to_word": 75, "layout": "full" | "split_top" | "pip",
             "start": 0.0, "split": 0.4}],
  "overlays": [{"file": "DRAFTS/_work/gfx/stat.mov", "from_word": 90, "to_word": 99}],   # HyperFrames MOV (alpha) or PNG
  "music": {"file": "ASSETS/track.mp3", "under_db": 20, "start": 0},   # bed sits under_db LU below the leveled voice; start = seconds into the song
  "style": {"caption_size": 96},         per-video overrides of brand.json
  "captions_mode": "phrase",             "phrase" = 2-4 words at a time, plain white, one fixed position (style: phrase_words,
                                         phrase_chars); "word" = one word at a time; default "chunk" = 3 words, spoken word in accent
  "captions_off": [[413, 429]],          no captions over these words (when a graphic shows the words itself)
  "tail": 1.5,                           hold the last frame this many seconds after the last word
  "final_zoom": 1.07,                    trial reels: zoom the footage (tight crop + PiP) a touch; graphics and captions stay put
  "graphics": [{"id": "G1", "type": "OVERLAY", "title": "Best hits", "from_word": 102, "to_word": 153,
                "desc": "what it shows and when, beat by beat"}]   the plan shown in the review page's Graphics tab
  (broll / overlays items also take "until_end": true to run to the very end, tail included)
}
Pauses inside kept speech over 0.3s ("max_gap") are cut automatically. Each cut is moved onto the real quiet
point in the audio near the word edge ("snap": false turns this off); a pause cut that would remove under
"min_cut" (0.12s) or that the audio shows is not a real pause is skipped, so words aren't clipped and the
picture doesn't twitch.
"""
import argparse
import array
import json
import math
import shutil
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import common  # noqa: E402
from common import audio_source, has_audio, raw_videos, sub, work  # noqa: E402

FPS = "30"  # replaced by the first raw clip's frame rate in main()
MAX_GAP = 0.30
PAD_IN, PAD_OUT = 0.06, 0.12
SPLIT_AFTER = 4.0
ZOOM_MIN_HOLD = 2.0
MIN_CUT = 0.12        # a cut that would remove less than this (and no dropped words) is skipped: it only twitches
SNAP_WIN = 0.35       # how far past a word boundary a cut may move to find the quiet point
ENV_RATE = 100        # loudness samples per second for cut snapping
SLACK = 0.08          # Whisper word edges can be this far off, so the search may reach this far past them
BRAND = dict(common.BRAND)


def hex_to_ass(hex_color, alpha="00"):
    h = hex_color.lstrip("#")
    return f"&H{alpha}{h[4:6]}{h[2:4]}{h[0:2]}".upper()


def ass_time(t):
    cs = int(round(max(0.0, t) * 100))
    h, cs = divmod(cs, 360000)
    m, cs = divmod(cs, 6000)
    s, cs = divmod(cs, 100)
    return f"{h}:{m:02d}:{s:02d}.{cs:02d}"


def clean(txt):
    return txt.replace("{", "").replace("}", "").replace("\\", "")


def envelope(path):
    """Loudness (dB) of a clip's audio every 10 ms, for placing cuts where it is actually quiet."""
    raw = subprocess.run(["ffmpeg", "-v", "error", "-i", str(path), "-vn", "-ac", "1", "-ar", "16000", "-f", "f32le", "-"],
                         capture_output=True, check=True).stdout
    a = array.array("f")
    a.frombytes(raw[: len(raw) // 4 * 4])
    blk = 16000 // ENV_RATE
    return [10 * math.log10(1e-12 + sum(x * x for x in a[i:i + blk]) / blk) for i in range(0, len(a) - blk + 1, blk)]


def quiet_point(env, lo, hi, latest, floor=-200.0):
    """The quietest moment in [lo, hi] (smoothed over 40 ms). Anything under `floor` is silence already: without it a
    word's fading tail (-65 then -85 dB) pushes the cut to the end of the pause. Among points within 3 dB of the quietest, the
    earliest for a cut out of speech, the latest for a cut into speech, so the pause is trimmed, not the word."""
    a, b = max(0, int(lo * ENV_RATE)), min(len(env) - 1, int(hi * ENV_RATE))
    if b - a < 2:
        return None
    sm = [max(env[max(0, k - 2):k + 3]) for k in range(a, b + 1)]
    m = min(sm)
    ok = [k for k, v in enumerate(sm) if v <= max(m + 3, floor)]
    return (a + (ok[-1] if latest else ok[0])) / ENV_RATE


def levels(env):
    """(quiet, loud) thresholds for a clip in dB: below quiet = a real pause, above loud = clearly someone speaking."""
    srt = sorted(env)
    lo, hi = srt[len(srt) // 10], srt[len(srt) * 7 // 10]
    return lo + 0.45 * (hi - lo), lo + 0.72 * (hi - lo)


def speech_runs(env, t0, t1, quiet, loud, min_quiet=0.10):
    """Stretches of real speech inside [t0, t1], as (start, end) seconds. Dips shorter than min_quiet don't split one;
    a run only counts when it is at least 80 ms long and gets loud (breaths and clicks don't)."""
    a, b = max(0, int(t0 * ENV_RATE)), min(len(env), int(t1 * ENV_RATE) + 1)
    runs = []
    for k in range(a, b):
        if env[k] > quiet:
            if runs and (k - runs[-1][1]) / ENV_RATE < min_quiet:
                runs[-1][1] = k + 1
            else:
                runs.append([k, k + 1])
    return [(x / ENV_RATE, y / ENV_RATE) for x, y in runs if y - x >= 8 and sum(v > loud for v in env[x:y]) >= 5]


def place_words(words, envs):
    """Whisper sometimes puts a word after the pause that really follows it ("overlapping ... audiences" heard as
    "overlapping [pause] audiences"). The pause cut then deletes the spoken word. Where the gap between two words holds
    speech, decide from the speaking time whether that speech is the tail of the first word or the next word said
    before the pause, and move the edges to where the audio says they are."""
    out = [dict(w) for w in words]
    per_char = 0.062
    size = lambda w: max(2, sum(c.isalnum() for c in w["w"]))
    moved = []
    for k in range(len(out) - 1):
        a, b = out[k], out[k + 1]
        env = envs.get(a["src"])
        if a["src"] != b["src"] or not env or b["s"] - a["e"] < 0.25:
            continue
        runs = speech_runs(env, a["e"], b["s"], *levels(env))
        if not runs or runs[0][0] - a["e"] > 0.12:
            continue  # nothing spoken right after the first word: an ordinary pause
        end = runs[0][1]
        if end > b["s"] - 0.12:
            continue  # speech runs all the way into the next word: no pause here at all
        have = end - a["s"]
        if have - size(a) * per_char > 0.12 and abs(have - (size(a) + size(b)) * per_char) < abs(have - size(a) * per_char):
            old = b["s"]
            a["e"] = b["s"] = round(a["s"] + have * size(a) / (size(a) + size(b)), 3)
            b["e"] = round(end, 3)
            c = out[k + 2] if k + 2 < len(out) and out[k + 2]["src"] == b["src"] else None
            if c:  # the word after the pause starts where the sound comes back
                nxt = speech_runs(env, end + 0.05, c["s"] + 0.1, *levels(env))
                if nxt and 0 < c["s"] - nxt[0][0] < 0.6:
                    c["s"] = round(nxt[0][0], 3)
            moved.append((b["w"], old, b["s"]))
        else:
            a["e"] = round(end, 3)
    for w, o, n in moved:
        print(f"WORD_MOVED '{w}' {o:.2f}s -> {n:.2f}s (spoken before the pause)")
    return out


def snap_cuts(segs, words, durs, envs, drop):
    """Move every real cut (not the zoom splits inside continuous speech) onto the quiet point between the word
    it keeps and the neighbouring source word, never into a neighbouring word. Whisper's word edges are
    50-100 ms off, which is what clips word endings and onsets."""
    def nb(i, d):
        j = i + d
        return words[j] if 0 <= j < len(words) and words[j]["src"] == words[i]["src"] else None
    floors = {k: levels(v)[0] - 8 for k, v in envs.items() if v}
    for k, sg in enumerate(segs):
        env = envs.get(sg["src"])
        if not env or not sg["words"]:
            continue
        if not (k and segs[k - 1].get("joined_next")):
            F, P = sg["words"][0], nb(sg["words"][0]["i"], -1)
            lo = max(F["s"] - SNAP_WIN, P["e"] - SLACK if P else 0.0)
            t = quiet_point(env, lo, F["s"] + SLACK, latest=True, floor=floors[sg["src"]])
            if t is not None:
                sg["s"] = max(0.0, t)
        if not sg.get("joined_next"):
            L, N = sg["words"][-1], nb(sg["words"][-1]["i"], 1)
            hi = min(L["e"] + SNAP_WIN, N["s"] + SLACK if N else durs[sg["src"]])
            t = quiet_point(env, L["e"] - SLACK, hi, latest=False, floor=floors[sg["src"]])
            if t is not None:
                sg["e"] = min(durs[sg["src"]], max(t, sg["s"] + 0.1))
    for k in range(1, len(segs)):  # never replay audio across a cut
        a, b = segs[k - 1], segs[k]
        if a["src"] == b["src"] and b["s"] < a["e"] and b["words"] and a["words"] and b["words"][0]["i"] > a["words"][-1]["i"]:
            b["s"] = a["e"]
    # Keep a stretch whole instead of cutting it when the cut only removes a pause (no dropped words) and either
    # removes almost nothing (a twitch, not an edit) or there is no real pause there: Whisper put a gap between
    # two words that the audio says is continuous speech, and cutting it would chop a word.
    gates = {k: levels(v)[0] for k, v in envs.items() if v}
    def no_pause(src, t0, t1):
        env = envs.get(src)
        a, b = int(t0 * ENV_RATE), int(t1 * ENV_RATE)
        return bool(env) and b > a and min(env[a:b + 1]) > gates[src]
    # A pause cut may only remove quiet. If what it would remove still holds speech, shrink it to the longest real
    # pause in there (or to nothing), whatever the word times say.
    for p, sg in zip(segs, segs[1:]):
        env = envs.get(sg["src"])
        if (not env or p.get("joined_next") or p["src"] != sg["src"] or not p["words"] or not sg["words"] or sg["s"] - p["e"] < MIN_CUT
                or sg["words"][0]["i"] <= p["words"][-1]["i"] or any(j in drop for j in range(p["words"][-1]["i"] + 1, sg["words"][0]["i"]))
                or sg["words"][0]["i"] != p["words"][-1]["i"] + 1):
            continue
        runs = speech_runs(env, p["e"], sg["s"], *levels(env))
        if not runs:
            continue
        edges = [p["e"]] + [x for r in runs for x in r] + [sg["s"]]
        qa, qb = max(zip(edges[::2], edges[1::2]), key=lambda q: q[1] - q[0])
        print(f"CUT_SHRUNK after '{p['words'][-1]['w']}': kept {sum(y - x for x, y in runs):.2f}s of speech a pause cut would have removed")
        if qb - qa < MIN_CUT:
            qa = qb = sg["s"]
        p["e"], sg["s"] = min(qb, qa + 0.05) if qb > qa else qa, max(qa, qb - 0.03) if qb > qa else qb
    out = []
    for sg in segs:
        p = out[-1] if out else None
        if (p and not p.get("joined_next") and p["src"] == sg["src"] and p["words"] and sg["words"]
                and sg["s"] >= p["e"] and (sg["s"] - p["e"] < MIN_CUT or no_pause(sg["src"], p["e"], sg["s"]))
                and not any(j in drop for j in range(p["words"][-1]["i"] + 1, sg["words"][0]["i"]))
                and sg["words"][0]["i"] > p["words"][-1]["i"]):
            p.update({"e": sg["e"], "words": p["words"] + sg["words"], "last": sg["last"], "joined_next": sg.get("joined_next", False)})
        else:
            out.append(sg)
    return out


def build_segments(words, edl, durs, envs=None):
    drop = set(edl.get("drop_words", []))
    kept = [words[i] for a, b in edl["keep"] for i in range(a, b + 1) if 0 <= i < len(words) and i not in drop]
    runs, cur = [], []
    for w in kept:
        if cur:
            p = cur[-1]
            contiguous = w["src"] == p["src"] and w["i"] > p["i"] and all(j in drop for j in range(p["i"] + 1, w["i"]))
            if not contiguous or w["s"] - p["e"] > MAX_GAP:
                runs.append(cur); cur = []
        cur.append(w)
    if cur:
        runs.append(cur)
    segs = []
    for run in runs:
        src = run[0]["src"]
        s = max(0.0, run[0]["s"] - PAD_IN)
        e = min(durs[src], run[-1]["e"] + PAD_OUT)
        if segs and segs[-1]["src"] == src and s < segs[-1]["e"] and run[0]["i"] > segs[-1]["last"]:
            s = segs[-1]["e"]
        ps, pw = s, []
        for k, w in enumerate(run):
            pw.append(w)
            nxt = run[k + 1] if k + 1 < len(run) else None
            if nxt and (w["e"] - ps) >= SPLIT_AFTER and (e - w["e"]) >= 1.5:
                cut = (w["e"] + nxt["s"]) / 2
                segs.append({"src": src, "s": ps, "e": cut, "words": pw, "last": w["i"], "joined_next": True})
                ps, pw = cut, []
        if e - ps > 0.05:
            segs.append({"src": src, "s": ps, "e": e, "words": pw, "last": run[-1]["i"], "joined_next": False})
    if envs:
        segs = snap_cuts(segs, words, durs, envs, drop)
    return segs


def fps_float():
    num, _, den = FPS.partition("/")
    return float(num) / float(den or 1)


def frame_lock(segs):
    """Give every segment a whole number of frames, with each cut on the output frame grid. Otherwise each segment's
    length rounds on its own, the rounding adds up, and the picture cut drifts a frame away from where graphics,
    PiP and captions switch."""
    f, acc, prev = fps_float(), 0.0, 0
    for sg in segs:
        acc += sg["e"] - sg["s"]
        c = max(prev + 1, round(acc * f))
        sg["frames"] = c - prev
        sg["e"] = sg["s"] + sg["frames"] / f
        acc, prev = c / f, c


def frames_exact(sg):
    """Filter tail that makes a segment exactly its frame count (holds the last frame if the source runs short)."""
    return f"tpad=stop_mode=clone:stop_duration=0.5,trim=end_frame={sg['frames']},setpts=PTS-STARTPTS"


def on(t0, t1):
    """Overlay enable window in frames: [t0, t1) on the frame grid, so a section ends exactly at the cut."""
    h = 0.5 / fps_float()
    return f"between(t,{t0 - h:.4f},{t1 - h:.4f})"


def assign_zooms(segs, zoom):
    level, since = 1.0, 0.0
    for k, sg in enumerate(segs):
        if zoom > 1.0 and k > 0 and since >= ZOOM_MIN_HOLD:
            level, since = (zoom if level == 1.0 else 1.0), 0.0
        sg["zoom"] = level
        since += sg["e"] - sg["s"]


def timeline(segs):
    out, t = [], 0.0
    for sg in segs:
        for w in sg["words"]:
            ws = t + max(0.0, w["s"] - sg["s"])
            we = t + min(sg["e"], w["e"]) - sg["s"]
            out.append({"i": w["i"], "w": w["w"], "t": round(ws, 3), "e": round(max(we, ws + 0.05), 3)})
        t += sg["e"] - sg["s"]
    return out, t


def word_span(tl, a, b):
    """Output-time span covering kept words a..b (falls back to the nearest kept words)."""
    inside = [w for w in tl if a <= w["i"] <= b]
    if not inside:
        after = [w for w in tl if w["i"] >= a]
        if not after:
            return None
        inside = [after[0]]
    return inside[0]["t"], inside[-1]["e"]


def snap_span(span, cuts, before=0.15, after=0.6):
    """Line a graphic / b-roll section up with the picture cuts. Sections are timed to words, but the cut sits after
    the pause that follows the last word, so a section that ends on its word leaves a sliver of full-frame talking
    head before the real cut: two cuts in a row. Move each edge onto the nearest cut just past it (up to `after`
    seconds), or one just before it (up to `before`)."""
    if not span:
        return span
    t0, t1 = span
    c0 = [c for c in cuts if t0 - after <= c <= t0 + before]
    c1 = [c for c in cuts if t1 - before <= c <= t1 + after]
    if c0:
        t0 = min(c0, key=lambda c: abs(c - t0))
    if c1:
        t1 = min(c1, key=lambda c: abs(c - t1))
    return (t0, t1) if t1 > t0 else span


def chunk_words(tl, max_words):
    chunks, cur = [], []
    for k, w in enumerate(tl):
        cur.append(w)
        nxt = tl[k + 1] if k + 1 < len(tl) else None
        chars = sum(len(x["w"]) + 1 for x in cur)
        if nxt is None or len(cur) >= max_words or chars >= 18 or w["w"][-1:] in ".?!," or nxt["t"] - w["e"] > 0.25:
            chunks.append(cur); cur = []
    return chunks


def phrase_words(tl, max_words, max_chars):
    """Caption phrases of 2-4 words: break at punctuation and pauses, keep each on one line, and don't strand a single
    word when the phrase before it can spare one."""
    chunks, cur = [], []
    for k, w in enumerate(tl):
        if cur and sum(len(x["w"]) + 1 for x in cur) + len(w["w"]) > max_chars:
            chunks.append(cur); cur = []
        cur.append(w)
        nxt = tl[k + 1] if k + 1 < len(tl) else None
        if nxt is None or len(cur) >= max_words or w["w"][-1:] in ".?!," or nxt["t"] - w["e"] > 0.3:
            chunks.append(cur); cur = []
    for a, b in zip(chunks, chunks[1:]):
        if (len(b) == 1 and len(a) >= 3 and a[-1]["w"][-1:] not in ".?!," and b[0]["t"] - a[-1]["e"] < 0.3
                and len(a[-1]["w"]) + len(b[0]["w"]) < max_chars):
            b.insert(0, a.pop())
    return chunks


def write_ass(path, tl, total, hook, captions, W, H, kind, off=(), low=(), mode="chunk", pipr=(), cuts=()):
    at_cut = lambda t0, t1: min([c - 0.02 for c in cuts if t0 + 0.04 < c < t1] or [t1])  # a caption never runs past a picture cut
    sc = H / 1920 if kind == "short" else H / 1080 * 0.6  # long form: smaller, lower captions
    accent, white, dark = hex_to_ass(BRAND["accent"]), hex_to_ass("#FFFFFF"), hex_to_ass(BRAND["dark"])
    box = hex_to_ass(BRAND.get("hook_box", BRAND["dark"]), "10")
    font, weight = BRAND["caption_font"], BRAND.get("caption_weight", 0)
    cap_mv = int(BRAND["caption_margin_v"] * (H / 1920)) if kind == "short" else int(H * 0.08)
    lines = [
        "[Script Info]", "ScriptType: v4.00+", f"PlayResX: {W}", f"PlayResY: {H}", "WrapStyle: 0", "",
        "[V4+ Styles]",
        "Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, "
        "Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding",
        f"Style: Cap,{font},{int(BRAND['caption_size'] * sc)},{white},{white},{dark},{dark},{weight},0,0,0,100,100,0,0,1,{max(3, int(7 * sc))},0,2,90,90,{cap_mv},1",
        f"Style: CapLow,{font},{int(BRAND['caption_size'] * sc)},{white},{white},{dark},{dark},{weight},0,0,0,100,100,0,0,1,{max(3, int(7 * sc))},0,2,90,90,{int(H * 0.085)},1",
        f"Style: CapPhrase,{font},{int(BRAND['caption_size'] * sc)},{white},{white},{dark},&H78000000,{weight},0,0,0,100,100,0,0,1,{max(2, int(5 * sc))},{max(1, int(2 * sc))},2,130,130,{cap_mv},1",
        f"Style: CapWord,{BRAND.get('word_font', 'Inter Bold')},{int(BRAND.get('word_size', 62) * sc)},{white},{white},&H00000000,&H64000000,0,0,0,0,100,100,0,0,1,0,3,2,60,60,{int(BRAND.get('word_margin_v', 648) * H / 1920)},1",
        f"Style: CapWordPip,{BRAND.get('word_font', 'Inter Bold')},{int(BRAND.get('word_size', 62) * sc)},{white},{white},&H00000000,&H64000000,0,0,0,0,100,100,0,0,1,0,3,2,60,60,{int(BRAND.get('word_pip_margin_v', 86) * H / 1920)},1",
        f"Style: Hook,{font},{int(BRAND['hook_size'] * sc)},{white},{white},{box},{box},{weight},0,0,0,100,100,0,0,3,{int(22 * sc)},0,8,110,110,{int(BRAND['hook_margin_v'] * H / 1920)},1",
        "", "[Events]", "Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text",
    ]
    if hook and hook.get("text"):
        lines.append(f"Dialogue: 1,{ass_time(0)},{ass_time(min(total, float(hook.get('seconds', 2.5))))},Hook,,0,0,0,,{clean(hook['text'])}")
    if captions and mode == "word":
        # one word on screen at a time, white, shadow only, no highlight
        ws = [x for x in tl if not any(a <= x["i"] <= b for a, b in off)]
        for k, x in enumerate(ws):
            e = ws[k + 1]["t"] if k + 1 < len(ws) and ws[k + 1]["t"] - x["e"] < 0.6 else min(total, x["e"] + 0.3)
            e = at_cut(x["e"], e)
            if e - x["t"] >= 0.02:
                st = "CapWordPip" if any(a <= x["i"] <= b for a, b in pipr) else "CapWord"
                lines.append(f"Dialogue: 0,{ass_time(x['t'])},{ass_time(e)},{st},,0,0,0,,{clean(x['w'])}")
    elif captions and mode == "phrase":
        # a short phrase at a time, one color, always on the same line
        chunks = phrase_words([x for x in tl if not any(a <= x["i"] <= b for a, b in off)],
                              int(BRAND.get("phrase_words", 4)), int(BRAND.get("phrase_chars", 20)))
        for c, ch in enumerate(chunks):
            nxt = chunks[c + 1][0]["t"] if c + 1 < len(chunks) else total
            e = at_cut(ch[-1]["e"], nxt if nxt - ch[-1]["e"] < 0.35 else ch[-1]["e"] + 0.3)
            text = " ".join(clean(x["w"]) for x in ch).rstrip(",.")
            lines.append(f"Dialogue: 0,{ass_time(ch[0]['t'])},{ass_time(e)},CapPhrase,,0,0,0,,{text}")
    elif captions:
        chunks = chunk_words([w for w in tl if not any(a <= w["i"] <= b for a, b in off)], 3 if kind == "short" else 6)
        for c, ch in enumerate(chunks):
            nxt_start = chunks[c + 1][0]["t"] if c + 1 < len(chunks) else total
            ch_end = at_cut(ch[-1]["e"], min(nxt_start, ch[-1]["e"] + 0.35))
            for k, w in enumerate(ch):
                s, e = w["t"], (ch[k + 1]["t"] if k + 1 < len(ch) else ch_end)
                if e - s < 0.02:
                    continue
                parts = [(f"{{\\c{accent}}}{clean(x['w']).rstrip(',.')}{{\\c{white}}}" if j == k else clean(x["w"]).rstrip(",."))
                         for j, x in enumerate(ch)]
                style = "CapLow" if any(a <= ch[0]["i"] <= b for a, b in low) else "Cap"
                lines.append(f"Dialogue: 0,{ass_time(s)},{ass_time(e)},{style},,0,0,0,,{' '.join(parts)}")
    path.write_text("\n".join(lines) + "\n")


def pip_prepass(w, raws, segs, tail, pw, ph2, zoom, top, pop):
    """Render the speaker's wide PiP picture once (pw x ph2, zoomed in, headroom above the window) and, when the head
    should break out of the window (pop > 0), a person mask for it with Apple Vision (scripts/person_mask.swift).
    Cached in DRAFTS/_work by a key of everything that changes the picture."""
    import hashlib
    key = hashlib.sha1(json.dumps([[sg["src"], round(sg["s"], 3), round(sg["e"], 3), sg.get("frames")] for sg in segs] +
                                  [tail, pw, ph2, zoom, top, pop, FPS, [str(r) for r in raws]]).encode()).hexdigest()[:12]
    vid, msk = w / f"pip_wide_{key}.mp4", w / f"pip_person_{key}.mp4"
    if not vid.exists():
        parts, ins = [], []
        for r in raws:
            ins += ["-i", str(r)]
        used = sorted({sg["src"] for sg in segs})
        for src in used:
            ks = [k for k, sg in enumerate(segs) if sg["src"] == src]
            parts.append(f"[{src}:v]split={len(ks)}" + "".join(f"[s{k}]" for k in ks))
        ch = f"ih/{zoom}"
        cw = f"ih/{zoom}*{pw}/{ph2}"
        for k, sg in enumerate(segs):
            parts.append(f"[s{k}]trim=start={sg['s']:.4f}:end={sg['e'] + 0.1:.4f},setpts=PTS-STARTPTS,fps={FPS},{frames_exact(sg)},"
                         f"crop=w='{cw}':h='{ch}':x='(iw-{cw})/2':y='ih*{top}',scale={pw}:{ph2},setsar=1[p{k}]")
        parts.append("".join(f"[p{k}]" for k in range(len(segs))) + f"concat=n={len(segs)}:v=1:a=0" + ("[c]" if tail > 0 else "[out]"))
        if tail > 0:
            parts.append(f"[c]tpad=stop_mode=clone:stop_duration={tail:.3f}[out]")
        r = subprocess.run(["ffmpeg", "-hide_banner", "-loglevel", "error", "-y", *ins, "-filter_complex", ";".join(parts),
                            "-map", "[out]", "-c:v", "libx264", "-preset", "fast", "-crf", "14", "-pix_fmt", "yuv420p", str(vid)],
                           capture_output=True, text=True)
        if r.returncode != 0:
            sys.exit("PiP pre-pass failed:\n" + r.stderr[-2000:])
    if pop > 0 and not msk.exists():
        here = Path(__file__).resolve().parent
        binp = here / "person_mask.bin"
        if not binp.exists() or binp.stat().st_mtime < (here / "person_mask.swift").stat().st_mtime:
            subprocess.run(["swiftc", "-O", "-swift-version", "5", str(here / "person_mask.swift"), "-o", str(binp)],
                           check=True, capture_output=True)
        mk = subprocess.Popen([str(binp), str(vid)], stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
        enc = subprocess.run(["ffmpeg", "-hide_banner", "-loglevel", "error", "-y", "-f", "rawvideo", "-pix_fmt", "gray",
                              "-s", f"{pw}x{ph2}", "-r", FPS, "-i", "-", "-c:v", "libx264", "-preset", "fast", "-crf", "16",
                              "-pix_fmt", "yuv420p", str(msk)], stdin=mk.stdout, capture_output=True, text=True)
        mk.wait()
        if enc.returncode != 0 or mk.returncode != 0:
            sys.exit("person mask failed:\n" + enc.stderr[-1500:])
    return vid, (msk if pop > 0 else None)


def lufs(path, start=0.0):
    """Integrated loudness (LUFS) of an audio/video file from `start` on."""
    out = subprocess.run(["ffmpeg", "-hide_banner", "-ss", f"{start:.3f}", "-i", str(path), "-vn", "-af", "ebur128=framelog=quiet",
                          "-f", "null", "-"], capture_output=True, text=True).stderr
    vals = [l.split("I:")[1].split("LUFS")[0].strip() for l in out.splitlines() if l.strip().startswith("I:")]
    try:
        return float(vals[-1])
    except (IndexError, ValueError):
        return -16.0


def safe_box(W, H):
    """Shrink a full-frame graphic into Instagram's safe area: `gfx_safe_scale` (e.g. 0.85) with the point
    `gfx_safe_anchor_y` (e.g. 1120, the line above the fixed caption) held in place, so the top clears the status bar /
    Dynamic Island / Instagram header and the sides clear the edges. Black fills the margin (graphics are black)."""
    sc = float(BRAND.get("gfx_safe_scale", 1.0))
    if sc >= 1.0:
        return ""
    sw, sh = int(round(W * sc / 2) * 2), int(round(H * sc / 2) * 2)
    ay = float(BRAND.get("gfx_safe_anchor_y", H))
    x, y = (W - sw) // 2, int(round(ay - sc * ay))
    return f",scale={sw}:{sh},pad={W}:{H}:{x}:{y}:color=black"


def safe_for(f, W, H):
    """Graphics of kind "scene" (see gfx.py) are built inside the safe area already: never shrink those again."""
    g = Path(f).with_suffix("") / "gfx.json"
    if g.exists() and json.loads(g.read_text()).get("kind") == "scene":
        return ""
    return safe_box(W, H)


def cover(w, h):
    return f"scale={w}:{h}:force_original_aspect_ratio=increase,crop={w}:{h},setsar=1"


def main():
    global BRAND
    ap = argparse.ArgumentParser()
    ap.add_argument("project")
    ap.add_argument("--edl")
    ap.add_argument("--out")
    ap.add_argument("--timeline-only", action="store_true", help="write DRAFTS/_work/plan.timeline.json (word timings of this cut) and stop")
    a = ap.parse_args()
    project = Path(a.project).expanduser().resolve()
    w = work(project)
    meta = json.loads((w / "meta.json").read_text())
    W, H, kind = meta["width"], meta["height"], meta["format"]
    edl = json.loads(Path(a.edl or (w / "edl.json")).read_text())
    BRAND = {**common.BRAND, **edl.get("style", {})}
    words = json.loads((w / "words.json").read_text())
    raws = raw_videos(project)
    durs = [common.duration(r) for r in raws]
    global FPS
    vstream = next(s for s in common.probe(raws[0])["streams"] if s.get("codec_type") == "video")
    num, _, den = vstream.get("r_frame_rate", "30/1").partition("/")
    rate = float(num) / float(den or 1) if float(num or 0) else 30.0
    FPS = vstream["r_frame_rate"] if 20 <= rate <= 61 else "30"  # keep the camera's rate; converting 24p to 30 judders

    global MAX_GAP, PAD_IN, PAD_OUT
    MAX_GAP = float(edl.get("max_gap", MAX_GAP))        # a fast style cuts every pause: ~0.12
    PAD_IN, PAD_OUT = edl.get("pad", [PAD_IN, PAD_OUT])
    global MIN_CUT
    MIN_CUT = float(edl.get("min_cut", MIN_CUT))
    # cut points land on the real quiet between words (edl "snap": false turns this off)
    envs = {k: envelope(audio_source(project, r)) for k, r in enumerate(raws)} if edl.get("snap", True) else None
    if envs:
        words = place_words(words, envs)
    segs = build_segments(words, edl, durs, envs)
    if not segs:
        sys.exit("edl keeps nothing")
    frame_lock(segs)
    assign_zooms(segs, float(edl.get("zoom", BRAND.get("zoom", 1.12) if kind == "short" else 1.0)))
    tl, total = timeline(segs)
    cuts, acc = [0.0], 0.0
    for sg in segs:
        acc += sg["e"] - sg["s"]
        cuts.append(round(acc, 3))
    tail = float(edl.get("tail", 0))  # seconds to hold after the last word (closing graphic)
    total += tail
    if tail:
        cuts.append(round(total, 3))
    if a.timeline_only:
        (w / "plan.timeline.json").write_text(json.dumps(tl))
        print(f"PLAN_TIMELINE={w / 'plan.timeline.json'}  ({total:.2f}s, {len(segs)} cuts)")
        return

    versions_f = w / "versions.json"
    versions = json.loads(versions_f.read_text()) if versions_f.exists() else []
    if a.out:
        out, tag = Path(a.out).expanduser().resolve(), "variant"
    else:
        n = len(versions) + 1
        tag = f"v{n}"
        out = sub(project, "DRAFTS") / f"{meta['name']}_{tag}.mp4"
    ass_name = f"{tag}.ass"
    write_ass(w / ass_name, tl, total, edl.get("hook"), edl.get("captions", kind == "short"), W, H, kind, edl.get("captions_off", []),
              [(b["from_word"], b["to_word"]) for b in edl.get("broll", []) if b.get("layout") == "split_top"],
              edl.get("captions_mode", "chunk"),
              [(b["from_word"], b["to_word"]) for b in edl.get("broll", []) if b.get("layout") == "pip" and BRAND.get("pip_pop", 0)],
              cuts)

    inputs = [str(r) for r in raws]
    used = sorted({sg["src"] for sg in segs})
    asrc = {}  # input index of each clip's audio: the clip itself, or its synced mic track (sync.py)
    for src in used:
        au = audio_source(project, raws[src])
        if au == raws[src]:
            asrc[src] = src
        else:
            asrc[src] = len(inputs)
            inputs.append(str(au))
    pips = [b for b in edl.get("broll", []) if b.get("layout") == "pip"]
    pw = int(BRAND.get("pip_width", 956)) // 2 * 2
    ph = int(round(pw * 9 / 16 / 2) * 2)
    vst = [next(x for x in common.probe(r)["streams"] if x.get("codec_type") == "video") for r in raws]
    # Horizontal footage: the PiP window shows the real wide frame, not a slice of the vertical crop.
    wide_pip = bool(pips) and all(int(v["width"]) > int(v["height"]) for v in vst)
    parts = []
    for src in used:
        ks = [k for k, sg in enumerate(segs) if sg["src"] == src]
        parts.append(f"[{src}:v]split={len(ks)}" + "".join(f"[vs{k}]" for k in ks))
        parts.append(f"[{asrc[src]}:a]asplit={len(ks)}" + "".join(f"[as{k}]" for k in ks))
    cat = []
    for k, sg in enumerate(segs):
        z = sg["zoom"]
        zw, zh = int(round(W * z / 2) * 2), int(round(H * z / 2) * 2)
        parts.append(f"[vs{k}]trim=start={sg['s']:.4f}:end={sg['e'] + 0.1:.4f},setpts=PTS-STARTPTS,fps={FPS},{frames_exact(sg)},"
                     f"scale={zw}:{zh}:force_original_aspect_ratio=increase,crop={W}:{H}:(iw-{W})/2:(ih-{H})*0.4,setsar=1[v{k}]")
        d = sg["e"] - sg["s"]
        fi = "" if k > 0 and segs[k - 1].get("joined_next") and segs[k - 1]["src"] == sg["src"] else "afade=t=in:d=0.012,"
        fo = "" if sg.get("joined_next") else f",afade=t=out:st={max(0, d - 0.015):.3f}:d=0.015"
        parts.append(f"[as{k}]atrim=start={sg['s']:.4f}:end={sg['e']:.4f},asetpts=PTS-STARTPTS,aresample=48000,"
                     f"aformat=channel_layouts=stereo,apad,atrim=0:{d:.6f},{fi}anull{fo}[a{k}]")
        cat.append(f"[v{k}][a{k}]")
    if tail > 0:
        parts.append("".join(cat) + f"concat=n={len(segs)}:v=1:a=1[base0][abase0]")
        parts.append(f"[base0]tpad=stop_mode=clone:stop_duration={tail:.3f}[base]")
        parts.append(f"[abase0]apad=pad_dur={tail:.3f}[abase]")
    else:
        parts.append("".join(cat) + f"concat=n={len(segs)}:v=1:a=1[base][abase]")

    vlab, nin = "base", len(inputs)
    fz = float(edl.get("final_zoom", 1.0))  # trial reels: zoom the footage a touch (graphics and captions stay put)
    tight = float(edl.get("tight", 1.0)) * fz
    pop = int(BRAND.get("pip_pop", 0)) if wide_pip else 0
    if wide_pip:
        pvid, pmsk = pip_prepass(w, raws, segs, tail, pw, ph + pop, float(BRAND.get("pip_zoom", 1.0)) * fz, float(BRAND.get("pip_top", 0.08)), pop)
        inputs.append(str(pvid)); vidx = nin; nin += 1
        n = len(pips)
        parts.append(f"[{vidx}:v]setpts=PTS-STARTPTS,split={2 * n}" + "".join(f"[wv{k}][wb{k}]" for k in range(n)))
        for k in range(n):
            parts.append(f"[wv{k}]crop={pw}:{ph}:0:{pop}[bpip{k}]")
        if pop:
            inputs.append(str(pmsk)); midx2 = nin; nin += 1
            rr = int(BRAND.get("pip_radius", 26))
            # person matte for the band above the window (plus the corner radius, so the head joins the window cleanly)
            parts.append(f"[{midx2}:v]setpts=PTS-STARTPTS,format=gray,boxblur=2:1,split={n}" + "".join(f"[mk{k}]" for k in range(n)))
            for k in range(n):
                parts.append(f"[wb{k}]crop={pw}:{pop + rr}:0:0,format=rgba[bb{k}]")
                parts.append(f"[mk{k}]crop={pw}:{pop + rr}:0:0[mb{k}]")
                parts.append(f"[bb{k}][mb{k}]alphamerge[pp{k}]")
        else:
            for k in range(n):
                parts.append(f"[wb{k}]nullsink")
    if (pips and not wide_pip) or tight > 1.0:
        # [base] stays the untouched frame (the PiP slice comes from it); the main picture gets the tight crop.
        n_pip = 0 if wide_pip else len(pips)
        parts.append(f"[base]split={1 + n_pip}[bmain]" + "".join(f"[bpip{k}]" for k in range(n_pip)) if n_pip else "[base]null[bmain]")
        tw, th = int(round(W * tight / 2) * 2), int(round(H * tight / 2) * 2)
        ty = float(edl.get("tight_y", 0.32))
        parts.append(f"[bmain]scale={tw}:{th},crop={W}:{H}:(iw-{W})/2:(ih-{H})*{ty}[btight]" if tight > 1.0 else "[bmain]null[btight]")
        vlab = "btight"
    if pips:
        px, py = (W - pw) // 2, H - ph - int(BRAND.get("pip_bottom", 34))
        r = int(BRAND.get("pip_radius", 26))
        mask = w / f"pipmask_{pw}x{ph}_{r}.png"
        if not mask.exists():
            geq = (f"lum='if(gt(abs(X-{pw}/2),{pw}/2-{r})*gt(abs(Y-{ph}/2),{ph}/2-{r}),"
                   f"if(lte(hypot(abs(X-{pw}/2)-({pw}/2-{r}),abs(Y-{ph}/2)-({ph}/2-{r})),{r}),255,0),255)'")
            subprocess.run(["ffmpeg", "-hide_banner", "-loglevel", "error", "-y", "-f", "lavfi", "-i", f"color=white:s={pw}x{ph}",
                            "-vf", f"format=gray,geq={geq}", "-frames:v", "1", str(mask)], check=True)
        inputs.append(("IMG", str(mask), total + 1))
        midx = nin; nin += 1
        parts.append(f"[{midx}:v]fps={FPS},format=gray,split={len(pips)}" + "".join(f"[pm{k}]" for k in range(len(pips))))
        crop_h = int(round(W * 9 / 16 / 2) * 2)
        cy = float(BRAND.get("pip_crop_y", 0.16))
        for k in range(len(pips)):
            if wide_pip:
                parts.append(f"[bpip{k}]format=rgba[pv{k}]")
            else:
                parts.append(f"[bpip{k}]crop={W}:{crop_h}:0:ih*{cy},scale={pw}:{ph},format=rgba[pv{k}]")
            parts.append(f"[pv{k}][pm{k}]alphamerge[pa{k}]")
    pip_k = 0
    for j, b in enumerate(edl.get("broll", [])):
        span = snap_span(word_span(tl, b["from_word"], b["to_word"]), cuts)
        if not span:
            continue
        t0, t1 = span
        if b.get("until_end"):
            t1 = total
        inputs.append(str((project / b["file"]).resolve()))
        idx = nin; nin += 1
        st = float(b.get("start", 0))
        if b.get("layout") == "pip":
            # graphic fills the frame, the speaker's wide slice sits in the rounded window at the bottom
            parts.append(f"[{idx}:v]tpad=stop_mode=clone:stop_duration=2,trim=start={st:.3f}:end={st + t1 - t0 + 0.1:.3f},setpts=PTS-STARTPTS+{t0:.3f}/TB,fps={FPS},{cover(W, H)}{safe_for(project / b['file'], W, H)}[br{j}]")
            parts.append(f"[{vlab}][br{j}]overlay=0:0:eof_action=pass:enable='{on(t0, t1)}'[bg{j}]")
            if pop:
                parts.append(f"[bg{j}][pa{pip_k}]overlay={px}:{py}:enable='{on(t0, t1)}'[bw{j}]")
                parts.append(f"[bw{j}][pp{pip_k}]overlay={px}:{py - pop}:enable='{on(t0, t1)}'[vb{j}]")
            else:
                parts.append(f"[bg{j}][pa{pip_k}]overlay={px}:{py}:enable='{on(t0, t1)}'[vb{j}]")
            pip_k += 1
        elif b.get("layout") == "split_top":
            top = int(round(H * float(b.get("split", 0.4)) / 2) * 2)
            bot = H - top
            parts.append(f"[{vlab}]split[bs{j}][bf{j}]")
            parts.append(f"[bf{j}]crop={W}:{bot}:0:(ih-{bot})*0.35[bface{j}]")
            parts.append(f"[{idx}:v]tpad=stop_mode=clone:stop_duration=2,trim=start={st:.3f}:end={st + t1 - t0 + 0.1:.3f},setpts=PTS-STARTPTS+{t0:.3f}/TB,fps={FPS},{cover(W, top)}[br{j}]")
            parts.append(f"[bs{j}][bface{j}]overlay=0:{top}:enable='{on(t0, t1)}'[bm{j}]")
            parts.append(f"[bm{j}][br{j}]overlay=0:0:eof_action=pass:enable='{on(t0, t1)}'[vb{j}]")
        else:
            parts.append(f"[{idx}:v]tpad=stop_mode=clone:stop_duration=2,trim=start={st:.3f}:end={st + t1 - t0 + 0.1:.3f},setpts=PTS-STARTPTS+{t0:.3f}/TB,fps={FPS},{cover(W, H)}{safe_for(project / b['file'], W, H)}[br{j}]")
            parts.append(f"[{vlab}][br{j}]overlay=0:0:eof_action=pass:enable='{on(t0, t1)}'[vb{j}]")
        vlab = f"vb{j}"

    for j, o in enumerate(edl.get("overlays", [])):
        span = snap_span(word_span(tl, o["from_word"], o["to_word"]), cuts)
        if not span:
            continue
        t0, t1 = span
        if o.get("until_end"):
            t1 = total
        f = (project / o["file"]).resolve()
        if f.suffix.lower() in (".png", ".jpg", ".jpeg", ".webp"):
            inputs.append(("IMG", str(f), t1 + 0.5))
        else:
            inputs.append(str(f))
        idx = nin; nin += 1
        parts.append(f"[{idx}:v]setpts=PTS-STARTPTS+{t0:.3f}/TB,fps={FPS},scale={W}:{H}:force_original_aspect_ratio=decrease,"
                     f"pad={W}:{H}:(ow-iw)/2:(oh-ih)/2:color=black@0,format=rgba[ov{j}]")
        parts.append(f"[{vlab}][ov{j}]overlay=0:0:eof_action=pass:enable='{on(t0, t1)}'[vo{j}]")
        vlab = f"vo{j}"

    fonts = str(common.SKILL / "assets" / "fonts")
    parts.append(f"[{vlab}]ass={ass_name}:fontsdir='{fonts}',format=yuv420p[vout]")

    # Voice is leveled on its own first (camera mics can be 20 dB quiet), so the music sits a fixed distance under it.
    VOICE_LUFS = -16.0
    parts.append(f"[abase]loudnorm=I={VOICE_LUFS}:TP=-2:LRA=11,aresample=48000,aformat=channel_layouts=stereo[avoice]")
    alab = "avoice"
    mus = edl.get("music")
    if mus:
        mfile = str((project / mus["file"]).resolve())
        mstart, xf = float(mus.get("start", 0)), 2.0
        mdur = common.duration(Path(mfile)) - mstart  # usable length from the start point
        # Track shorter than the video: chain copies (each from the start point) with a 2s crossfade,
        # so the loop point isn't a hard jump.
        copies = 1 if mdur >= total else min(8, 1 + int((total - mdur) // max(1.0, mdur - xf)) + 1)
        first = nin
        for _ in range(copies):
            inputs.append(("MUSIC", mfile, None))
            nin += 1
        for c in range(copies):
            parts.append(f"[{first + c}:a]atrim=start={mstart:.3f},asetpts=PTS-STARTPTS[mc{c}]")
        prev = "mc0"
        for c in range(1, copies):
            parts.append(f"[{prev}][mc{c}]acrossfade=d={xf}:c1=tri:c2=tri[mx{c}]")
            prev = f"mx{c}"
        fade_in = "afade=t=in:d=0.6," if mstart > 0 else ""
        under = float(mus.get("under_db", BRAND.get("music_under_db", 20)))  # how far the bed sits under the voice, in LU
        gain = (VOICE_LUFS - under) - lufs(mfile, mstart)
        parts.append(f"[{prev}]atrim=0:{total:.3f},{fade_in}volume={gain:.2f}dB,"
                     f"afade=t=out:st={max(0, total - 1.5):.3f}:d=1.5,aresample=48000,aformat=channel_layouts=stereo[mus]")
        parts.append("[avoice][mus]amix=inputs=2:duration=first:normalize=0[amix]")
        alab = "amix"
    parts.append(f"[{alab}]loudnorm=I=-14:TP=-1.5:LRA=11,aresample=48000[aout]")

    cmd = ["ffmpeg", "-y", "-hide_banner", "-loglevel", "error"]
    for i in inputs:
        if isinstance(i, tuple):
            if i[0] == "IMG":
                cmd += ["-loop", "1", "-t", f"{i[2]:.3f}", "-i", i[1]]
            else:
                cmd += ["-i", i[1]]
        else:
            cmd += ["-i", i]
    cmd += ["-filter_complex", ";".join(parts), "-map", "[vout]", "-map", "[aout]",
            "-c:v", "libx264", "-preset", "fast", "-crf", "18", "-r", FPS,
            "-c:a", "aac", "-b:a", "192k", "-movflags", "+faststart", "-t", f"{total:.3f}", str(out)]
    for src in used:
        if not has_audio(Path(inputs[asrc[src]])):
            sys.exit(f"ASK_USER: {raws[src].name} has no audio track; this editor cuts on speech.")
    res = subprocess.run(cmd, cwd=w, capture_output=True, text=True)
    if res.returncode != 0:
        sys.exit("ffmpeg failed:\n" + res.stderr[-3000:])

    if a.out:
        print(f"VARIANT={out}  ({total:.1f}s)")
        return
    (w / f"{tag}.timeline.json").write_text(json.dumps(tl))
    plan = []
    for gi in edl.get("graphics", []):  # the timestamped motion-graphics plan shown in the review page
        span = snap_span(word_span(tl, gi["from_word"], gi["to_word"]), cuts)
        if span:
            t1 = total if gi.get("until_end") else span[1]
            plan.append({**gi, "t": round(span[0], 2), "e": round(t1, 2)})
    (w / f"{tag}.graphics.json").write_text(json.dumps(plan))
    shutil.copy(Path(a.edl) if a.edl else w / "edl.json", w / f"{tag}.edl.json")
    versions.append({"version": len(versions) + 1, "file": out.name, "duration": round(total, 2), "segments": len(segs),
                     "music": Path(mus["file"]).stem if mus else None})
    versions_f.write_text(json.dumps(versions, indent=1))
    print(f"{tag}: {out}  ({total:.1f}s from {sum(durs):.1f}s raw, {len(segs)} cuts)")


if __name__ == "__main__":
    main()
