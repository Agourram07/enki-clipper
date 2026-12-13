# enki-clipper

Turn a long video into ranked vertical clips with burned captions.
Free, open source, runs entirely on your machine. No upload, no account,
no watermark.

Give it a podcast, stream or interview. It finds the strongest moments,
cuts them to 9:16, normalizes the audio and burns word-by-word captions
in a creator style. You get ready-to-post MP4 files plus a `clips.json`
manifest with scores and titles.

## Install

Requires Python 3.9+ and [ffmpeg](https://ffmpeg.org/download.html).

```bash
pip install git+https://github.com/Agourram07/enki-clipper
```

Optional local transcription (if you have no subtitle file):

```bash
pip install "enki-clipper[whisper] @ git+https://github.com/Agourram07/enki-clipper"
```

## Usage

With a subtitle file:

```bash
enki-clipper podcast.mp4 --srt podcast.srt -n 5
```

Without one (uses Whisper locally if installed):

```bash
enki-clipper podcast.mp4 -n 5 --style bold-highlight --platform tiktok
```

Preview the ranking without rendering:

```bash
enki-clipper podcast.mp4 --srt podcast.srt --dry-run
```

No SRT and no Whisper? Make free captions in your browser at
[subtools.me](https://subtools.me), download the SRT, pass it with `--srt`.

Useful options: `--min/--max` clip length in seconds (default 25 to 60),
`--style` caption style, `--platform` safe-zone position
(tiktok, reels, shorts, everywhere), `--mode crop|pad`,
`--trim-silence`, `--no-karaoke`, `--no-loudnorm`.

## How scoring works

Every possible window of 25 to 60 seconds is scored from the transcript:

- Hook signals in the opening lines: questions, numbers, strong words
  (secret, mistake, money, never...), story words (when, suddenly,
  happened...), exclamations.
- Speech density: steady talking beats dead air.
- Silence penalty: long gaps between cues lower the score.

The top non-overlapping windows win. Titles come from the first hook line.

## Roadmap

- Face tracking crop so the speaker stays centered
- Speaker diarization for multi-person podcasts
- Energy and laughter detection from audio
- More caption styles from the [Caption Kit](https://subtools.me/kit)

## License

MIT. Caption style logic adapted from
[shorts-caption-cli](https://github.com/Agourram07/shorts-caption-cli).
