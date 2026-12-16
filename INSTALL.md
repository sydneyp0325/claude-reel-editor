# Install

macOS only: cutting the speaker out uses Apple's Vision framework, and captions use macOS fonts. Apple Silicon is recommended (Whisper Large V3 runs on the GPU).

## The quick way

```bash
git clone https://github.com/sydneyp0325/claude-reel-editor.git ~/claude-reel-editor
mkdir -p ~/.claude/skills
for s in reel-setup reel-editor trial-reels; do ln -s ~/claude-reel-editor/$s ~/.claude/skills/$s; done
```

Clone it somewhere permanent and keep the three folders side by side; they use each other. Start a new Claude Code session and type:

```
/reel-setup
```

It walks you through four things, and you can stop and pick up later:

1. **Software.** It checks your Mac, lists what's missing with sizes, and installs it after you say yes. The biggest item is the 3.1 GB speech model. If Homebrew is missing, you run that one command in Terminal yourself, because it asks for your Mac password.
2. **Your brand.** Name, accent color, caption font.
3. **Project folders.** It creates them where you want them.
4. **Your styles, 2 to 3.** For each, have 3 to 5 reels ready that share one look, with timestamps of the moments you like and why. It's the part worth preparing. It also helps to have one raw clip of yours to test on.

Want to edit right away? Tell it to skip the styles. The built-in `generic` style works as soon as the software is installed.

## Updating

```bash
cd ~/claude-reel-editor && git pull
```

Your brand, your styles, your setup and your keys are ignored by git, so an update leaves them alone. If you installed an earlier version and edited `reel-editor/brand.json`, copy your values somewhere first, run `git checkout reel-editor/brand.json`, pull, then run `/reel-setup` to set them again.

---

# Manual install

Everything `/reel-setup` does, by hand. To see what's still missing at any point:

```bash
python3 reel-setup/scripts/doctor.py
```

## 1. Tools

```bash
brew install ffmpeg-full whisper-cpp node yt-dlp
```

- **ffmpeg-full**: the build with libass, which the captions need. Check: `ffmpeg -hide_banner -filters | grep " ass "` should print a line. Homebrew doesn't put it on your PATH. The scripts find it anyway; to use it in your own shell, follow the note in `brew info ffmpeg-full`.
- **whisper-cpp**: provides `whisper-cli` for local transcription.
- **node** (22 or newer): runs HyperFrames through `npx`. Nothing to install; it downloads `hyperframes@0.9.40` and its render browser (~200 MB) on first use.
- **yt-dlp**: downloads the reference reels a style is built from.

Then:

```bash
xcode-select --install          # Swift compiler, for the person mask (skip if already installed)
pip3 install fonttools certifi  # caption fonts + secure downloads for the music API
```

If pip refuses ("externally managed environment"), run `doctor.py`: it prints the right command for your Python.

## 2. Whisper model (~3.1 GB)

```bash
mkdir -p ~/.cache/whisper-cpp
curl -L -C - -o ~/.cache/whisper-cpp/ggml-large-v3.bin \
  https://huggingface.co/ggerganov/whisper.cpp/resolve/main/ggml-large-v3.bin
```

## 3. Fonts

```bash
brew install --cask font-inter              # or install Inter from https://rsms.me/inter/
python3 reel-editor/scripts/make_fonts.py   # builds the static caption fonts
```

## 4. Brand

```bash
python3 reel-setup/scripts/setup.py brand --name "Your Brand" --accent "#3CADFF" --font "Inter Black" --sample caption.png
python3 reel-setup/scripts/setup.py finish
```

Any installed font works if it's a static file (not a variable font) and you give its full name, weight included, like "Montserrat ExtraBold". `caption.png` shows you how it renders.

## 5. Project folders

`python3 reel-setup/scripts/setup.py folders "<where>"` creates this. Local disk and Google Drive for desktop both work:

```
Content OS/
  SHORT FORM/                  -> vertical 9:16 reels (1080x1920)
    PROJECT TEMPLATE/
      RAW INPUTS/              your raw clip(s); never modified
      ASSETS/                  b-roll, screen recordings, songs, logos
      TRANSCRIPTIONS/          transcript.txt
      DRAFTS/                  v1, v2, ... drafts (+ _work/ for the editor's files)
      FINAL OUTPUTS/           <raw>-FINAL.mp4, <raw>-TRIAL-1..3.mp4
  LONG FORM/                   -> horizontal 16:9 (1920x1080)
    PROJECT TEMPLATE/          same folders + THUMBNAIL/ (left alone)
```

For each video, copy the right PROJECT TEMPLATE, rename it (e.g. `2026-01-15_topic`), and drop the raw clip in `RAW INPUTS`. The parent folder (SHORT FORM / LONG FORM) decides the format.

Shooting tip: horizontal 4K gives a style the most to work with, because the editor can crop a tight vertical shot and also show the wide frame in a picture-in-picture window. Vertical works fine for the generic style.

## 6. Optional: AI music (KIE)

```bash
cp reel-editor/.env.example reel-editor/.env
```

Paste your key from kie.ai (API keys) after `KIE_API_KEY=`. Each song costs KIE credits; the editor prints the credits each run used. Without a key, put a track in the project's ASSETS and tell the editor to use it.

## 7. Optional: post trial reels to Instagram

Posting trial reels needs:
- an **Instagram professional account**
- a **Meta developer app** token (Instagram API, "Unified login", never-expiring system-user token)
- a private **Cloudflare R2** bucket, so Meta can fetch each video

It takes about 15 minutes, once. Follow **[trial-reels/SETUP-INSTAGRAM.md](trial-reels/SETUP-INSTAGRAM.md)**, then check it:

```bash
python3 trial-reels/scripts/post_trials.py check   # prints READY when it's set up
```

## First edit

In Claude Code: `/reel-editor`, paste the project folder path, pick a style. The review page opens in Claude Code's browser pane (desktop app); in the terminal CLI, open the `REVIEW_URL` it prints in any browser.
