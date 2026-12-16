# Generic: clean captions, light zooms, a few simple graphics

The built-in style, and the fallback when the user has no style of their own. It isn't modeled on any creator. The aim is a reel that looks tidy and is easy to follow, with nothing that fights the speaker.

## Core idea
The speaker carries the reel. Captions make it work with the sound off, zooms keep the picture from going stale, and a graphic appears only when seeing something is quicker than hearing it.

## Layouts
| Layout | Share | What's on screen |
|---|---|---|
| Talking head | 75-85% | Speaker full frame, caption under the face, sometimes a label under the caption |
| Full-frame card | 15-25% | One number, one short list, one screenshot or logo, or the call to action. Caption stays on the same line |

Don't use split screen or picture-in-picture here: both would force the caption to move.

## Rhythm
- Pauses over 0.25s are trimmed. Breaths between sentences stay, so it doesn't sound chopped.
- Punch-in zoom to 1.08 on cuts, then back out. Enough to hide a jump cut without being noticed as an effect.
- Hard cuts only. Open on the strongest line, with no intro.

## Captions
- 2-4 words at a time, white with a thin dark outline, the `brand.json` caption font at 72px. No highlight color, no box.
- One line, one position: the baseline sits near y 1360 for the whole reel. That clears the face on normal head-and-shoulders framing, Instagram's username at the bottom and its buttons on the right. If the footage is framed so it covers the mouth, change `caption_margin_v` once for the whole reel.
- When a card shows the exact words being said (list items, the CTA keyword), turn captions off for those words with `captions_off`. The same words twice is noise.

## Color and type
- Accent color and font from `brand.json`. The accent marks one thing per graphic: the number, the list chip, the send button. Everything else is white on the dark brand color.

## Graphics
Two to four in a 30-60s reel. None is better than a forced one. Examples are in `../gfx-examples.py`:

| Graphic | Function | Use it when |
|---|---|---|
| Lower-third label | `label()` (overlay) | Introducing the speaker, or naming the topic. Once, early |
| Stat card | `stat()` (full) | The speaker says a number that matters |
| List card | `list_card()` (full) | They list 2-4 things. Each line lands on its word |
| Screenshot or logo | `shot()` (full) | They name a tool, site or page that can be shown for real |
| CTA card | `cta()` (full) | They say "comment X". Only if they say it |

Full cards last 1.5-4s. Keep them between y 260 and y 1200.

## Motion
- Entrances take 0.25-0.45s with a fast start and soft landing (`expo.out`), arriving about 0.1s before the word.
- Full cards creep in by 3-4% while they're up, so they never freeze.
- Cards start and end on picture cuts. No transitions.

## Audio
- Voice leveled, full mix at -14 LUFS (the renderer does this).
- Music is optional: a quiet instrumental bed 22 LU under the voice (`"music": {"file": "...", "under_db": 22}`).

## What the footage needs
A talking head, vertical or horizontal with the speaker near the middle, and clear audio. Nothing else.

## Recipe
`generic.recipe.json`. Apply it with `styles.py apply "<project>" generic`.

## Do / don't
- Do leave long stretches with no graphic. Do use the real page or logo instead of drawing one.
- Don't put a card over an emotional or personal line; the face is the point there.
- Don't show a number or claim the speaker didn't say.
