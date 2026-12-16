# Building a style from reference reels

The method for turning 3-5 reels and the user's notes into a style the editor can repeat on new footage. It says how to look, not what to like: each style should come out looking like its references, not like the last one you built.

## 1. Look properly

Run `study.py <slug> ...` and, for each reel, open every sheet. `study.json` and `transcript.txt` sit next to them. Then run `study.py moment` on **every timestamp the user gave**.

A normal contact sheet shows what appears. It can't show how it got there, and the "how" is usually what the user liked. So for each moment:

1. Start with `--span 3` (a frame every 125 ms) to see the whole event.
2. Go to `--span 1`, or `--span 0.5`, across the move itself.
3. Write down, in words:
   - **What moves**: the element, the camera, or both? From where to where, and how big is the change?
   - **How**: duration in frames. Even steps between frames mean linear. Big steps then small ones mean ease-out; small, big, small means a ramp. Is there overshoot? Motion blur?
   - **What causes it**: does it enter from off screen, grow out of something already there, or replace it?
   - **What it's timed to**: read `words.json` at that time. Does it land on the word, before it, or on the cut?
   - **What stays still**, and what the eye has nothing else to look at.
4. Check your reading against the user's reason. If they said "I know exactly where to look", the thing to keep is whatever removed the competition, and the zoom may only be half of it.

The cut times are an estimate. Hard cuts are reliable; small punch-ins on one shot can be missed, and a flash or fast hand can count as a cut. Compare with `shots.jpg` before quoting numbers.

## 2. Separate the system from the content

Go across all the reels. What repeats in most of them is the **system**. What appears once is probably content.

| Copy (the system) | Never copy (the content) |
|---|---|
| Layouts and how much of the runtime each gets | Their footage, screenshots, b-roll |
| Cut rhythm, how long a graphic holds | Their name, handle, logo, face |
| How captions appear, where, how many words | Their script, hooks, offers |
| Type size and weight relationships | Their font if it's a custom or licensed one |
| What color is used *for* (accent = the key word) | Their actual brand colors |
| Kinds of graphics and when each is used | Their specific graphics, redrawn |
| Motion, timing, sound design habits | Their numbers, results, testimonials |

Then swap in the user's brand from `brand.json`: their accent plays the role the reference's accent played. If the reference relies on something the brand lacks (a second color, a serif for one word), ask, or drop it. Don't name the creator anywhere in the style files.

A moment the user timestamped belongs in the style even if it appears once. They asked for it.

## 3. Check it against how they film

Compare the references with the user's answers, and with a real clip if there is one.

- **Horizontal footage** can be cropped tight and also shown wide in a picture-in-picture window (`pip`). **Vertical footage** can't show a wide shot; `pip` falls back to a slice of the frame.
- A tight crop needs resolution: 1080p horizontal cropped to vertical is already soft, and 4K isn't.
- Graphics placed beside the speaker need empty space beside the speaker.
- References built on b-roll, several locations or several camera angles can't be faked from one talking-head shot.
- Cutting out the speaker works best when they stand apart from the background.

For each gap, say so plainly and offer the nearest thing that keeps the user's *reason*. Put what to film differently in the style file.

## 4. What the renderer can do

`render.py`'s header lists every edl field. The ones a style usually sets, which go in the recipe's `edl`:

| Field | Controls |
|---|---|
| `max_gap`, `pad` | How hard pauses are trimmed (0.12 = relentless, 0.3 = relaxed) |
| `zoom` | Punch-in on cuts (1.0 = off) |
| `tight`, `tight_y` | Constant closer crop of the speaker |
| `captions_mode` | `phrase` (2-4 words, plain), `word` (one at a time), `chunk` (3 words, the spoken one in the accent color) |
| `style` | Overrides of `brand.json`: `caption_size`, `caption_margin_v` (distance from the bottom), `phrase_words`, `phrase_chars`, `word_font`, `word_size`, `word_margin_v`, `word_pip_margin_v`, and for picture-in-picture `pip_width`, `pip_bottom`, `pip_radius`, `pip_zoom`, `pip_top`, `pip_pop` (head breaks out of the window) |

Graphics go in as `overlays`, or as `broll` with `layout` `full`, `split_top` or `pip`. If the look needs something the renderer can't do, such as captions animated letter by letter, build it as an overlay graphic with captions off for those words. Otherwise leave it out and tell the user. Don't write a rule the editor can't follow.

## 5. Write the style file

`<editor>/references/styles/<slug>.md`, always with these headings. Use numbers rather than adjectives: "0.4s, `expo.inOut`, lands 0.1s before the word" can be repeated, "snappy" can't.

```markdown
# <Name>: <the look in under ten words>

## Core idea            Two or three sentences: what this style does to the viewer, and why it works.
## Layouts              Table: layout | share of runtime | what's on screen | which lines get it
## Rhythm               Median shot, range, how long graphics hold, how a cut happens
## Captions             Words at a time, font, size, color, exact position, when they're off
## Color and type       What each color is for; sizes for title / body / label
## Graphics             Table: graphic | use it when | example function. Plus how many per reel
## Motion               For each signature move: what moves, duration, easing, blur, what it's timed to
## Audio                Pace, music level, sound effects
## Safe zones           Where graphics may go given this caption position (see graphics-style.md)
## Recipe               Points to <slug>.recipe.json, with any framing values to re-check per shoot
## Worked examples      What each function in <slug>-examples.py shows
## What the footage needs
## Do / don't           Include what the user said they do NOT want
## From the user        Their timestamps and reasons, in their words (no creator names or links)
```

`<slug>.recipe.json`:

```json
{
  "name": "Calm Explainer",
  "one_line": "Wide shots, one slow zoom per point, small captions",
  "status": "draft",
  "layout_for_hook": "full",
  "edl": {"max_gap": 0.25, "zoom": 1.0, "captions_mode": "phrase", "style": {"caption_size": 64}}
}
```

`layout_for_hook` (`full`, `pip` or `split_top`) is where a trial reel's hook graphic goes when the reel opens on the speaker.

## 6. Build 2-3 worked examples

`<slug>-examples.py`, written like `<editor>/references/gfx-examples.py`: one function per graphic that calls `gfx.write(project, name, kind, seconds, css, body, js)`. A file in `styles/` reaches `gfx` with `sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts"))`. Build the graphics the user timestamped first. Text, numbers and beat times are parameters, never baked in.

Iterate with `gfx.py render ... --draft`, look at `gfx.py sheet` just before and after each beat, then run your own render through `study.py moment` and compare it with the reference strip. Stills that look right can still move wrong.

### What makes graphics look amateur or AI-made, and the fix
| Giveaway | Fix |
|---|---|
| Everything on screen at once, all small | One thing at a time, filling most of the width. If four things matter, show them one after another |
| Cards fading in and out on a still screen | Move something: push in, slide, let one thing turn into the next. Keep a 2-4% creep while it holds |
| Grey placeholder bars and icon tiles standing in for an app | The real page, screenshot or logo (`fetch_asset.py`, or ask the user), zoomed to the part that matters |
| A default system serif for the "elegant" word | The brand font in another weight or the accent color, or a serif the user actually picked and installed |
| Text under 34px on a 1080-wide frame | Cut words until it can be bigger |
| Empty first frames while things animate in | Frame 1 already shows the main thing, mid-move if needed |
| The same layout every time | Plan all the graphics for a reel together and make sure neighbors differ |
| Glow, gradients and glass on everything | One effect, on the one thing that matters |
| Everything enters with the same bounce | Pick easing by weight: big things ramp, small things snap. Overshoot rarely |
| Motion that ignores the voice | Land about 0.1s before the word |

### Motion that looks real
- Cameras and big objects accelerate and brake: `expo.inOut` or `power4.inOut`, 0.5-0.85s. Small elements: `expo.out`, 0.25-0.45s.
- Real motion blur comes from rendering at a higher frame rate and blending down. `gfx.py render --blur` does this for `full` and `split`, and `scene` always has it. On a very fast whip you can still see separate copies, so add a short directional blur to the moving element too.
- Set the starting CSS filter before animating it (`tl.set(el, {filter: "blur(0px)"}, 0)`), or the browser animates from "none" and it flashes.
- `overlay` graphics keep transparency and can't use `--blur`. Keep their moves short.

## 7. Test on the user's footage

A style isn't finished until it has worked on their face, in their light, with their voice.

1. Ask for one raw clip in a project folder (a copy of PROJECT TEMPLATE), and transcribe it with `<editor>/scripts/transcribe.py`.
2. Pick **6-10 seconds** where they say something that calls for the moment they liked most.
3. Write `{"keep": [[a, b]]}` to `DRAFTS/_work/edl.json`, run `styles.py apply "<project>" <slug>`, build the graphic for those words, and render with `--out "<project>/DRAFTS/style-test-<slug>-1.mp4"` so it doesn't count as a version.
4. Look at it yourself first with `moment`. Fix what's obviously off.
5. Put them side by side and show the user both files:
   ```bash
   python3 "<reel-setup>/scripts/study.py" compare <reference file> <t> <test file> <t>
   ```
6. Ask: *"Reference on the left, yours on the right. What's different that bothers you?"* That gets better notes than "do you like it?".
7. Put each note **into the style files**, not only into this render, then re-render. Repeat until they approve. If two rounds haven't moved it, the gap is probably the footage (step 3): say so.

Only then: `styles.py check <slug>`, and `styles.py ready <slug>`. Until that point it stays `draft` and the editor won't offer it.

Last, remove the test's `edl.json` if the user will edit that project for real, and leave everything else in their folder alone.
