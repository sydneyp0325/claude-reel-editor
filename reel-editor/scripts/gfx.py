#!/usr/bin/env python3
"""Motion graphics helper (HyperFrames 0.9.40, pinned).

  gfx.py new    "<project>" <name> <overlay|split|full|scene> <seconds>
        Scaffold DRAFTS/_work/gfx/<name>/ with a blank shell that already has your brand font and colors (brand.json):
        overlay = 1080x1920 transparent (or 1920x1080 long form), split = top half, full = whole frame.
        Then replace the BODY / CSS / TIMELINE placeholders in its index.html.
        scene = the 1080x1120 area above a speaker window (layout pip), for graphics with fast camera moves:
        always rendered with motion blur, padded to the full frame, never shrunk by gfx_safe_scale.
  gfx.py render "<project>" <name> [--draft] [--blur]
        Lint (stops on errors), then render at the raw footage's frame rate:
        overlay -> <name>.mov (ProRes 4444 with alpha), split/full -> <name>.mp4. Prints GFX=<path>.
        --blur (split/full; a scene always has it) renders at ~240 fps and blends down for real motion blur. Use it
        when something moves fast; it takes about twice as long. --draft is a quick low-quality pass without blur:
        use it until layout and timing are right.
  gfx.py sheet  "<project>" <name> <t1> [t2 ...]
        Contact sheet of the rendered graphic at those seconds (overlays composited on grey so you can
        see them). Prints SHEET=<png>; look at it before using the graphic.

Wire the result into edl.json: overlay -> "overlays", split -> "broll" with layout split_top + split 0.5,
full -> "broll" with layout full, scene -> "broll" with layout pip. Anchor every one to words (from_word / to_word).

From a Python script (see references/gfx-examples.py):  import gfx; gfx.write(project, name, kind, seconds, css, body, js)
"""
import json
import os
import shutil
import subprocess
import sys
from fractions import Fraction
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import common  # noqa: E402
from common import BRAND, graphics_font, probe, raw_videos, work  # noqa: E402

HF = "hyperframes@0.9.40"
ENV = {**os.environ, "npm_config_before": "2026-11-13T00:45:00Z", "HYPERFRAMES_SKIP_SKILLS": "1", "HYPERFRAMES_NO_TELEMETRY": "1"}

# {{ }} are literal braces: the string goes through str.format. The /* CSS */, <!-- BODY --> and // TIMELINE markers stay.
SHELL = """<!doctype html>
<html lang="en">
<head>
<meta charset="UTF-8" />
<meta name="viewport" content="width={W}, height={H}" />
<script src="https://cdn.jsdelivr.net/npm/gsap@3.15.0/dist/gsap.min.js"></script>
<style>
  @font-face {{ font-family: "Brand"; src: url("{FONTFILE}"); font-weight: 100 900; }}
  :root {{ --accent: {ACCENT}; --on-accent: {ON_ACCENT}; --bg: {DARK}; --light: {LIGHT}; --mute: rgba(255,255,255,.62); }}
  * {{ margin: 0; padding: 0; box-sizing: border-box; }}
  html, body {{ width: {W}px; height: {H}px; overflow: hidden; background: {BG}; }}
  #root {{ position: relative; width: 100%; height: 100%; font-family: "Brand", sans-serif; color: #fff; }}
  .scene {{ position: absolute; inset: 0; }}
  .h {{ font-weight: 800; letter-spacing: -0.035em; }}
  .glass {{ background: rgba(20, 20, 27, .80); border: 1px solid rgba(255,255,255,.10); border-radius: 28px;
           box-shadow: 0 22px 60px rgba(0,0,0,.45), inset 0 1px 0 rgba(255,255,255,.06); }}
  .abs {{ position: absolute; }}
  /* CSS */
</style>
</head>
<body>
<div id="root" data-composition-id="main" data-start="0" data-duration="{D}" data-width="{W}" data-height="{H}">
  <div class="clip scene" data-start="0" data-duration="{D}" data-track-index="0">
    <!-- BODY -->
  </div>
</div>
<script>
  window.__timelines = window.__timelines || {{}};
  const tl = gsap.timeline({{ paused: true }});
  const rnd = (i) => {{ const x = Math.sin(i * 12.9898 + 4.1) * 43758.5453; return x - Math.floor(x); }};
  const fmt = (n) => Math.round(n).toLocaleString("en-US");
  // beats are seconds from the start of this graphic (word time minus the graphic's first word time)
  // TIMELINE
  window.__timelines["main"] = tl;
  tl.seek(0);
</script>
</body>
</html>
"""


def on_color(hex_color):
    """Near-black or white, whichever reads better on this color."""
    r, g, b = (int(hex_color.lstrip("#")[i:i + 2], 16) / 255 for i in (0, 2, 4))
    lin = [c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4 for c in (r, g, b)]
    lum = 0.2126 * lin[0] + 0.7152 * lin[1] + 0.0722 * lin[2]
    return "#0B0B0C" if lum > 0.18 else "#FFFFFF"


def scaffold(project, name, kind, dur):
    """Create (or reset) the HyperFrames project for one graphic; returns its folder."""
    meta = json.loads((work(project) / "meta.json").read_text())
    W, H = meta["width"], meta["height"]
    if kind == "split":
        H //= 2
    elif kind == "scene":
        W, H = 1080, 1120
    elif kind not in ("overlay", "full"):
        sys.exit(f"unknown kind '{kind}': use overlay, split, full or scene")
    font = graphics_font()
    if not font or not font.exists():
        sys.exit(f"MISSING_FONT: {font or 'Inter'} not found. Run reel-setup's doctor.py, or fix graphics_font in brand.json.")
    g = gdir(project)
    d = g / name
    if not d.exists():
        r = hf(["init", name, "--example", "blank", "--non-interactive"], g)
        if r.returncode != 0:
            sys.exit("hyperframes init failed:\n" + r.stderr[-1500:])
    fontfile = "brand-font" + font.suffix.lower()
    shutil.copy(font, d / fontfile)
    (d / "index.html").write_text(SHELL.format(
        W=W, H=H, D=round(dur, 2), BG={"overlay": "transparent", "scene": "#000"}.get(kind, "var(--bg)"), FONTFILE=fontfile,
        ACCENT=BRAND["accent"], ON_ACCENT=on_color(BRAND["accent"]), DARK=BRAND["dark"], LIGHT=BRAND["light"]))
    (d / "gfx.json").write_text(json.dumps({"kind": kind, "width": W, "height": H, "duration": dur}))
    return d


def write(project, name, kind, dur, css, body, js):
    """Scaffold a graphic and fill in its CSS, HTML and GSAP timeline in one go."""
    f = scaffold(Path(project).expanduser().resolve(), name, kind, dur) / "index.html"
    html = f.read_text()
    for marker, text in (("/* CSS */", css), ("<!-- BODY -->", body), ("// TIMELINE", js)):
        html = html.replace(marker, text, 1)
    f.write_text(html)
    return f


def hf(args, cwd):
    return subprocess.run(["npx", "-y", HF, *args], cwd=cwd, env=ENV, capture_output=True, text=True)


def gdir(project):
    d = work(project) / "gfx"
    d.mkdir(exist_ok=True)
    return d


def kind_of(d: Path):
    m = d / "gfx.json"
    return json.loads(m.read_text())["kind"] if m.exists() else "overlay"


def main():
    if len(sys.argv) < 4:
        sys.exit(__doc__)
    cmd, project, name = sys.argv[1], Path(sys.argv[2]).expanduser().resolve(), sys.argv[3]
    meta = json.loads((work(project) / "meta.json").read_text())
    FW, FH = meta["width"], meta["height"]
    g = gdir(project)
    d = g / name

    if cmd == "new":
        kind, dur = sys.argv[4], float(sys.argv[5])
        scaffold(project, name, kind, dur)
        info = json.loads((d / "gfx.json").read_text())
        print(f"NEW={d / 'index.html'}  ({kind} {info['width']}x{info['height']}, {dur:.2f}s)")

    elif cmd == "render":
        lint = hf(["lint", name, "--json"], g)
        out = lint.stdout
        try:
            data = json.loads(out[out.index("{"):])
            errs = [f for f in data.get("findings", data.get("results", [])) if f.get("severity") == "error"]
        except ValueError:
            errs = []
        if errs:
            sys.exit("LINT_ERRORS:\n" + "\n".join(f"{e.get('code')}: {e.get('message')}" for e in errs))
        vs = next(s for s in probe(raw_videos(project)[0])["streams"] if s.get("codec_type") == "video")
        fps = vs.get("r_frame_rate", "30/1")
        kind = kind_of(d)
        if kind == "overlay":
            out_f, extra = g / f"{name}.mov", ["--format", "mov"]
        else:
            out_f, extra = g / f"{name}.mp4", ["--quality", "delivery"]
        draft = "--draft" in sys.argv
        final_f, mult = out_f, 1
        if "--blur" in sys.argv and kind == "overlay":
            sys.exit("--blur works on split, full and scene graphics; an overlay keeps its transparency and can't be blended.")
        blend = kind == "scene" or (kind != "overlay" and ("--blur" in sys.argv or draft))  # goes through a second pass
        if blend:
            mult = 1 if draft else max(1, int(240 // float(Fraction(fps))))
            out_f, extra = g / f".{name}.hi.mp4", ["--quality", "draft" if draft else "looks"]
            out_f.unlink(missing_ok=True)
        r = hf(["render", name, "-o", str(out_f), "--fps", str(Fraction(fps) * mult), "--quiet", *extra], g)
        if r.returncode != 0 or not out_f.exists():
            sys.exit("render failed:\n" + (r.stderr or r.stdout)[-2000:])
        if blend:
            # shutter: average ~70% of the sub-frames of each output frame; a scene is padded to the full frame (the speaker window goes below)
            n = max(1, round(mult * 0.7))
            blur = f"tmix=frames={n},select='not(mod(n-{n - 1}\\,{mult}))',setpts=N/({fps})/TB," if mult > 1 else ""
            pad = f"pad={FW}:{FH}:0:0:color=black," if kind == "scene" else ""
            p = subprocess.run(["ffmpeg", "-hide_banner", "-loglevel", "error", "-y", "-i", str(out_f), "-vf",
                                f"{blur}{pad}format=yuv420p", "-r", fps, "-c:v", "libx264", "-crf", "12", str(final_f)],
                               capture_output=True, text=True)
            out_f.unlink(missing_ok=True)
            if p.returncode:
                sys.exit("motion blur pass failed:\n" + p.stderr[-1500:])
            out_f = final_f
        print(f"GFX={out_f.relative_to(project)}" + ("  DRAFT quality: render again without --draft before the review" if draft and blend else ""))

    elif cmd == "sheet":
        times = sys.argv[4:]
        kind = kind_of(d)
        f = g / (f"{name}.mov" if kind == "overlay" else f"{name}.mp4")
        tiles = []
        for k, t in enumerate(times):
            png = g / f".{name}.{k}.png"
            vf = (f"[1:v]trim=start={t},setpts=PTS-STARTPTS[o];[0][o]overlay=format=auto,scale=270:-1"
                  if kind == "overlay" else f"[0:v]trim=start={t},setpts=PTS-STARTPTS,scale=270:-1")
            inputs = (["-f", "lavfi", "-i", f"color=c=0x556070:s={FW}x{FH}:d=1", "-i", str(f)] if kind == "overlay" else ["-i", str(f)])
            subprocess.run(["ffmpeg", "-hide_banner", "-loglevel", "error", "-y", *inputs, "-filter_complex", vf, "-frames:v", "1", str(png)], check=True)
            tiles.append(png)
        sheet = g / f".{name}.sheet.png"
        args = sum((["-i", str(p)] for p in tiles), [])
        flt = f"hstack={len(tiles)}" if len(tiles) > 1 else "null"
        subprocess.run(["ffmpeg", "-hide_banner", "-loglevel", "error", "-y", *args, "-filter_complex", flt, str(sheet)], check=True)
        for p in tiles:
            p.unlink()
        print(f"SHEET={sheet}")
    else:
        sys.exit(__doc__)


if __name__ == "__main__":
    main()
