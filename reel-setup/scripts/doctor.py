#!/usr/bin/env python3
"""Check everything the reel editor needs on this Mac. Never installs or changes anything.

Usage: doctor.py

One line per dependency:
  OK       <name>
  MISSING  <name>: <what it's for, size>  ->  <exact install command>
Lines starting NOTE are worth knowing but don't block. The last line is READY or NOT_READY.
Install in the order printed (Homebrew comes before the things Homebrew installs), then run it again.
"""
import importlib.util
import os
import platform
import shlex
import shutil
import subprocess
import sys
import sysconfig
from pathlib import Path

EDITOR = Path(__file__).resolve().parents[2] / "reel-editor"
RAW_PATH = os.environ.get("PATH", "")
for p in ("/opt/homebrew/bin", "/usr/local/bin"):  # Homebrew may be installed but not on this shell's PATH yet
    if p not in RAW_PATH.split(":"):
        os.environ["PATH"] += ":" + p
sys.dont_write_bytecode = True
sys.path.insert(0, str(EDITOR / "scripts"))

missing = 0


def report(ok, name, why="", fix=""):
    global missing
    if ok:
        print(f"OK       {name}")
    else:
        missing += 1
        print(f"MISSING  {name}: {why}  ->  {fix}")


def out(*cmd):
    try:
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=30)
    except (OSError, subprocess.TimeoutExpired):
        return 1, ""
    return r.returncode, r.stdout + r.stderr


def main():
    if platform.system() != "Darwin":
        print("MISSING  macOS: the editor uses Apple's speech and vision tools and only runs on a Mac  ->  use a Mac")
        print("NOT_READY")
        sys.exit(1)
    print(f"OK       macOS {platform.mac_ver()[0]} ({platform.machine()})")
    if platform.machine() != "arm64":
        print("NOTE     Intel Mac: transcription works but is slow (Apple Silicon runs it on the GPU)")
    if not (EDITOR / "scripts" / "common.py").exists():
        print(f"MISSING  reel-editor: the skill folder next to this one  ->  clone the whole repo again; {EDITOR} is not there")
        print("NOT_READY")
        sys.exit(1)

    # `swiftc` always exists as a stub that opens an install window, so ask xcode-select instead of running it
    tools = out("xcode-select", "-p")[0] == 0 and out("xcrun", "--find", "swiftc")[0] == 0
    report(tools, "Swift (Xcode command line tools)", "cuts the speaker out of the background for picture-in-picture, ~1-3 GB; opens an Apple install window",
           "xcode-select --install")
    report(shutil.which("brew"), "Homebrew", "installs the tools below; asks for the Mac password, so the user runs it in Terminal",
           '/bin/bash -c "$(curl -fsSL https://raw.githubusercontent.com/Homebrew/install/HEAD/install.sh)"')

    import common  # noqa: E402  (also puts Homebrew's ffmpeg-full on this process's PATH)
    has_ass = any(l.split()[1:2] == ["ass"] for l in out("ffmpeg", "-hide_banner", "-filters")[1].splitlines())
    report(has_ass, "ffmpeg with captions (libass)", "cuts, mixes and renders the video; the plain ffmpeg build can't draw captions, ~100 MB plus libraries",
           "brew install ffmpeg-full")
    if has_ass and not shutil.which("ffmpeg", path=RAW_PATH):
        keg = Path(shutil.which("ffmpeg")).parent
        print(f"NOTE     the editor finds ffmpeg, but your shell doesn't  ->  echo 'export PATH=\"{keg}:$PATH\"' >> ~/.zshrc   (then start a new session)")
    report(shutil.which("whisper-cli"), "whisper-cpp", "transcribes speech on this Mac, nothing is uploaded, ~10 MB", "brew install whisper-cpp")
    code, ver = out("node", "--version")
    major = int(ver.strip().lstrip("v").split(".")[0]) if code == 0 and ver.strip().lstrip("v")[:1].isdigit() else 0
    report(major >= 22, f"node {ver.strip() if major else ''}".strip() + ("" if major >= 22 else " (22 or newer)"),
           "runs HyperFrames, which renders the graphics, ~80 MB (HyperFrames adds ~200 MB on first use)", "brew install node" if not major else "brew upgrade node || brew install node")
    report(shutil.which("yt-dlp"), "yt-dlp", "downloads the reference reels you want a style built from, ~30 MB", "brew install yt-dlp")

    need = [m for m, mod in (("fonttools", "fontTools"), ("certifi", "certifi")) if importlib.util.find_spec(mod) is None]
    managed = (Path(sysconfig.get_path("stdlib")) / "EXTERNALLY-MANAGED").exists()
    report(not need, "Python packages (fonttools, certifi)", "build the caption fonts; secure downloads for the music service, ~5 MB",
           f"{shlex.quote(sys.executable)} -m pip install --user {'--break-system-packages ' if managed else ''}{' '.join(need)}")
    report(common.inter_font(), "Inter font", "the default font for captions and graphics, ~10 MB", "brew install --cask font-inter")
    fonts = all((EDITOR / "assets" / "fonts" / f).exists() for f in ("Inter-Black.ttf", "Inter-Bold.ttf"))
    report(fonts, "caption fonts", "Inter in the exact weights the captions need, built on this Mac in a second (needs the two above)",
           f"{shlex.quote(sys.executable)} {shlex.quote(str(EDITOR / 'scripts' / 'make_fonts.py'))}")
    report(Path("/Applications/Google Chrome.app").exists(), "Google Chrome", "takes screenshots of public pages for graphics, ~1 GB",
           "brew install --cask google-chrome")

    # last, because it is by far the biggest. A partial download is resumed by the same command (-C -).
    model = Path.home() / ".cache" / "whisper-cpp" / "ggml-large-v3.bin"
    whole = model.exists() and model.stat().st_size > 3_000_000_000
    report(whole, "Whisper Large V3 model" + (" (download is incomplete)" if model.exists() and not whole else ""), "the speech model itself, 3.1 GB, 5-20 minutes",
           "mkdir -p ~/.cache/whisper-cpp && curl -L -C - -o ~/.cache/whisper-cpp/ggml-large-v3.bin "
           "https://huggingface.co/ggerganov/whisper.cpp/resolve/main/ggml-large-v3.bin")
    if not whole:
        free = shutil.disk_usage(Path.home()).free / 1e9
        if free < 12:
            print(f"NOTE     only {free:.0f} GB free on this Mac; leave about 12 GB for the model, the tools and renders")

    print("NOT_READY" if missing else "READY")
    sys.exit(1 if missing else 0)


if __name__ == "__main__":
    main()
