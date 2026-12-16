#!/usr/bin/env python3
"""Study reference reels, so a style can be written from what is really in them.

  study.py <style-slug> <link-or-file> [more ...]
        Fetch each reference into reel-setup/work/<style-slug>/ as ref1, ref2, ... and write next to it, in ref<N>/:
          overview-1.jpg ...  the whole reel as a contact sheet, each frame stamped with its time
          shots.jpg           one frame from the middle of every shot (shows layouts and how often they repeat)
          samples.jpg         8 larger frames, to read captions and graphics properly
          captions.jpg        2 seconds at 12 frames a second, to see how captions change
          study.json          size, fps, length, loudness, cut times, shot lengths
          transcript.txt, words.json   what is said, with word times (if Whisper is installed)
        Running it again with more references adds them.
  study.py moment <file> <t> [--span 3] [--frames 24]
        A dense strip around one timestamp (14, 14.5 or 0:14): a third of the span before it, the rest after.
        Motion only shows at this density. For a fast move use --span 1, which is every frame of a 24 fps reel.
  study.py compare <reference> <t> <yours> <t> [--span 3]
        Both moments side by side: an mp4 to show the user and a strip to check yourself.
"""
import argparse
import json
import re
import shutil
import statistics
import subprocess
import sys
import tempfile
from pathlib import Path

EDITOR = Path(__file__).resolve().parents[2] / "reel-editor"
sys.path.insert(0, str(EDITOR / "scripts"))
from common import VIDEO_EXT, has_audio  # noqa: E402

WORK = Path(__file__).resolve().parents[1] / "work"
CUT = 0.16  # scene-change score that counts as a cut; punch-ins on the same shot score low
STAMP_FONT = next((f for f in ("/System/Library/Fonts/Supplemental/Arial Bold.ttf", "/System/Library/Fonts/Helvetica.ttc") if Path(f).exists()), None)


def ff(*args):
    return subprocess.run(["ffmpeg", "-hide_banner", "-y", *map(str, args)], capture_output=True, text=True)


def seconds(t):
    try:
        out = 0.0
        for part in str(t).split(":"):
            out = out * 60 + float(part)
        return out
    except ValueError:
        sys.exit(f"'{t}' is not a timestamp: use 14, 14.5 or 0:14")


def clock(t):
    return f"{int(t // 60)}:{t % 60:04.1f}"


def info(f):
    r = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries",
                        "stream=width,height,avg_frame_rate,duration:stream_side_data=rotation:format=duration", "-of", "json", str(f)],
                       capture_output=True, text=True)
    try:
        d = json.loads(r.stdout)
        s = d["streams"][0]
        num, _, den = s["avg_frame_rate"].partition("/")
        w, h = s["width"], s["height"]
        if any(abs(int(x.get("rotation", 0))) % 180 == 90 for x in s.get("side_data_list", [])):
            w, h = h, w
        return {"width": w, "height": h, "fps": round(float(num) / float(den or 1), 3), "duration": round(float(s.get("duration") or d["format"]["duration"]), 2)}
    except (KeyError, IndexError, ValueError, ZeroDivisionError):
        sys.exit(f"NOT_A_VIDEO: can't read {f}")


def sheet(f, times, cols, cell, dest):
    """Grid of the frames at `times`, each stamped with its time. Frames are grabbed one by one, then tiled, so odd
    sizes, variable frame rates and ffmpeg's own tile limits don't matter."""
    v = info(f)
    cell_h = max(2, round(cell * v["height"] / v["width"] / 2) * 2)
    with tempfile.TemporaryDirectory() as tmp:
        n = 0
        for t in times:
            t = min(max(0.0, t), max(0.0, v["duration"] - 0.06))
            stamp = ""
            if STAMP_FONT:
                stamp = (f",drawtext=fontfile='{STAMP_FONT}':text='{clock(t).replace(':', chr(92) + ':')}':x=6:y=6:fontsize={max(16, cell // 13)}"
                         ":fontcolor=white:box=1:boxcolor=black@0.7:boxborderw=5")
            png = Path(tmp) / f"{n:04d}.png"
            base = f"scale={cell}:{cell_h},setsar=1"
            r = ff("-v", "error", "-ss", f"{t:.3f}", "-i", f, "-frames:v", 1, "-vf", base + stamp, png)
            if not png.exists() and stamp:  # an ffmpeg without drawtext: no stamps, the times are still in the output below
                r = ff("-v", "error", "-ss", f"{t:.3f}", "-i", f, "-frames:v", 1, "-vf", base, png)
            if png.exists():
                n += 1
        if not n:
            sys.exit(f"couldn't read any frames from {f}:\n{r.stderr[-500:]}")
        rows = -(-n // cols)
        r = ff("-v", "error", "-framerate", 1, "-i", Path(tmp) / "%04d.png", "-vf", f"tile={cols}x{rows}:padding=6:color=0x202020", "-frames:v", 1, "-q:v", 3, dest)
        if r.returncode:
            sys.exit(f"contact sheet failed:\n{r.stderr[-500:]}")
    return dest


def spread(a, b, n):
    return [a + (b - a) * (k + 0.5) / n for k in range(n)]


def grid(v, portrait, landscape):
    return portrait if v["height"] >= v["width"] else landscape


def cuts(f):
    """Times where the picture changes at once. An estimate: hard cuts are reliable, punch-ins on one shot may be missed."""
    r = ff("-i", f, "-an", "-vf", f"scale=240:-2,select='gt(scene,{CUT})',showinfo", "-f", "null", "-")
    out = []
    for t in (float(x) for x in re.findall(r"pts_time:\s*([\d.]+)", r.stderr)):
        if t > 0.1 and (not out or t - out[-1] > 0.2):
            out.append(round(t, 2))
    return out


def loudness(f):
    if not has_audio(f):
        return None
    vals = re.findall(r"I:\s+(-?[\d.]+) LUFS", ff("-i", f, "-vn", "-af", "ebur128=framelog=quiet", "-f", "null", "-").stderr)
    return float(vals[-1]) if vals else None


def transcript(f, d):
    """Word-timed transcript with the editor's own Whisper step. Returns the words, or None with a printed reason."""
    import transcribe
    if not has_audio(f):
        return None, "no audio"
    if not transcribe.MODEL.exists() or not shutil.which("whisper-cli"):
        return None, "Whisper isn't installed yet (run doctor.py)"
    try:
        with tempfile.TemporaryDirectory() as tmp:
            ws = transcribe.whisper(f, Path(tmp))
    except (subprocess.CalledProcessError, OSError, ValueError, KeyError) as e:
        return None, f"Whisper failed: {e}"
    (d / "words.json").write_text(json.dumps([{"w": w, "s": round(s, 2), "e": round(e, 2)} for w, s, e in ws]))
    lines, line = [], []
    for k, (w, s, e) in enumerate(ws):
        line.append((w, s))
        if w[-1:] in ".?!" or k + 1 == len(ws) or ws[k + 1][1] - e > 0.6:
            lines.append(f"[{clock(line[0][1])}] " + " ".join(x for x, _ in line))
            line = []
    (d / "transcript.txt").write_text("\n".join(lines) + "\n")
    return ws, None


def fetch(src, dest):
    """Copy a local file or download a link to dest (.mp4 or the file's own extension). Returns the path, or None."""
    if not re.match(r"https?://", src):
        p = Path(src).expanduser()
        if not p.is_file() or p.suffix.lower() not in VIDEO_EXT:
            print(f"NOT_FOUND: {src} is not a video file on this Mac or a link.")
            return None
        out = dest.with_suffix(p.suffix.lower())
        shutil.copy(p, out)
        return out
    if not shutil.which("yt-dlp"):
        print("DOWNLOAD_FAILED: yt-dlp isn't installed (run doctor.py).")
        return None
    out = dest.with_suffix(".mp4")
    r = subprocess.run(["yt-dlp", "--no-playlist", "--no-warnings", "-q", "-S", "res:1080,vcodec:h264,ext:mp4", "--merge-output-format", "mp4",
                        "--remux-video", "mp4", "-o", str(out), "--", src], capture_output=True, text=True)
    if r.returncode or not out.exists():
        print(f"DOWNLOAD_FAILED: {src}\n  {(r.stderr.strip().splitlines() or ['no reason given'])[-1][:300]}\n"
              "  Ask the user to play the reel full screen, record it (Screen Recording on the phone, or Cmd+Shift+5 on the Mac, "
              "with sound), and give the path to that file instead.")
        return None
    return out


def study(slug, sources):
    if not re.fullmatch(r"[a-z0-9]+(-[a-z0-9]+)*", slug) or slug in ("generic", "moment", "compare", "moments"):
        sys.exit(f"'{slug}' can't be a style slug: use lowercase letters, digits and dashes, like calm-explainer")
    home = WORK / slug
    home.mkdir(parents=True, exist_ok=True)
    refs_f = home / "refs.json"
    refs = json.loads(refs_f.read_text()) if refs_f.exists() else {}  # name -> where it came from
    failed = 0
    for src in sources:
        name = next((n for n, s in refs.items() if s == src), f"ref{len(refs) + 1}")
        f = next((p for p in home.glob(f"{name}.*") if p.suffix.lower() in VIDEO_EXT), None) or fetch(src, home / name)
        if not f:
            failed += 1
            continue
        refs[name] = src
        refs_f.write_text(json.dumps(refs, indent=1))
        d = home / name
        d.mkdir(exist_ok=True)
        v = info(f)
        dur = v["duration"]
        cut = [c for c in cuts(f) if c < dur - 0.1]
        edges = [0.0] + cut + [dur]
        shots = [round(b - a, 2) for a, b in zip(edges, edges[1:])]
        ws, why = transcript(f, d)
        wpm = round(len(ws) / max(1, ws[-1][2] - ws[0][1]) * 60) if ws else None
        facts = {"source": src, "file": str(f), **v, "loudness_lufs": loudness(f), "cuts": cut, "shot_count": len(shots),
                 "median_shot": round(statistics.median(shots), 2), "shortest_shot": min(shots), "longest_shot": max(shots), "words_per_minute": wpm}
        (d / "study.json").write_text(json.dumps(facts, indent=1))
        # a frame every second or so, 32 to a sheet, at most 4 sheets
        cols, cell, per = grid(v, (8, 230, 32), (5, 380, 30))
        for old in d.glob("overview-*.jpg"):
            old.unlink()
        count = max(8, min(4 * per, round(dur)))
        times = spread(0, dur, count)
        sheets = [sheet(f, times[k:k + per], cols, cell, d / f"overview-{k // per + 1}.jpg") for k in range(0, count, per)]
        mids = [(a + b) / 2 for a, b in zip(edges, edges[1:])]
        if len(mids) > 40:
            mids = mids[::-(-len(mids) // 40)]
        sheet(f, mids, cols, cell, d / "shots.jpg")
        sheet(f, spread(0, dur, 8), *grid(v, (4, 480), (2, 900)), d / "samples.jpg")
        start = min(max(0, dur * 0.4), max(0, dur - 2))
        sheet(f, [start + k / 12 for k in range(24)], *grid(v, (6, 320), (4, 480)), d / "captions.jpg")
        print(f"{name}: {v['width']}x{v['height']} {v['fps']} fps, {dur:.1f}s, {facts['loudness_lufs']} LUFS, {len(shots)} shots "
              f"(median {facts['median_shot']}s, {min(shots)}-{max(shots)}s), {f'{wpm} words/min' if wpm else 'no transcript: ' + (why or 'no speech')}")
        print(f"  FILE={f}\n  LOOK={d}  (overview-1..{len(sheets)}.jpg, shots.jpg, samples.jpg, captions.jpg, study.json{', transcript.txt' if ws else ''})")
    if failed:
        sys.exit(f"{failed} of {len(sources)} references couldn't be fetched (see above).")


def window(t, span, dur):
    a = max(0.0, min(t - span / 3, dur - span))
    return a, min(span, dur - a)


def moment(f, t, span, frames, dest=None):
    f = Path(f).expanduser().resolve()
    v = info(f)
    if not 0 <= t <= v["duration"]:
        sys.exit(f"{clock(t)} is past the end: {f.name} is {clock(v['duration'])} long. Check the timestamp with the user.")
    a, span = window(t, span, v["duration"])
    if not dest:
        d = f.parent / f.stem if f.is_relative_to(WORK) else WORK / "moments"
        d.mkdir(parents=True, exist_ok=True)
        dest = d / f"moment-{f.stem}-{t:.1f}s-span{span:g}.jpg"
    frames = max(2, min(60, frames))
    sheet(f, [a + span * k / frames for k in range(frames)], *grid(v, (8, 230), (4, 480)), dest)
    print(f"MOMENT={dest}  ({clock(a)}-{clock(a + span)}, {frames} frames, one every {span / frames * 1000:.0f} ms)")


def compare(fa, ta, fb, tb, span):
    WORK.joinpath("moments").mkdir(parents=True, exist_ok=True)
    cells, inputs = [], []
    with tempfile.TemporaryDirectory() as tmp:
        for k, (f, t) in enumerate(((fa, ta), (fb, tb))):
            f = Path(f).expanduser().resolve()
            v = info(f)
            a, s = window(t, span, v["duration"])
            inputs += ["-ss", f"{a:.3f}", "-t", f"{s:.3f}", "-i", f]
            cells.append(sheet(f, [a + s * n / 12 for n in range(12)], 12, 160, Path(tmp) / f"{k}.jpg"))
        stem = WORK / "moments" / f"compare-{Path(fa).stem}-{ta:.1f}s-{Path(fb).stem}-{tb:.1f}s"
        r = ff("-v", "error", *inputs, "-filter_complex", "".join(f"[{k}:v]fps=30,scale=-2:1280,setsar=1,setpts=PTS-STARTPTS[v{k}];" for k in (0, 1)) +
               "[v0][v1]hstack=inputs=2,pad=ceil(iw/2)*2:ih[v]", "-map", "[v]", "-c:v", "libx264", "-crf", 18, "-pix_fmt", "yuv420p", f"{stem}.mp4")
        if r.returncode:
            sys.exit("compare failed:\n" + r.stderr[-800:])
        ff("-v", "error", "-i", cells[0], "-i", cells[1], "-filter_complex", "vstack", "-frames:v", 1, "-q:v", 3, f"{stem}.jpg")
    print(f"COMPARE={stem}.mp4  (reference left, yours right, no sound)\nSTRIP={stem}.jpg  (reference on top)")


def main():
    if len(sys.argv) < 3:
        sys.exit(__doc__)
    ap = argparse.ArgumentParser(usage=__doc__)
    cmd = sys.argv[1]
    if cmd == "moment":
        ap.add_argument("file")
        ap.add_argument("t", type=seconds)
        ap.add_argument("--span", type=float, default=3)
        ap.add_argument("--frames", type=int, default=24)
        a = ap.parse_args(sys.argv[2:])
        moment(a.file, a.t, a.span, a.frames)
    elif cmd == "compare":
        ap.add_argument("ref")
        ap.add_argument("t1", type=seconds)
        ap.add_argument("yours")
        ap.add_argument("t2", type=seconds)
        ap.add_argument("--span", type=float, default=3)
        a = ap.parse_args(sys.argv[2:])
        compare(a.ref, a.t1, a.yours, a.t2, a.span)
    else:
        study(cmd, sys.argv[2:])


if __name__ == "__main__":
    main()
