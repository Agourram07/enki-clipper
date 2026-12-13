"""enki-clipper CLI: long video in, ranked vertical clips out."""
import argparse
import json
import sys
from pathlib import Path

from .captions import PLATFORMS, STYLES, build_ass
from .render import render_clip
from .scoring import find_clips
from .srt import Cue, parse_srt


def transcribe(video, model="small"):
    """Transcribe with faster-whisper or openai-whisper if installed."""
    try:
        from faster_whisper import WhisperModel
        segments, _ = WhisperModel(model).transcribe(str(video))
        return [Cue(s.start, s.end, s.text.strip()) for s in segments if s.text.strip()]
    except ImportError:
        pass
    try:
        import whisper
        result = whisper.load_model(model).transcribe(str(video))
        return [Cue(s["start"], s["end"], s["text"].strip())
                for s in result["segments"] if s["text"].strip()]
    except ImportError:
        raise SystemExit(
            "No SRT given and no Whisper installed.\n"
            "Options:\n"
            "  1. pip install 'enki-clipper[whisper]'  (local transcription)\n"
            "  2. Pass --srt captions.srt\n"
            "  3. Make free captions at https://subtools.me and pass the SRT"
        )


def fmt(seconds):
    m, s = divmod(int(seconds), 60)
    return f"{m:02d}:{s:02d}"


def main(argv=None):
    p = argparse.ArgumentParser(prog="enki-clipper",
                                description="Turn a long video into ranked vertical clips with burned captions.")
    p.add_argument("video", help="input video file")
    p.add_argument("--srt", help="subtitle file (skip transcription)")
    p.add_argument("-o", "--out", default="clips", help="output folder")
    p.add_argument("-n", "--count", type=int, default=5, help="number of clips")
    p.add_argument("--min", type=float, default=25, dest="min_seconds")
    p.add_argument("--max", type=float, default=60, dest="max_seconds")
    p.add_argument("--style", default="bold-highlight", choices=sorted(STYLES))
    p.add_argument("--platform", default="everywhere", choices=sorted(PLATFORMS))
    p.add_argument("--mode", default="crop", choices=["crop", "pad"])
    p.add_argument("--no-karaoke", action="store_true")
    p.add_argument("--no-loudnorm", action="store_true")
    p.add_argument("--trim-silence", action="store_true")
    p.add_argument("--model", default="small", help="whisper model size")
    p.add_argument("--dry-run", action="store_true",
                   help="print ranked clips without rendering")
    args = p.parse_args(argv)

    if args.srt:
        cues = parse_srt(Path(args.srt).read_text(encoding="utf-8-sig"))
    else:
        cues = transcribe(args.video, args.model)
    if not cues:
        raise SystemExit("No subtitle cues found.")

    clips = find_clips(cues, args.count, args.min_seconds, args.max_seconds)
    if not clips:
        raise SystemExit("No clip window fits. Lower --min or check the SRT.")

    for rank, clip in enumerate(clips, 1):
        print(f"{rank}. [{fmt(clip.start)}-{fmt(clip.end)}] "
              f"score {clip.score}  {clip.title}")
    if args.dry_run:
        return 0

    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    manifest = []
    for rank, clip in enumerate(clips, 1):
        ass_path = out / f"clip-{rank:02d}.ass"
        ass_path.write_text(
            build_ass(cues[clip.cue_start:clip.cue_end], offset=clip.start,
                      style=args.style, platform=args.platform,
                      karaoke=not args.no_karaoke),
            encoding="utf-8")
        output = out / f"clip-{rank:02d}.mp4"
        render_clip(args.video, clip, ass_path, output, mode=args.mode,
                    loudnorm=not args.no_loudnorm,
                    trim_silence=args.trim_silence)
        manifest.append({"rank": rank, "file": output.name,
                         "start": clip.start, "end": clip.end,
                         "duration": round(clip.duration, 2),
                         "score": clip.score, "title": clip.title})
        print(f"rendered {output}")
    (out / "clips.json").write_text(json.dumps(manifest, indent=2),
                                     encoding="utf-8")
    print(f"manifest: {out / 'clips.json'}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
