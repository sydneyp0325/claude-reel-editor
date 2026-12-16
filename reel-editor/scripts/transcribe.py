#!/usr/bin/env python3
"""Check a project folder and transcribe every clip in RAW INPUTS with Whisper Large V3 (local).

Usage: transcribe.py "<project folder>"

Writes:
  TRANSCRIPTIONS/transcript.txt      readable transcript, per clip, with timestamps (for the user)
  DRAFTS/_work/words.json            [{"i", "src", "w", "s", "e"}]  word-level, source seconds
  DRAFTS/_work/transcript_index.txt  numbered lines with word ranges (for making the cut)
  DRAFTS/_work/meta.json             project name, format, size, raw clip list
Never modifies RAW INPUTS. Only one Whisper job runs at a time on this Mac (lock), so parallel
editors queue here instead of running out of memory.
"""
import fcntl
import json
import subprocess
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from common import BRAND, SUBFOLDERS, audio_source, duration, project_format, raw_audios, raw_videos, sub, work  # noqa: E402
import sync  # noqa: E402

MODEL_DIR = Path.home() / ".cache" / "whisper-cpp"
MODEL = MODEL_DIR / "ggml-large-v3.bin"
MODEL_URL = "https://huggingface.co/ggerganov/whisper.cpp/resolve/main/ggml-large-v3.bin"


def fmt_ts(t):
    m, s = divmod(int(t), 60)
    h, m = divmod(m, 60)
    return f"{h}:{m:02d}:{s:02d}" if h else f"{m:02d}:{s:02d}"


def whisper(video: Path, tmp: Path):
    wav = tmp / "a.wav"
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", str(video), "-vn", "-ac", "1", "-ar", "16000",
                    "-c:a", "pcm_s16le", str(wav)], check=True)
    # Whisper hears a leveled copy: a quiet camera mic (-30 dB speech) otherwise comes back as hallucinated "Thank you".
    # Silence detection below still runs on the original, where pauses stay quiet.
    heard = tmp / "heard.wav"
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", str(wav), "-af", "highpass=f=80,dynaudnorm=f=150:g=15,loudnorm",
                    "-ar", "16000", "-c:a", "pcm_s16le", str(heard)], check=True)
    with open(MODEL_DIR / ".lock", "w") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        # DTW alignment gives each token a real timestamp (t_dtw, centiseconds). It only works with flash attention
        # off (-nfa); with it on, t_dtw comes back -1. Plain -ml 1 timestamps drift early around pauses.
        subprocess.run(["whisper-cli", "-m", str(MODEL), "-f", str(heard), "-l", "en", "-t", "8", "-dtw", "large.v3", "-nfa",
                        "-ojf", "-of", str(tmp / "w")], check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    data = json.loads((tmp / "w.json").read_text())
    sil = silences(wav)
    words = []  # [text, start, segment_end]
    for seg in data.get("transcription", []):
        seg_end = seg["offsets"]["to"] / 1000
        for tk in seg.get("tokens", []):
            txt = tk["text"]
            if txt.startswith("[_") or not txt.strip():
                continue
            t = tk.get("t_dtw", -1)
            t = t / 100 if t is not None and t >= 0 else tk["offsets"]["from"] / 1000
            if txt.startswith(" ") or not words:
                words.append([txt.strip(), t, seg_end])
            else:
                words[-1][0] += txt.strip()  # sub-word piece or punctuation joins the previous word
    out = []
    for k, (text, s, seg_end) in enumerate(words):
        if not text or text[0] in "[(*♪" or "*" in text:  # *sound tags* Whisper writes for hiss or music
            continue
        nxt = words[k + 1][1] if k + 1 < len(words) else seg_end
        e = min(max(nxt, s + 0.08), s + 1.2, max(seg_end, s + 0.08)) if nxt > s else s + 0.25
        s, e = snap(s, max(e, s + 0.05), sil)
        out.append((text, s, e))
    return realign(respread(out, sil), sil)


def realign(ws, sil):
    """Words Whisper placed inside a silent stretch belong to the speech that resumes after it (it stamps the next
    sentence early). Move them, plus the first word after them if it also starts too early, to just after the pause,
    packed up to that word's end in proportion to word length."""
    ws = [list(x) for x in ws]
    for a, b in sil:
        if b - a < 0.25:
            continue
        G = [k for k, x in enumerate(ws) if a + 0.02 < (x[1] + x[2]) / 2 < b - 0.02]
        if not G:
            continue
        k = G[-1] + 1
        grp = G + ([k] if k < len(ws) and ws[k][1] < b + 0.1 else [])
        start = b - 0.03
        end = ws[grp[-1]][2] if grp[-1] != G[-1] else max(ws[G[-1]][2], start + 0.25 * len(G))
        if k < len(ws) and grp[-1] == G[-1]:
            end = min(end, ws[k][1])
        if end - start < 0.08 * len(grp):
            continue
        weights = [len(ws[q][0]) + 2 for q in grp]
        tot, t = float(sum(weights)), start
        for q, wgt in zip(grp, weights):
            d = (end - start) * wgt / tot
            ws[q][1], ws[q][2] = round(t, 3), round(t + d, 3)
            t += d
    return [tuple(x) for x in ws]


def respread(ws, sil):
    """After a long pause Whisper often stamps the first few words of a sentence onto one instant (5 words, 0.05s each).
    Spread such a run from where speech really resumes (end of the silence after the previous word) up to the next
    properly timed word, in proportion to word length. Without this the cut drops those words."""
    ws = [list(x) for x in ws]
    i = 0
    while i < len(ws):
        j = i
        while (j + 1 < len(ws) and abs(ws[j + 1][1] - ws[i][1]) < 0.03
               and ws[j + 1][2] - ws[j + 1][1] < 0.12 and ws[i][2] - ws[i][1] < 0.12):
            j += 1
        if j > i:
            prev_e = ws[i - 1][2] if i > 0 else 0.0
            end = ws[j + 1][1] if j + 1 < len(ws) else ws[j][2] + 0.25 * (j - i + 1)
            # speech resumes at the end of the last pause that sits between the previous word and the next timed word
            ends = [b for a, b in sil if b > prev_e and a < end and b < end - 0.05]
            onset = max(prev_e, max(ends) - 0.03) if ends else prev_e
            n = j - i + 1
            if end - onset < 0.12 * n:  # no room after the pause: borrow time before the run instead
                onset = max(prev_e, end - 0.22 * n)
            weights = [len(ws[k][0]) + 2 for k in range(i, j + 1)]
            tot, t = float(sum(weights)), onset
            for k, wgt in zip(range(i, j + 1), weights):
                d = (end - onset) * wgt / tot
                ws[k][1], ws[k][2] = round(t, 3), round(t + d, 3)
                t += d
        i = j + 1
    return [tuple(x) for x in ws]


def silences(wav: Path):
    """Silent stretches, threshold relative to the clip's loudness (phones and mics differ)."""
    vd = subprocess.run(["ffmpeg", "-hide_banner", "-i", str(wav), "-af", "volumedetect", "-f", "null", "-"],
                        capture_output=True, text=True).stderr
    mean = next((float(l.split("mean_volume:")[1].split()[0]) for l in vd.splitlines() if "mean_volume:" in l), -25.0)
    thr = max(-55.0, min(-28.0, mean - 14))
    sd = subprocess.run(["ffmpeg", "-hide_banner", "-i", str(wav), "-af", f"silencedetect=n={thr:.1f}dB:d=0.15", "-f", "null", "-"],
                        capture_output=True, text=True).stderr
    out, start = [], None
    for l in sd.splitlines():
        if "silence_start:" in l:
            start = float(l.split("silence_start:")[1].split()[0])
        elif "silence_end:" in l and start is not None:
            out.append((max(0.0, start), float(l.split("silence_end:")[1].split()[0])))
            start = None
    return out


def snap(s, e, sil):
    """Whisper stretches words across pauses; pull each word's edges out of silent stretches."""
    for a, b in sil:
        if a < e <= b + 0.02 and a > s + 0.08:
            e = a + 0.03
        if a - 0.02 <= s < b and b < e - 0.08:
            s = b - 0.03
    return round(s, 3), round(max(e, s + 0.05), 3)


def main():
    if len(sys.argv) != 2:
        sys.exit(__doc__)
    project = Path(sys.argv[1]).expanduser().resolve()
    kind, W, H = project_format(project)
    missing = [n for n in SUBFOLDERS if not sub(project, n).is_dir()]
    if missing:
        sys.exit(f"ASK_USER: {project.name} is missing {', '.join(missing)}. Was it copied from PROJECT TEMPLATE?")
    vids = raw_videos(project)
    if not vids:
        sys.exit(f"NO_FOOTAGE: RAW INPUTS in {project.name} has no video files. Ask the user once.")
    if not MODEL.exists():
        sys.exit(f"MISSING_MODEL: {MODEL} not found. Download (~3.1 GB, ask first): curl -L -o {MODEL} {MODEL_URL}")

    w = work(project)
    smap = sync.run(project)  # external mic files in RAW INPUTS: line them up first, then transcribe the mic audio
    words, readable, index = [], [], []
    for k, v in enumerate(vids):
        with tempfile.TemporaryDirectory() as tmp:
            ws = whisper(audio_source(project, v), Path(tmp))
        start = len(words)
        for text, s, e in ws:
            words.append({"i": len(words), "src": k, "w": text, "s": round(s, 3), "e": round(e, 3)})
        clip = words[start:]
        readable.append(f"=== {v.name} ({fmt_ts(duration(v))}) ===")
        index.append(f"=== src {k}: {v.name} ===")
        line, n = [], 0
        for j, wd in enumerate(clip):
            line.append(wd)
            nxt = clip[j + 1] if j + 1 < len(clip) else None
            if nxt is None or wd["w"][-1:] in ".?!" or nxt["s"] - wd["e"] > 0.6:
                txt = " ".join(x["w"] for x in line)
                readable.append(f"[{fmt_ts(line[0]['s'])}] {txt}")
                index.append(f"L{n:03d}  w{line[0]['i']}-w{line[-1]['i']}  {line[0]['s']:.2f}-{line[-1]['e']:.2f}s  {txt}")
                line, n = [], n + 1
        readable.append("")

    (w / "words.json").write_text(json.dumps(words))
    (w / "transcript_index.txt").write_text("\n".join(index) + "\n")
    (sub(project, "TRANSCRIPTIONS") / "transcript.txt").write_text("\n".join(readable))
    meta_f = w / "meta.json"
    meta = json.loads(meta_f.read_text()) if meta_f.exists() else {}
    meta.update({"name": project.name, "project": str(project), "format": kind, "width": W, "height": H,
                 "brand": BRAND.get("brand", ""), "raw": [v.name for v in vids],
                 "mic": {k: {"audio": e["audio"], "offset": e["offset"]} for k, e in smap.items()}})
    meta_f.write_text(json.dumps(meta, indent=1))
    print(f"{len(words)} words from {len(vids)} clip(s), format {kind} {W}x{H} -> TRANSCRIPTIONS/transcript.txt")


if __name__ == "__main__":
    main()
