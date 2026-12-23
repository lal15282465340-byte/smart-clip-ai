import json
import sqlite3
from contextlib import closing, contextmanager


class Store:
    def __init__(self, root):
        self.root = root.resolve()
        self.root.mkdir(parents=True, exist_ok=True)
        with self.connect() as db:
            db.execute("""CREATE TABLE IF NOT EXISTS jobs (
                job_id TEXT PRIMARY KEY, status TEXT, progress INTEGER,
                message TEXT, error_message TEXT, is_mock INTEGER,
                options TEXT, filename TEXT, duration REAL, clips TEXT)""")
            db.execute("""UPDATE jobs SET status='failed', message='处理已中断',
                error_message='服务重启，请重新提交'
                WHERE status NOT IN ('completed','failed')""")

    @contextmanager
    def connect(self):
        with closing(sqlite3.connect(self.root / "jobs.sqlite")) as db, db:
            db.row_factory = sqlite3.Row
            yield db

    def add(self, key, mock, options, filename, duration):
        with self.connect() as db:
            db.execute("INSERT INTO jobs VALUES (?, 'queued', 0, '排队中', NULL, ?, ?, ?, ?, '[]')",
                       (key, mock, json.dumps(options), filename, duration))

    def get(self, key):
        with self.connect() as db:
            row = db.execute("SELECT * FROM jobs WHERE job_id=?", (key,)).fetchone()
        if row:
            data = dict(row)
            for field in ("options", "clips"):
                data[field] = json.loads(data[field])
            return data

    def update(self, key, state, progress, message, clips=None):
        with self.connect() as db:
            db.execute("""UPDATE jobs SET status=?, progress=?, message=?,
                       error_message=?, clips=? WHERE job_id=?""",
                       (state, progress, message, message if state == "failed" else None,
                        json.dumps(clips or []), key))
