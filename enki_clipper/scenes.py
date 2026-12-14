"""Scene-boundary-aware clip edges via ffmpeg native scene detection.

One extra ffmpeg pass decodes the video with
``select='gt(scene,0.4)',showinfo`` and the cut timestamps are parsed from
stderr. Clip starts and ends then snap to the nearest cut within a small
window so clips do not begin or end mid-shot. Every failure (no ffmpeg,
unreadable file, timeout) degrades gracefully to "no cuts", which leaves
the transcript-based edges untouched.
"""
import re
import shutil
import subprocess
from dataclasses import replace

_PTS_TIME = re.compile(r"pts_time:([0-9]+(?:\.[0-9]+)?)")


def build_scene_command(video, threshold=0.4):
    return [
        "ffmpeg", "-hide_banner", "-i", str(video),
        "-filter:v", f"select='gt(scene,{threshold})',showinfo",
        "-vsync", "vfr",
        "-f", "null", "-",
    ]


def parse_showinfo(text):
    """Extract sorted, de-duplicated cut timestamps from showinfo output."""
    cuts = sorted({float(m) for m in _PTS_TIME.findall(text or "")})
    return [c for c in cuts if c > 0]


def detect_scenes(video, threshold=0.4, timeout=None):
    """Return scene-cut timestamps in seconds, or [] on any failure."""
    if not shutil.which("ffmpeg"):
        return []
    try:
        result = subprocess.run(build_scene_command(video, threshold),
                                capture_output=True, text=True,
                                timeout=timeout)
    except (OSError, subprocess.TimeoutExpired):
        return []
    if result.returncode != 0:
        return []
    return parse_showinfo(result.stderr)


def _nearest(cuts, moment, window):
    best = None
    for cut in cuts:
        if abs(cut - moment) <= window and (
                best is None or abs(cut - moment) < abs(best - moment)):
            best = cut
    return best


def snap_to_scenes(clips, cuts, window=2.0, outward=False):
    """Snap each clip start/end to a scene cut within ``window`` seconds.

    Guards: a snapped clip must keep a sane duration and must not overlap
    its neighbour; an edge that would break either rule keeps its original
    transcript-based position. With ``outward=True`` edges only move away
    from the clip (start earlier, end later), which preserves complete
    sentences chosen by LLM selection instead of cutting into them.
    """
    if not cuts:
        return list(clips)
    snapped = []
    for clip in clips:
        if outward:
            before = [c for c in cuts if clip.start - window <= c <= clip.start]
            after = [c for c in cuts if clip.end <= c <= clip.end + window]
            start_cut = max(before) if before else None
            end_cut = min(after) if after else None
        else:
            start_cut = _nearest(cuts, clip.start, window)
            end_cut = _nearest(cuts, clip.end, window)
        start = start_cut if start_cut is not None else clip.start
        end = end_cut if end_cut is not None else clip.end
        if end - start < 5.0:  # snapping collapsed the clip; revert both
            start, end = clip.start, clip.end
        snapped.append(replace(clip, start=start, end=end))
    # Overlap guard: revert the offending edge of the later clip.
    for i in range(1, len(snapped)):
        if snapped[i].start < snapped[i - 1].end:
            snapped[i] = replace(snapped[i], start=clips[i].start)
            if snapped[i].start < snapped[i - 1].end:
                snapped[i - 1] = replace(snapped[i - 1], end=clips[i - 1].end)
    return snapped
