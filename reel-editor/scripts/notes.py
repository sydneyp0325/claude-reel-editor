#!/usr/bin/env python3
"""Read and answer review notes.

Usage:
  notes.py open  "<project>"                                  list notes still waiting on the editor (sent)
                                                               a pinned note also gets a still of that frame with the
                                                               spot circled: DRAFTS/_work/pins/<id>.jpg (look at it)
  notes.py reply "<project>" <note_id> <fixed_in_version> "Done: ..."   mark a note addressed with what you did

The reply shows under the note in the review page as the editor's answer ("Done: ...", "v7 -> v8").
"""
import json
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from common import sub, work  # noqa: E402


def pin_frame(project, n, versions):
    """Still of the pinned frame with the spot ringed in the accent blue."""
    v = next((x for x in versions if x["version"] == n["version"]), None)
    draft = sub(project, "DRAFTS") / v["file"] if v else None
    if not draft or not draft.exists():
        return "draft missing"
    out = work(project) / "pins" / f"{n['id']}.jpg"
    out.parent.mkdir(exist_ok=True)
    x, y = n["pin"]["x"], n["pin"]["y"]
    ring = lambda r, t: f"drawbox=x=iw*{x}-{r}:y=ih*{y}-{r}:w={2 * r}:h={2 * r}:color=0x3CADFF:t={t}"
    vf = ",".join([ring(46, 8), ring(54, 3), f"drawbox=x=iw*{x}-3:y=ih*{y}-3:w=6:h=6:color=0x3CADFF:t=fill"])
    r = subprocess.run(["ffmpeg", "-hide_banner", "-loglevel", "error", "-y", "-ss", f"{n['t']:.3f}", "-i", str(draft),
                        "-frames:v", "1", "-vf", vf, "-q:v", "3", str(out)], capture_output=True)
    return str(out) if r.returncode == 0 and out.exists() else "frame failed"


def main():
    if len(sys.argv) < 3:
        sys.exit(__doc__)
    cmd, project = sys.argv[1], Path(sys.argv[2]).expanduser().resolve()
    f = work(project) / "notes.json"
    notes = json.loads(f.read_text()) if f.exists() else []
    if cmd == "open":
        vf = work(project) / "versions.json"
        versions = json.loads(vf.read_text()) if vf.exists() else []
        for n in notes:
            if n["status"] == "sent":
                span = "general" if n["t"] is None else (f"{n['t']:.2f}" + (f"-{n['t_end']:.2f}" if n.get("t_end") is not None else "") + "s")
                flag = " [ALWAYS]" if n.get("always") else ""
                g = n.get("graphic")
                if g:  # note left on a specific graphic in the lane: change that graphic only
                    flag += f" [GRAPHIC {g.get('id') or '?'} \"{g.get('title', '')}\" {g.get('t', 0):.2f}-{g.get('e', 0):.2f}s]"
                p = n.get("pin")
                if p and n["t"] is not None:  # clicked on a spot in the frame: show exactly where
                    flag += f" [PIN x={p['x'] * 100:.0f}% y={p['y'] * 100:.0f}% from top-left -> {pin_frame(project, n, versions)}]"
                print(f"{n['id']}  v{n['version']}  {n['kind'].upper():4}  {span:>14}  {n['text']}{flag}   said: \"{n.get('said','')}\"")
    elif cmd == "reply" and len(sys.argv) == 6:
        nid, fixed_in, text = sys.argv[3], int(sys.argv[4]), sys.argv[5]
        n = next((x for x in notes if x["id"] == nid), None)
        if not n:
            sys.exit(f"no note {nid}")
        n.update({"status": "addressed", "reply": text, "fixed_in": fixed_in})
        f.write_text(json.dumps(notes, indent=1))
        print(f"{nid} addressed in v{fixed_in}")
    else:
        sys.exit(__doc__)


if __name__ == "__main__":
    main()
