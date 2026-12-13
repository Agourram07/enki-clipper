"""SRT parsing (robust: multiline, missing indices, inline tags)."""
import re
from dataclasses import dataclass


@dataclass
class Cue:
    start: float
    end: float
    text: str


_TS = re.compile(r"(\d+):(\d{2}):(\d{2})[,.](\d{1,3})\s*-->\s*(\d+):(\d{2}):(\d{2})[,.](\d{1,3})")
_TAG = re.compile(r"<[^>]+>")


def _ts(h, m, s, ms):
    return int(h) * 3600 + int(m) * 60 + int(s) + int(ms.ljust(3, "0")) / 1000


def parse_srt(content):
    cues = []
    blocks = re.split(r"\n\s*\n", content.replace("\r\n", "\n").strip())
    for block in blocks:
        m = _TS.search(block)
        if not m:
            continue
        start = _ts(*m.groups()[:4])
        end = _ts(*m.groups()[4:])
        text = block[m.end():].strip()
        text = _TAG.sub("", text)
        text = " ".join(text.split())
        if text and end > start:
            cues.append(Cue(start, end, text))
    cues.sort(key=lambda c: c.start)
    return cues
