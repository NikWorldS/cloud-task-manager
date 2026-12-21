import uuid
from datetime import datetime, timezone

import ydb


def utc_now():
    return datetime.now(timezone.utc).isoformat()


class YdbTaskRepository:
    def __init__(self, endpoint, database):
        if not endpoint or not database:
            raise RuntimeError("YDB_ENDPOINT and YDB_DATABASE are required")

        credentials = ydb.credentials_from_env_variables()
        driver_config = ydb.DriverConfig(
            endpoint,
            database,
            credentials=credentials,
        )
        self.driver = ydb.Driver(driver_config)
        try:
            self.driver.wait(fail_fast=True, timeout=10)
            self.pool = ydb.SessionPool(self.driver)
        except Exception:
            self.driver.stop()
            raise

    def close(self):
        self.driver.stop()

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
