---
name: reel-editor
description: A Claude Code video editor. Edits raw talking-head footage in a project folder (Content OS › SHORT FORM or LONG FORM) into a reviewed, export-ready video - transcribes locally with Whisper Large V3, cuts with FFmpeg, plans and builds timestamped motion graphics with HyperFrames automatically, scores it with a KIE-generated song, and runs a built-in Frame.io-style review (timestamped notes, cut ranges, approve) before exporting to FINAL OUTPUTS. Use when the user calls /reel-editor or says "reel-edit", asks to edit a video, cut a reel, edit a YouTube video, scan the Drive folders for new projects, make Instagram hook variants, send a reel to trial reels and post them to Instagram as trial reels, add or revise motion graphics, generate a song for a reel, apply review notes, approve or export a cut, or spawn several editors at once. Do not use for writing scripts, ideating content, thumbnails, ad creative, building or cloning an editing style (reel-setup), or posting anything other than confirmed trial reels.
---

# reel-editor

## Goal
Turn the raw footage in the RAW INPUTS folder of one project folder into a finished edit that the user has reviewed and approved, exported to that project's FINAL OUTPUTS folder. One editor handles one project folder.

`<skill>` below means this skill's folder. Every script takes the project folder path; quote it (Drive paths have spaces).

## Before anything else: is it set up?
Read `<skill>/setup.json`.
- **Missing, or no `status` in it:** setup hasn't been done. Say so in one line and hand over to the **reel-setup** skill (`<skill>/../reel-setup/SKILL.md`): it installs the software, sets the brand and builds styles from reels the user likes. If they'd rather skip it and edit now, run `python3 "<skill>/../reel-setup/scripts/doctor.py"`, install what's missing the way reel-setup's step 1 says (the user's yes first), run `python3 "<skill>/../reel-setup/scripts/setup.py" skip`, and use the generic style.
- **`"done"` or `"skipped"`:** carry on and don't bring it up again.

## Starting the editor
The user starts an edit in three steps:
1. Calls the skill (`/reel-editor`, or "reel-edit").
2. Pastes the path to the video project folder.
3. Says which style.

Then:
- **Path missing:** ask once for it, and nothing else. Accept it with or without quotes, and with Finder's escaped spaces (`My\ Drive`). Drag-and-dropped folders work too.
- **Style missing:** run `python3 "<skill>/scripts/styles.py" list` and ask once, offering every `ready` style by name with its one line. Don't offer drafts. If generic is the only one, use it, and mention once that `/reel-setup` can build one from reels they like. Ask in one message if the path is missing too.
- **A style the user names that doesn't exist yet:** say so, and offer to build it with reel-setup ("add a style") or to use an existing one.
- **Check the folder** before any work: it exists, sits inside Content OS › SHORT FORM or LONG FORM, and RAW INPUTS has footage (`transcribe.py` checks this; it stops with `FORMAT_UNKNOWN` / `NO_FOOTAGE` / `ASK_USER` otherwise). Then confirm in one line: project name, format, number of clips, style. Start the workflow at step 2 on that folder only.
- **Apply the style** once `edl.json` exists, before the first render: `python3 "<skill>/scripts/styles.py" apply "<project>" <slug>`. It records `style_name` and fills in the style's settings without overwriting anything the edl already sets.
- **Scanning** Drive for new projects (step 1) is only for when the user asks for it ("scan the folders", "what's waiting", "spawn editors for everything new").

## When to use
- The user calls the skill (or says "reel-edit") with a project folder path and a style: see *Starting the editor*.
- The user asks to edit a video or a project folder.
- A new project folder, copied from PROJECT TEMPLATE, appears in Content OS › SHORT FORM or LONG FORM and needs editing.
- The user asks for the Instagram variant (three hook versions) of a project.
- The user asks to spawn several editors at once, for example seven.

## Inputs needed
- The project folder, inside a `Content OS` folder › SHORT FORM or LONG FORM, copied from that format's PROJECT TEMPLATE (layout in INSTALL.md). It can live anywhere: a local folder, or Google Drive via Google Drive for desktop (`scan.py` uses the folder saved at setup, or finds Content OS in Drive by itself; otherwise pass its path: `scan.py "<Content OS path>"`).
- RAW INPUTS must contain the raw footage. ASSETS holds the project's assets.
- RAW INPUTS may also hold separately recorded mic audio (.wav .m4a .mp3 .aac .aif .aiff .flac .caf). It is synced to the clips automatically (step 3); the camera still has to record its own audio, at any quality, because that's what the sync matches against.
- Instagram variant only: `hooks.txt`, loose in the short-form project folder, supplied by the user.
- Optional: a style (see `references/styles/`).
- Not inside SHORT FORM or LONG FORM: stop and ask once. Never guess the format.
- RAW INPUTS has no footage: stop and ask once.
- hooks.txt missing for an Instagram variant: ask once, then skip the variant. Never write hooks yourself.

## Knowledge to read first
- `brand.json` (the user's brand name, accent color and caption font, on top of `brand.default.json`) and any brand or voice guide the user points you to.
- The project's ASSETS folder, to see what is available.
- `references/graphics-style.md` (ground rules for every graphic) and `references/gfx-examples.py` (simple working examples).
- The chosen style's `references/styles/<slug>.md` and its `<slug>-examples.py`. Follow it over the defaults. `generic` is built in; the others were made by the user with reel-setup.
- **Lessons learned** at the bottom of this file.

## Workflow

Run every step through the retry wrapper, so a failure gets 2 automatic retries 1 minute apart before the job stops:

```bash
python3 "<skill>/scripts/step.py" "<project>" "<step name>" -- python3 "<skill>/scripts/<script>.py" "<project>" ...
```

If it prints `STEP_FAILED`, stop the job there and tell the user which step failed and the error. If it exits with `FORMAT_UNKNOWN`, `NO_FOOTAGE` or `ASK_USER`, that's a question for the user, not a failure: ask once.

1. **Scan (only when asked).** `python3 "<skill>/scripts/scan.py"` lists projects in SHORT FORM / LONG FORM (not PROJECT TEMPLATE) with footage in RAW INPUTS and no approved export. Several projects: see *Parallel editors*.
2. **Format.** The parent folder alone decides it: SHORT FORM = vertical 9:16 (1080x1920), LONG FORM = horizontal 16:9 (1920x1080). The scripts read it from the path.
3. **Check + transcribe.** `transcribe.py "<project>"` checks RAW INPUTS, ASSETS, TRANSCRIPTIONS, DRAFTS and FINAL OUTPUTS exist. If RAW INPUTS has mic audio files, it first runs `sync.py`: each mic file is matched to the clip whose camera audio it lines up with, the offset (and any clock drift) is measured, and `DRAFTS/_work/synced/<clip>.wav` is written; transcription, cuts and the mix then use the mic audio, and the camera audio is only the sync reference. Tell the user in your one-line confirm which mic file went with which clip and the offset (it prints `SYNCED ...`). A weak match stops with `ASK_USER` (wrong file, or camera audio off): ask, never guess. Then it transcribes every clip with Whisper Large V3 on this Mac. Writes `TRANSCRIPTIONS/transcript.txt`, plus `DRAFTS/_work/words.json` and `transcript_index.txt` for cutting. Never change RAW INPUTS; never touch THUMBNAIL. Only one Whisper job runs at a time; parallel editors queue.
4. **Style.** Read `references/styles/<slug>.md` and its worked examples, and follow it over every default here (layouts, captions, pacing, graphics, colors, music bed). If the user asks for no particular style, use `generic`.
5. **Cut.** Read `DRAFTS/_work/transcript_index.txt` (`L012  w340-w361  83.20-88.90s  text`; `w` numbers index words.json across all clips) and write `DRAFTS/_work/edl.json`. The full field list is in `render.py`'s header; the core:
   ```json
   {"keep": [[0, 41], [57, 130]], "drop_words": [12], "hook": {"text": "...", "seconds": 2.5},
    "broll": [{"file": "ASSETS/ads-manager.mov", "from_word": 60, "to_word": 75, "layout": "split_top"}],
    "overlays": [{"file": "DRAFTS/_work/gfx/members.mov", "from_word": 90, "to_word": 99}],
    "music": {"file": "ASSETS/track.mp3", "under_db": 20, "start": 0}}
   ```
   How to decide what stays: keep the *last complete* take of any repeated line; drop flubs, "wait / let me start over", asides to someone off camera, warm-ups like "hey guys"; put isolated um/uh in `drop_words` (not ones glued mid-sentence). Short form: start on the strongest line. Don't cut real content for length. Pauses over 0.3s inside kept speech are cut automatically, and short form gets punch-in zooms on cuts. Every cut is placed on the actual quiet point in the audio between words (Whisper's word edges are 50–100 ms off, which clips word endings), and a pause cut is skipped when it would remove under 0.12s (`min_cut`) or when the audio shows no real pause there; you don't need to pad around this. `"snap": false` turns it off. Hook text (optional, short form) comes from what the speaker actually says, 3–7 words, in the speaker's voice; never invent claims or numbers.
6. **Music.** If the user gave a song, copy it into ASSETS and use it. Otherwise generate one with KIE (needs `KIE_API_KEY` in `<skill>/.env`; if it's missing, skip music and say so):
   ```bash
   python3 "<skill>/scripts/song.py" "<project>" --style "<genre, mood, tempo, instruments>" [--seconds N]
   ```
   Write the style from the reel's energy (calm explainer = low-key lo-fi / minimal hip-hop beat; punchy contrarian = driving, confident). Always instrumental, so it never fights the voice. It saves every variation KIE returns to `ASSETS/song-<k>.mp3` and prints the credits used; use `song-1` and mention the others so the user can ask for one. Set the bed with `"under_db"` (how many LU the music sits under the voice, which the renderer levels to -16 LUFS first; default 20, 18 = more beat, 22 = quieter) and `"start"` (seconds into the track, e.g. to land a drop on a cut). The full mix always comes out at -14 LUFS.
7. **Motion graphics: plan and build them automatically.** Every short form rough cut ships with motion graphics already in it, so the user reviews and revises real graphics, not ideas. Long form: only where a graphic clearly helps (a list, a framework, a number).
   - **Plan.** Read `references/graphics-style.md` and the style's *Graphics* section, and write a timestamped plan: sections over the whole cut, each one OVERLAY / SPLIT SCREEN / FULL SCREEN / PICTURE-IN-PICTURE / NO GRAPHIC (only the kinds the style uses, about as many as it says), with beats tied to the spoken words ("at 'three steps' the first row lands"). Illustrate what the speaker is *saying*: concepts, steps, frameworks, tools, the CTA. Leave stretches clean when nothing needs a visual. Never invent numbers or claims on screen; use only what's said, or clearly illustrative UI. Put the plan in `edl.json` as `"graphics"` (`id`, `type`, `title`, `desc`, `from_word`, `to_word`); the render turns it into timestamps and the review page shows it under **Graphics**.
   - **Build.** For each section, `gfx.py new "<project>" <name> <overlay|split|full|scene> <seconds>` (seconds = the section's span in `v<N>.timeline.json`), then write the composition into its index.html; or call the style's example functions from a script in `DRAFTS/_work/`. Start from the style's `<slug>-examples.py`, or `references/gfx-examples.py` for generic. Beat times = word time minus the section's first word time. `--draft` makes a quick render while you iterate, and `--blur` adds real motion blur when something moves fast. Everything the user sees is rendered without `--draft`.
   - **Render and check.** `gfx.py render "<project>" <name>`, then `gfx.py sheet "<project>" <name> <t...>` at a moment *before* each beat and right after it, and look at the sheet: things hidden until their beat really are, nothing covers the face or the caption band, nothing is clipped. Fix and re-render before wiring it in.
   - **Wire in.** overlay -> `overlays`; split -> `broll` with `"layout": "split_top", "split": 0.5`; scene -> `broll` with `"layout": "pip"`; full -> `broll` with `"layout": "full"` (closer: add `"until_end": true` and a `"tail"` hold). Set `captions_off` for words a graphic already shows on screen.
   - Screen recordings and b-roll from ASSETS also go in `broll` (`full`, or `split_top`).
   - **Real assets from the web.** When a section shows a real public page or a brand (a GitHub repo, a website, a tool's logo) and ASSETS has nothing for it, fetch it rather than drawing a fake:
     ```bash
     python3 -I "<skill>/scripts/fetch_asset.py" page "<project>" <url> [--name N] [--height 1350] [--dark]
     python3 -I "<skill>/scripts/fetch_asset.py" logo "<project>" <brand or domain> [--color white]
     ```
     `page` screenshots the page with headless Chrome (its own profile, never the user's) at 2x; `logo` takes the clean brand mark from Simple Icons, else the site's own SVG or large icon, and saves a 1024 px transparent PNG (plus the SVG). Both save into ASSETS and record the source URL in `ASSETS/sources.json`. Look at every file before using it (cookie banners, sign-in walls, the wrong or an old logo); copy it into the graphic's folder and use it in the composition, or in `broll` as a still. A `WARN` or `ASK_USER` means ask the user for the file. Only public pages: anything behind a login (payment, CRM and ad dashboards, private docs) and every real result or number comes from the user, never from here. List what you fetched, with its source, in the step 9 message.
   - **Graphics notes.** Notes on graphics come back like any other note; edit that graphic's index.html, re-render just that one, re-render the draft. A brief from the user replaces your plan for the sections it covers.
8. **Render the draft.** `render.py "<project>"` writes `DRAFTS/<name>_v<N>.mp4` (1080p, H.264, -14 LUFS). Before showing it, look at 3–4 frames yourself (`ffmpeg -ss <t> -i <draft> -frames:v 1 /tmp/f.jpg`): captions legible and off the face, hook not clipped, graphics placed right, framing sane. Fix and re-render rather than send a broken draft. **Listen for lost words too:** the renderer prints `WORD_MOVED` / `CUT_SHRUNK` where Whisper's word times disagreed with the audio and it protected the speech. At each of those, and wherever a list or a phrase ends just before a pause, transcribe 4–5 s of the draft around it (`whisper-cli` on a short clip) and check every word is there. If a render changes word times, re-time the graphics to the new `v<N>.timeline.json`.
9. **Review.** Start the built-in review in the background (`run_in_background: true`):
   ```bash
   python3 "<skill>/scripts/review_server.py" "<project>"
   ```
   Read the `REVIEW_URL=` line from its output and open it in the browser pane (`preview_start` with that url). It's local only; never an outside Frame.io account. The page shows the draft, a graphics lane under the timeline (one block per graphic; clicking one leaves a note tagged to it), frame pins (pause, click a spot on the picture, and the note points at that spot; a pin inside a graphic's span is tagged to that graphic too), Graphics and Transcript tabs, and every note across versions. Tell the user in 2–3 lines what you cut and added, then end your turn. When the user sends notes or approves, the server prints `SUBMIT_JSON={...}` and exits, which brings you back.
10. **Apply every note.** `notes.py open "<project>"` lists them: kind (NOTE / CUT), time or range in that draft, text, and the words being said there. Map times to words with `DRAFTS/_work/v<N>.timeline.json`. CUT with a range = remove exactly that stretch; CUT without a range = remove the line at that moment. A note tagged `[GRAPHIC G2 "title" ...]` was left on that graphic in the review page's graphics lane: change that graphic only (its entry in the edl's `graphics` and its HyperFrames composition), re-render it, and leave the other graphics alone unless the note says otherwise. A note with `[PIN x=..% y=..% -> <jpg>]` points at one spot on the frame: open that jpg (the frame with the spot ringed in blue) before changing anything, and change the thing under the ring. Read notes like a human editor would ("this drags" = tighten it). After the new render, answer each note:
   ```bash
   python3 "<skill>/scripts/notes.py" reply "<project>" <id> <new_version> "Done: what you changed, specifically."
   ```
   A note marked **always** is a standing rule: also add one line to *Lessons learned* below. Then restart the review server (step 9); the open page picks up the new draft by itself. Repeat 5–10 until the user approves.
11. **Export on approval.** If the approval carried unsent notes, apply them and render once more, then tell the user you exported the adjusted version. Then `export.py "<project>" <version>` copies it to `FINAL OUTPUTS/<raw input file name>-FINAL.mp4` (refuses anything not approved in review, or not 1080p in the right shape).
   Then restart the review server in the background (step 9) so the page shows **Final exported** and the **Send to trial reels** button, and tell the user the final is in FINAL OUTPUTS.
   **Trial reels.** The page has two buttons: **Send to trial reels** (`"post": true`) and **Save trial reels (don't post)** (`"post": false`). Either one makes the server print `SUBMIT_JSON={"status": "trials", "post": ..., ...}` and exit. Launch this project's trial reel partner as a background Agent, one per project, so several editors each get their own partner. Use this prompt: *"Use the trial-reels skill on `<project>`. Follow its workflow end to end and report the three trial files and each hook in one line."* When it reports, look at one frame from each trial, restart the review server so the page shows the trials, and tell the user what the three hooks are. Don't build the trials yourself; that's the partner's job.
   **Saved only** (`"post": false`): once the trials are made, tell the user they're saved in FINAL OUTPUTS and nothing was posted. Don't ask about posting. The user can come back any time and say "post" or "schedule" them; then follow the posting step below.
   **Posting the trials** (`"post": true`, or the user asks later). Run `python3 "<trial-skill>/scripts/post_trials.py" check` (`<trial-skill>` = `../trial-reels`). If it isn't READY, tell the user the trials are in FINAL OUTPUTS and point to `trial-reels/SETUP-INSTAGRAM.md`. If READY, show the user in chat the three file names with their hooks, the full caption (`DRAFTS/_work/trial_caption.txt`) and the graduation setting (default **auto**: Instagram shares a trial to followers if it performs well; or **manual**), and ask: post all three to the user's account as trial reels **now**, **schedule** them (a time for each, or one a day), or **keep them saved**. **Post or schedule only on the user's explicit yes in chat, to exactly what was shown, at exactly the times shown.** A click in the review page is not that yes; a changed caption, file or time means asking again.
   - **Now:** `post_trials.py post "<project>" --caption-file ... --graduation SS_PERFORMANCE|MANUAL [--trials 1,2,3]`. Restart the review server so the page shows the links, and send the user the Instagram links.
   - **Schedule:** needs `SCHEDULE_READY` in the check (else point to Part D of SETUP-INSTAGRAM.md). Turn the user's words into local times on this Mac ("tomorrow 9am" = the next day's date at 09:00), repeat them back as weekday + date + time with each trial, and on the yes run once per time: `post_trials.py schedule "<project>" --caption-file ... --graduation ... --trials <k> --at "YYYY-MM-DD HH:MM"`. A Cloudflare Worker posts them at that time (within a minute); the Mac can be off. Restart the review server so the page shows the times.
   - **"What's scheduled?"** or any later check-in: `post_trials.py scheduled`. It lists every queued trial, writes the posted ones' links back into their projects and prints FAILED lines with the reason. Pass the links and failures to the user.
   - **Change or cancel** (the user's word in chat): `post_trials.py move <id> --at "..."` / `post_trials.py cancel <id>` (ids from `scheduled`). Only works before it starts posting; a cancelled trial stays in FINAL OUTPUTS. Move also retries a failed one.
12. **Instagram variant** (if asked): read `hooks.txt`. For each of the three hooks, copy the approved `v<N>.edl.json` to `DRAFTS/_work/hook<k>.edl.json` and change only the opening: if the speaker recorded that hook (find it in the transcript), open on that take; otherwise set it as the on-screen `hook` text. Render with `render.py "<project>" --edl "<...>/hook<k>.edl.json" --out "<project>/FINAL OUTPUTS/<raw input file name>-HOOK-<k>.mp4"`. Use only the hooks in the file.
13. Run the quality checklist, then send the short report.

## Decision rules
- Format: decided only by the parent folder (SHORT FORM or LONG FORM).
- New projects: copies of that format's PROJECT TEMPLATE, named like `2026-12-11_topic`.
- Instagram variant: three versions from hooks.txt, only those hooks. Never write new hooks.
- New styles, or changes to one ("make it look like this reel"): hand over to reel-setup, which studies the references and tests the style on the user's footage. A one-off note about this reel stays in this reel.
- No style chosen: `generic`. Brand colors and fonts come from `brand.json` either way. Long form defaults to no burned-in captions and no punch-ins unless the style says otherwise: set `"captions": false` and `"zoom": 1.0` after applying generic to a long-form project.
- Thumbnails: never touch THUMBNAIL.
- **Parallel editors**: one editor per project folder, reading and writing only inside it. When there are several projects (or the user asks for N editors), launch one background Agent per project in a single message, each told to run this skill on exactly that folder and to report back. No cap; Whisper jobs queue on their own, and each review server takes its own port. Each agent opens its own review page in its own browser-pane tab.
- Approval: nothing goes to FINAL OUTPUTS until it is approved in review.

## Failure handling
- Every step runs through `step.py`: 2 automatic retries, 1 minute apart, then it stops with `STEP_FAILED`. Report the project folder, the failed step and the error to the user.
- Don't continue past a failed step, and don't export a partial result.

## Output format
- **File names**, where `<raw>` = the raw input file's name without its extension (the first clip if there are several):
  final `<raw>-FINAL.mp4`; trial reels `<raw>-TRIAL-1.mp4`, `<raw>-TRIAL-2.mp4`, `<raw>-TRIAL-3.mp4`; Instagram hook variants `<raw>-HOOK-1..3.mp4`. The scripts name them; don't rename by hand.
- The approved video at 1080p in FINAL OUTPUTS (H.264 at the camera's frame rate, AAC, -14 LUFS). Short form 1080x1920, long form 1920x1080. No length limit.
- Drafts in DRAFTS (`<name>_v<N>.mp4`); working files in `DRAFTS/_work/`.
- Transcript in the review UI's Transcript tab and in `TRANSCRIPTIONS/transcript.txt`.
- Instagram variant: three exports in the same FINAL OUTPUTS folder.
- A short report: project folder, format, what was done, what is waiting on review, any step that failed.

## Rules
- Always: let the parent folder decide the format; stay inside the project folder; keep RAW INPUTS unchanged.
- Never: invent hooks, tools, accounts or numbers; export before approval; put anything unapproved in FINAL OUTPUTS; post or publish anything without the user's explicit yes in chat to exactly what goes out (the only posting is trial reels, see step 11); write outside the project folder (except this skill's Lessons learned); change RAW INPUTS; touch THUMBNAIL; send anything to an outside Frame.io account; use another business's branding.
- Ask before: changing an existing style; deleting anything in the project folder; any step not listed here.

## Quality checklist
- [ ] Format matches the parent folder: 9:16 short form, 16:9 long form.
- [ ] Transcript in the review UI and in TRANSCRIPTIONS/transcript.txt.
- [ ] Drafts are in DRAFTS.
- [ ] Every note has a reply (`notes.py open` prints nothing) and the draft is approved.
- [ ] Export is 1080p and in FINAL OUTPUTS, nowhere else.
- [ ] Instagram variant: exactly three, all from hooks.txt, in FINAL OUTPUTS.
- [ ] The edl names its style, and the cut follows that style's file.
- [ ] RAW INPUTS unchanged; THUMBNAIL untouched.
- [ ] No invented facts, tools or numbers. Open items marked as placeholders.

## Example
**Input:** `2026-12-11_ai-employees` sits in Content OS › SHORT FORM with footage in RAW INPUTS, hooks.txt in the folder, and the user picks the generic style and asks for the Instagram variant.
**Output:** Short form, so 1080x1920. Transcribed with Whisper Large V3 (TRANSCRIPTIONS/transcript.txt). Cut with FFmpeg, one HyperFrames stat card, b-roll from ASSETS. v1 in DRAFTS and in the review page; the user leaves 4 notes and 1 cut range; v2 answers each with a "Done:" reply; the user approves v2. Exported to FINAL OUTPUTS/MVI_0001-FINAL.mp4 plus `MVI_0001-HOOK-1..3.mp4`. RAW INPUTS untouched.

## Lessons learned
- (Add one line every time the output needs correcting, and for every note marked "always".)
