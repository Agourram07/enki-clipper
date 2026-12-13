"""ASS caption generation for a clip window.

Style logic adapted from shorts-caption-cli (same author, MIT):
https://github.com/Agourram07/shorts-caption-cli
"""
from dataclasses import replace

STYLES = {
    "bold-highlight": dict(font="Arial Black", size=70, primary="#FFFFFF",
                           secondary="#FFD60A", outline_color="#111111",
                           back="#111111", bold=True, outline=4, shadow=2,
                           border=1, uppercase=False),
    "big-stroke": dict(font="Arial Black", size=88, primary="#FFFFFF",
                       secondary="#FF3B30", outline_color="#000000",
                       back="#000000", bold=True, outline=8, shadow=0,
                       border=1, uppercase=True),
    "minimal-podcast": dict(font="Arial", size=48, primary="#F5F2EA",
                            secondary="#FFC24D", outline_color="#1A1A1A",
                            back="#1A1A1A", bold=False, outline=2, shadow=1,
                            border=3, uppercase=False),
    "karaoke-words": dict(font="Arial", size=62, primary="#3DDC84",
                          secondary="#8E8E93", outline_color="#111111",
                          back="#111111", bold=True, outline=4, shadow=2,
                          border=1, uppercase=False),
}
PLATFORMS = {"tiktok": 420, "reels": 460, "shorts": 400, "everywhere": 480}


def _hex(color):
    h = color.lstrip("#")
    return f"&H00{h[4:6]}{h[2:4]}{h[0:2]}".upper()


def _time(seconds):
    cs = int(round(max(0.0, seconds) * 100))
    h, cs = divmod(cs, 360000)
    m, cs = divmod(cs, 6000)
    s, cs = divmod(cs, 100)
    return f"{h}:{m:02d}:{s:02d}.{cs:02d}"


def _karaoke(text, duration, max_words=4):
    words = text.split()
    if not words:
        return text
    total = max(int(round(duration * 100)), len(words))
    base = total // len(words)
    parts = []
    for i, word in enumerate(words):
        cs = base if i < len(words) - 1 else total - base * (len(words) - 1)
        sep = "" if i == 0 else (r"\N" if i % max_words == 0 else " ")
        parts.append(f"{sep}{{\\kf{cs}}}{word}")
    return "".join(parts)


def build_ass(cues, offset=0.0, style="bold-highlight", platform="everywhere",
              karaoke=True, max_words=4):
    """ASS for cues, times shifted by -offset (clip start)."""
    if style not in STYLES:
        raise ValueError(f"unknown style {style!r}, choose from {sorted(STYLES)}")
    if platform not in PLATFORMS:
        raise ValueError(f"unknown platform {platform!r}, choose from {sorted(PLATFORMS)}")
    st = STYLES[style]
    header = (
        "[Script Info]\nTitle: enki-clipper captions\nScriptType: v4.00+\n"
        "PlayResX: 1080\nPlayResY: 1920\nWrapStyle: 2\n"
        "ScaledBorderAndShadow: yes\n\n[V4+ Styles]\n"
        "Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, "
        "OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, "
        "ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, "
        "Alignment, MarginL, MarginR, MarginV, Encoding\n"
        f"Style: Caption,{st['font']},{st['size']},{_hex(st['primary'])},"
        f"{_hex(st['secondary'])},{_hex(st['outline_color'])},{_hex(st['back'])},"
        f"{-1 if st['bold'] else 0},0,0,0,100,100,0,0,{st['border']},"
        f"{st['outline']},{st['shadow']},2,60,60,{PLATFORMS[platform]},1\n\n"
        "[Events]\nFormat: Layer, Start, End, Style, Name, MarginL, "
        "MarginR, MarginV, Effect, Text\n"
    )
    lines = [header]
    for cue in cues:
        c = replace(cue, start=cue.start - offset, end=cue.end - offset)
        if c.end <= 0:
            continue
        text = c.text.upper() if st["uppercase"] else c.text
        text = text.replace("{", "(").replace("}", ")")
        body = _karaoke(text, c.end - c.start, max_words) if karaoke else text
        lines.append(f"Dialogue: 0,{_time(c.start)},{_time(c.end)},"
                     f"Caption,,0,0,0,,{body}")
    return "\n".join(lines) + "\n"
