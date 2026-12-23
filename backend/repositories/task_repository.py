import uuid
from datetime import datetime, timezone

import ydb
from pydantic import ValidationError

from backend.schemas.task import TaskCreate, TaskResponse, TaskUpdate

SELECT_TASKS = "SELECT id, title, completed, created_at, updated_at FROM tasks"
SELECT_ONE = "DECLARE $id AS Utf8; " + SELECT_TASKS + " WHERE id = $id;"
DELETE_ONE = "DECLARE $id AS Utf8; DELETE FROM tasks WHERE id = $id;"
DECLARE = """
    DECLARE $id AS Utf8;
    DECLARE $title AS Utf8;
    DECLARE $completed AS Bool;
    DECLARE $created_at AS Utf8;
    DECLARE $updated_at AS Utf8;
"""
INSERT_ONE = DECLARE + """
    INSERT INTO tasks (id, title, completed, created_at, updated_at)
    VALUES ($id, $title, $completed, $created_at, $updated_at);
"""
UPDATE_ONE = DECLARE + """
    UPDATE tasks SET title = $title, completed = $completed,
        created_at = $created_at, updated_at = $updated_at WHERE id = $id;
"""


def parameters(row):
    # Prepared Table API queries expect native Python values.
    TaskResponse.model_validate(row)
    if not all(isinstance(row[key], str) for key in ("created_at", "updated_at")):
        raise ValueError("Expected timestamp strings")
    return {"$" + key: value for key, value in row.items()}


def utc_now():
    return datetime.now(timezone.utc).isoformat()


class YdbTaskRepository:
    def __init__(self, endpoint, database, *, metrics):
        self.metrics = metrics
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

    def _run(self, name, operation):
        with self.metrics.observe_ydb(name):
            return self.pool.retry_operation_sync(operation)

    def execute(self, yql, parameters=None, *, name="query"):
        def operation(session):
            prepared = session.prepare(yql)
            return session.transaction(ydb.SerializableReadWrite()).execute(
                prepared,
                parameters or {},
                commit_tx=True,
            )

        return self._run(name, operation)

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

        try:
            self._run("init", create_table)
        except ydb.AlreadyExists:
            # Another worker may have won the DDL race. Verify the table is usable.
            self.check()

    def check(self):
        self.execute(SELECT_TASKS + " LIMIT 1;", name="health")
        return True  # A successful read of an empty table is healthy.

    def list(self):
        return [dict(row) for row in self.execute(SELECT_TASKS, name="list")[0].rows]

    def get(self, task_id):
        rows = self.execute(SELECT_ONE, {"$id": task_id}, name="get")[0].rows
        return dict(rows[0]) if rows else None

    def create(self, title):
        now = utc_now()
        task = {
            "id": str(uuid.uuid4()),
            "title": TaskCreate(title=title).title,
            "completed": False,
            "created_at": now,
            "updated_at": now,
        }
        self.execute(INSERT_ONE, parameters(task), name="create")
        self.metrics.created.inc()
        return task

    def _modify(self, task_id, change):
        # Retry the entire read/write pair so every attempt reads a fresh row.
        def operation(session):
            read = session.prepare(SELECT_ONE)
            write = session.prepare(DELETE_ONE if change is None else UPDATE_ONE)
            key = {"$id": task_id}
            with session.transaction(ydb.SerializableReadWrite()) as tx:
                rows = tx.execute(read, key)[0].rows
                if not rows:
                    tx.rollback()
                    return None
                task = dict(rows[0])
                was_completed = task.get("completed")
                if change is None:
                    values = key
                else:
                    task.update(change(task), updated_at=utc_now())
                    values = parameters(task)
                tx.execute(write, values, commit_tx=True)
                return task, was_completed

        result = self._run("delete" if change is None else "update", operation)
        if result is None:
            return None
        task, was_completed = result
        # Only count the committed attempt, even if YDB retried the callback.
        if change is None:
            self.metrics.deleted.inc()
        elif was_completed is False and task["completed"] is True:
            self.metrics.completed.inc()
        return task

    def update(self, task_id, **changes):
        patch = TaskUpdate.model_validate(changes).model_dump(exclude_unset=True)
        return self._modify(task_id, lambda task: patch)

    def delete(self, task_id):
        return self._modify(task_id, None) is not None

    def repair(self, task_id, changes):
        """Only repair invalid records, never replace a healthy concurrent edit."""
        if changes.keys() - {"title", "completed", "created_at"}:
            raise ValueError("Invalid repair fields")

        def restore(task):
            try:
                TaskResponse.model_validate(task)
            except ValidationError:
                return changes
            raise ValueError("Task is already valid")

        return self._modify(task_id, restore)
