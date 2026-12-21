import os
import uuid
from datetime import datetime, timezone
from pathlib import Path

from flask import Flask, jsonify, request

import ydb


FRONTEND = Path(__file__).resolve().parent.parent / "frontend"
app = Flask(__name__, static_folder=str(FRONTEND), static_url_path="/static")


def utc_now():
    return datetime.now(timezone.utc).isoformat()


class YdbTaskRepository:
    def __init__(self):
        endpoint = os.environ.get("YDB_ENDPOINT")
        database = os.environ.get("YDB_DATABASE")
        if not endpoint or not database:
            raise RuntimeError("YDB_ENDPOINT and YDB_DATABASE are required")

        credentials = ydb.credentials_from_env_variables()
        if credentials is None:
            credentials = ydb.iam.MetadataUrlCredentials()
        driver_config = ydb.DriverConfig(
            endpoint,
            database,
            credentials=credentials,
        )
        self.driver = ydb.Driver(driver_config)
        self.driver.wait(fail_fast=True, timeout=10)
        self.pool = ydb.SessionPool(self.driver)

    def execute(self, yql, parameters=None):
        def operation(session):
            prepared = session.prepare(yql)
            return session.transaction(ydb.SerializableReadWrite()).execute(
                prepared,
                parameters or {},
                commit_tx=True,
            )

        return self.pool.retry_operation_sync(operation)

    def init(self):
        def create_table(session):
            session.execute_scheme(
                """
                CREATE TABLE IF NOT EXISTS tasks (
                    id Utf8,
                    title Utf8,
                    completed Bool,
                    created_at Utf8,
                    updated_at Utf8,
                    PRIMARY KEY (id)
                );
                """
            )

        self.pool.retry_operation_sync(create_table)

    def check(self):
        result = self.execute("SELECT 1 AS ready;")
        return len(result[0].rows) == 1

    def list(self):
        result = self.execute(
            "SELECT id, title, completed, created_at, updated_at FROM tasks"
        )
        return [dict(row) for row in result[0].rows]

    def get(self, task_id):
        result = self.execute(
            """
            DECLARE $id AS Utf8;
            SELECT id, title, completed, created_at, updated_at
            FROM tasks WHERE id = $id;
            """,
            {
                "$id": ydb.TypedValue(task_id, ydb.PrimitiveType.Utf8),
            },
        )
        rows = result[0].rows
        return dict(rows[0]) if rows else None

    def create(self, title):
        now = utc_now()
        task_id = str(uuid.uuid4())
        task = {
            "id": task_id,
            "title": title,
            "completed": False,
            "created_at": now,
            "updated_at": now,
        }
        self.execute(
            """
            DECLARE $id AS Utf8;
            DECLARE $title AS Utf8;
            DECLARE $completed AS Bool;
            DECLARE $created_at AS Utf8;
            DECLARE $updated_at AS Utf8;
            UPSERT INTO tasks (id, title, completed, created_at, updated_at)
            VALUES ($id, $title, $completed, $created_at, $updated_at);
            """,
            {
                "$id": ydb.TypedValue(task_id, ydb.PrimitiveType.Utf8),
                "$title": ydb.TypedValue(title, ydb.PrimitiveType.Utf8),
                "$completed": ydb.TypedValue(False, ydb.PrimitiveType.Bool),
                "$created_at": ydb.TypedValue(now, ydb.PrimitiveType.Utf8),
                "$updated_at": ydb.TypedValue(now, ydb.PrimitiveType.Utf8),
            },
        )
        return task

    def update(self, task_id, title=None, completed=None):
        existing = self.get(task_id)
        if not existing:
            return None

        title = existing["title"] if title is None else title
        completed = existing["completed"] if completed is None else bool(completed)
        now = utc_now()
        self.execute(
            """
            DECLARE $id AS Utf8;
            DECLARE $title AS Utf8;
            DECLARE $completed AS Bool;
            DECLARE $created_at AS Utf8;
            DECLARE $updated_at AS Utf8;
            UPSERT INTO tasks (id, title, completed, created_at, updated_at)
            VALUES ($id, $title, $completed, $created_at, $updated_at);
            """,
            {
                "$id": ydb.TypedValue(task_id, ydb.PrimitiveType.Utf8),
                "$title": ydb.TypedValue(title, ydb.PrimitiveType.Utf8),
                "$completed": ydb.TypedValue(completed, ydb.PrimitiveType.Bool),
                "$created_at": ydb.TypedValue(existing["created_at"], ydb.PrimitiveType.Utf8),
                "$updated_at": ydb.TypedValue(now, ydb.PrimitiveType.Utf8),
            },
        )
        existing.update(title=title, completed=completed, updated_at=now)
        return existing

    def delete(self, task_id):
        if not self.get(task_id):
            return False
        self.execute(
            """
            DECLARE $id AS Utf8;
            DELETE FROM tasks WHERE id = $id;
            """,
            {"$id": ydb.TypedValue(task_id, ydb.PrimitiveType.Utf8)},
        )
        return True


repository = None
repository_initialization_error = None


def get_repository():
    global repository, repository_initialization_error
    if repository is None:
        candidate = YdbTaskRepository()
        try:
            candidate.init()
        except Exception as error:
            repository_initialization_error = error
            try:
                candidate.driver.stop()
            except Exception:
                pass
            raise
        repository_initialization_error = None
        repository = candidate
    return repository


@app.before_request
def ensure_repository():
    if request.path == "/health":
        return
    if request.path.startswith("/api/"):
        get_repository()


@app.get("/")
def index():
    static_base = (os.environ.get("STATIC_BASE_URL") or app.static_url_path).rstrip("/")
    html = (FRONTEND / "index.html").read_text(encoding="utf-8")
    return html.replace("__STATIC_BASE_URL__", static_base)


@app.get("/health")
def health():
    try:
        health_repository = get_repository()
        if health_repository.check():
            return jsonify(status="ok", database="ready")
        return jsonify(status="degraded", database="unavailable"), 503
    except Exception:
        app.logger.exception("Database health check failed")
        return jsonify(status="degraded", database="unavailable"), 503


@app.get("/api/tasks")
def list_tasks():
    return jsonify(get_repository().list())


@app.post("/api/tasks")
def create_task():
    body = request.get_json(silent=True) or {}
    title = body.get("title")
    if not isinstance(title, str) or not title.strip():
        return jsonify(error="title is required"), 400
    return jsonify(get_repository().create(title.strip())), 201


@app.put("/api/tasks/<task_id>")
def update_task(task_id):
    body = request.get_json(silent=True) or {}
    if "title" in body and (not isinstance(body["title"], str) or not body["title"].strip()):
        return jsonify(error="title must be a non-empty string"), 400
    title = body["title"].strip() if isinstance(body.get("title"), str) else None
    completed = body["completed"] if "completed" in body else None
    if completed is not None and not isinstance(completed, bool):
        return jsonify(error="completed must be a boolean"), 400
    task = get_repository().update(task_id, title=title, completed=completed)
    if task is None:
        return jsonify(error="task not found"), 404
    return jsonify(task)


@app.delete("/api/tasks/<task_id>")
def delete_task(task_id):
    if not get_repository().delete(task_id):
        return jsonify(error="task not found"), 404
    return "", 204


if __name__ == "__main__":
    from flask.cli import load_dotenv

    load_dotenv(Path(__file__).resolve().parents[1] / ".env", load_defaults=False)
    app.run(host="127.0.0.1", port=int(os.environ.get("PORT", "8080")), load_dotenv=False)
