"""Clip window scoring: hook signals, speech density, silence penalty.

Clean-room note: the virality score shape (a 0-99 score with a visible
breakdown) follows the public behavior of commercial auto-clippers such
as Opus Clip, studied from their public feature pages only. The scoring
itself is our own heuristic, not their model.
"""
import re
from dataclasses import dataclass, field

STRONG = {
    "never", "always", "secret", "mistake", "free", "money", "stop",
    "wrong", "best", "worst", "truth", "nobody", "everyone", "why",
    "how", "first", "million", "billion", "percent", "guaranteed",
    "warning", "dangerous", "insane", "crazy", "shocking", "proven",
    # Arabic hook words, podcasts in Arabic are a first-class input.
    "سر", "خطأ", "أبدا", "ابدا", "لماذا", "كيف", "حقيقة", "مال",
    "مليون", "أفضل", "افضل", "أسوأ", "اسوأ", "توقف", "خطر", "مجاني",
    "لا أحد", "الجميع", "أول", "اول",
}
STORY = {
    "when", "then", "suddenly", "remember", "story", "happened",
    "years", "ago", "started", "lost", "won", "failed", "learned",
    "عندما", "ثم", "فجأة", "قصة", "حدث", "سنوات", "بدأت", "خسرت",
    "فشلت", "تعلمت", "تذكر",
}
NUMBER = re.compile(r"\d")
SENTENCE_END = re.compile(r"[.!?؟…][\"')\]]?\s*$")
FILLER_START = re.compile(
    r"^(so|well|and|but|yeah|yes|okay|ok|um+|uh+|like|يعني|طيب|حسنا)[,،\s]+",
    re.IGNORECASE)


@dataclass
class Clip:
    start: float
    end: float
    score: float
    title: str
    cue_start: int
    cue_end: int  # exclusive
    virality: int = 0
    breakdown: dict = field(default_factory=dict)
    hook: str = ""
    topic: str = ""          # clear topic title (LLM selection)
    why: str = ""            # why this clip works (LLM selection)
    completeness: float = 0.0  # 0-100 self-contained-idea score (LLM)
    source: str = "heuristic"  # "heuristic" or "llm"

    @property
    def duration(self):
        return self.end - self.start


def cue_hook_score(text):
    words = re.findall(r"[a-z']+|[\u0600-\u06FF]+", text.lower())
    score = 0.0
    if "?" in text or "؟" in text:
        score += 3.0
    if "!" in text:
        score += 2.0
    if NUMBER.search(text):
        score += 2.0
    score += 1.5 * sum(1 for w in words if w in STRONG)
    score += 1.0 * sum(1 for w in words if w in STORY)
    return score


def _boundary_bonus(cues, i, j):
    """Clips that start and end on sentence boundaries feel complete.
    Mid-sentence starts were the top quality complaint in testing."""
    bonus = 0.0
    if i == 0 or SENTENCE_END.search(cues[i - 1].text.strip()):
        bonus += 2.0
    if SENTENCE_END.search(cues[j - 1].text.strip()):
        bonus += 2.0
    return bonus


def score_parts(cues, i, j):
    """Score cues[i:j] as named parts, so users see why a clip ranked.

    hook: opening lines weigh most. flow: steady speech, few silences.
    completeness: sentence boundaries plus a 30-45s sweet spot.
    """
    window = cues[i:j]
    duration = window[-1].end - window[0].start
    if duration <= 0:
        return {"hook": 0.0, "flow": 0.0, "completeness": 0.0}
    hook = sum(cue_hook_score(c.text) * (1.0 if k < 2 else 0.4)
               for k, c in enumerate(window))
    words = sum(len(c.text.split()) for c in window)
    density = words / duration  # words per second, speech ~2.5
    gaps = [window[k + 1].start - window[k].end
            for k in range(len(window) - 1)]
    silence_penalty = sum(max(0.0, g - 1.0) for g in gaps) * 1.5
    flow = min(density, 3.5) * 2.0 - silence_penalty
    sweet = 2.0 if 30 <= duration <= 45 else (1.0 if duration <= 55 else 0.0)
    completeness = _boundary_bonus(cues, i, j) + sweet
    return {"hook": round(hook, 2), "flow": round(flow, 2),
            "completeness": round(completeness, 2)}


def score_window(cues, i, j):
    return sum(score_parts(cues, i, j).values())


def extract_hook(cues, i, j):
    """Best complete sentence inside the window, cleaned for a title.

    Joins cues until sentence punctuation so titles do not start or end
    mid-sentence, strips filler openers, caps length at a word edge.
    """
    best, best_score = "", -1.0
    k = i
    while k < j:
        parts, m = [], k
        while m < j:
            parts.append(cues[m].text.strip())
            m += 1
            if SENTENCE_END.search(parts[-1]) or m - k >= 4:
                break
            # No punctuation in many auto-captions: a capitalized next cue
            # after a full-looking line is a new sentence, not a continuation.
            nxt = cues[m].text.strip() if m < j else ""
            if (len(" ".join(parts).split()) >= 5 and nxt[:1].isupper()):
                break
        sentence = " ".join(parts).strip()
        score = cue_hook_score(sentence) - (0.5 if m - k > 2 else 0)
        if score > best_score and len(sentence) >= 12:
            best, best_score = sentence, score
        k = m
    title = FILLER_START.sub("", best).strip()
    if title:
        title = title[0].upper() + title[1:]
    if len(title) > 70:
        title = title[:67].rsplit(" ", 1)[0] + "..."
    return title or cues[i].text.strip()[:70]


def _virality(score, best_score):
    """Normalize to 0-99 relative to the strongest window in this video.
    A ranking aid, not a prediction of views."""
    if best_score <= 0:
        return 0
    return max(1, min(99, round(99 * score / best_score)))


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
    best_score = candidates[0][0] if candidates else 0.0
    chosen, used = [], []
    for score, i, j in candidates:
        start, end = cues[i].start, cues[j - 1].end
        if any(start < u_end and end > u_start for u_start, u_end in used):
            continue
        title = extract_hook(cues, i, j)
        chosen.append(Clip(start, end, round(score, 2), title, i, j,
                           virality=_virality(score, best_score),
                           breakdown=score_parts(cues, i, j),
                           hook=title))
        used.append((start, end))
        if len(chosen) >= count:
            break
    chosen.sort(key=lambda c: c.start)
    return chosen
