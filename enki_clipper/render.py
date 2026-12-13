"""ffmpeg pipeline: cut, vertical, loudnorm, silence trim, burn captions."""
import shutil
import subprocess


def build_command(video, clip, ass_path, output, mode="crop",
                  loudnorm=True, trim_silence=False):
    """mode: crop (fill 1080x1920) or pad (fit with blurred-free black bars)."""
    if mode == "crop":
        vf = "scale=1080:1920:force_original_aspect_ratio=increase,crop=1080:1920"
    elif mode == "pad":
        vf = ("scale=1080:1920:force_original_aspect_ratio=decrease,"
              "pad=1080:1920:(ow-iw)/2:(oh-ih)/2:black")
    else:
        raise ValueError(f"unknown mode {mode!r}, choose crop or pad")
    if ass_path:
        escaped = str(ass_path).replace("\\", "/").replace(":", r"\:").replace("'", r"\'")
        vf += f",ass='{escaped}'"
    af = []
    if trim_silence:
        af.append("silenceremove=start_periods=1:start_threshold=-45dB:"
                  "start_silence=0.3,areverse,"
                  "silenceremove=start_periods=1:start_threshold=-45dB:"
                  "start_silence=0.3,areverse")
    if loudnorm:
        af.append("loudnorm=I=-14:TP=-1.5:LRA=11")
    cmd = ["ffmpeg", "-y", "-ss", f"{clip.start:.3f}", "-to", f"{clip.end:.3f}",
           "-i", str(video), "-vf", vf]
    if af:
        cmd += ["-af", ",".join(af)]
    cmd += ["-c:v", "libx264", "-preset", "veryfast", "-crf", "20",
            "-c:a", "aac", "-b:a", "160k", "-movflags", "+faststart",
            str(output)]
    return cmd


def render_clip(video, clip, ass_path, output, **kwargs):
    if not shutil.which("ffmpeg"):
        raise RuntimeError("ffmpeg not found. Install it: https://ffmpeg.org/download.html")
    cmd = build_command(video, clip, ass_path, output, **kwargs)
    subprocess.run(cmd, check=True, capture_output=True, text=True)
    return output
