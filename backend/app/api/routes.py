import shutil
import subprocess
from pathlib import Path
from typing import Literal
from uuid import UUID, uuid4

from fastapi import APIRouter, Form, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse, JSONResponse

from app.models.schemas import Accepted, Options, Results, Status
from app.services.media import InvalidVideo, probe
from app.services.pipeline import run

router = APIRouter()
LIMIT = 300 * 1024 * 1024


class UploadLimit:
    """Bound multipart spooling even if the client omits Content-Length."""

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http" or scope["method"] != "POST":
            return await self.app(scope, receive, send)
        remaining = LIMIT + 1024 * 1024  # allowance for multipart headers and fields
        length = dict(scope["headers"]).get(b"content-length")
        if length and length.isdigit() and (len(length) > 16 or int(length) > remaining):
            response = JSONResponse({"detail": "上传请求过大"}, status_code=413)
            return await response(scope, receive, send)

        async def limited_receive():
            nonlocal remaining
            message = await receive()
            remaining -= len(message.get("body", b""))
            if remaining < 0:
                raise HTTPException(413, "上传请求过大")
            return message

        await self.app(scope, limited_receive, send)


@router.post("/api/videos", status_code=202, response_model=Accepted, summary="上传视频")
def upload(request: Request, file: UploadFile,
           mode: Literal["auto", "custom"] = Form("auto"),
           instruction: str = Form(""), target_duration: int = Form(60),
           max_clips: int = Form(3, ge=1, le=3),
           aspect_ratio: Literal["9:16", "16:9"] = Form("9:16"),
           subtitles: bool = Form(True)):
    suffix = Path(file.filename or "").suffix.lower()
    if suffix not in (".mp4", ".mov"):
        raise HTTPException(415, "仅支持 MP4、MOV")
    if mode == "custom" and not instruction.strip():
        raise HTTPException(422, "自定义选片需要填写需求")
    if target_duration not in (30, 60, 90):
        raise HTTPException(422, "目标时长仅支持 30、60 或 90 秒")
    options = Options(mode=mode, instruction=instruction.strip(),
                      target_duration=target_duration, max_clips=max_clips,
                      aspect_ratio=aspect_ratio, subtitles=subtitles)
    state = request.app.state
    key = str(uuid4())
    folder = state.store.root / key
    folder.mkdir()
    path = folder / ("input" + suffix)
    try:
        with path.open("xb") as dst:
            while chunk := file.file.read(1024 * 1024):
                if dst.tell() + len(chunk) > LIMIT:
                    raise HTTPException(413, "文件超过 300 MB")
                dst.write(chunk)
        try:
            duration = probe(path)
        except InvalidVideo:
            raise HTTPException(400, "视频损坏、没有视频流或时长无效")
        except (OSError, subprocess.TimeoutExpired):
            raise HTTPException(503, "ffprobe 不可用或检测超时")
        state.store.add(key, state.mock, options.model_dump(), path.name, duration)
    except Exception:
        shutil.rmtree(folder, ignore_errors=True)
        raise
    try:
        state.pool.submit(run, state.store, key)
    except RuntimeError as exc:
        state.store.update(key, "failed", 0, "任务队列不可用，请重新提交")
        raise HTTPException(503, "任务队列不可用，请重新提交") from exc
    return Accepted(job_id=key)


def lookup(request, job_id):
    job = request.app.state.store.get(str(job_id))
    if not job:
        raise HTTPException(404, "未找到任务")
    return job


@router.get("/api/jobs/{job_id}", response_model=Status, summary="查询进度")
def status(request: Request, job_id: UUID):
    return lookup(request, job_id)


@router.get("/api/jobs/{job_id}/results", response_model=Results, summary="获取成品")
def results(request: Request, job_id: UUID):
    job = lookup(request, job_id)
    if job["status"] != "completed":
        raise HTTPException(409, job["error_message"] or "任务尚未完成")
    return job


@router.get("/outputs/{job_id}/{filename}", summary="播放或下载成品")
def output(request: Request, job_id: UUID, filename: str):
    job = lookup(request, job_id)
    allowed = {clip["clip_id"] + suffix for clip in job["clips"]
               for suffix in (".mp4", ".srt")}
    base = request.app.state.store.root / str(job_id) / "output"
    path = base / filename
    if (job["status"] != "completed" or filename not in allowed
            or path.resolve() != path or not path.is_file()):
        raise HTTPException(404, "未找到成品")
    if path.suffix == ".srt":
        return FileResponse(path, filename=filename, media_type="application/x-subrip")
    return FileResponse(path, media_type="video/mp4")
