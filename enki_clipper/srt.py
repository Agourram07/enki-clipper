"""SRT parsing (robust: multiline, missing indices, inline tags).

Also cleans YouTube-style rolling auto-captions: consecutive cues that
repeat the previous line and add a new one, with overlapping times.
Left alone they burn as 3-4 stacked lines at once. ``clean_cues``
strips ``>>`` speaker markers, drops the repeated words, and clamps
cue ends so captions never overlap.
"""
import re
from dataclasses import dataclass


@dataclass
class Cue:
    start: float
    end: float
    text: str


_TS = re.compile(r"(\d+):(\d{2}):(\d{2})[,.](\d{1,3})\s*-->\s*(\d+):(\d{2}):(\d{2})[,.](\d{1,3})")
_TAG = re.compile(r"<[^>]+>")
_SPEAKER = re.compile(r">>\s*")


def _ts(h, m, s, ms):
    return int(h) * 3600 + int(m) * 60 + int(s) + int(ms.ljust(3, "0")) / 1000


def _norm_word(word):
    return word.strip(".,!?؟…\"'()[]").lower()


def _overlap_len(emitted, words):
    """Longest k where emitted[-k:] == words[:k] (normalized compare)."""
    best = 0
    for k in range(1, min(len(emitted), len(words)) + 1):
        if [_norm_word(w) for w in emitted[-k:]] == \
                [_norm_word(w) for w in words[:k]]:
            best = k
    return best


def clean_cues(cues):
    """Strip speaker markers, dedupe rolling captions, un-overlap times.

    Only cues that overlap in time (or start within 0.3s of the previous
    cue's end) are treated as rolling repeats, so a phrase genuinely
    repeated later in the video survives.
    """
    cleaned = []
    emitted = []  # words of the last kept cue(s), for overlap matching
    for cue in sorted(cues, key=lambda c: c.start):
        text = " ".join(_SPEAKER.sub("", cue.text).split())
        if not text or cue.end <= cue.start:
            continue
        words = text.split()
        rolling = cleaned and cue.start < cleaned[-1].end + 0.3
        if rolling:
            k = _overlap_len(emitted, words)
            if k == len(words):
                # Pure repeat of what is already on screen: extend the
                # previous cue instead of stacking a duplicate line.
                cleaned[-1] = Cue(cleaned[-1].start,
                                  max(cleaned[-1].end, cue.end),
                                  cleaned[-1].text)
                continue
            if k:
                words = words[k:]
                text = " ".join(words)
        cleaned.append(Cue(cue.start, cue.end, text))
        emitted = (emitted + words)[-60:]
    # Clamp ends so two captions are never on screen at the same time.
    for i in range(len(cleaned) - 1):
        if cleaned[i].end > cleaned[i + 1].start:
            end = max(cleaned[i].start + 0.1, cleaned[i + 1].start)
            cleaned[i] = Cue(cleaned[i].start, end, cleaned[i].text)
    return cleaned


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
    return clean_cues(cues)
