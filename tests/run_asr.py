"""在项目目录执行 python tests/run_asr.py test.mp4。仅本地测试写出 JSON。"""
import argparse
import json
import os
import platform
import shutil
import sys
import time
from datetime import datetime
from importlib.metadata import version
from pathlib import Path
from dotenv import load_dotenv

backend = Path(__file__).resolve().parents[1] / "backend"
sys.path.insert(0, str(backend))
load_dotenv(backend / ".env")
from app.services.transcribe import _probe, transcribe_video


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("video", type=Path)
    parser.add_argument("--silent", action="store_true", help="检查无语音样片")
    args = parser.parse_args()
    folder = Path.cwd() / "asr_results" / datetime.now().strftime("%Y%m%d_%H%M%S_%f")
    video = args.video.resolve()
    duration, audio = _probe(video)
    print(f"时长 {duration:.2f} 秒，正在转写……", flush=True)
    start = time.perf_counter()
    result = transcribe_video(str(video), str(folder))
    elapsed = time.perf_counter() - start
    rows = result["segments"]
    assert all(s["id"] == i and 0 <= s["start"] < s["end"] <= duration + 1e-6
               and s["text"].strip() for i, s in enumerate(rows)), "编号或字幕内容异常"
    assert all(a["start"] <= b["start"] for a, b in zip(rows, rows[1:])), "时间顺序异常"
    srt = (folder / "source.srt").read_text(encoding="utf-8")
    assert srt.count(" --> ") == len(rows), "字幕数量不一致"
    if args.silent or not audio:
        assert not rows, "无语音测试未通过"
    report = dict(video=video.name, duration_s=round(duration, 3),
                  elapsed_s=round(elapsed, 3), segment_count=len(rows),
                  python=platform.python_version(), probe="ffprobe" if shutil.which("ffprobe") else "PyAV",
                  model=os.getenv("ASR_MODEL", "base"), device=os.getenv("ASR_DEVICE", "cpu"),
                  compute_type=os.getenv("ASR_COMPUTE_TYPE", "int8"),
                  dependencies={p: version(p) for p in
                                ("faster-whisper", "python-dotenv", "av", "ctranslate2")})
    for name, data in [("transcript.json", result), ("report.json", report)]:
        (folder / name).write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    for s in rows[:3] + rows[max(3, len(rows)-3):]:
        print(f"[{s['id']}] {s['start']:.3f} - {s['end']:.3f}  {s['text']}")
    print(f"共 {len(rows)} 段，耗时 {elapsed:.2f} 秒")
    if not rows:
        print("未检测到语音。如果视频有讲话，请检查音轨和音量。")
    print(f"结果目录 {folder}")


if __name__ == "__main__":
    main()
