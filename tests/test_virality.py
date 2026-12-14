import unittest

from enki_clipper.scoring import (cue_hook_score, extract_hook, find_clips,
                                  score_parts)
from enki_clipper.srt import Cue


def cues():
    rows = [
        (0, 4, "Welcome back to the show everyone."),
        (5, 9, "So why does nobody tell you"),
        (9, 13, "the secret about money?"),
        (13, 17, "I lost 10000 dollars in one year."),
        (17, 21, "Never repeat that mistake, it was dangerous!"),
        (21, 25, "Then we rebuilt everything slowly."),
        (25, 29, "Plain talking continues here now."),
        (29, 33, "More plain talking after that."),
        (33, 37, "And the story ended well."),
    ]
    return [Cue(a, b, t) for a, b, t in rows]


class TestVirality(unittest.TestCase):
    def test_breakdown_parts(self):
        parts = score_parts(cues(), 0, 9)
        self.assertEqual(set(parts), {"hook", "flow", "completeness"})
        self.assertGreater(parts["hook"], 0)
        self.assertGreater(parts["completeness"], 0)

    def test_virality_range_and_rank(self):
        clips = find_clips(cues(), count=1, min_seconds=25, max_seconds=40)
        self.assertTrue(clips)
        self.assertGreaterEqual(clips[0].virality, 1)
        self.assertLessEqual(clips[0].virality, 99)
        self.assertTrue(clips[0].breakdown)

    def test_hook_is_complete_sentence(self):
        title = extract_hook(cues(), 0, 9)
        self.assertTrue(title.endswith(("?", ".", "!")))
        self.assertNotIn("So why", title)

    def test_arabic_hook_words(self):
        self.assertGreater(cue_hook_score("لماذا لا أحد يخبرك سر المال؟"),
                           cue_hook_score("كلام عادي هنا"))


if __name__ == "__main__":
    unittest.main()
