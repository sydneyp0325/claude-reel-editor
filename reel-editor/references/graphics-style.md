# Motion graphics: ground rules

These apply to every style. A style's own file wins where it says something different. Edit this to make it yours.

## Look
- Colors and font come from `brand.json`. `gfx.py` puts them in every new graphic as `var(--accent)`, `var(--on-accent)` (readable text on the accent), `var(--bg)`, `var(--light)`, `var(--mute)` and the `Brand` font.
- One heavy sans-serif for headlines (`.h` class: weight 800, tight tracking).
- One idea on screen at a time, big. Anything meant to be read is 34px or larger on a 1080-wide frame.

## Motion
- Entrances 0.25-0.5s with a fast start and soft landing (`expo.out`, `power3.out`). Slow fades look like a slideshow.
- Time every beat to the word it illustrates (`v<N>.timeline.json`), landing about 0.1s before it.
- Frame 1 already shows something, and nothing sits completely still: creep the card in by 3-4%.
- If something travels fast, render with `--blur`. Without it, fast moves at 24-30 fps stutter.

## Placement
- **Instagram's safe zones (1080x1920):** nothing important in the top 250px (status bar, header), the right 130px between y 1180 and 1720 (like / comment / share), or the bottom 320px (username, caption). Keep 80px side margins.
- Overlays stay off the speaker's face.
- Know where the style puts captions and leave that band empty. When a graphic shows the spoken words itself, switch captions off for them (`captions_off`).
- Kinds: `overlay` (transparent, over the speaker), `full` (whole frame), `split` (top half, speaker below), `scene` (the 1080x1120 area above a picture-in-picture speaker window).

## Honesty
- Only show numbers and claims the speaker says. Show real pages and logos (`fetch_asset.py`, or files from the user). Invented examples must be obviously examples, with no fake counts or results.

## HyperFrames gotchas
- Don't put a CSS `transform` on anything GSAP animates (lint error `gsap_css_transform_conflict`). Center with `xPercent: -50` in GSAP, and set starting values with `tl.set` or `fromTo`.
- Set a starting CSS `filter` (`tl.set(el, { filter: "blur(0px) brightness(1)" }, 0)`) before animating one, or it flashes dark on the first frame of the move.
- Things hidden until a later beat need `fromTo` with `immediateRender: true`. Check a frame *before* the beat to confirm they're hidden.
- Only deterministic code: no `Math.random()`; use the `rnd(i)` helper.
- Data from Python into the page's JavaScript goes through `json.dumps`.
- Ignore the `nested_structure_needs_subcomposition` warning; it only affects HyperFrames Studio's timeline.
