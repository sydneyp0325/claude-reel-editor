#!/usr/bin/env python3
"""Find project folders waiting for an edit.

Usage: scan.py [content_os_path]

Without a path, uses the Content OS folder saved by reel-setup; if there is none, searches every Google Drive for desktop account under ~/Library/CloudStorage for a
folder named "Content OS" (My Drive and Shared drives). Lists each project in SHORT FORM / LONG FORM
(not PROJECT TEMPLATE) with footage in RAW INPUTS and no approved export yet.
"""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from common import FORMATS, SETUP_FILE, raw_videos, sub  # noqa: E402


def find_content_os():
    saved = json.loads(SETUP_FILE.read_text()).get("content_os") if SETUP_FILE.exists() else None
    if saved and Path(saved).is_dir():
        return [Path(saved)]
    roots = list((Path.home() / "Library" / "CloudStorage").glob("GoogleDrive-*"))
    hits = []
    for r in roots:
        for top in (r / "My Drive", r / "Shared drives"):
            if not top.is_dir():
                continue
            # Content OS is usually near the top; don't crawl the whole Drive.
            for depth in ("*", "*/*", "*/*/*"):
                hits += [p for p in top.glob(depth) if p.is_dir() and p.name.strip().lower() == "content os"]
    return hits


def status(project: Path):
    meta = sub(project, "DRAFTS") / "_work" / "meta.json"
    m = json.loads(meta.read_text()) if meta.exists() else {}
    if m.get("approved_version"):
        return "done"
    if m:
        return "in progress"
    return "new"


def main():
    roots = [Path(sys.argv[1]).expanduser()] if len(sys.argv) > 1 else find_content_os()
    if not roots:
        sys.exit("NO_CONTENT_OS: no 'Content OS' folder in any Google Drive synced to this Mac. "
                 "Add the Google account that holds it to Google Drive for desktop, or pass the path.")
    rows = []
    for root in roots:
        for fmt in FORMATS:
            d = next((p for p in root.iterdir() if p.is_dir() and p.name.strip().upper() == fmt), None)
            if not d:
                continue
            for project in sorted(d.iterdir()):
                if not project.is_dir() or project.name.strip().upper() == "PROJECT TEMPLATE" or project.name.startswith("."):
                    continue
                vids = raw_videos(project)
                st = status(project)
                if st == "done":
                    continue
                rows.append({"project": str(project), "format": fmt, "raw_files": len(vids), "status": st if vids else "no footage"})
    print(json.dumps({"content_os": [str(r) for r in roots], "projects": rows}, indent=1))


if __name__ == "__main__":
    main()
