# Styles

Each style is three files:

| File | What it holds |
|---|---|
| `<slug>.md` | The rules: layouts, rhythm, captions, color, graphics, motion, audio, what the footage needs |
| `<slug>.recipe.json` | Name, one line, status (`draft` / `ready`), `layout_for_hook` for trial reels, and the `edl` settings the renderer reads |
| `<slug>-examples.py` | Two or three worked graphics to copy from |

`generic` ships with the skill (its examples are `../gfx-examples.py`). Every other style here is yours, built by `/reel-setup`. Yours are left out of git, so `git pull` never overwrites or conflicts with them. It also means git isn't backing them up: copy this folder somewhere if you'd hate to lose them.

```bash
python3 ../../scripts/styles.py list                        # what's here
python3 ../../scripts/styles.py apply "<project>" <slug>    # put a style's settings into a project's edl.json
```

To add one, say "add a style" or run `/reel-setup`. The method is in `reel-setup/references/building-a-style.md`.
