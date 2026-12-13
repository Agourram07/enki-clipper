"""Clip window scoring: hook signals, speech density, silence penalty."""
import re
from dataclasses import dataclass

STRONG = {
    "never", "always", "secret", "mistake", "free", "money", "stop",
    "wrong", "best", "worst", "truth", "nobody", "everyone", "why",
    "how", "first", "million", "billion", "percent", "guaranteed",
    "warning", "dangerous", "insane", "crazy", "shocking", "proven",
}
STORY = {
    "when", "then", "suddenly", "remember", "story", "happened",
    "years", "ago", "started", "lost", "won", "failed", "learned",
}
NUMBER = re.compile(r"\d")


@dataclass
class Clip:
    start: float
    end: float
    score: float
    title: str
    cue_start: int
    cue_end: int  # exclusive

    @property
    def duration(self):
        return self.end - self.start


def cue_hook_score(text):
    words = re.findall(r"[a-z']+", text.lower())
    score = 0.0
    if "?" in text:
        score += 3.0
    if "!" in text:
        score += 2.0
    if NUMBER.search(text):
        score += 2.0
    score += 1.5 * sum(1 for w in words if w in STRONG)
    score += 1.0 * sum(1 for w in words if w in STORY)
    return score


def score_window(cues, i, j):
    """Score cues[i:j]. Hook of first cues weighs most, density helps,
    long silence gaps hurt."""
    window = cues[i:j]
    duration = window[-1].end - window[0].start
    if duration <= 0:
        return 0.0
    hook = sum(cue_hook_score(c.text) * (1.0 if k < 2 else 0.4)
               for k, c in enumerate(window))
    words = sum(len(c.text.split()) for c in window)
    density = words / duration  # words per second, speech ~2.5
    density_score = min(density, 3.5) * 2.0
    gaps = [window[k + 1].start - window[k].end for k in range(len(window) - 1)]
    silence_penalty = sum(max(0.0, g - 1.0) for g in gaps) * 1.5
    return hook + density_score - silence_penalty


def find_clips(cues, count=5, min_seconds=25, max_seconds=60):
    """Greedy non-overlapping top windows between min and max seconds."""
    candidates = []
    n = len(cues)
    for i in range(n):
        for j in range(i + 1, n + 1):
            duration = cues[j - 1].end - cues[i].start
            if duration > max_seconds:
                break
            if duration >= min_seconds:
                candidates.append((score_window(cues, i, j), i, j))
    candidates.sort(reverse=True)
    chosen, used = [], []
    for score, i, j in candidates:
        start, end = cues[i].start, cues[j - 1].end
        if any(start < u_end and end > u_start for u_start, u_end in used):
            continue
        title = cues[i].text.strip()
        if len(title) > 70:
            title = title[:67].rsplit(" ", 1)[0] + "..."
        chosen.append(Clip(start, end, round(score, 2), title, i, j))
        used.append((start, end))
        if len(chosen) >= count:
            break
    chosen.sort(key=lambda c: c.start)
    return chosen
