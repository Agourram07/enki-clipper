import json
import os
import unittest
from unittest.mock import patch

from enki_clipper.llm import (LLMConfig, LLMError, chunk_transcript,
                              parse_llm_clips, select_clips_llm)
from enki_clipper.scenes import snap_to_scenes
from enki_clipper.scoring import Clip
from enki_clipper.srt import Cue, clean_cues, parse_srt


def podcast_cues():
    rows = [
        (0, 5, "Welcome to the show, today we talk about money."),
        (5, 10, "First, a story about my first year in business."),
        (10, 15, "I lost everything because I ignored one rule."),
        (15, 20, "The rule is simple: never spend before you earn."),
        (20, 25, "That single rule rebuilt my savings in a year."),
        (25, 30, "Now let us move to a completely different topic."),
        (30, 35, "Cooking rice properly takes patience and salt."),
        (35, 40, "You rinse it three times, then rest it ten minutes."),
        (40, 45, "That is how restaurants get perfect rice daily."),
        (45, 50, "Thanks for listening, see you next week."),
    ]
    return [Cue(a, b, t) for a, b, t in rows]


MOCK_REPLY = json.dumps({"clips": [
    {"start": 5.2, "end": 24.8, "title": "The money rule that rebuilt his savings",
     "hook": "First, a story about my first year in business.",
     "why": "Complete story with a clear payoff rule.",
     "completeness": 92},
    {"start": 30.1, "end": 44.9, "title": "How restaurants cook perfect rice",
     "hook": "Cooking rice properly takes patience and salt.",
     "why": "Self-contained how-to with steps and result.",
     "completeness": 80},
    # Overlapping duplicate of the first clip: must be deduped away.
    {"start": 10.0, "end": 25.0, "title": "Duplicate money clip",
     "hook": "I lost everything", "why": "overlap", "completeness": 70},
    # Garbage entries must be skipped, not crash.
    {"start": "soon", "end": None, "title": "broken"},
    {"start": 40, "end": 35, "title": "backwards"},
]})


def fake_transport(url, payload, config):
    assert url.endswith("/chat/completions")
    body = json.loads(payload.decode("utf-8"))
    assert body["model"] == "test-model"
    assert "complete idea" in body["messages"][0]["content"]
    assert "[5.0-10.0]" in body["messages"][1]["content"]
    return "```json\n" + MOCK_REPLY + "\n```"


class TestLLMSelection(unittest.TestCase):
    def setUp(self):
        self.config = LLMConfig(api_key="test-key",
                                base_url="https://example.test/v1",
                                model="test-model")

    def test_complete_ideas_snapped_and_deduped(self):
        clips = select_clips_llm(podcast_cues(), count=5, min_seconds=15,
                                 max_seconds=30, config=self.config,
                                 transport=fake_transport)
        self.assertEqual(len(clips), 2)
        first = clips[0]
        self.assertEqual((first.start, first.end), (5, 25))
        self.assertEqual(first.topic,
                         "The money rule that rebuilt his savings")
        self.assertEqual(first.title, first.topic)
        self.assertTrue(first.why)
        self.assertEqual(first.completeness, 92)
        self.assertEqual(first.source, "llm")
        self.assertEqual(first.cue_start, 1)
        self.assertEqual(first.cue_end, 5)
        # No overlaps, time order.
        self.assertLessEqual(clips[0].end, clips[1].start)

    def test_no_key_raises_for_fallback(self):
        with patch.dict(os.environ, {}, clear=True):
            self.assertIsNone(LLMConfig.from_env())
            with self.assertRaises(LLMError):
                select_clips_llm(podcast_cues(), config=None)

    def test_env_config(self):
        env = {"ENKI_LLM_API_KEY": "k",
               "ENKI_LLM_BASE_URL": "https://api.groq.com/openai/v1/",
               "ENKI_LLM_MODEL": "llama-3.3-70b-versatile"}
        with patch.dict(os.environ, env, clear=True):
            config = LLMConfig.from_env()
        self.assertEqual(config.base_url, "https://api.groq.com/openai/v1")
        self.assertEqual(config.model, "llama-3.3-70b-versatile")

    def test_transport_failure_raises(self):
        def boom(url, payload, config):
            raise LLMError("network down")
        with self.assertRaises(LLMError):
            select_clips_llm(podcast_cues(), config=self.config,
                             transport=boom)

    def test_parse_tolerates_prose_and_fences(self):
        clips = parse_llm_clips('Here you go:\n```json\n{"clips": []}\n```')
        self.assertEqual(clips, [])
        with self.assertRaises(LLMError):
            parse_llm_clips("no json here")

    def test_chunking_covers_all_cues_with_overlap(self):
        cues = [Cue(i * 5, i * 5 + 5, "word " * 20) for i in range(200)]
        chunks = chunk_transcript(cues, max_chars=2000)
        self.assertGreater(len(chunks), 1)
        self.assertEqual(chunks[0][0], 0)
        self.assertEqual(chunks[-1][1], 200)
        for (a, b), (c, d) in zip(chunks, chunks[1:]):
            self.assertLess(c, b)  # overlap between neighbours
            self.assertGreater(c, a)  # but always progress

    def test_outward_scene_snap_preserves_sentence_edges(self):
        clip = Clip(10, 40, 90, "t", 0, 6, source="llm")
        snapped = snap_to_scenes([clip], cuts=[11.5, 38.5], outward=True)
        self.assertEqual((snapped[0].start, snapped[0].end), (10, 40))
        snapped = snap_to_scenes([clip], cuts=[8.5, 41.5], outward=True)
        self.assertEqual((snapped[0].start, snapped[0].end), (8.5, 41.5))


ROLLING_SRT = """1
00:00:00,000 --> 00:00:04,000
>> لماذا لا أحد يخبرك

2
00:00:02,000 --> 00:00:06,000
لماذا لا أحد يخبرك بالحقيقة عن المال؟

3
00:00:04,000 --> 00:00:08,000
بالحقيقة عن المال؟ لأن الجميع يبيع لك شيئا

4
00:00:06,000 --> 00:00:10,000
لأن الجميع يبيع لك شيئا >> وهذه هي القصة كاملة

5
00:00:12,000 --> 00:00:16,000
وهذه هي القصة كاملة
"""


class TestRollingCaptions(unittest.TestCase):
    def test_rolling_dedupe_and_speaker_markers(self):
        cues = parse_srt(ROLLING_SRT)
        texts = [c.text for c in cues]
        self.assertFalse(any(">>" in t for t in texts))
        joined = " ".join(texts)
        # Each phrase appears once, not stacked in every cue.
        self.assertEqual(joined.count("لماذا لا أحد يخبرك"), 1)
        self.assertEqual(joined.count("بالحقيقة عن المال؟"), 1)
        self.assertEqual(joined.count("لأن الجميع يبيع لك شيئا"), 1)
        # The genuine repeat at 12s (non-overlapping) survives.
        self.assertEqual(joined.count("وهذه هي القصة كاملة"), 2)
        # No two captions overlap in time anymore.
        for a, b in zip(cues, cues[1:]):
            self.assertLessEqual(a.end, b.start)

    def test_identical_overlapping_cues_merge(self):
        cues = clean_cues([Cue(0, 4, "hello world"),
                           Cue(2, 6, "hello world"),
                           Cue(6, 9, "next line here")])
        self.assertEqual([c.text for c in cues],
                         ["hello world", "next line here"])
        self.assertLessEqual(cues[0].end, cues[1].start)

    def test_clean_is_idempotent(self):
        once = parse_srt(ROLLING_SRT)
        twice = clean_cues(once)
        self.assertEqual([(c.start, c.end, c.text) for c in once],
                         [(c.start, c.end, c.text) for c in twice])


if __name__ == "__main__":
    unittest.main()
