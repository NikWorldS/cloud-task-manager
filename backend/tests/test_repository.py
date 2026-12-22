import re
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest
import ydb
from pydantic import ValidationError
from ydb import convert

from backend.app import create_app
from backend.metrics import Metrics
from backend.repositories.task_repository import YdbTaskRepository


@pytest.fixture
def repo():
    repository = object.__new__(YdbTaskRepository)
    repository.metrics = Metrics()
    repository.pool = MagicMock()
    session = repository.session = MagicMock()
    session.prepare.side_effect = lambda query: query
    repository.pool.retry_operation_sync.side_effect = lambda operation: operation(session)
    repository.init = lambda: None
    return repository


@pytest.fixture
def tx(repo):
    session = repo.session
    transaction = session.transaction.return_value
    transaction.__enter__.return_value = transaction
    transaction.execute.return_value = [SimpleNamespace(rows=[])]
    return transaction


def test_native_parameters(repo, tx):
    task = repo.create("Test")
    tx.execute.return_value = [SimpleNamespace(rows=[task])]
    assert repo.get(task["id"]) == task
    assert repo.update(task["id"], completed=True)["completed"]
    assert repo.delete(task["id"])
    assert tx.execute.call_count == 6
    for call in tx.execute.call_args_list:
        query, values = call.args
        types = {key: getattr(ydb.PrimitiveType, name)
                 for key, name in re.findall(r"DECLARE ([$]\w+) AS (\w+)", query)}
        assert types.keys() == values.keys()
        assert convert.parameters_to_pb(types, values)


@pytest.mark.parametrize("delete", [True, False])
def test_missing_row(repo, tx, delete):
    if delete:
        assert repo.delete("missing") is False
    else:
        assert repo.update("missing", title="Missing") is None
    tx.rollback.assert_called_once()
    assert tx.execute.call_count == 1


def test_retry_rereads_and_preserves_changes(repo, tx):
    row = repo.create("Before")
    repo.session.reset_mock()
    session = repo.session

    def retry(operation):
        with pytest.raises(ydb.Aborted):
            operation(session)
        return operation(session)

    repo.pool.retry_operation_sync.side_effect = retry
    tx.execute.side_effect = [
        [SimpleNamespace(rows=[row])], ydb.Aborted("conflict"),
        [SimpleNamespace(rows=[dict(row, title="After")])], [],
    ]
    updated = repo.update(row["id"], completed=True)
    assert updated["title"] == "After"
    assert updated["completed"] is True
    assert session.transaction.call_count == 2
    sample = repo.metrics.registry.get_sample_value
    assert sample("tasks_completed_total") == 1
    assert sample("ydb_requests_total", {"operation": "update"}) == 1
    assert sample("ydb_errors_total", {"operation": "update"}) == 0
    assert "UPDATE tasks" in tx.execute.call_args.args[0]
    assert tx.execute.call_args.kwargs["commit_tx"] is True


def test_table_probe(repo, tx):
    client = create_app(lambda: repo).test_client()
    assert client.get("/health").status_code == 200
    assert "FROM tasks LIMIT 1" in tx.execute.call_args.args[0]
    tx.execute.side_effect = RuntimeError("table missing")
    assert client.get("/health").status_code == 503


def test_audit_and_repair(repo, tx):
    runner = create_app(lambda: repo).test_cli_runner()
    row = repo.create("private")
    tx.execute.return_value = [SimpleNamespace(rows=[dict(row, completed=None)])]
    result = runner.invoke(args=["audit-tasks"])
    assert result.exit_code == 1 and row["id"] in result.output
    assert "private" not in result.output and "completed" in result.output
    with pytest.raises(ValidationError):
        repo.repair(row["id"], {"title": "Still invalid"})
    result = runner.invoke(args=["audit-tasks", "--repair-id", row["id"], "--completed", "false"])
    assert result.exit_code == 0
    assert tx.execute.call_args.args[1]["$completed"] is False
    tx.execute.return_value = [SimpleNamespace(rows=[row])]
    with pytest.raises(ValueError, match="already valid"):
        repo.repair(row["id"], {"title": "Overwrite"})


def test_delete_during_update_does_not_recreate(repo, tx):
    row = repo.create("Before")
    repo.session.reset_mock()

    def retry(operation):
        with pytest.raises(ydb.Aborted):
            operation(repo.session)
        return operation(repo.session)

    repo.pool.retry_operation_sync.side_effect = retry
    tx.execute.side_effect = [
        [SimpleNamespace(rows=[row])], ydb.Aborted("deleted"),
        [SimpleNamespace(rows=[])],
    ]
    assert repo.update(row["id"], title="After") is None
    assert tx.execute.call_count == 3
    tx.rollback.assert_called_once()


def test_invalid_create_is_not_written(repo, tx):
    with pytest.raises(ValidationError):
        repo.create("  ")
    tx.execute.assert_not_called()


def test_committed_task_metrics(repo, tx):
    sample = repo.metrics.registry.get_sample_value
    task = repo.create("private")
    tx.execute.return_value = [SimpleNamespace(rows=[dict(task, completed=True)])]
    repo.update(task["id"], completed=True)
    assert sample("tasks_completed_total") == 0
    assert repo.delete(task["id"])
    tx.execute.return_value = [SimpleNamespace(rows=[])]
    assert not repo.delete("missing")
    tx.execute.side_effect = RuntimeError("write failed")
    with pytest.raises(RuntimeError):
        repo.create("failed")
    assert sample("tasks_created_total") == 1
    assert sample("tasks_deleted_total") == 1
    assert sample("ydb_errors_total", {"operation": "create"}) == 1
    assert sample("ydb_request_duration_seconds_count", {"operation": "create"}) == 2


def test_concurrent_table_creation_verifies_schema(repo, tx):
    repo.session.execute_scheme.side_effect = ydb.AlreadyExists("concurrent create")
    YdbTaskRepository.init(repo)
    assert "CREATE TABLE IF NOT EXISTS" in repo.session.execute_scheme.call_args.args[0]
    assert "FROM tasks LIMIT 1" in tx.execute.call_args.args[0]

    tx.execute.side_effect = ydb.SchemeError("wrong schema")
    with pytest.raises(ydb.SchemeError):
        YdbTaskRepository.init(repo)


def test_concurrent_delete_during_update_retry(repo, tx):
    row = repo.create("Before")

    def retry(operation):
        with pytest.raises(ydb.Aborted):
            operation(repo.session)
        return operation(repo.session)

    repo.pool.retry_operation_sync.side_effect = retry
    tx.execute.side_effect = [
        [SimpleNamespace(rows=[row])], ydb.Aborted("deleted"), [SimpleNamespace(rows=[])]
    ]
    assert repo.update(row["id"], completed=True) is None
    tx.rollback.assert_called_once()
    assert repo.metrics.registry.get_sample_value("tasks_completed_total") == 0
