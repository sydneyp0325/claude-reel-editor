#!/usr/bin/env python3
"""The editing styles in references/styles/.

  styles.py list
        One line per style: slug, status, what it looks like. Only offer the ready ones for an edit.
  styles.py apply "<project>" <slug>
        Put the style's recipe into DRAFTS/_work/edl.json (creates it if needed). Anything you changed in the edl
        wins; settings left over from the style it had before are replaced.
  styles.py check <slug>
        Before a new style is saved: are its files there, is the recipe valid? Prints STYLE_OK or what's wrong.
  styles.py ready <slug>
        Mark a style as ready to use. Only after the user approved its test on their own footage.

A style is <slug>.md (the rules), <slug>.recipe.json (the edl settings) and <slug>-examples.py (worked graphics).
"""
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from common import STYLES, recipe, work  # noqa: E402

LAYOUTS = ("full", "pip", "split_top")
EDL_FIELDS = {"max_gap", "pad", "min_cut", "snap", "zoom", "tight", "tight_y", "captions", "captions_mode", "style", "tail"}


def problems(slug):
    out = []
    if not re.fullmatch(r"[a-z0-9]+(-[a-z0-9]+)*", slug):
        return [f"'{slug}' is not a slug: lowercase letters, digits and dashes only"]
    if not (STYLES / f"{slug}.md").exists():
        out.append(f"missing {slug}.md")
    examples = STYLES / f"{slug}-examples.py"
    if slug != "generic" and not examples.exists():
        out.append(f"missing {examples.name}")
    elif examples.exists():
        try:
            compile(examples.read_text(), str(examples), "exec")
        except SyntaxError as e:
            out.append(f"{examples.name} doesn't compile: {e}")
    try:
        r = recipe(slug)
    except ValueError as e:
        return out + [f"{slug}.recipe.json is not valid JSON: {e}"]
    if not r:
        return out + [f"missing {slug}.recipe.json"]
    out += [f"recipe has no \"{k}\"" for k in ("name", "one_line", "edl") if not r.get(k)]
    if r.get("layout_for_hook", "full") not in LAYOUTS:
        out.append(f"layout_for_hook must be one of {', '.join(LAYOUTS)}")
    unknown = set(r.get("edl", {})) - EDL_FIELDS
    if unknown:
        out.append(f"recipe edl has fields that aren't style settings: {', '.join(sorted(unknown))}")
    return out


def main():
    a = sys.argv[1:]
    if a == ["list"]:
        slugs = sorted((f.name[:-len(".recipe.json")] for f in STYLES.glob("*.recipe.json")), key=lambda s: (s == "generic", s))
        for s in slugs:
            try:
                r = recipe(s)
            except ValueError:
                print(f"{s}  [broken recipe.json]")
                continue
            print(f"{s}  [{r.get('status', 'draft')}]  {r.get('name', s)}: {r.get('one_line', '')}")
    elif len(a) == 3 and a[0] == "apply":
        project, slug = Path(a[1]).expanduser().resolve(), a[2]
        r = recipe(slug)
        if not r:
            sys.exit(f"ASK_USER: no style '{slug}'. Run styles.py list.")
        f = work(project) / "edl.json"
        edl = json.loads(f.read_text()) if f.exists() else {}
        old = recipe(edl.get("style_name", "")).get("edl", {})  # switching styles: drop what the previous one filled in
        edl["style"] = {k: v for k, v in edl.get("style", {}).items() if old.get("style", {}).get(k) != v}
        edl = {k: v for k, v in edl.items() if k == "style" or k not in old or old[k] != v}
        look = {**r["edl"].get("style", {}), **edl.get("style", {})}
        merged = {**r["edl"], **edl, "style": look, "style_name": slug}
        f.write_text(json.dumps(merged, indent=1))
        print(f"EDL={f}  style {slug}")
    elif len(a) == 2 and a[0] in ("check", "ready"):
        bad = problems(a[1])
        if bad:
            sys.exit("STYLE_NOT_OK\n" + "\n".join(f"- {b}" for b in bad))
        if a[0] == "ready":
            r = recipe(a[1])
            r["status"] = "ready"
            (STYLES / f"{a[1]}.recipe.json").write_text(json.dumps(r, indent=2) + "\n")
        print(f"STYLE_{'READY' if a[0] == 'ready' else 'OK'} {a[1]}")
    else:
        sys.exit(__doc__)


if __name__ == "__main__":
    main()
