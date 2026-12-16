---
name: trial-reels
description: Trial reel editor, the partner to the reel-editor skill. Takes one approved, exported reel and makes 3 Instagram trial reels from it - each opens on a different new visual hook graphic built from the reel's own words and is zoomed in slightly - then exports them straight to the project's FINAL OUTPUTS (no review) and writes the caption; the video editor posts them to Instagram as trial reels after the user confirms in chat. Use when the review page's "Send to trial reels" or "Save trial reels" button was clicked (SUBMIT_JSON status "trials"), or the user asks for trial reels / trial versions / test hooks of a finished reel. Not for editing the main cut, or hook text variants from hooks.txt (that's the editor's Instagram variant).
---

# trial-reels

## Goal
Every reel that ships gets 3 trial reels. Each is the approved cut with **a different visual hook** (the first ~2–3 seconds open on a new hook graphic) and **a slight zoom** (6%, 7%, 8%), so Instagram treats each as its own video and the user learns which opening hooks hardest. One trial reel editor partners with one video editor and works only inside that editor's project folder.

`<skill>` = this folder. `<editor>` = `../reel-editor` (its scripts, style files and examples are reused).

## When it runs
- The user clicks **Send to trial reels** on an exported reel in the review page. The review server prints `SUBMIT_JSON={"status": "trials", ...}` and exits; the video editor then launches this partner in the background on that project.
- Or the user asks for trial reels of a finished project.
- Not before approval: `trials.py` refuses a project with no approved export.

## Workflow
1. **Plan.** `python3 "<skill>/scripts/trials.py" plan "<project>"` prints the approved version, format, style, the opening words with times, a suggested hook span (`suggested_hook_to_word`, ending around 2.5–3.2s on a phrase boundary), the opening graphic the hook takes over, and `layout_for_hook` (where the hook will sit: the same place as the reel's own opening graphic, or what its style says). Read the reel's transcript (`TRANSCRIPTIONS/transcript.txt`) and the style file the reel used (`<editor>/references/styles/<style>.md`, or `<editor>/references/graphics-style.md`).
2. **Pick 3 hooks that are genuinely different kinds**, each built only from what the user actually says in this reel:
   - **Title slam:** the reel's core claim as a big kinetic headline, with the key word or two in the accent color.
   - **Number / proof reveal:** a number the user says, counting up big. If the reel has no number, a single key term revealed hard instead.
   - **Pattern interrupt:** a question or contrast lifted from the script (e.g. "love it or ignore it?"), or a fast visual that makes the viewer stop.
   Never invent claims, numbers, logos, names or testimonials. Never use a real person's name or likeness. Write the three in one line each before building.
3. **Build each hook graphic** in HyperFrames, sized to the hook span (`suggested_hook_seconds`, or your own `to_word`):
   ```bash
   python3 "<editor>/scripts/gfx.py" new "<project>" trial<k>-hook <kind> <seconds>
   ```
   `<kind>` follows `layout_for_hook`: `full` -> `full`, `split_top` -> `split`, `pip` -> `scene`. Follow the reel's style file exactly and start from its examples (`<editor>/references/styles/<style>-examples.py`, or `<editor>/references/gfx-examples.py` for generic). Use a different layout for each of the three hooks. If the reel's style file is gone, match what the approved cut looks like. Make it hit in the first 0.3s: the hook's whole job is the first frame and the first second. Iterate with `render ... --draft`; the final render is without it.
   ```bash
   python3 "<editor>/scripts/gfx.py" render "<project>" trial<k>-hook
   python3 "<editor>/scripts/gfx.py" sheet "<project>" trial<k>-hook 0.1 0.6 <end-0.2>
   ```
   Look at the sheet: something strong on screen at 0.1s, nothing clipped, nothing under Instagram's buttons or on the caption line, text readable.
4. **Wire, render, check.**
   ```bash
   python3 "<skill>/scripts/trials.py" edl    "<project>" <k> "DRAFTS/_work/gfx/trial<k>-hook.mp4" <to_word>
   python3 "<skill>/scripts/trials.py" render "<project>" <k>
   ```
   The hook takes over the opening; the reel's original opening graphic continues from the exact moment the hook ends; captions, music and everything after are the approved cut, and the whole picture is zoomed (captions stay unscaled). Grab frames at 0.2s, the handover, and the middle (`ffmpeg -ss <t> -i <trial> -frames:v 1 ...`) and look at them before moving on.
5. **Caption.** Write one caption for the three trials into `DRAFTS/_work/trial_caption.txt`, from what the speaker actually says in the reel and in their voice (no invented claims or numbers; follow any brand or voice guide the user points you to). Shape: a first line that works before "... more", 1–3 short lines on the idea, the reel's own CTA keyword if the speaker says one ("Comment *crowd* ..."), then 3 relevant hashtags. Under 2,200 characters. If the reel shows results, add whatever results disclaimer the brand requires.
6. **Finish.** `python3 "<skill>/scripts/trials.py" done "<project>"` records them (the review page then shows "3 trial reels in FINAL OUTPUTS"). Report back to the editor: the three files, each hook in one line, and the caption. **Never post.** Posting is the video editor's step, only after the user says yes in chat.

## Posting (the video editor runs this, after the user's yes)
- One-time setup: `SETUP-INSTAGRAM.md` (Meta token + Cloudflare R2 bucket). `post_trials.py check` prints READY when it's done.
- `python3 "<skill>/scripts/post_trials.py" post "<project>" --caption-file "<project>/DRAFTS/_work/trial_caption.txt" --graduation SS_PERFORMANCE` (or `MANUAL`). Posts each trial as an Instagram **trial reel**, prints `POSTED=<k> <permalink>`, never posts the same trial twice, deletes the temporary upload.
- Refresh the token before it lapses (60 days): `post_trials.py refresh`.
- Scheduling: `post_trials.py schedule "<project>" ... --trials <k> --at "YYYY-MM-DD HH:MM"` queues a trial for a Cloudflare Worker that posts it at that time (setup: SETUP-INSTAGRAM.md Part D). `scheduled` lists and syncs the queue; `move <id> --at` and `cancel <id>` change it. The video editor runs these, after the user's yes to the exact times.

## Rules
- Only inside the project folder. Never change RAW INPUTS, the approved draft, or the final export.
- Output: `FINAL OUTPUTS/<raw input file name>-TRIAL-1.mp4`, `-TRIAL-2.mp4`, `-TRIAL-3.mp4` (next to `<raw>-FINAL.mp4`), same size and frame rate as the final, -14 LUFS (the renderer handles it).
- No review step: you check your own frames. If a trial looks wrong, fix and re-render it before calling `done`.
- Never post or publish anything yourself; the video editor posts after the user confirms in chat.
- Steps that fail go through `<editor>/scripts/step.py` (2 retries, then stop and report).

## Lessons learned
- (Add one line every time a trial needs correcting.)
