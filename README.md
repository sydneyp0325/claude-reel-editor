# claude-reel-editor

Three [Claude Code](https://claude.com/claude-code) skills that turn raw talking-head footage into finished Instagram reels (and long-form YouTube cuts), with a built-in Frame.io-style review loop.

| Skill | What it does |
|---|---|
| **`reel-setup`** | Run this first. Checks and installs the software, saves your brand, creates your project folders, then builds 2-3 editing styles from reels you like. You say what you like and when it happens ("0:14, the zoom into the one line he's talking about, because I know where to look"); it studies those moments frame by frame, writes the style, and tests it on your own footage until you approve it. |
| **`reel-editor`** | Transcribes locally (Whisper Large V3 with word-level alignment), cuts flubs, retakes and dead air with FFmpeg, plans and builds timestamped motion graphics in [HyperFrames](https://hyperframes.heygen.com), adds an AI music bed (KIE / Suno, optional), renders a draft, and opens a local review page where you leave timestamped notes, cut ranges and approvals. It applies every note, replies to each one, and exports the approved cut. |
| **`trial-reels`** | Partner to the editor. After export, one click on **Send to trial reels** makes 3 trial reels: each opens on a different new visual hook graphic and is zoomed in slightly, so you can test openings. It writes a caption, and after you confirm in chat, posts all three to Instagram **as trial reels** (shown to non-followers first) straight through Meta's API, now or at times you pick (a small Cloudflare Worker posts scheduled ones, so your computer can be off). **Save trial reels** makes them without posting. |

## Install
```bash
git clone https://github.com/sydneyp0325/claude-reel-editor.git ~/claude-reel-editor
mkdir -p ~/.claude/skills
for s in reel-setup reel-editor trial-reels; do ln -s ~/claude-reel-editor/$s ~/.claude/skills/$s; done
```
Start a new Claude Code session and type `/reel-setup`. It walks you through the rest. macOS only, Apple Silicon recommended. Manual steps and updating: **[INSTALL.md](INSTALL.md)**.

## How you use it
1. In Claude Code, call `/reel-editor`.
2. Paste the path to a project folder (`Content OS/SHORT FORM/<project>`, with your raw clip in `RAW INPUTS`).
3. Pick a style: one you built, or the built-in `generic`.

Claude cuts the reel, builds the graphics, renders v1 and opens the review page. Leave notes, send them, get v2, and so on. Approve to export `<raw>-FINAL.mp4`, then hit **Send to trial reels** for `<raw>-TRIAL-1..3.mp4`. Claude shows you the three trials and the caption; say post now, schedule ("one a day at 9am"), or keep them saved. Posted trials get their links back on the review page.

## What's inside
- **Review page** (`reel-editor/assets/review.html`, served locally by `review_server.py`): video player, timeline with note markers, a graphics lane (click any graphic to leave a note tagged to it), frame pins (pause, click a spot on the picture, and the editor gets that frame with the spot ringed), Note / Cut modes with in/out ranges, "Always do this" standing rules, notes grouped by version with the editor's "Done:" replies, Graphics and Transcript tabs, approve & export, send to trial reels or save them without posting. The review page runs locally, and so does transcription; the only things sent out are music requests (KIE), public page and logo fetches, downloads of the reference reels you link, and, after you confirm, trial reel posts (Cloudflare R2 + Meta).
- **Renderer** (`render.py`): word-anchored cuts, automatic pause trimming, punch-in zooms, phrase, highlighted-word or one-word captions, b-roll, split screen, picture-in-picture with the speaker's head breaking out of the window (Apple Vision person mask), HyperFrames overlays, music bed leveled under the voice, -14 LUFS output at the camera's frame rate.
- **Mic sync** (`sync.py`): drop a separately recorded mic file (.wav, .m4a, .mp3 and others) in RAW INPUTS next to the video. It is matched to its clip by waveform, offset and clock drift are corrected, and the edit uses the mic audio. The camera has to record its own audio too (any quality); that's what it syncs against. A weak match stops and asks instead of guessing.
- **Real assets** (`fetch_asset.py`): when a graphic needs a real public page or a brand logo and ASSETS has none, the editor fetches it: page screenshots with headless Chrome (needs Google Chrome installed), logos from Simple Icons or the site's own icons as 1024 px transparent PNGs. Every file's source URL goes in `ASSETS/sources.json`. Anything behind a login, and every real result or number, you supply yourself.
- **Styles** (`reel-editor/references/styles/`): how a reel gets cut, captioned and illustrated. `generic` is built in: clean phrase captions, trimmed pauses, light zooms, and a few simple graphics in your color and font. Your own come from `/reel-setup`; say "add a style" any time. They copy a reference's editing system (layout, rhythm, captions, motion), never its footage, branding or numbers. Your styles and brand stay out of git, so updating never touches them.
- **Graphics** (`reel-editor/references/`): ground rules and five simple HyperFrames examples (lower-third label, stat card, list, screenshot or logo, comment CTA).

## Optional extras
AI music needs your own KIE key (INSTALL.md, step 6). Without one, use your own track or none.

Posting trial reels to Instagram needs a Meta app token and a Cloudflare R2 bucket. Scheduling posts also needs the Worker deployed to that Cloudflare account (`post_trials.py worker-setup`). Step-by-step: **[trial-reels/SETUP-INSTAGRAM.md](trial-reels/SETUP-INSTAGRAM.md)**.

## Make it yours
- `/reel-setup`: change your brand, add or redo a style, check the install.
- `reel-editor/brand.json` (written by setup): brand name, accent color, caption font. Any other value in `brand.default.json`, such as caption size, can be overridden there.
- `reel-editor/references/graphics-style.md`: ground rules for every graphic.
- Each skill has a **Lessons learned** section; "Always do this" notes from review land there.

## Notes
- The text in the example graphics is sample text. Don't use real people's names or likenesses in graphics without permission.
- HyperFrames is pinned to 0.9.40. Music generation uses your own KIE API key and credits.
- Nothing is ever posted without your explicit yes in chat. Instagram trial reels use Meta's `trial_params` (Dec 2025). Graduation to followers is automatic (`SS_PERFORMANCE`) or done by you in the Instagram app; Meta has no API for it. Limit: 100 API posts per 24h.

MIT licensed.
