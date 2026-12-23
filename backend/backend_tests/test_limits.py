import threading

import pytest
from fastapi.testclient import TestClient

from app.api import routes
from app.main import create_app
from app.services import pipeline as p
from app.store import Store


@pytest.fixture
def client(tmp_path):
    with TestClient(create_app(tmp_path, "mock")) as c:
        yield c


@pytest.mark.parametrize("chunked", [True, False])
def test_request_limit(client, monkeypatch, chunked):
    monkeypatch.setattr(routes, "LIMIT", 20)
    header = b'--test\r\nContent-Disposition: form-data; name="file"; filename="a.mp4"\r\n\r\n'
    chunks = [header, b"x" * (1024 * 1024), b"\r\n--test--\r\n"]
    response = client.post("/api/videos", headers={"Content-Type":"multipart/form-data; boundary=test"},
                           content=iter(chunks) if chunked else b"".join(chunks))
    assert response.status_code == 413
    assert not any(x.is_dir() for x in client.app.state.store.root.iterdir())


def test_queue_failure(client, monkeypatch):
    monkeypatch.setattr(routes, "probe", lambda _: 60)
    client.app.state.pool.shutdown()
    response = client.post("/api/videos", files={"file": ("test.mp4", b"test")})
    assert response.status_code == 503
    store = client.app.state.store
    key = next(x.name for x in store.root.iterdir() if x.is_dir())
    assert store.get(key)["status"] == "failed"


def test_serial_queue(client, monkeypatch):
    entered, release = threading.Event(), threading.Event()
    order = []

    def worker(store, key):
        order.append(key)
        store.update(key, "transcribing", 15, "working")
        entered.set()
        release.wait(10)
        store.update(key, "completed", 100, "done")

    def enqueue():
        res = client.post("/api/videos", files={"file": ("test.mp4", b"test")})
        assert res.status_code == 202
        return res.json()["job_id"]

    monkeypatch.setattr(routes, "probe", lambda _: 60)
    monkeypatch.setattr(routes, "run", worker)
    try:
        first = enqueue()
        assert entered.wait(3)
        second = enqueue()
        assert first != second
        assert client.get("/api/jobs/" + first).json()["progress"] == 15
        assert client.get("/api/jobs/" + second).json()["status"] == "queued"
        assert order == [first]
    finally:
        release.set()
    client.app.state.pool.submit(lambda: None).result(timeout=5)
    assert order == [first, second]


def test_completed_survives_restart(tmp_path):
    store = Store(tmp_path)
    store.add("done", True, {}, "input.mp4", 60)
    store.update("done", "completed", 100, "ok")
    assert Store(tmp_path).get("done")["status"] == "completed"


@pytest.mark.parametrize("ratio,width,height,codec,audio,seconds,valid", [
    ("16:9", 1280, 720, "h264", ["aac"], 30.4, True),
    ("9:16", 1280, 720, "h264", ["aac"], 30, False),
    ("9:16", 720, 1280, "hevc", ["aac"], 30, False),
    ("9:16", 720, 1280, "h264", [], 30, False),
    ("9:16", 720, 1280, "h264", ["aac"], 31, False),
])
def test_media_contract(tmp_path, monkeypatch, ratio, width, height, codec, audio, seconds, valid):
    video, sub = tmp_path / "clip_01.mp4", tmp_path / "clip_01.srt"
    video.write_bytes(b"test")
    sub.write_text("example")
    stream = dict(width=width, height=height, codec_name=codec, pix_fmt="yuv420p")
    monkeypatch.setattr(p, "inspect_media", lambda _: (seconds, stream, audio))
    result = dict(video_path=video, subtitle_path=sub, duration=seconds)
    if valid:
        assert p.verify(result, tmp_path, "clip_01", 30, ratio, True) == seconds
    else:
        with pytest.raises(p.Problem):
            p.verify(result, tmp_path, "clip_01", 30, ratio, True)


def test_outside_output(tmp_path):
    other = tmp_path / "other.mp4"
    other.write_bytes(b"test")
    with pytest.raises(p.Problem):
        p.verify({"video_path":other}, tmp_path, "clip_01", 30, "9:16", True)


def test_missing_probe(client, monkeypatch):
    def unavailable(_):
        raise FileNotFoundError
    monkeypatch.setattr(routes, "probe", unavailable)
    res = client.post("/api/videos", files={"file": ("test.mov", b"test")})
    assert res.status_code == 503
    assert not any(x.is_dir() for x in client.app.state.store.root.iterdir())
