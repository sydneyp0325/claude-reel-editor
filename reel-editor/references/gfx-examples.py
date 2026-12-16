#!/usr/bin/env python3
"""Worked examples for the generic style: five simple HyperFrames graphics, each a function you can import or copy.

Try one with its sample text (writes the HyperFrames project into DRAFTS/_work/gfx/, then render it with gfx.py):
  gfx-examples.py "<project>" <label|stat|list|cta>      or:  gfx-examples.py "<project>" shot <image> "<title>"

For a real edit, put a script in the project (DRAFTS/_work/build_gfx.py) that calls them with the speaker's own
words and beat times from v<N>.timeline.json (word time minus the graphic's first word time):

  import importlib.util
  spec = importlib.util.spec_from_file_location("ex", "<skill>/references/gfx-examples.py")
  ex = importlib.util.module_from_spec(spec); spec.loader.exec_module(ex)
  ex.stat(project, "g2-hours", 3.4, value=12, suffix=" hours", label="Saved every week", land=0.8)

What they share, worth keeping in your own:
- Colors and font come from brand.json through gfx.write(): use var(--accent), var(--on-accent), var(--bg), var(--mute).
- Frame 1 already shows something. A graphic that opens on an empty background reads as a glitch.
- One thing at a time, big. Nothing under 34px on a 1080-wide frame.
- Full-frame cards keep everything between y 260 and y 1200, so they clear Instagram's header and the captions.
- The whole card creeps in by 3-4% while it is up, so it never sits dead still.
"""
import html
import json
import shutil
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import gfx  # noqa: E402

esc = html.escape
PUSH = 'tl.fromTo("#card", {{ scale: 1 }}, {{ scale: 1.035, duration: {D}, ease: "none" }}, 0);\n'
CARD = """
  #glow { left: -200px; top: -300px; width: 1480px; height: 1300px; opacity: .16;
          background: radial-gradient(closest-side, var(--accent), transparent); }
  #card { left: 80px; top: 260px; width: 920px; height: 940px; display: flex; flex-direction: column; justify-content: center; }
"""


def label(project, name, secs, title, sub):
    """Lower-third name or topic label. Overlay; sits under the caption line, clear of Instagram's buttons and username."""
    css = """
  #lab { left: 80px; top: 1420px; width: 820px; height: 160px; overflow: hidden; }
  #bar { left: 0; top: 0; width: 10px; height: 160px; background: var(--accent); border-radius: 5px; }
  #panel { left: 26px; top: 0; height: 160px; padding: 0 40px; border-radius: 18px; background: rgba(11,11,12,.88);
           display: flex; flex-direction: column; justify-content: center; white-space: nowrap; }
  #panel .t { font-size: 54px; line-height: 1.1; }
  #panel .s { font-size: 36px; line-height: 1.2; font-weight: 500; margin-top: 8px; color: rgba(255,255,255,.8); }
"""
    body = f"""<div id="lab" class="abs"><div id="panel" class="abs"><div class="t h">{esc(title)}</div><div class="s">{esc(sub)}</div></div>
    <div id="bar" class="abs"></div></div>"""
    js = f"""
  tl.fromTo("#bar", {{ scaleY: 0, transformOrigin: "50% 100%" }}, {{ scaleY: 1, duration: 0.25, ease: "power3.out" }}, 0);
  tl.fromTo("#panel", {{ x: -860 }}, {{ x: 0, duration: 0.45, ease: "expo.out" }}, 0.1);
  tl.to("#panel", {{ x: -860, duration: 0.3, ease: "power3.in" }}, {secs - 0.42});
  tl.to("#bar", {{ scaleY: 0, duration: 0.15, ease: "power2.in" }}, {secs - 0.16});
"""
    return gfx.write(project, name, "overlay", secs, css, body, js)


def stat(project, name, secs, value, label, prefix="", suffix="", land=0.8):
    """One number the speaker says, counting up to land on the word. Full frame. `land` = when the number is said."""
    text = f"{prefix}{value:,}{suffix}"
    size = min(340, int(920 / (0.56 * len(text))))
    css = CARD + f"""
  #num {{ font-size: {size}px; line-height: 1; color: var(--accent); font-variant-numeric: tabular-nums; white-space: nowrap; }}
  #rule {{ width: 920px; height: 8px; border-radius: 4px; background: rgba(255,255,255,.14); margin: 48px 0 44px; overflow: hidden; }}
  #fill {{ width: 920px; height: 8px; background: var(--accent); }}
  #lbl {{ font-size: 68px; line-height: 1.12; }}
"""
    body = f"""<div id="glow" class="abs"></div><div id="card" class="abs">
      <div id="num" class="h">{esc(prefix)}0{esc(suffix)}</div><div id="rule"><div id="fill"></div></div><div id="lbl" class="h">{esc(label)}</div></div>"""
    js = PUSH.format(D=secs) + f"""
  const c = {{ v: 0 }}, num = document.getElementById("num");
  tl.to(c, {{ v: {value}, duration: {land}, ease: "power3.out", onUpdate: () => {{ num.textContent = {json.dumps(prefix)} + fmt(c.v) + {json.dumps(suffix)}; }} }}, 0);
  tl.fromTo("#fill", {{ scaleX: 0, transformOrigin: "0% 50%" }}, {{ scaleX: 1, duration: {land}, ease: "power3.out" }}, 0);
"""
    return gfx.write(project, name, "full", secs, css, body, js)


def list_card(project, name, secs, title, items, beats):
    """A short list (2-4 items) that builds as the speaker says each one. Full frame. beats = seconds each item is said."""
    css = CARD + """
  #ttl { font-size: 84px; line-height: 1.05; margin-bottom: 56px; }
  .row { display: flex; align-items: center; gap: 32px; height: 132px; }
  .n { flex: none; width: 84px; height: 84px; border-radius: 22px; display: flex; align-items: center; justify-content: center;
       background: var(--accent); color: var(--on-accent); font-size: 46px; }
  .x { font-size: 56px; line-height: 1.08; }
"""
    rows = "".join(f'<div class="row" id="r{k}"><div class="n h">{k + 1}</div><div class="x h">{esc(t)}</div></div>' for k, t in enumerate(items))
    body = f'<div id="glow" class="abs"></div><div id="card" class="abs"><div id="ttl" class="h">{esc(title)}</div>{rows}</div>'
    js = PUSH.format(D=secs)
    for k, b in enumerate(beats):
        js += f'  tl.fromTo("#r{k}", {{ x: -70, opacity: 0 }}, {{ x: 0, opacity: 1, duration: 0.35, ease: "expo.out", immediateRender: true }}, {max(0, b - 0.1):.2f});\n'
        if k:  # the one being talked about stays bright
            js += f'  tl.to("#r{k - 1}", {{ opacity: 0.45, duration: 0.25, ease: "power2.out" }}, {max(0, b - 0.1):.2f});\n'
    js += f'  tl.to(".row", {{ opacity: 1, duration: 0.3, ease: "power2.out" }}, {min(secs - 0.4, beats[-1] + 1.0):.2f});\n'
    return gfx.write(project, name, "full", secs, css, body, js)


def shot(project, name, secs, image, title, focus=(0.5, 0.3), zoom=1.5, at=0.6):
    """A real screenshot or logo (from ASSETS or fetch_asset.py), pushing in on the part being talked about. Full frame.
    focus = that part as (x, y) fractions of the image; zoom=1 for a logo."""
    css = CARD + f"""
  #card {{ justify-content: flex-start; }}
  #ttl {{ font-size: 68px; line-height: 1.08; margin-bottom: 44px; }}
  #frame {{ position: relative; width: 920px; height: 700px; border-radius: 28px; overflow: hidden; background: #fff; box-shadow: 0 30px 80px rgba(0,0,0,.5); }}
  #img {{ position: absolute; left: 0; top: 0; width: 920px; {"" if zoom > 1 else "height: 700px; object-fit: contain; padding: 110px;"} }}
"""
    body = f'<div id="glow" class="abs"></div><div id="card" class="abs"><div id="ttl" class="h">{esc(title)}</div><div id="frame"><img id="img" src="shot{Path(image).suffix}" /></div></div>'
    js = PUSH.format(D=secs)
    if zoom > 1:
        js += f"""  const im = document.getElementById("img"), z = {zoom};
  const h = {json.dumps(_height(image, 920))};  // image height at 920 wide
  const clamp = (v, lo) => Math.max(lo, Math.min(0, v));
  tl.fromTo("#img", {{ x: 0, y: 0, scale: 1, transformOrigin: "0 0" }}, {{ scale: z, x: clamp(460 - {focus[0]} * 920 * z, 920 - 920 * z),
    y: clamp(350 - {focus[1]} * h * z, Math.min(0, 700 - h * z)), duration: 0.8, ease: "expo.inOut" }}, {max(0, at - 0.5):.2f});
"""
    f = gfx.write(project, name, "full", secs, css, body, js)
    shutil.copy(image, f.parent / f"shot{Path(image).suffix}")
    return f


def _height(image, width):
    from common import probe
    s = next(x for x in probe(Path(image))["streams"] if x.get("width"))
    return round(width * s["height"] / s["width"])


def cta(project, name, secs, lead, keyword, after, at=0.5):
    """The spoken call to action: a comment box with the keyword typed in. Full frame. at = when the keyword is said."""
    step = min(0.07, 0.5 / max(1, len(keyword)))
    css = CARD + """
  #lead { font-size: 104px; line-height: 1.05; }
  #box { position: relative; width: 920px; height: 176px; margin: 52px 0; border-radius: 88px; background: #fff; display: flex; align-items: center; padding-left: 60px; }
  #key { font-size: 78px; color: #0B0B0C; white-space: pre; }
  #cur { width: 5px; height: 84px; margin-left: 6px; background: var(--accent); }
  #send { right: 22px; top: 22px; width: 132px; height: 132px; border-radius: 66px; background: var(--accent); color: var(--on-accent); display: flex; align-items: center; justify-content: center; }
  #after { font-size: 60px; line-height: 1.12; color: rgba(255,255,255,.85); }
"""
    body = f"""<div id="glow" class="abs"></div><div id="card" class="abs"><div id="lead" class="h">{esc(lead)}</div>
      <div id="box"><span id="key" class="h"></span><span id="cur"></span><div id="send" class="abs"><svg width="64" height="64" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="3" stroke-linecap="round" stroke-linejoin="round"><path d="M12 20V4M5 11l7-7 7 7"/></svg></div></div>
      <div id="after" class="h">{esc(after)}</div></div>"""
    js = PUSH.format(D=secs) + f"""
  const word = {json.dumps(keyword)}, key = document.getElementById("key"), k = {{ n: 0 }};
  tl.to(k, {{ n: word.length, duration: {len(keyword) * step:.2f}, ease: "none", onUpdate: () => {{ key.textContent = word.slice(0, Math.round(k.n)); }} }}, {max(0.1, at - 0.1):.2f});
  tl.to("#cur", {{ opacity: 0, duration: 0.01, repeat: {int(secs / 0.45)}, yoyo: true, repeatDelay: 0.44 }}, 0.45);
  tl.to("#send", {{ scale: 0.86, duration: 0.1, ease: "power2.in" }}, {at + len(keyword) * step + 0.2:.2f}).to("#send", {{ scale: 1, duration: 0.3, ease: "back.out(2.5)" }});
"""
    return gfx.write(project, name, "full", secs, css, body, js)


SAMPLES = {
    "label": lambda p: label(p, "ex-label", 3.0, "Your Name", "What you help people do"),
    "stat": lambda p: stat(p, "ex-stat", 3.0, 12, "Saved every week", suffix=" hours"),
    "list": lambda p: list_card(p, "ex-list", 4.0, "Before you post", ["Cut the first line", "Check the captions", "Say one next step"], [0.4, 1.4, 2.4]),
    "cta": lambda p: cta(p, "ex-cta", 3.0, "Comment", "GUIDE", "and I'll send it to you"),
}

if __name__ == "__main__":
    if len(sys.argv) == 5 and sys.argv[2] == "shot":
        f = shot(sys.argv[1], "ex-shot", 3.5, sys.argv[3], sys.argv[4])
    elif len(sys.argv) == 3 and sys.argv[2] in SAMPLES:
        f = SAMPLES[sys.argv[2]](sys.argv[1])
    else:
        sys.exit(__doc__)
    print(f"NEW={f}\nNext: gfx.py render \"{sys.argv[1]}\" {f.parent.name}")
