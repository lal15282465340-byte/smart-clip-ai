import subprocess
import sys
import time
from pathlib import Path
from types import SimpleNamespace
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from app.api import routes
from app.main import create_app
from app.models.schemas import Analysis
from app.services import pipeline as p
from app.store import Store


@pytest.fixture(scope="session")
def sample(tmp_path_factory):
    path = tmp_path_factory.mktemp("media") / "demo.mp4"
    subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i",
                    "color=size=160x90:rate=2", "-f", "lavfi", "-i", "sine=frequency=440",
                    "-t", "60", "-c:a", "aac", str(path)], check=True)
    return path.read_bytes()


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setattr(p, "FIXTURES", tmp_path)
    with TestClient(create_app(tmp_path, "mock")) as c:
        yield c


def submit(c, data, **options):
    res = c.post("/api/videos", files={"file": ("../中文.MOV", data)}, data=options)
    assert res.status_code == 202, res.text
    url = "/api/jobs/" + res.json()["job_id"]
    for _ in range(200):
        status = c.get(url).json()
        if status["status"] in ("completed", "failed"):
            return status, c.get(url + "/results")
        time.sleep(0.05)
    pytest.fail("任务超时")


@pytest.mark.parametrize("name,options,code", [
    ("a.avi", {}, 415), ("a.mp4", {}, 400), ("a.mov", {"mode":"custom"}, 422),
    ("a.mp4", {"target_duration":31}, 422), ("a.mp4", {"max_clips":4}, 422)])
def test_invalid(client, name, options, code):
    assert client.post("/api/videos", files={"file":(name,b"x")}, data=options).status_code == code


def test_limit(client, monkeypatch):
    monkeypatch.setattr(routes, "LIMIT", 2)
    assert client.post("/api/videos", files={"file":("a.mp4",b"123")}).status_code == 413


def test_status(client):
    key = str(uuid4())
    url = "/api/jobs/" + key
    assert client.get(url).status_code == 404
    client.app.state.store.add(key, True, {}, "input.mp4", 60)
    assert client.get(url + "/results").status_code == 409
    assert client.get(url).json()["status"] == "queued"


def test_restart(tmp_path):
    Store(tmp_path).add("test", False, {}, "input.mp4", 60)
    assert Store(tmp_path).get("test")["status"] == "failed"


def test_placeholder(client, sample, monkeypatch):
    def missing(name):
        raise ModuleNotFoundError(name=name)
    monkeypatch.setattr(p, "import_module", missing)
    status, result = submit(client, sample)
    assert status["is_mock"] and status["progress"] == 100
    assert "未生成视频" in result.json()["message"]
    assert result.json()["clips"] == []


@pytest.mark.parametrize("ranges", [[(-1, 2)], [(1, 4)], [(1, 0)], [(0,0)],
                                    [(0,1),(1,2)], [(0,1),(0,1)]])
def test_ranges(ranges, tmp_path, monkeypatch):
    monkeypatch.setattr(p, "FIXTURES", tmp_path)
    raw, data = p.mock_data()
    data["clips"] = [dict(data["clips"][0], start_segment=a, end_segment=b) for a,b in ranges]
    with pytest.raises(p.Problem):
        p.select(Analysis(**data), p.validate_segments(raw, 60), 3)


def test_empty_and_time():
    for segments in ([], [dict(id=0, start=2, end=61, text="x")]):
        with pytest.raises(p.Problem):
            p.validate_segments({"segments":segments}, 60)


@pytest.mark.parametrize("case", ["success", "empty", "exception", "missing"])
def test_real_dispatch_with_doubles(tmp_path, monkeypatch, sample, case):
    # No ASR model, external LLM or team implementation used.
    monkeypatch.setattr(p, "FIXTURES", tmp_path)
    raw, data = p.mock_data()

    def analyze(segments, options):
        assert options["subtitles"] is False and options["target_duration"] == 30
        if case == "exception":
            raise RuntimeError("secret-value")
        if case == "empty":
            return {"clips": [], "message":"无匹配"}
        data["clips"].append(dict(data["clips"][0], start_segment=2, end_segment=3))
        return data

    def edit(video, start, end, segments, output, name, options):
        base = Path(output) / name
        mp4, srt = base.with_suffix(".mp4"), base.with_suffix(".srt")
        if case != "missing":
            subprocess.run(["ffmpeg", "-v", "error", "-ss", str(start), "-i", video,
                            "-t", str(end-start), "-vf", "scale=720:1280", "-c:v", "libx264",
                            "-pix_fmt", "yuv420p", "-c:a", "aac", str(mp4)], check=True)
            srt.write_text("1\n00:00:00,000 --> 00:00:01,000\n测试", encoding="utf-8")
        return dict(video_path=str(mp4), subtitle_path=str(srt), duration=end-start)

    for module, fn in {"transcribe":dict(transcribe_video=lambda *_:raw),
                       "analyze":dict(analyze_transcript=analyze),
                       "edit":dict(create_short_video=edit)}.items():
        monkeypatch.setitem(sys.modules, "app.services."+module, SimpleNamespace(**fn))
    with TestClient(create_app(tmp_path, "real")) as c:
        status, result = submit(c, sample, mode="custom", instruction="测试",
                                target_duration=30, subtitles="false")
        assert not status["is_mock"]
        if case in ("exception", "missing"):
            assert status["status"] == "failed" and result.status_code == 409
            assert "secret-value" not in str(status)
        elif case == "empty":
            assert result.json()["clips"] == [] and status["status"] == "completed"
        else:
            assert status["status"] == "completed", status
            clips = result.json()["clips"]
            assert len(clips) == 2 and clips[1]["start"] == 30
            res = c.get(clips[0]["video_url"], headers={"Range":"bytes=0-9"})
            assert res.status_code == 206 and len(res.content) == 10
            assert c.get(clips[0]["subtitle_url"]).status_code == 200
            assert c.get("/outputs/"+status["job_id"]+"/input.mp4").status_code == 404


def test_fixture_pair(tmp_path, client, sample):
    p.save(tmp_path / "transcript.json", {"segments":[dict(id=0, start=0, end=60, text="示例")]})
    p.save(tmp_path / "clips.json", {"clips":[], "message":"指定主题无匹配"})
    status, result = submit(client, sample)
    assert status["status"] == "completed"
    assert result.json()["message"] == "指定主题无匹配"


def test_no_fallback(tmp_path, sample, monkeypatch):
    monkeypatch.setitem(sys.modules, "app.services.transcribe", None)
    with TestClient(create_app(tmp_path, "real")) as c:
        status, result = submit(c, sample)
        assert not status["is_mock"] and status["status"] == "failed"
        assert result.status_code == 409


def test_bad_timeline():
    with pytest.raises(p.Problem):
        p.validate_segments({"segments":[dict(id=0,start=0,end=30,text="a"),
                                         dict(id=1,start=20,end=25,text="b")]},60)
