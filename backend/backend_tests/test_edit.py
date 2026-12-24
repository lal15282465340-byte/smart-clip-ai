import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

from app.services.edit import create_short_video, _make_srt, _probe


class SubtitleTests(unittest.TestCase):
    def test_intersection_and_relative_time(self):
        segments = [
            dict(start=0, end=2, text="before"),
            dict(start=2, end=5, text="first"),
            dict(start=5, end=9, text="second"),
            dict(start=9, end=12, text="after"),
        ]
        self.assertEqual(_make_srt(segments, 3, 8),
            "1\n00:00:00,000 --> 00:00:02,000\nfirst\n\n"
            "2\n00:00:02,000 --> 00:00:05,000\nsecond\n")

    def test_empty_intersection(self):
        with self.assertRaises(ValueError):
            _make_srt([dict(start=0, end=1, text="x")], 2, 3)


@unittest.skipUnless(shutil.which("ffmpeg") and shutil.which("ffprobe"),
                     "FFmpeg and ffprobe required")
class ExportTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name) / "\u6d4b\u8bd5 video"
        self.root.mkdir()
        self.input = self.root / "input sample.mp4"
        self.output = self.root / "output space"
        subprocess.run([
            "ffmpeg", "-v", "error", "-f", "lavfi", "-i",
            "testsrc2=size=320x180:rate=10", "-f", "lavfi", "-i",
            "anullsrc=r=48000:cl=mono", "-t", "6", "-c:v", "libx264",
            "-c:a", "aac", "-y", str(self.input)
        ], check=True)
        self.segments = [
            dict(id=0, start=0, end=3, text="\u4e2d\u6587\u5b57\u5e55\u6d4b\u8bd5"),
            dict(id=1, start=3, end=6, text="\u7b2c\u4e8c\u53e5")
        ]

    def tearDown(self):
        self.temp.cleanup()

    def test_export_both_modes_and_clip_ids(self):
        for i, (ratio, burn, size) in enumerate([
            ("9:16", True, (720, 1280)),
            ("16:9", False, (1280, 720))
        ], 1):
            with self.subTest(ratio=ratio):
                name = f"clip_{i:02}"
                result = create_short_video(
                    str(self.input), 1.2, 4.5, self.segments, str(self.output),
                    name, {"aspect_ratio": ratio, "subtitles": burn}
                )
                actual, stream, audio = _probe(result["video_path"])
                self.assertEqual(Path(result["video_path"]), self.output / (name + ".mp4"))
                self.assertEqual((stream["width"], stream["height"]), size)
                self.assertEqual(stream["codec_name"], "h264")
                self.assertEqual(stream["pix_fmt"], "yuv420p")
                self.assertTrue(any(s["codec_name"] == "aac" for s in audio))
                self.assertAlmostEqual(actual, 3.3, delta=0.5)
                self.assertAlmostEqual(result["duration"], actual)
                self.assertIn("00:00:00,000 --> 00:00:01,800",
                    Path(result["subtitle_path"]).read_text(encoding="utf-8"))
        self.assertEqual(len(list(self.output.iterdir())), 4)

    def test_invalid_interval(self):
        with self.assertRaises(ValueError):
            create_short_video(str(self.input), 1, 99, self.segments,
                               str(self.output), "clip_01", {})
        self.assertFalse(self.output.exists())


if __name__ == "__main__":
    unittest.main()
