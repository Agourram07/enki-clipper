"""LLM-based moment selection: complete ideas, not keyword windows.

The heuristic scorer finds windows full of hook words, but it cannot
tell whether a window is a complete thought with a clear topic. That
was the top quality complaint in real podcast testing: clips that
start mid-idea and leave the viewer asking what this is even about.

When an API key is configured, the timestamped transcript is sent in
chunks to any OpenAI-compatible chat endpoint (NVIDIA NIM, Groq,
OpenRouter, a local server...) and the model returns clips that each
stand alone: start at a sentence/topic boundary, end after the
payoff, with a topic title, the hook line, and why it works.

Configuration via environment:
    ENKI_LLM_API_KEY    required to enable LLM selection
    ENKI_LLM_BASE_URL   default https://integrate.api.nvidia.com/v1
    ENKI_LLM_MODEL      default meta/llama-3.3-70b-instruct

Privacy note: enabling this sends the transcript text (not the video)
to the provider you configured. Without a key, or on any error, the
caller falls back to the local heuristic scorer. Zero dependencies:
the HTTP call is urllib from the standard library.
"""
import json
import os
import re
import time
import urllib.error
import urllib.request
from dataclasses import dataclass

from .scoring import Clip, score_parts

DEFAULT_BASE_URL = "https://integrate.api.nvidia.com/v1"
DEFAULT_MODEL = "meta/llama-3.3-70b-instruct"
CHUNK_CHARS = 14000        # transcript chars per request
CHUNK_OVERLAP_SECONDS = 75  # ideas crossing a chunk edge stay visible


class LLMError(Exception):
    pass


@dataclass
class LLMConfig:
    api_key: str
    base_url: str = DEFAULT_BASE_URL
    model: str = DEFAULT_MODEL

    @classmethod
    def from_env(cls, model_override=None):
        key = os.environ.get("ENKI_LLM_API_KEY", "").strip()
        if not key:
            return None
        return cls(
            api_key=key,
            base_url=os.environ.get("ENKI_LLM_BASE_URL",
                                    DEFAULT_BASE_URL).rstrip("/"),
            model=model_override or os.environ.get("ENKI_LLM_MODEL",
                                                   DEFAULT_MODEL),
        )


SYSTEM_PROMPT = """You are a short-form video editor. You read a timestamped \
transcript and pick moments that work as standalone clips.

A good clip is ONE complete idea:
- It starts at the beginning of a sentence or a new topic, never \
mid-sentence and never mid-thought. A viewer who sees only this clip \
must immediately know what it is about.
- It ends after the payoff: the answer, the punchline, the conclusion \
of the story. Never cut before the idea lands.
- It needs no context from before or after. Reject moments that only \
make sense inside the longer conversation, however exciting the words.
- Prefer a strong opening line (question, claim, story start), a clear \
topic, and a satisfying ending.

Reply with JSON only, no markdown, in exactly this shape:
{"clips": [{"start": 123.4, "end": 168.0, "title": "clear topic title", \
"hook": "the opening line", "why": "one sentence on why it works", \
"completeness": 85}]}

Rules:
- start and end are seconds, copied from the transcript timestamps. \
start is the start time of the first line of the idea, end is the end \
time of its last line.
- completeness is 0-100: how self-contained and clear the idea is.
- title and hook in the same language as the transcript. The title \
names the topic, it is not a quote fragment.
- Clips must not overlap each other."""


def chunk_transcript(cues, max_chars=CHUNK_CHARS,
                     overlap_seconds=CHUNK_OVERLAP_SECONDS):
    """Split cues into (start_idx, end_idx) chunks that fit one request.

    Consecutive chunks overlap in time so an idea crossing the boundary
    is fully visible in at least one chunk.
    """
    if not cues:
        return []
    chunks = []
    i = 0
    n = len(cues)
    while i < n:
        chars = 0
        j = i
        while j < n:
            line_len = len(cues[j].text) + 24
            if j > i and chars + line_len > max_chars:
                break
            chars += line_len
            j += 1
        chunks.append((i, j))
        if j >= n:
            break
        # Next chunk rewinds by the overlap, but always moves forward.
        boundary = cues[j - 1].end - overlap_seconds
        nxt = j
        while nxt > i + 1 and cues[nxt - 1].start > boundary:
            nxt -= 1
        i = max(nxt, i + 1)
    return chunks


def _transcript_lines(cues, i, j):
    return "\n".join(f"[{c.start:.1f}-{c.end:.1f}] {c.text}"
                     for c in cues[i:j])


def build_messages(cues, i, j, want, min_seconds, max_seconds):
    user = (
        f"Pick up to {want} clips from this transcript chunk. "
        f"Each clip must be between {min_seconds:.0f} and "
        f"{max_seconds:.0f} seconds long. Fewer, complete ideas beat "
        f"more, unclear ones: if nothing stands alone, return "
        f'{{"clips": []}}.\n\n'
        f"Transcript:\n{_transcript_lines(cues, i, j)}"
    )
    return [{"role": "system", "content": SYSTEM_PROMPT},
            {"role": "user", "content": user}]


def _post_chat(config, messages, transport=None, timeout=120):
    """POST /chat/completions, return the reply text. Raises LLMError."""
    payload = json.dumps({
        "model": config.model,
        "messages": messages,
        "temperature": 0.2,
    }).encode("utf-8")
    url = config.base_url + "/chat/completions"
    if transport is not None:  # tests inject a fake transport
        return transport(url, payload, config)
    last_error = None
    for attempt in range(2):
        request = urllib.request.Request(
            url, data=payload, method="POST",
            headers={"Content-Type": "application/json",
                     "Authorization": f"Bearer {config.api_key}"})
        try:
            with urllib.request.urlopen(request, timeout=timeout) as resp:
                data = json.loads(resp.read().decode("utf-8"))
            return data["choices"][0]["message"]["content"]
        except urllib.error.HTTPError as exc:
            last_error = exc
            if exc.code not in (429, 500, 502, 503) or attempt == 1:
                break
            time.sleep(3)
        except (urllib.error.URLError, OSError, ValueError, KeyError,
                IndexError, TypeError) as exc:
            last_error = exc
            break
    raise LLMError(f"LLM request failed: {last_error}")


def parse_llm_clips(content):
    """Extract the clips list from a model reply, tolerating fences."""
    if not content:
        raise LLMError("empty LLM reply")
    text = content.strip()
    fence = re.search(r"```(?:json)?\s*(.*?)```", text, re.DOTALL)
    if fence:
        text = fence.group(1).strip()
    start = text.find("{")
    end = text.rfind("}")
    if start < 0 or end <= start:
        raise LLMError("no JSON object in LLM reply")
    try:
        data = json.loads(text[start:end + 1])
    except ValueError as exc:
        raise LLMError(f"invalid JSON in LLM reply: {exc}")
    clips = data.get("clips") if isinstance(data, dict) else None
    if not isinstance(clips, list):
        raise LLMError("LLM reply has no clips list")
    return clips


def _snap_to_cues(cues, raw, min_seconds, max_seconds):
    """Validate one raw LLM clip and clamp it to cue boundaries.

    Returns a Clip or None. Start snaps to the nearest cue start, end
    to the nearest cue end, then the window grows/shrinks at cue edges
    to fit the duration limits, preferring sentence-final endings.
    """
    try:
        start = float(raw["start"])
        end = float(raw["end"])
    except (KeyError, TypeError, ValueError):
        return None
    if end <= start:
        return None
    i = min(range(len(cues)), key=lambda k: abs(cues[k].start - start))
    j = min(range(len(cues)), key=lambda k: abs(cues[k].end - end)) + 1
    if j <= i:
        j = i + 1
    # Grow to the minimum, extending the end first (payoff side).
    while cues[j - 1].end - cues[i].start < min_seconds:
        if j < len(cues):
            j += 1
        elif i > 0:
            i -= 1
        else:
            return None
    # Shrink to the maximum from the end, keeping sentence endings.
    while cues[j - 1].end - cues[i].start > max_seconds and j - i > 1:
        j -= 1
    duration = cues[j - 1].end - cues[i].start
    if duration < min_seconds * 0.8 or duration > max_seconds * 1.15:
        return None
    title = str(raw.get("title") or "").strip()
    hook = str(raw.get("hook") or "").strip()
    why = str(raw.get("why") or "").strip()
    try:
        completeness = float(raw.get("completeness", 0))
    except (TypeError, ValueError):
        completeness = 0.0
    completeness = max(0.0, min(100.0, completeness))
    if not title:
        title = hook or cues[i].text.strip()[:70]
    breakdown = score_parts(cues, i, j)
    breakdown["completeness"] = round(completeness, 2)
    return Clip(
        start=cues[i].start, end=cues[j - 1].end,
        score=round(completeness, 2), title=title, cue_start=i, cue_end=j,
        virality=max(1, min(99, round(completeness))),
        breakdown=breakdown, hook=hook or title, topic=title, why=why,
        completeness=round(completeness, 2), source="llm")


def select_clips_llm(cues, count=5, min_seconds=25, max_seconds=60,
                     config=None, transport=None):
    """Pick complete-idea clips via an OpenAI-compatible endpoint.

    Raises LLMError when unconfigured or when every chunk fails, so the
    caller can fall back to heuristic scoring.
    """
    if config is None:
        config = LLMConfig.from_env()
    if config is None:
        raise LLMError("ENKI_LLM_API_KEY is not set")
    if not cues:
        raise LLMError("no cues")
    chunks = chunk_transcript(cues)
    total = max(cues[-1].end - cues[0].start, 1.0)
    candidates = []
    failures = 0
    for i, j in chunks:
        share = (cues[j - 1].end - cues[i].start) / total
        want = max(1, round(count * share) + 1)
        messages = build_messages(cues, i, j, want,
                                  min_seconds, max_seconds)
        try:
            content = _post_chat(config, messages, transport=transport)
            raw_clips = parse_llm_clips(content)
        except LLMError:
            failures += 1
            continue
        for raw in raw_clips:
            if isinstance(raw, dict):
                clip = _snap_to_cues(cues, raw, min_seconds, max_seconds)
                if clip is not None:
                    candidates.append(clip)
    if failures == len(chunks):
        raise LLMError("all LLM chunk requests failed")
    if not candidates:
        raise LLMError("LLM returned no usable clips")
    # Best completeness first, greedy non-overlap, then time order.
    candidates.sort(key=lambda c: c.completeness, reverse=True)
    chosen, used = [], []
    for clip in candidates:
        if any(clip.start < u_end and clip.end > u_start
               for u_start, u_end in used):
            continue
        chosen.append(clip)
        used.append((clip.start, clip.end))
        if len(chosen) >= count:
            break
    if not chosen:
        raise LLMError("LLM clips all overlapped or were invalid")
    chosen.sort(key=lambda c: c.start)
    return chosen
