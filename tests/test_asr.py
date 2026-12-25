"""结构测试，不下载模型。真实语音用同目录 run_asr.py 检验。"""
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))
from app.services import transcribe as asr


def segment(start, end, text):
    return SimpleNamespace(start=start, end=end, text=text)


class ASRTests(unittest.TestCase):
    def test_timestamp(self):
        self.assertEqual(asr._timestamp(59.9999), "00:01:00,000")
        self.assertEqual(asr._timestamp(3601.9), "01:00:01,900")

    def test_normalization(self):
        data = [segment(2, 9, " 乙 "), segment(-1, 1.3, "甲"), segment(1, 1, "错误"),
                segment(2, 3, "  "), segment(8, 9, "范围外"), segment(2, 1, "倒序")]
        self.assertEqual(asr._clean(data, 3.5), [
            dict(id=0, start=0.0, end=1.3, text="甲"),
            dict(id=1, start=2.0, end=3.5, text="乙")])

    def test_srt(self):
        with TemporaryDirectory() as d, patch.object(asr, "_probe", return_value=(4, True)), \
                patch.object(asr, "_load_model") as load:
            load.return_value.transcribe.return_value = (iter([segment(1.234, 2, "中文。")]), None)
            rows = asr.transcribe_video("unit.mp4", d)["segments"]
            self.assertEqual(rows[0]["id"], 0)
            self.assertEqual((Path(d) / "source.srt").read_text(encoding="utf-8"),
                             "1\n00:00:01,234 --> 00:00:02,000\n中文。\n\n")
            self.assertFalse((Path(d) / "transcript.json").exists())

    def test_no_speech(self):
        for audio in [True, False]:
            with TemporaryDirectory() as d, patch.object(asr, "_probe", return_value=(3, audio)), \
                    patch.object(asr, "_load_model") as load:
                load.return_value.transcribe.return_value = (iter([]), None)
                self.assertEqual(asr.transcribe_video("unit.mp4", d), {"segments": []})
                self.assertEqual((Path(d) / "source.srt").read_bytes(), b"")
                self.assertEqual(load.call_count, int(audio))

    def test_missing(self):
        with TemporaryDirectory() as d, self.assertRaises(FileNotFoundError):
            asr.transcribe_video(str(Path(d) / "missing.mp4"), d)


if __name__ == "__main__":
    unittest.main()
