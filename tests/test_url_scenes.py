"""URL download (yt-dlp mocked, no network) and scene-edge snapping."""
import io
import subprocess
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest import mock

from enki_clipper import cli, download, scenes
from enki_clipper.scoring import Clip


def fake_result(returncode=0, stdout="", stderr=""):
    return subprocess.CompletedProcess([], returncode, stdout, stderr)


class TestIsUrl(unittest.TestCase):
    def test_urls(self):
        self.assertTrue(download.is_url("https://youtube.com/watch?v=x"))
        self.assertTrue(download.is_url("http://example.com/v.mp4"))

    def test_local_paths(self):
        self.assertFalse(download.is_url("podcast.mp4"))
        self.assertFalse(download.is_url("/home/me/https-video.mp4"))
        self.assertFalse(download.is_url(None))


class TestDownload(unittest.TestCase):
    def test_command_prefers_720p_mp4_and_subs(self):
        with mock.patch.object(download.importlib.util, "find_spec",
                               return_value=object()):
            cmd = download.build_ytdlp_command("https://youtu.be/x", "out/src")
        joined = " ".join(cmd)
        self.assertIn("height<=720", joined)
        self.assertIn("ext=mp4", joined)
        self.assertIn("--write-subs", cmd)
        self.assertIn("--write-auto-subs", cmd)
        self.assertIn("--convert-subs", cmd)
        self.assertIn("srt", cmd)
        self.assertIn("--no-playlist", cmd)
        self.assertEqual(cmd[-1], "https://youtu.be/x")

    def test_missing_ytdlp_clear_error(self):
        with mock.patch.object(download.importlib.util, "find_spec",
                               return_value=None), \
             mock.patch.object(download.shutil, "which", return_value=None):
            with self.assertRaises(SystemExit) as ctx:
                download.download_url("https://youtu.be/x", "out/src")
        self.assertIn("pip install 'enki-clipper[url]'", str(ctx.exception))

    def test_download_returns_video_and_srt(self):
        with tempfile.TemporaryDirectory() as tmp:
            dest = Path(tmp) / "src"

            def fake_run(cmd, **kwargs):
                dest.mkdir(parents=True, exist_ok=True)
                (dest / "source.mp4").write_bytes(b"fake")
                (dest / "source.en.srt").write_text("subs", encoding="utf-8")
                return fake_result()

            with mock.patch.object(download.importlib.util, "find_spec",
                                   return_value=object()), \
                 mock.patch.object(download.subprocess, "run",
                                   side_effect=fake_run) as run:
                video, srt = download.download_url("https://youtu.be/x", dest)
            run.assert_called_once()
            self.assertEqual(video.name, "source.mp4")
            self.assertEqual(srt.name, "source.en.srt")

    def test_download_without_subs_returns_none_srt(self):
        with tempfile.TemporaryDirectory() as tmp:
            dest = Path(tmp) / "src"

            def fake_run(cmd, **kwargs):
                dest.mkdir(parents=True, exist_ok=True)
                (dest / "source.mp4").write_bytes(b"fake")
                return fake_result()

            with mock.patch.object(download.shutil, "which",
                                   return_value="/usr/bin/yt-dlp"), \
                 mock.patch.object(download.importlib.util, "find_spec",
                                   return_value=None), \
                 mock.patch.object(download.subprocess, "run",
                                   side_effect=fake_run):
                video, srt = download.download_url("https://youtu.be/x", dest)
            self.assertEqual(video.name, "source.mp4")
            self.assertIsNone(srt)

    def test_download_failure_surfaces_stderr(self):
        with tempfile.TemporaryDirectory() as tmp:
            with mock.patch.object(download.importlib.util, "find_spec",
                                   return_value=object()), \
                 mock.patch.object(download.subprocess, "run",
                                   return_value=fake_result(
                                       1, stderr="ERROR: Video unavailable")):
                with self.assertRaises(SystemExit) as ctx:
                    download.download_url("https://youtu.be/x", Path(tmp))
            self.assertIn("Video unavailable", str(ctx.exception))


SHOWINFO = (
    "[Parsed_showinfo_1 @ 0x55] n:   0 pts:  12288 pts_time:12.5 "
    "duration:512 duration_time:0.04 fmt:yuv420p\n"
    "[Parsed_showinfo_1 @ 0x55] n:   1 pts:  49152 pts_time:48.25 "
    "duration:512 duration_time:0.04 fmt:yuv420p\n"
    "[Parsed_showinfo_1 @ 0x55] n:   2 pts:  49152 pts_time:48.25 "
    "duration:512 duration_time:0.04 fmt:yuv420p\n"
)


class TestScenes(unittest.TestCase):
    def test_parse_showinfo(self):
        self.assertEqual(scenes.parse_showinfo(SHOWINFO), [12.5, 48.25])
        self.assertEqual(scenes.parse_showinfo(""), [])
        self.assertEqual(scenes.parse_showinfo(None), [])

    def test_scene_command(self):
        cmd = scenes.build_scene_command("in.mp4")
        joined = " ".join(cmd)
        self.assertIn("select='gt(scene,0.4)',showinfo", joined)
        self.assertEqual(cmd[0], "ffmpeg")

    def test_detect_scenes_parses_stderr(self):
        with mock.patch.object(scenes.shutil, "which",
                               return_value="/usr/bin/ffmpeg"), \
             mock.patch.object(scenes.subprocess, "run",
                               return_value=fake_result(0, stderr=SHOWINFO)):
            self.assertEqual(scenes.detect_scenes("in.mp4"), [12.5, 48.25])

    def test_detect_scenes_graceful_fallback(self):
        with mock.patch.object(scenes.shutil, "which", return_value=None):
            self.assertEqual(scenes.detect_scenes("in.mp4"), [])
        with mock.patch.object(scenes.shutil, "which",
                               return_value="/usr/bin/ffmpeg"), \
             mock.patch.object(scenes.subprocess, "run",
                               return_value=fake_result(1, stderr="bad file")):
            self.assertEqual(scenes.detect_scenes("missing.mp4"), [])
        with mock.patch.object(scenes.shutil, "which",
                               return_value="/usr/bin/ffmpeg"), \
             mock.patch.object(scenes.subprocess, "run",
                               side_effect=OSError("boom")):
            self.assertEqual(scenes.detect_scenes("in.mp4"), [])

    def test_snap_within_window_only(self):
        clip = Clip(50.0, 90.0, 9.0, "t", 0, 8)
        snapped = scenes.snap_to_scenes([clip], [48.25, 91.5, 200.0])
        self.assertEqual(snapped[0].start, 48.25)   # 1.75s away: snap
        self.assertEqual(snapped[0].end, 91.5)      # 1.5s away: snap
        far = scenes.snap_to_scenes([clip], [40.0, 100.0])
        self.assertEqual((far[0].start, far[0].end), (50.0, 90.0))
        self.assertEqual(scenes.snap_to_scenes([clip], []), [clip])

    def test_snap_picks_nearest_cut(self):
        clip = Clip(50.0, 90.0, 9.0, "t", 0, 8)
        snapped = scenes.snap_to_scenes([clip], [48.4, 49.8])
        self.assertEqual(snapped[0].start, 49.8)

    def test_snap_never_overlaps_neighbour(self):
        a = Clip(0.0, 40.0, 9.0, "a", 0, 8)
        b = Clip(41.0, 80.0, 8.0, "b", 9, 16)
        snapped = scenes.snap_to_scenes([a, b], [41.5])
        # a.end and b.start both want 41.5; result must stay non-overlapping.
        self.assertLessEqual(snapped[0].end, snapped[1].start)


def write_srt(path, n=30):
    blocks = []
    for i in range(n):
        text = "plain talking here now"
        if i == 10:
            text = "Why does nobody tell you the secret about money?"
        start, end = i * 5, i * 5 + 4
        blocks.append(
            f"{i + 1}\n00:{start // 60:02d}:{start % 60:02d},000 --> "
            f"00:{end // 60:02d}:{end % 60:02d},000\n{text}\n")
    Path(path).write_text("\n".join(blocks), encoding="utf-8")


class TestCliUrlFlow(unittest.TestCase):
    def test_url_input_uses_downloaded_subs_and_snaps(self):
        with tempfile.TemporaryDirectory() as tmp:
            srt = Path(tmp) / "source.en.srt"
            write_srt(srt)
            out = io.StringIO()
            with mock.patch.object(
                    cli, "download_url",
                    return_value=(Path(tmp) / "source.mp4", srt)) as dl, \
                 mock.patch.object(cli, "detect_scenes",
                                   return_value=[48.25, 91.0]), \
                 redirect_stdout(out):
                rc = cli.main(["https://youtube.com/watch?v=x",
                               "-o", str(Path(tmp) / "clips"),
                               "-n", "1", "--dry-run"])
            self.assertEqual(rc, 0)
            dl.assert_called_once()
            self.assertEqual(dl.call_args[0][0],
                             "https://youtube.com/watch?v=x")
            # Download lands in a per-URL folder inside the output folder.
            self.assertTrue(dl.call_args[0][1].name.startswith("source-"))
            self.assertIn("with subtitles source.en.srt", out.getvalue())
            self.assertIn("scene cuts: 2", out.getvalue())

    def test_url_without_subs_falls_back_to_whisper(self):
        with tempfile.TemporaryDirectory() as tmp:
            srt = Path(tmp) / "caps.srt"
            write_srt(srt)
            from enki_clipper.srt import parse_srt
            cues = parse_srt(srt.read_text(encoding="utf-8"))
            with mock.patch.object(
                    cli, "download_url",
                    return_value=(Path(tmp) / "source.mp4", None)), \
                 mock.patch.object(cli, "transcribe",
                                   return_value=cues) as transcribe, \
                 mock.patch.object(cli, "detect_scenes", return_value=[]), \
                 redirect_stdout(io.StringIO()):
                rc = cli.main(["https://youtu.be/x", "-o", tmp,
                               "-n", "1", "--dry-run"])
            self.assertEqual(rc, 0)
            transcribe.assert_called_once()

    def test_local_file_still_works(self):
        with tempfile.TemporaryDirectory() as tmp:
            srt = Path(tmp) / "caps.srt"
            write_srt(srt)
            with mock.patch.object(cli, "download_url") as dl, \
                 mock.patch.object(cli, "detect_scenes", return_value=[]), \
                 redirect_stdout(io.StringIO()):
                rc = cli.main(["podcast.mp4", "--srt", str(srt),
                               "-o", tmp, "-n", "1", "--dry-run"])
            self.assertEqual(rc, 0)
            dl.assert_not_called()


if __name__ == "__main__":
    unittest.main()
