#!/usr/bin/env python3
"""Export the approved draft to FINAL OUTPUTS. Only call this after the user approved it in review.

Usage: export.py "<project>" <approved_version>

Checks the draft really is 1080p in the project's format (1080x1920 short, 1920x1080 long) and that
the version was approved in review, copies it to FINAL OUTPUTS/<raw input file name>-FINAL.mp4, and
records the approval. Prints FINAL=<path>.
"""
import json
import shutil
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from common import out_base, probe, sub, work  # noqa: E402


def main():
    if len(sys.argv) != 3:
        sys.exit(__doc__)
    project, n = Path(sys.argv[1]).expanduser().resolve(), int(sys.argv[2])
    w = work(project)
    meta = json.loads((w / "meta.json").read_text())
    sf = w / f"submit-v{n}.json"
    if not sf.exists() or json.loads(sf.read_text()).get("status") != "approve":
        sys.exit(f"NOT_APPROVED: v{n} was not approved in review. Nothing goes to FINAL OUTPUTS before approval.")
    versions = json.loads((w / "versions.json").read_text())
    v = next(x for x in versions if x["version"] == n)
    src = sub(project, "DRAFTS") / v["file"]
    vs = next(s for s in probe(src)["streams"] if s.get("codec_type") == "video")
    if (vs["width"], vs["height"]) != (meta["width"], meta["height"]):
        sys.exit(f"BAD_SIZE: {src.name} is {vs['width']}x{vs['height']}, expected {meta['width']}x{meta['height']}")
    final_dir = sub(project, "FINAL OUTPUTS")
    final = final_dir / f"{out_base(project)}-FINAL.mp4"
    shutil.copy2(src, final)
    meta.update({"approved_version": n, "final": final.name})
    (w / "meta.json").write_text(json.dumps(meta, indent=1))
    print(f"FINAL={final}")


if __name__ == "__main__":
    main()
