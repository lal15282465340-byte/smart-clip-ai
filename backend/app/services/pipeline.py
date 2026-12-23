import json
import logging
import math
from importlib import import_module
from pathlib import Path

from app.models.schemas import Analysis, Clip, Segment
from app.services.media import inspect_media

FIXTURES = Path(__file__).resolve().parents[3] / "tests" / "fixtures"
log = logging.getLogger(__name__)


class Problem(Exception):
    """Safe, user-facing error raised by our own checks."""


def mock_data():
    paths = [FIXTURES / name for name in ("transcript.json", "clips.json")]
    if any(path.is_file() for path in paths) and not all(path.is_file() for path in paths):
        raise Problem("请同时提供 transcript.json 和 clips.json")
    if all(path.is_file() for path in paths):
        return tuple(json.loads(path.read_text(encoding="utf-8-sig")) for path in paths)
    texts = ["决策树通过条件划分数据。", "选择信息增益较高的属性进行划分。",
             "贝叶斯分类器利用先验和似然。", "结合证据计算后验概率。"]
    return ({"segments": [dict(id=i, start=i*15, end=i*15+15, text=t)
                          for i, t in enumerate(texts)]},
            {"clips": [dict(start_segment=0, end_segment=1, title="决策树原理",
                            reason="与指定主题相关且表达完整", score=90)], "message": ""})


def validate_segments(raw, duration):
    segments = [Segment.model_validate(s).model_dump() for s in raw["segments"]]
    if not segments:
        raise Problem("没有识别到语音，请检查音轨")
    previous = 0
    for i, s in enumerate(segments):
        if s["id"] != i or not previous <= s["start"] < s["end"] <= duration:
            raise Problem("转写编号或时间戳异常，请检查转写结果")
        previous = s["end"]
    return segments


def select(analysis, segments, maximum):
    if len(analysis.clips) > maximum:
        raise Problem("候选数量超限")
    intervals = []
    for clip in analysis.clips:
        a, b = clip.start_segment, clip.end_segment
        if not 0 <= a <= b < len(segments):
            raise Problem("选片句子编号越界或顺序错误")
        start, end = segments[a]["start"], segments[b]["end"]
        if not 20 <= end - start <= 90:
            raise Problem("片段时长不在 20–90 秒内")
        if any(start < right and end > left for left, right in intervals):
            raise Problem("候选片段重复或重叠")
        intervals.append((start, end))
    return intervals


def save(path, data):
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")


def verify(result, folder, name, expected, ratio, source_audio):
    for field, ext in (("video_path", ".mp4"), ("subtitle_path", ".srt")):
        path = Path(result[field])
        if (not path.is_absolute() or path.resolve() != folder / (name + ext)
                or not path.is_file() or not path.stat().st_size):
            raise Problem("剪辑输出缺失或路径不符合约定")
    if not Path(result["subtitle_path"]).read_text(encoding="utf-8-sig").strip():
        raise Problem("字幕为空")
    actual, stream, audio = inspect_media(result["video_path"])
    size = (720, 1280) if ratio == "9:16" else (1280, 720)
    if (stream["width"], stream["height"]) != size:
        raise Problem("成品尺寸与请求比例不符")
    if stream["codec_name"] != "h264" or stream.get("pix_fmt") != "yuv420p":
        raise Problem("成品需使用 H.264 和 yuv420p")
    if source_audio and "aac" not in audio:
        raise Problem("原视频有音轨，成品缺少 AAC 音轨")
    if abs(actual - expected) > 0.5 or not math.isclose(
            actual, float(result["duration"]), abs_tol=0.5):
        raise Problem("导出视频时长与选片不一致")
    return actual


def run(store, key):
    stage, progress = "初始化", 0
    try:
        job = store.get(key)
        mock, options = job["is_mock"], job["options"]
        folder = store.root / key
        video = str(folder / job["filename"])
        stage, progress = "语音转写", 15
        store.update(key, "transcribing", progress, stage)
        if mock:
            raw, candidates = mock_data()
            if job["duration"] < 60:
                raise Problem("模拟模式请使用至少 60 秒的测试视频")
        else:
            from app.services.transcribe import transcribe_video
            raw = transcribe_video(video, str(folder))
        segments = validate_segments(raw, job["duration"])
        save(folder / "transcript.json", {"segments": segments})

        stage, progress = "内容分析", 45
        store.update(key, "analyzing", progress, stage)
        if not mock:
            from app.services.analyze import analyze_transcript
            candidates = analyze_transcript(segments, options)
        analysis = Analysis.model_validate(candidates)
        if mock:
            analysis.clips = analysis.clips[:options["max_clips"]]
        intervals = select(analysis, segments, options["max_clips"])
        save(folder / "clips.json", analysis.model_dump())
        if not intervals:
            store.update(key, "completed", 100, analysis.message or "未找到匹配内容")
            return

        stage, progress = "视频剪辑", 70
        store.update(key, "editing", progress, stage)
        try:
            edit = import_module("app.services.edit").create_short_video
        except ModuleNotFoundError as exc:
            if mock and exc.name == "app.services.edit":
                store.update(key, "completed", 100, "模拟选片完成，剪辑模块未接入，未生成视频")
                return
            raise
        output = folder / "output"
        output.mkdir()
        source_audio = bool(inspect_media(video)[2])
        clips = []
        for i, (candidate, (start, end)) in enumerate(zip(analysis.clips, intervals), 1):
            name = f"clip_{i:02d}"
            result = edit(video, start, end, segments, str(output), name, options)
            duration = verify(result, output, name, end - start,
                              options["aspect_ratio"], source_audio)
            url = f"/outputs/{key}/{name}"
            clips.append(Clip(clip_id=name, title=candidate.title, reason=candidate.reason,
                              score=candidate.score, start=start, end=end, duration=duration,
                              video_url=url+".mp4", subtitle_url=url+".srt").model_dump())
            progress = 70 + int(25*i/len(intervals))
            store.update(key, "editing", progress, f"已剪辑 {i}/{len(intervals)}")
        store.update(key, "completed", 100, analysis.message or "处理完成", clips)
    except Exception as exc:
        # Third-party exception strings may contain credentials or local paths.
        log.error("job=%s stage=%s type=%s", key, stage, type(exc).__name__)
        message = str(exc) if isinstance(exc, Problem) else f"{stage}失败，请检查模块、配置及返回格式"
        store.update(key, "failed", progress, message)
