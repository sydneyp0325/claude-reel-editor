#!/usr/bin/env python3
"""Everything reel-setup writes: your brand, the project folders, and the marker that says setup is done.

  setup.py status                                   what is set up so far
  setup.py brand --name "..." --accent "#RRGGBB" [--font "Inter Black"] [--sample out.jpg]
        Write reel-editor/brand.json. Finds the font on this Mac and renders a sample caption to look at.
  setup.py folders "<folder>"                       create Content OS/{SHORT FORM,LONG FORM}/PROJECT TEMPLATE there
  setup.py finish                                   setup is done (needs a brand; styles are optional)
  setup.py skip                                     edit with the generic style for now
"""
import argparse
import json
import re
import subprocess
import sys
import tempfile
from datetime import date
from pathlib import Path

EDITOR = Path(__file__).resolve().parents[2] / "reel-editor"
sys.path.insert(0, str(EDITOR / "scripts"))
from common import BRAND, FONT_DIRS, FORMATS, SETUP_FILE, SKILL, STYLES, SUBFOLDERS  # noqa: E402

BRAND_FILE = SKILL / "brand.json"
SYSTEM_FONTS = [Path("/System/Library/Fonts"), Path("/System/Library/Fonts/Supplemental")]
INTER = ("Inter Black", "Inter Bold")  # built by make_fonts.py


def load(f):
    return json.loads(f.read_text()) if f.exists() else {}


def save(f, data):
    f.write_text(json.dumps(data, indent=2) + "\n")


def find_font(name):
    """(file, problem) for a static font whose full name is `name`, e.g. "Montserrat ExtraBold"."""
    try:
        from fontTools.ttLib import TTFont
    except ImportError:
        sys.exit("Needs fonttools: run doctor.py first.")
    want, near = name.strip().lower(), set()
    for d in FONT_DIRS + SYSTEM_FONTS:
        for f in sorted(p for ext in ("*.ttf", "*.otf") for p in (d.rglob(ext) if d in FONT_DIRS else d.glob(ext))):
            if want.split()[0] not in f.name.lower().replace("_", " ") and want.replace(" ", "")[:5] not in f.name.lower():
                continue
            try:
                t = TTFont(f, lazy=True)
                names = {t["name"].getDebugName(i) for i in (4, 6)} - {None}
                variable = "fvar" in t
            except Exception:
                continue
            if want in {n.lower() for n in names}:
                if variable:
                    return None, (f"'{name}' is a variable font ({f.name}); the caption renderer can't pick a weight from one. "
                                  "Install the static files of that font (the 'static' folder in a Google Fonts download).")
                return f, None
            near |= {t["name"].getDebugName(4) or ""}
    hint = f" Close matches: {', '.join(sorted(n for n in near if n)[:8])}." if near else ""
    return None, f"no installed font is called '{name}'.{hint} Use the full name shown in Font Book, weight included."


def sample(dest, brand):
    """Render one caption in the brand font, and report which font the renderer really used."""
    with tempfile.TemporaryDirectory() as tmp:
        ass = Path(tmp) / "s.ass"
        ass.write_text("[Script Info]\nScriptType: v4.00+\nPlayResX: 1080\nPlayResY: 500\n\n[V4+ Styles]\n"
                       "Format: Name, Fontname, Fontsize, PrimaryColour, OutlineColour, BackColour, Bold, BorderStyle, Outline, Shadow, Alignment, MarginV\n"
                       f"Style: C,{brand['caption_font']},96,&H00FFFFFF,&H00000000,&H78000000,0,1,5,2,2,170\n\n[Events]\n"
                       "Format: Layer, Start, End, Style, Text\nDialogue: 0,0:00:00.00,0:00:05.00,C,This is your caption\n")
        r = subprocess.run(["ffmpeg", "-hide_banner", "-v", "verbose", "-y", "-f", "lavfi", "-i", "color=c=0x3A3F47:s=1080x500:d=1", "-vf",
                            f"drawbox=x=390:y=390:w=300:h=16:color={brand['accent'].replace('#', '0x')}:t=fill,ass=s.ass:fontsdir='{SKILL / 'assets' / 'fonts'}'",
                            "-frames:v", "1", str(Path(dest).expanduser().resolve())], cwd=tmp, capture_output=True, text=True)
    if r.returncode:
        sys.exit("sample failed:\n" + r.stderr[-800:])
    m = re.search(r"fontselect: \((.+?),.*?-> (.+?),", r.stderr)
    print(f"SAMPLE={Path(dest).expanduser().resolve()}" + (f"  (asked for {m.group(1)}, rendered with {m.group(2)})" if m else ""))


def brand(a):
    b = load(BRAND_FILE)
    if a.accent:
        if not re.fullmatch(r"#?[0-9a-fA-F]{6}", a.accent):
            sys.exit("ASK_USER: the accent color has to be a hex code like #FF6A3D.")
        b["accent"] = "#" + a.accent.lstrip("#").upper()
    if a.name:
        b["brand"] = a.name
    if a.font:
        inter = next((n for n in INTER if n.lower() == a.font.strip().lower()), None)
        if inter:
            b.update({"caption_font": inter, "graphics_font": ""})
        else:
            f, problem = find_font(a.font)
            if problem:
                sys.exit(f"ASK_USER: {problem}")
            b.update({"caption_font": a.font.strip(), "graphics_font": str(f)})
    save(BRAND_FILE, b)
    print(f"BRAND={BRAND_FILE}\n{json.dumps(b, indent=2)}")
    if a.sample:
        sample(a.sample, {**BRAND, **b})


def child(parent, name):
    """An existing subfolder whatever its capitals, else a new one."""
    d = next((p for p in parent.iterdir() if p.is_dir() and p.name.strip().upper() == name.upper()), parent / name)
    d.mkdir(exist_ok=True)
    return d


def folders(a):
    top = Path(a.folder).expanduser().resolve()
    if not top.is_dir():
        sys.exit(f"ASK_USER: {top} doesn't exist. Which folder should Content OS go in?")
    root = top if top.name.strip().lower() == "content os" else child(top, "Content OS")
    for fmt in FORMATS:
        tpl = child(child(root, fmt), "PROJECT TEMPLATE")
        for name in SUBFOLDERS + (["THUMBNAIL"] if fmt == "LONG FORM" else []):
            child(tpl, name)
    s = load(SETUP_FILE)
    s["content_os"] = str(root)
    save(SETUP_FILE, s)
    print(f"CONTENT_OS={root}")


def mark(status):
    if status == "done" and not BRAND_FILE.exists():
        sys.exit("NOT_DONE: no brand.json yet. Run setup.py brand first, or setup.py skip.")
    s = load(SETUP_FILE)
    s.update({"status": status, "date": date.today().isoformat()})
    save(SETUP_FILE, s)
    print(f"SETUP={status}")


def status(_):
    s, b = load(SETUP_FILE), load(BRAND_FILE)
    print(f"setup: {s.get('status', 'not done')}")
    print(f"brand: {b.get('brand') or 'not set'}" + (f", {b.get('accent', BRAND['accent'])}, {b.get('caption_font', BRAND['caption_font'])}" if b else ""))
    print(f"project folders: {s.get('content_os', 'not set')}")
    for f in sorted(STYLES.glob("*.recipe.json")):
        print(f"style: {f.name[:-len('.recipe.json')]} [{load(f).get('status', 'draft')}]")


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sp = ap.add_subparsers(dest="cmd", required=True)
    sp.add_parser("status").set_defaults(run=status)
    p = sp.add_parser("brand")
    for o in ("--name", "--accent", "--font", "--sample"):
        p.add_argument(o)
    p.set_defaults(run=brand)
    p = sp.add_parser("folders")
    p.add_argument("folder")
    p.set_defaults(run=folders)
    sp.add_parser("finish").set_defaults(run=lambda _: mark("done"))
    sp.add_parser("skip").set_defaults(run=lambda _: mark("skipped"))
    a = ap.parse_args()
    a.run(a)


if __name__ == "__main__":
    main()
