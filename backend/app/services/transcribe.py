"""智剪 AI 3号模块。保留原片时间，主流程负责保存 transcript.json。"""
import json
import math
import os
import shutil
import subprocess
import tempfile
from functools import lru_cache
from pathlib import Path
from threading import Lock

_init_lock = Lock()


@lru_cache(maxsize=1)
def _load_model(name, device, compute_type):
    from faster_whisper import WhisperModel
    return WhisperModel(name, device=device, compute_type=compute_type)


def _probe(path):
    """优先用 ffprobe 校验视频，未安装命令行工具时使用 PyAV。"""
    if not path.is_file():
        raise FileNotFoundError(f"找不到输入视频 {path}")
    exe = shutil.which("ffprobe")
    try:
        if exe:
            result = subprocess.run(
                [exe, "-v", "error", "-show_entries", "format=duration:stream=codec_type",
                 "-of", "json", str(path.resolve())],
                capture_output=True, timeout=30, check=True,
            )
            info = json.loads(result.stdout)
            types = {s["codec_type"] for s in info.get("streams", [])}
            duration = float(info["format"]["duration"])
        else:
            import av
            with av.open(str(path)) as container:
                types = {s.type for s in container.streams}
                duration = container.duration / av.time_base
    except (OSError, ValueError, TypeError, KeyError, subprocess.SubprocessError) as exc:
        raise ValueError(f"无法读取视频或时长，请检查文件是否完整 {path.name}") from exc
    if "video" not in types or not math.isfinite(duration) or duration <= 0:
        raise ValueError("没有有效的视频轨或视频时长。")
    return duration, "audio" in types


def _clean(raw, duration):
    limit = int(duration * 1000 + 1e-6)
    items = []
    for s in raw:
        text = " ".join((s.text or "").split())
        if not text or not (math.isfinite(s.start) and math.isfinite(s.end)):
            continue
        start = max(0, round(s.start * 1000))
        end = min(limit, round(s.end * 1000))
        if start < end:
            items.append((start, end, text))
    items.sort(key=lambda x: (x[0], x[1]))
    return [dict(id=i, start=a / 1000, end=b / 1000, text=t)
            for i, (a, b, t) in enumerate(items)]


def _timestamp(seconds):
    minutes, ms = divmod(round(seconds * 1000), 60000)
    hours, minutes = divmod(minutes, 60)
    seconds, ms = divmod(ms, 1000)
    return f"{hours:02d}:{minutes:02d}:{seconds:02d},{ms:03d}"


def _write_srt(folder, rows):
    folder.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=folder, mode="w", encoding="utf-8",
                                     delete=False) as out:
        tmp = Path(out.name)
        for r in rows:
            print(r["id"] + 1, file=out)
            print(_timestamp(r["start"]), "-->", _timestamp(r["end"]), file=out)
            print(r["text"], file=out)
            print(file=out)
    try:
        tmp.replace(folder / "source.srt")
    finally:
        tmp.unlink(missing_ok=True)


def transcribe_video(video_path: str, work_dir: str) -> dict:
    """输入 MP4/MOV，返回带原始时间戳的 segments，同时写入 source.srt。"""
    path = Path(video_path)
    duration, has_audio = _probe(path)
    rows = []
    if has_audio:
        name = os.getenv("ASR_MODEL", "base")
        device = os.getenv("ASR_DEVICE", "cpu")
        precision = os.getenv("ASR_COMPUTE_TYPE", "int8")
        try:
            with _init_lock:
                model = _load_model(name, device, precision)
            raw, _ = model.transcribe(str(path), language="zh", task="transcribe",
                                      vad_filter=True, beam_size=5)
            rows = _clean(raw, duration)
        except Exception as exc:
            raise RuntimeError(
                f"语音转写失败（{name}, {device}, {precision}）{exc}"
            ) from exc
    _write_srt(Path(work_dir), rows)
    return {"segments": rows}
