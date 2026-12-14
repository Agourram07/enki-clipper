"""enki-clipper CLI: long video in, ranked vertical clips out."""
import argparse
import hashlib
import json
import sys
from pathlib import Path

from .captions import PLATFORMS, STYLES, build_ass
from .download import download_url, is_url
from .llm import LLMConfig, LLMError, select_clips_llm
from .render import render_clip
from .scenes import detect_scenes, snap_to_scenes
from .scoring import find_clips
from .srt import Cue, clean_cues, parse_srt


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
    p.add_argument("video",
                   help="input video file, or an http(s) URL to download "
                        "with yt-dlp (pip install 'enki-clipper[url]')")
    p.add_argument("--srt", help="subtitle file (skip transcription)")
    p.add_argument("--sub-lang", default="en.*,en",
                   help="subtitle languages to fetch for URL input "
                        "(yt-dlp --sub-langs syntax)")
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
    p.add_argument("--no-scene-snap", action="store_true",
                   help="do not snap clip edges to scene cuts")
    p.add_argument("--llm", default="auto", choices=["auto", "on", "off"],
                   help="LLM moment selection for complete ideas: auto "
                        "uses it when ENKI_LLM_API_KEY is set, on requires "
                        "it, off forces heuristic scoring. Falls back to "
                        "heuristic on any LLM error")
    p.add_argument("--llm-model", default=None,
                   help="LLM model name (overrides ENKI_LLM_MODEL)")
    p.add_argument("--dry-run", action="store_true",
                   help="print ranked clips without rendering")
    args = p.parse_args(argv)

    video = args.video
    downloaded_srt = None
    if is_url(args.video):
        # One folder per URL inside the output folder, so re-runs reuse the
        # download and a different link never reuses the wrong source.
        digest = hashlib.sha1(args.video.encode("utf-8")).hexdigest()[:8]
        dest = Path(args.out) / f"source-{digest}"
        print(f"downloading {args.video} ...")
        video, downloaded_srt = download_url(args.video, dest,
                                             sub_langs=args.sub_lang)
        print(f"downloaded {video}"
              + (f" with subtitles {downloaded_srt.name}"
                 if downloaded_srt else " (no subtitles found)"))

    if args.srt:
        cues = parse_srt(Path(args.srt).read_text(encoding="utf-8-sig"))
    elif downloaded_srt:
        cues = parse_srt(Path(downloaded_srt).read_text(encoding="utf-8-sig"))
        if not cues:  # empty or unusable subtitle file: transcribe instead
            cues = transcribe(video, args.model)
    else:
        cues = transcribe(video, args.model)
    cues = clean_cues(cues)
    if not cues:
        raise SystemExit("No subtitle cues found.")

    clips = None
    if args.llm != "off":
        config = LLMConfig.from_env(model_override=args.llm_model)
        if config is None:
            if args.llm == "on":
                print("warning: --llm on but ENKI_LLM_API_KEY is not set, "
                      "falling back to heuristic scoring")
        else:
            try:
                print(f"selecting complete ideas with LLM ({config.model}) ...")
                clips = select_clips_llm(cues, args.count, args.min_seconds,
                                         args.max_seconds, config=config)
            except LLMError as exc:
                print(f"warning: LLM selection failed ({exc}), "
                      "falling back to heuristic scoring")
    if clips is None:
        clips = find_clips(cues, args.count, args.min_seconds,
                           args.max_seconds)
    if not clips:
        raise SystemExit("No clip window fits. Lower --min or check the SRT.")

    if not args.no_scene_snap:
        cuts = detect_scenes(video)
        if cuts:
            # LLM edges are sentence boundaries: only expand to a cut,
            # never cut into the idea. Heuristic edges snap nearest.
            outward = clips[0].source == "llm"
            clips = snap_to_scenes(clips, cuts, window=2.0, outward=outward)
            print(f"scene cuts: {len(cuts)} (clip edges snapped within 2s)")

    for rank, clip in enumerate(clips, 1):
        b = clip.breakdown or {}
        print(f"{rank}. [{fmt(clip.start)}-{fmt(clip.end)}] "
              f"virality {clip.virality}/99 "
              f"(hook {b.get('hook', 0)}, flow {b.get('flow', 0)}, "
              f"complete {b.get('completeness', 0)})  {clip.title}")
        if clip.why:
            print(f"   why: {clip.why}")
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
        render_clip(video, clip, ass_path, output, mode=args.mode,
                    loudnorm=not args.no_loudnorm,
                    trim_silence=args.trim_silence)
        manifest.append({"rank": rank, "file": output.name,
                         "start": clip.start, "end": clip.end,
                         "duration": round(clip.duration, 2),
                         "score": clip.score, "virality": clip.virality,
                         "breakdown": clip.breakdown,
                         "title": clip.title, "hook": clip.hook,
                         "topic": clip.topic, "why": clip.why,
                         "completeness": clip.completeness,
                         "source": clip.source})
        print(f"rendered {output}")
    (out / "clips.json").write_text(json.dumps(manifest, indent=2),
                                     encoding="utf-8")
    print(f"manifest: {out / 'clips.json'}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
