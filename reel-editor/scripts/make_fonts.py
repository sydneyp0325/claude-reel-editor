#!/usr/bin/env python3
"""Build the static caption fonts the renderer needs from your installed Inter variable font.

Usage: make_fonts.py

libass (the caption renderer inside ffmpeg) can't pick weights out of a variable font, so this makes two static
files in assets/fonts/: Inter-Black.ttf (family "Inter Black", 900) and Inter-Bold.ttf (family "Inter Bold", 700).
Needs Inter installed (brew install --cask font-inter, or https://rsms.me/inter/) and `pip3 install fonttools`.
"""
import sys
from pathlib import Path

try:
    from fontTools.ttLib import TTFont
    from fontTools.varLib import instancer
except ImportError:
    sys.exit("Needs fontTools: pip3 install fonttools")

sys.path.insert(0, str(Path(__file__).resolve().parent))
from common import inter_font  # noqa: E402

OUT = Path(__file__).resolve().parent.parent / "assets" / "fonts"


def build(src, weight, family, out_name):
    f = TTFont(src)
    axes = {a.axisTag for a in f["fvar"].axes}
    loc = {"wght": weight, **({"opsz": 28} if "opsz" in axes else {})}
    inst = instancer.instantiateVariableFont(f, loc)
    for rec in inst["name"].names:
        if rec.nameID in (1, 4, 16):
            rec.string = family
        if rec.nameID in (2, 17):
            rec.string = "Regular"
        if rec.nameID == 6:
            rec.string = family.replace(" ", "-") + "Static"
    if "STAT" in inst:
        del inst["STAT"]
    inst["OS/2"].usWeightClass = weight
    inst.save(OUT / out_name)
    print(f"wrote {OUT / out_name}")


def main():
    src = inter_font()
    if not src:
        sys.exit("Inter variable font not found. Install it: brew install --cask font-inter")
    OUT.mkdir(parents=True, exist_ok=True)
    build(src, 900, "Inter Black", "Inter-Black.ttf")
    build(src, 700, "Inter Bold", "Inter-Bold.ttf")


if __name__ == "__main__":
    main()
