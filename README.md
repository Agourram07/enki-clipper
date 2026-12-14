<div align="center">

# 🎬 enki-clipper

**Turn a long video, or just a link, into ranked vertical clips with burned captions.**

Free, open source, runs entirely on your machine. No upload, no account, no watermark.

[![Python 3.9+](https://img.shields.io/badge/python-3.9%2B-3776AB?logo=python&logoColor=white)](https://www.python.org/)
[![License: MIT](https://img.shields.io/badge/license-MIT-green.svg)](LICENSE)
[![ffmpeg](https://img.shields.io/badge/ffmpeg-required-007808?logo=ffmpeg&logoColor=white)](https://ffmpeg.org/download.html)
[![Open Source](https://img.shields.io/badge/open%20source-%E2%9C%93-brightgreen?logo=github&logoColor=white)](https://github.com/Agourram07/enki-clipper)
[![Zero core dependencies](https://img.shields.io/badge/core%20dependencies-zero-blueviolet)](pyproject.toml)
[![PRs welcome](https://img.shields.io/badge/PRs-welcome-orange.svg)](https://github.com/Agourram07/enki-clipper/pulls)

[Quick start](#-quick-start) · [Features](#-features) · [How it works](#-how-it-works) · [Caption styles](#-caption-styles) · [Platforms](#-platforms) · [Options](#-options) · [Roadmap](#-roadmap)

</div>

---

Give it a podcast, stream or interview, as a file or a URL. It finds the
strongest moments, cuts them to 9:16, snaps the edges to real scene cuts,
normalizes the audio and burns word-by-word captions in a creator style.
You get ready-to-post MP4 files plus a `clips.json` manifest with scores
and titles.

## 🚀 Quick start

Requires Python 3.9+ and [ffmpeg](https://ffmpeg.org/download.html).

Paste a link and get clips. Subtitles are downloaded with the video when
the site provides them, so most links need no transcription at all:

```bash
pip install "enki-clipper[url] @ git+https://github.com/Agourram07/enki-clipper"

enki-clipper "https://www.youtube.com/watch?v=VIDEO_ID" -n 5
```

Already have the file and a subtitle file?

```bash
pip install git+https://github.com/Agourram07/enki-clipper

enki-clipper podcast.mp4 --srt podcast.srt -n 5 --style bold-highlight --platform tiktok
```

Preview the ranking without rendering anything:

```bash
enki-clipper podcast.mp4 --srt podcast.srt --dry-run
```

No SRT and no Whisper? Make free captions in your browser at
[subtools.me](https://subtools.me), download the SRT, pass it with `--srt`.
Caption style recipes and a safe-zone checker live in the free
[Caption Kit](https://subtools.me/kit).

### Install flavors

The core is pure Python with **zero dependencies**. Extras are opt-in:

| Install | Adds | Use it when |
| --- | --- | --- |
| `pip install git+https://github.com/Agourram07/enki-clipper` | nothing | you have a video file and an SRT |
| `pip install "enki-clipper[url] @ git+https://github.com/Agourram07/enki-clipper"` | yt-dlp | you want to paste a link instead of a file |
| `pip install "enki-clipper[whisper] @ git+https://github.com/Agourram07/enki-clipper"` | faster-whisper | you have no subtitles and want local transcription |
| `pip install "enki-clipper[url,whisper] @ git+https://github.com/Agourram07/enki-clipper"` | both | links in, clips out, fully automatic |

## ✨ Features

| Feature | What it does |
| --- | --- |
| 🔗 **URL input** | Pass any http(s) link yt-dlp supports. Downloads at most 720p MP4 plus subtitles (manual or automatic, converted to SRT) into a per-link folder inside your output folder, so re-runs reuse the download. No subtitles on the site? It falls back to local Whisper. |
| 🧠 **Complete-idea selection (LLM)** | Optional but recommended: with an API key set, a language model reads the timestamped transcript and picks clips that are one complete idea each, starting at a sentence or topic boundary, ending after the payoff, with a clear topic title, the hook line, why it works, and a completeness score. Works with any OpenAI-compatible endpoint: NVIDIA NIM, Groq, OpenRouter, a local server. See [LLM selection](#-llm-selection-complete-ideas). |
| 🎯 **Hook scoring (fallback)** | No key, or the LLM fails? Every 25 to 60 second window is scored locally from the transcript: questions, numbers, strong words, story words, speech density, silence penalty. Top non-overlapping windows win. |
| 🧹 **Rolling-caption cleanup** | YouTube auto-captions repeat the previous line in every cue and overlap in time, which used to burn as 3-4 stacked lines. Repeated words are deduped, `>>` speaker markers stripped, and cue times un-overlapped before anything else happens. |
| 📈 **Virality score** | Each clip gets a 0-99 score relative to the strongest moment in the same video, with a visible breakdown: hook, flow, completeness. A ranking aid for what to post first, not a promise of views. |
| 🪝 **Hook titles** | Titles are the best complete sentence in the clip, joined across cues and cleaned of filler openers, in English or Arabic. Windows that start and end on sentence boundaries score higher, so clips feel complete. |
| 🎞️ **Scene-aware edges** | ffmpeg native scene detection finds real cuts; clip starts and ends snap to the nearest cut within 2 seconds, so clips never begin or end mid-shot. Fails soft: no cuts found, transcript edges stay. |
| 📱 **Vertical render** | 1080x1920 crop or pad, loudness normalized to -14 LUFS, optional silence trim, faststart MP4. |
| 💬 **Karaoke captions** | Word-by-word highlighted ASS captions burned in, in 4 creator styles, positioned in each platform's safe zone. |
| 🗂️ **Manifest** | `clips.json` with rank, file, start, end, duration, score and a title taken from the hook line. |
| 🔒 **Private by design** | Everything runs locally by default. The only network calls are the download you asked for and, only if you set an LLM key, sending the transcript text (never the video) to the provider you configured. |

## 🧭 How it works

```mermaid
flowchart TD
    A["Video file or URL"] --> B{"URL?"}
    B -- yes --> C["yt-dlp: at most 720p MP4<br/>plus subtitles as SRT"]
    B -- no --> D["Local file"]
    C --> E{"Subtitles?"}
    D --> F{"--srt given?"}
    F -- yes --> G["Parse SRT"]
    F -- no --> H["Whisper, local"]
    E -- yes --> G
    E -- no --> H
    G --> I["Score every 25 to 60s window<br/>hooks, density, silence"]
    H --> I
    I --> J["Pick top non-overlapping clips"]
    J --> K["Snap edges to scene cuts<br/>ffmpeg select gt(scene,0.4)"]
    K --> L["Render: 9:16, loudnorm,<br/>burn karaoke captions"]
    L --> M["clip-01.mp4 ... clip-05.mp4<br/>+ clips.json"]
```

## 🧠 LLM selection: complete ideas

Keyword scoring finds exciting windows, but it cannot tell whether a
window is a complete thought. A clip that starts mid-idea and never
says what it is about does not get watched. With an API key set, a
language model reads the transcript in timestamped chunks and returns
clips that stand alone: sentence-boundary start, payoff ending, clear
topic title, hook line, why it works, and a 0-100 completeness score.
Returned times are validated and clamped to real cue boundaries,
overlaps are deduped, and any failure falls back to heuristic scoring.

Any OpenAI-compatible endpoint works. Free tiers that fit:

```bash
# NVIDIA NIM (default endpoint and model)
export ENKI_LLM_API_KEY="your-nvidia-key"

# Groq
export ENKI_LLM_API_KEY="your-groq-key"
export ENKI_LLM_BASE_URL="https://api.groq.com/openai/v1"
export ENKI_LLM_MODEL="llama-3.3-70b-versatile"

# OpenRouter
export ENKI_LLM_API_KEY="your-openrouter-key"
export ENKI_LLM_BASE_URL="https://openrouter.ai/api/v1"
export ENKI_LLM_MODEL="meta-llama/llama-3.3-70b-instruct"

enki-clipper "https://www.youtube.com/watch?v=VIDEO_ID" -n 5
```

`--llm auto` (default) uses the LLM when a key is set, `--llm on`
warns loudly if the key is missing, `--llm off` forces local scoring.
Note: this sends the transcript text to your chosen provider. The
video itself never leaves your machine either way.

### Scoring in short

- **Hook signals** in the opening lines weigh most: questions, numbers,
  strong words (secret, mistake, money, never...), story words (when,
  suddenly, happened...), exclamations.
- **Speech density**: steady talking beats dead air.
- **Silence penalty**: long gaps between cues lower the score.

## 💬 Caption styles

Pick with `--style`. All styles are karaoke word-by-word unless you pass
`--no-karaoke`. More recipes to preview live in the
[Caption Kit](https://subtools.me/kit).

| Style | Look | Good for |
| --- | --- | --- |
| `bold-highlight` (default) | Arial Black, white words, yellow highlight sweep | general creator clips |
| `big-stroke` | Arial Black, uppercase, thick black outline, red highlight | loud hooks, gaming, reactions |
| `minimal-podcast` | Arial, warm off-white on a dark box, amber highlight | interviews, calm podcasts |
| `karaoke-words` | Arial, grey words lighting up green as spoken | sing-along pacing, language learning |

## 📱 Platforms

Pick with `--platform`. It sets how high captions sit so they clear each
app's buttons and description area (bottom margin in the 1080x1920 frame).

| Platform | Caption bottom margin | Notes |
| --- | --- | --- |
| `tiktok` | 420 px | clears the right-side action rail and caption block |
| `reels` | 460 px | clears the taller Instagram UI |
| `shorts` | 400 px | YouTube Shorts overlay is the shortest |
| `everywhere` (default) | 480 px | safe on all three at once |

## ⚙️ Options

| Option | Default | Meaning |
| --- | --- | --- |
| `video` | required | video file path, or an http(s) URL (needs the `[url]` extra) |
| `--srt FILE` | none | subtitle file, skips transcription and downloaded subs |
| `--sub-lang LANGS` | `en.*,en` | subtitle languages for URL input, yt-dlp syntax, e.g. `ar.*,ar` |
| `-n, --count N` | `5` | number of clips |
| `-o, --out DIR` | `clips` | output folder (downloads land in `DIR/source-<hash>/`) |
| `--min / --max SECONDS` | `25 / 60` | clip length window |
| `--style STYLE` | `bold-highlight` | caption style, see table above |
| `--platform NAME` | `everywhere` | caption safe zone, see table above |
| `--mode crop\|pad` | `crop` | fill the 9:16 frame, or fit with black bars |
| `--trim-silence` | off | trim leading and trailing silence per clip |
| `--no-karaoke` | off | plain captions, no word highlighting |
| `--no-loudnorm` | off | skip loudness normalization |
| `--no-scene-snap` | off | keep transcript edges, skip scene detection |
| `--llm auto\|on\|off` | `auto` | LLM complete-idea selection when `ENKI_LLM_API_KEY` is set; heuristic fallback on any error |
| `--llm-model NAME` | env or default | LLM model name, overrides `ENKI_LLM_MODEL` |
| `--model SIZE` | `small` | Whisper model size when transcribing |
| `--dry-run` | off | print the ranked clips, render nothing |

## 🗺️ Roadmap

- [x] Virality score 0-99 with hook/flow/completeness breakdown
- [x] Hook title extraction, sentence-boundary windows, Arabic hook words
- [x] URL input with yt-dlp, subtitles included, Whisper fallback
- [x] Scene-boundary-aware clip edges via ffmpeg scene detection
- [x] Karaoke caption styles with per-platform safe zones
- [x] LLM complete-idea selection (NVIDIA NIM / Groq / OpenRouter),
      topic titles, completeness score, heuristic fallback
- [x] YouTube rolling-caption dedupe and speaker-marker cleanup
- [ ] Face-tracking crop so the speaker stays centered, planned as an
      optional `[face]` extra using OpenCV with the lightweight YuNet
      face detector. The core stays dependency-free either way.
- [ ] Audio energy bonus in scoring (loud peaks, laughter). Per-window
      `astats`/`volumedetect` passes are too costly today; this needs a
      single-pass loudness curve first.
- [ ] Speaker diarization for multi-person podcasts
- [ ] More caption styles from the [Caption Kit](https://subtools.me/kit)
- [ ] Batch mode: a folder or playlist in, clips out

## 🤝 Part of the SubTools family

- [subtools.me](https://subtools.me): free captions and subtitle tools in
  your browser. No upload, no account. Handy for making the SRT this tool
  eats.
- [subtools.me/kit](https://subtools.me/kit): the free Caption Kit, style
  recipes with live preview, a hook generator and a safe-zone checker.

## 📄 License

MIT. Caption style logic adapted from
[shorts-caption-cli](https://github.com/Agourram07/shorts-caption-cli).

<div align="center">

Made with ffmpeg and stubbornness. Star it if it saved you an edit. ⭐

</div>
