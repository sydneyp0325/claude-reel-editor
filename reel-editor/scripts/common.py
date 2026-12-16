"""Shared helpers: project folder layout, format, brand, ffprobe."""
import json
import os
import subprocess
from pathlib import Path

SKILL = Path(__file__).resolve().parent.parent
STYLES = SKILL / "references" / "styles"
SETUP_FILE = SKILL / "setup.json"  # written by the reel-setup skill; not in git

# Homebrew keeps ffmpeg-full (the build with the caption filter) off the PATH, so find it ourselves.
for _d in ("/opt/homebrew/opt/ffmpeg-full/bin", "/usr/local/opt/ffmpeg-full/bin"):
    if Path(_d, "ffmpeg").exists() and _d not in os.environ.get("PATH", "").split(":"):
        os.environ["PATH"] = _d + ":" + os.environ.get("PATH", "")

# brand.default.json ships with the skill; brand.json is the user's own (written by reel-setup, not in git).
BRAND = json.loads((SKILL / "brand.default.json").read_text())
if (SKILL / "brand.json").exists():
    BRAND.update(json.loads((SKILL / "brand.json").read_text()))
VIDEO_EXT = {".mp4", ".mov", ".m4v", ".mkv", ".avi", ".mts", ".webm"}
AUDIO_EXT = {".wav", ".m4a", ".mp3", ".aac", ".aif", ".aiff", ".flac", ".caf"}  # external mic files
SUBFOLDERS = ["RAW INPUTS", "ASSETS", "TRANSCRIPTIONS", "DRAFTS", "FINAL OUTPUTS"]
FONT_DIRS = [Path.home() / "Library" / "Fonts", Path("/Library/Fonts")]
FORMATS = {"SHORT FORM": ("short", 1080, 1920), "LONG FORM": ("long", 1920, 1080)}


def inter_font():
    """The installed Inter variable font, under any of the names its installers use, or None."""
    return next((d / n for d in FONT_DIRS for n in ("Inter-Variable.ttf", "InterVariable.ttf") if (d / n).exists()), None)


def graphics_font():
    """The font file motion graphics use: `graphics_font` in brand.json, else Inter."""
    f = BRAND.get("graphics_font")
    return Path(f).expanduser() if f else inter_font()


def recipe(style):
    """A style's recipe.json as a dict ({} if the style has none)."""
    f = STYLES / f"{Path(str(style)).name}.recipe.json"
    return json.loads(f.read_text()) if f.exists() else {}


def sub(project: Path, name: str) -> Path:
    """Find a project subfolder by name, case-insensitively. Returns the expected path if absent."""
    for p in project.iterdir():
        if p.is_dir() and p.name.strip().upper() == name:
            return p
    return project / name


def project_format(project: Path):
    """The parent folder alone decides the format. Returns (kind, W, H) or raises."""
    parent = project.parent.name.strip().upper()
    if parent not in FORMATS:
        raise SystemExit(
            f"FORMAT_UNKNOWN: {project} is not inside SHORT FORM or LONG FORM (parent is '{project.parent.name}'). "
            "Ask the user which it is; never guess."
        )
    return FORMATS[parent]


def work(project: Path) -> Path:
    w = sub(project, "DRAFTS") / "_work"
    w.mkdir(parents=True, exist_ok=True)
    return w


def raw_videos(project: Path):
    raw = sub(project, "RAW INPUTS")
    if not raw.is_dir():
        return []
    return sorted(p for p in raw.iterdir() if p.is_file() and p.suffix.lower() in VIDEO_EXT and not p.name.startswith("."))


def raw_audios(project: Path):
    """Separately recorded mic files in RAW INPUTS (synced to the clips by sync.py)."""
    raw = sub(project, "RAW INPUTS")
    if not raw.is_dir():
        return []
    return sorted(p for p in raw.iterdir() if p.is_file() and p.suffix.lower() in AUDIO_EXT and not p.name.startswith("."))


def audio_source(project: Path, video: Path) -> Path:
    """The audio to use for a clip: its synced mic track if sync.py made one for these exact files, else the clip."""
    f = work(project) / "sync.json"
    if f.exists():
        e = json.loads(f.read_text()).get(video.name)
        if e:
            a = sub(project, "RAW INPUTS") / e["audio"]
            synced = work(project) / e["file"]
            if a.exists() and synced.exists() and e.get("sig") == [video.stat().st_size, a.stat().st_size]:
                return synced
    return video


def probe(path: Path) -> dict:
    out = subprocess.run(
        ["ffprobe", "-v", "error", "-show_entries", "format=duration:stream=codec_type,width,height,r_frame_rate:stream_side_data=rotation",
         "-of", "json", str(path)], capture_output=True, text=True, check=True).stdout
    return json.loads(out)


def duration(path: Path) -> float:
    return float(probe(path)["format"]["duration"])


def has_audio(path: Path) -> bool:
    return any(s.get("codec_type") == "audio" for s in probe(path).get("streams", []))


def out_base(project: Path) -> str:
    """Base name for exports : the raw input file's name without its extension.
    Final = <base>-FINAL.mp4, trial reels = <base>-TRIAL-1..3.mp4. Several raw clips: the first one's name."""
    vids = raw_videos(project)
    return vids[0].stem if vids else project.name
