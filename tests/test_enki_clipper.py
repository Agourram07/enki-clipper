import unittest

from enki_clipper.captions import build_ass
from enki_clipper.render import build_command
from enki_clipper.scoring import Clip, cue_hook_score, find_clips
from enki_clipper.srt import Cue, parse_srt


def make_cues(n=30, hook_at=10):
    cues = []
    for i in range(n):
        text = "plain talking here now"
        if i == hook_at:
            text = "Why does nobody tell you the secret about money?"
        if i == hook_at + 1:
            text = "I lost 10000 dollars, never repeat that mistake!"
        cues.append(Cue(i * 5.0, i * 5.0 + 4.0, text))
    return cues


class TestParse(unittest.TestCase):
    def test_parse(self):
        cues = parse_srt("1\n00:00:01,000 --> 00:00:03,500\nHello <i>world</i>\n\n"
                         "00:00:04,000 --> 00:00:06,000\nSecond line\n")
        self.assertEqual(len(cues), 2)
        self.assertEqual(cues[0].text, "Hello world")
        self.assertAlmostEqual(cues[0].end, 3.5)


class TestScoring(unittest.TestCase):
    def test_hook_beats_plain(self):
        self.assertGreater(cue_hook_score("Why is this secret worth 1000 dollars?"),
                           cue_hook_score("plain talking here"))

    def test_find_clips_non_overlapping(self):
        clips = find_clips(make_cues(), count=3, min_seconds=25, max_seconds=60)
        self.assertTrue(clips)
        for a in clips:
            self.assertGreaterEqual(a.duration, 25)
            self.assertLessEqual(a.duration, 60)
        for i in range(len(clips)):
            for j in range(i + 1, len(clips)):
                self.assertTrue(clips[i].end <= clips[j].start or
                                clips[j].end <= clips[i].start)

    def test_best_clip_contains_hook(self):
        clips = find_clips(make_cues(), count=1, min_seconds=25, max_seconds=60)
        self.assertLessEqual(clips[0].start, 50)
        self.assertGreaterEqual(clips[0].end, 55)


class TestCaptions(unittest.TestCase):
    def test_ass_offset_and_karaoke(self):
        ass = build_ass([Cue(10.0, 12.0, "hello brave world")], offset=10.0)
        self.assertIn("[V4+ Styles]", ass)
        self.assertIn(r"{\kf", ass)
        self.assertIn("0:00:00.00", ass)


class TestRender(unittest.TestCase):
    def test_command(self):
        clip = Clip(10, 40, 9.5, "title", 0, 5)
        cmd = build_command("in.mp4", clip, "c.ass", "out.mp4",
                            trim_silence=True)
        joined = " ".join(cmd)
        self.assertIn("crop=1080:1920", joined)
        self.assertIn("loudnorm", joined)
        self.assertIn("silenceremove", joined)
        self.assertIn("ass='c.ass'", joined)


if __name__ == "__main__":
    unittest.main()
