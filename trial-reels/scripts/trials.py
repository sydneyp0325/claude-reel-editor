#!/usr/bin/env python3
"""Trial reels: the mechanical half. The trial reel editor (an agent following ../SKILL.md) builds the hook graphics.

  trials.py plan   "<project>"
        Approved version, format, style, the opening words with their times, a suggested hook span, the first
        graphic it would take over, and the zoom for each trial.
  trials.py edl    "<project>" <k> <hook_graphic_rel_path> <hook_to_word>
        Write DRAFTS/_work/trial<k>.edl.json: the approved cut, with the new hook graphic over the opening
        (first kept word .. hook_to_word), any graphic it overlaps picked up exactly where the hook ends, and
        the trial's zoom. Everything else stays as approved.
  trials.py render "<project>" <k>
        Render trial k to FINAL OUTPUTS/<raw input file name>-TRIAL-<k>.mp4. Prints TRIAL=<path>.
  trials.py done   "<project>"
        Record the finished trials so the review page shows them.
"""
import json
import subprocess
import sys
from datetime import datetime
from pathlib import Path

EDITOR = Path(__file__).resolve().parents[2] / "reel-editor" / "scripts"
sys.path.insert(0, str(EDITOR))
from common import out_base, recipe, sub, work  # noqa: E402

ZOOMS = {1: 1.06, 2: 1.07, 3: 1.08}  # slight, different per trial so each is its own video


def opening_graphic(edl, first):
    return next((b for b in edl.get("broll", []) if b["from_word"] <= first <= b["to_word"]), None)


def hook_layout(edl, first):
    """Where the hook graphic goes, as broll fields: the same place as the reel's own opening graphic. A reel that opens
    on the speaker uses its style's `layout_for_hook` (recipe.json), else full frame."""
    b = opening_graphic(edl, first)
    if b:
        return {k: b[k] for k in ("layout", "split") if k in b} or {"layout": "full"}
    layout = recipe(edl.get("style_name", "")).get("layout_for_hook", "full")
    return {"layout": layout, **({"split": 0.5} if layout == "split_top" else {})}


def load(project):
    w = work(project)
    meta = json.loads((w / "meta.json").read_text())
    n = meta.get("approved_version")
    if not n:
        sys.exit("NOT_APPROVED: no approved, exported version yet. Trial reels start from the approved cut.")
    edl = json.loads((w / f"v{n}.edl.json").read_text())
    tl = json.loads((w / f"v{n}.timeline.json").read_text())
    return w, meta, n, edl, tl


def main():
    if len(sys.argv) < 3:
        sys.exit(__doc__)
    cmd, project = sys.argv[1], Path(sys.argv[2]).expanduser().resolve()
    w, meta, n, edl, tl = load(project)
    t = {x["i"]: x for x in tl}
    first = tl[0]["i"]

    if cmd == "plan":
        style = edl.get("style_name", "default")
        opening = [x for x in tl if x["t"] < 6.0]
        # suggested hook: through the first word that ends past ~2.5s (end of a phrase if one is close)
        hook_to = opening[-1]["i"]
        for x in opening:
            if x["e"] >= 2.5:
                hook_to = x["i"]
                if x["w"][-1:] in ",.?!" or x["e"] >= 3.2:
                    break
        covered = [b for b in edl.get("broll", []) + edl.get("overlays", []) if b["from_word"] <= first <= b["to_word"]]
        print(json.dumps({
            "approved_version": n, "format": meta["format"], "size": [meta["width"], meta["height"]], "style": style,
            "opening": [f"{x['i']}:{x['w']}@{x['t']:.2f}-{x['e']:.2f}" for x in opening],
            "first_word": first, "suggested_hook_to_word": hook_to,
            "suggested_hook_seconds": round(t[hook_to]["e"] - t[first]["t"], 2),
            "opening_graphic_taken_over": covered[0] if covered else None,
            "layout_for_hook": hook_layout(edl, first),
            "zooms": ZOOMS, "final": meta.get("final"),
        }, indent=1))

    elif cmd == "edl":
        k, gfx, to_w = int(sys.argv[3]), sys.argv[4], int(sys.argv[5])
        hook_end_next = next((x for x in tl if x["i"] > to_w), None)
        out = json.loads(json.dumps(edl))
        place = hook_layout(edl, first)  # read before the opening graphic is dropped below
        for key in ("broll", "overlays"):
            kept = []
            for b in out.get(key, []):
                if b["to_word"] <= to_w and b["from_word"] >= first:
                    continue  # entirely inside the hook: the hook replaces it
                if b["from_word"] <= to_w < b["to_word"] and hook_end_next:
                    # continue this graphic from the moment the hook hands over
                    b["start"] = round(float(b.get("start", 0)) + hook_end_next["t"] - t[b["from_word"]]["t"], 3)
                    b["from_word"] = hook_end_next["i"]
                kept.append(b)
            out[key] = kept
        out.setdefault("broll", []).insert(0, {"file": gfx, "from_word": first, "to_word": to_w, **place})
        out["final_zoom"] = ZOOMS.get(k, 1.07)
        out.pop("hook", None)  # the new visual hook replaces any old hook text
        f = w / f"trial{k}.edl.json"
        f.write_text(json.dumps(out, indent=1))
        print(f"EDL={f}  hook words {first}-{to_w} ({t[to_w]['e'] - t[first]['t']:.2f}s), zoom {out['final_zoom']}")

    elif cmd == "render":
        k = int(sys.argv[3])
        dest = sub(project, "FINAL OUTPUTS") / f"{out_base(project)}-TRIAL-{k}.mp4"
        r = subprocess.run([sys.executable, "-I", str(EDITOR / "render.py"), str(project), "--edl", str(w / f"trial{k}.edl.json"),
                            "--out", str(dest)], capture_output=True, text=True)
        sys.stdout.write(r.stdout)
        if r.returncode != 0:
            sys.exit(r.stderr[-2000:])
        print(f"TRIAL={dest}")

    elif cmd == "done":
        fo = sub(project, "FINAL OUTPUTS")
        files = sorted(p.name for p in fo.glob(f"{out_base(project)}-TRIAL-*.mp4"))
        meta["trials"] = files
        meta["trials_done"] = datetime.now().isoformat(timespec="seconds")
        (w / "meta.json").write_text(json.dumps(meta, indent=1))
        print("TRIALS=" + ", ".join(files))
    else:
        sys.exit(__doc__)


if __name__ == "__main__":
    main()
