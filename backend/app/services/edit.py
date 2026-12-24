"""FFmpeg implementation of the shared short-video editing contract."""
import json
import math
import os
import re
import subprocess
import tempfile
from pathlib import Path


def _run(args, *, cwd=None, timeout=300):
    try:
        result = subprocess.run(
            args, cwd=cwd, capture_output=True, check=True, timeout=timeout
        )
    except FileNotFoundError as exc:
        raise RuntimeError(f"{args[0]} is not installed or not on PATH") from exc
    except subprocess.TimeoutExpired as exc:
        raise RuntimeError(f"{args[0]} timed out") from exc
    except subprocess.CalledProcessError as exc:
        detail = exc.stderr.decode("utf-8", errors="replace")[-2000:].strip()
        raise RuntimeError(f"{args[0]} failed: {detail}") from exc
    return result.stdout


def _probe(path):
    info = json.loads(_run([
        "ffprobe", "-v", "error", "-protocol_whitelist", "file",
        "-f", "mov", "-show_streams", "-show_format", "-of", "json", str(path)
    ], timeout=25))
    video = next((s for s in info.get("streams", [])
                  if s.get("codec_type") == "video"
                  and not s.get("disposition", {}).get("attached_pic")), None)
    if video is None:
        raise ValueError("Input/output does not contain a video stream")
    duration = float(info["format"]["duration"])
    if not math.isfinite(duration) or duration <= 0:
        raise ValueError("Invalid video duration")
    audio = [s for s in info["streams"] if s.get("codec_type") == "audio"]
    return duration, video, audio


def _timestamp(milliseconds):
    hours, rest = divmod(milliseconds, 3600000)
    minutes, rest = divmod(rest, 60000)
    seconds, ms = divmod(rest, 1000)
    return f"{hours:02d}:{minutes:02d}:{seconds:02d},{ms:03d}"


def _make_srt(segments, start, end):
    """Intersect source captions with the clip and reset their time origin."""
    captions = []
    limit = math.floor((end - start) * 1000 + 1e-6)
    for segment in segments:
        left, right = float(segment["start"]), float(segment["end"])
        if not (math.isfinite(left) and math.isfinite(right) and 0 <= left < right):
            raise ValueError("Invalid segment timestamp")
        text = " ".join(str(segment["text"]).split())
        if not text or left >= end or right <= start:
            continue
        a = max(0, round((max(left, start) - start) * 1000))
        b = min(limit, round((min(right, end) - start) * 1000))
        if a < b:
            captions.append((a, b, text))
    captions.sort(key=lambda row: (row[0], row[1]))
    if not captions:
        raise ValueError("No matching subtitle segments for the selected interval")
    return "\n\n".join(
        f"{i}\n{_timestamp(a)} --> {_timestamp(b)}\n{text}"
        for i, (a, b, text) in enumerate(captions, 1)
    ) + "\n"


def create_short_video(
    video_path: str, start: float, end: float, segments: list[dict],
    output_dir: str, clip_id: str, options: dict
) -> dict:
    """Export a real H.264 MP4 and its UTF-8, clip-relative SRT."""
    source = Path(video_path).resolve(strict=True)
    if not source.is_file():
        raise ValueError("Video path must be a file")
    start, end = float(start), float(end)
    if not (math.isfinite(start) and math.isfinite(end) and 0 <= start < end):
        raise ValueError("Invalid clip interval")
    if not re.fullmatch(r"clip_[0-9]+", clip_id):
        raise ValueError("clip_id must have the form clip_01")
    ratio = options.get("aspect_ratio", "9:16")
    dimensions = {"9:16": (720, 1280), "16:9": (1280, 720)}
    if ratio not in dimensions:
        raise ValueError("aspect_ratio must be 9:16 or 16:9")
    burn = options.get("subtitles", True)
    if not isinstance(burn, bool):
        raise ValueError("subtitles must be a boolean")
    duration, video, audio = _probe(source)
    if end > duration + 0.001:
        raise ValueError("Clip interval extends beyond the source video")
    requested = end - start
    captions = _make_srt(segments, start, end)

    folder = Path(output_dir).resolve()
    folder.mkdir(parents=True, exist_ok=True)
    mp4, srt = folder / f"{clip_id}.mp4", folder / f"{clip_id}.srt"
    if source in (mp4, srt):
        raise ValueError("Output must not overwrite the source video")
    width, height = dimensions[ratio]
    # Use the display aspect ratio, including non-square source pixels;
    # dimensions remain even for yuv420p. Pad instead of cropping.
    filters = (
        f"scale=w='max(2,trunc(min({width},{height}*dar)/2)*2)':"
        f"h='max(2,trunc(min({height},{width}/dar)/2)*2)',"
        f"setsar=1,pad={width}:{height}:(ow-iw)/2:(oh-ih)/2:color=black"
    )

    with tempfile.TemporaryDirectory(prefix=".edit-", dir=folder) as temporary:
        temp = Path(temporary)
        (temp / "captions.srt").write_text(captions, encoding="utf-8")
        if burn:
            # A relative ASCII filename avoids Windows drive-colon and path
            # escaping in libass; all other paths use subprocess arguments.
            font = os.environ.get(
                "CLIP_SUBTITLE_FONT", "Microsoft YaHei" if os.name == "nt"
                else "Noto Sans CJK SC"
            )
            if not re.fullmatch(r"[\w .-]+", font, flags=re.UNICODE):
                raise ValueError("Invalid CLIP_SUBTITLE_FONT")
            filters += (
                ",subtitles=filename=captions.srt:charenc=UTF-8:"
                f"force_style='FontName={font},FontSize={14 if ratio == '9:16' else 18},"
                "PrimaryColour=&H00FFFFFF,OutlineColour=&H00000000,"
                "BorderStyle=1,Outline=2,Shadow=0,Alignment=2,MarginV=24'"
            )
        _run([
            "ffmpeg", "-hide_banner", "-loglevel", "error", "-nostdin", "-y",
            "-ss", f"{start:.6f}", "-protocol_whitelist", "file", "-f", "mov",
            "-i", str(source), "-t", f"{requested:.6f}",
            "-map", f"0:{video['index']}", "-map", "0:a:0?",
            "-vf", filters, "-c:v", "libx264", "-preset", "fast",
            "-crf", "23", "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "128k",
            "-movflags", "+faststart", "-map_metadata", "-1",
            "result.mp4"
        ], cwd=temp, timeout=600)
        actual, stream, output_audio = _probe(temp / "result.mp4")
        if abs(actual - requested) > 0.5:
            raise RuntimeError("Exported video duration differs from the selected interval")
        if (stream.get("width"), stream.get("height")) != (width, height):
            raise RuntimeError("Exported video has incorrect dimensions")
        if stream.get("codec_name") != "h264" or stream.get("pix_fmt") != "yuv420p":
            raise RuntimeError("Exported video must be H.264 yuv420p")
        if audio and not any(s.get("codec_name") == "aac" for s in output_audio):
            raise RuntimeError("Exported video lost the source audio track")
        (temp / "result.mp4").replace(mp4)
        (temp / "captions.srt").replace(srt)
    return {"video_path": str(mp4), "subtitle_path": str(srt), "duration": actual}
