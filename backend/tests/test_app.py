import pytest

from backend import app as app_module


class MemoryRepository:
    def __init__(self):
        self.tasks = {}
        self.next_id = 1
        self.ready = True

    def init(self):
        return None

    def check(self):
        return self.ready

    def list(self):
        return list(self.tasks.values())

    def create(self, title):
        task = {
            "id": str(self.next_id),
            "title": title,
            "completed": False,
            "created_at": "2026-01-01T00:00:00+00:00",
            "updated_at": "2026-01-01T00:00:00+00:00",
        }
        self.next_id += 1
        self.tasks[task["id"]] = task
        return task

    def update(self, task_id, title=None, completed=None):
        task = self.tasks.get(task_id)
        if not task:
            return None
        if title is not None:
            task["title"] = title
        if completed is not None:
            task["completed"] = completed
        return task

    def delete(self, task_id):
        return self.tasks.pop(task_id, None) is not None


@pytest.fixture
def client(monkeypatch):
    memory = MemoryRepository()
    app_module.repository = memory
    app_module.repository_initialization_error = None
    app_module.app.config.update(TESTING=True)
    with app_module.app.test_client() as test_client:
        yield test_client


def test_health(client):
    response = client.get("/health")
    assert response.status_code == 200
    assert response.get_json() == {"status": "ok", "database": "ready"}


def test_root_replaces_static_base(monkeypatch):
    monkeypatch.setenv("STATIC_BASE_URL", "https://assets.example")
    app_module.app.config.update(TESTING=True)
    with app_module.app.test_client() as test_client:
        response = test_client.get("/")
    assert response.status_code == 200
    assert "https://assets.example/css/app.css" in response.get_data(as_text=True)
    assert "__STATIC_BASE_URL__" not in response.get_data(as_text=True)


def test_degraded_health_without_database(client):
    app_module.repository.ready = False
    response = client.get("/health")
    assert response.status_code == 503
    assert response.get_json() == {"status": "degraded", "database": "unavailable"}


def test_repeated_health_reuses_initialized_repository(monkeypatch):
    app_module.repository = None
    app_module.repository_initialization_error = None

    class TrackingRepository(MemoryRepository):
        init_calls = 0
        check_calls = 0

        def init(self):
            type(self).init_calls += 1

        def check(self):
            type(self).check_calls += 1
            return True

    monkeypatch.setattr(app_module, "YdbTaskRepository", TrackingRepository)
    app_module.app.config.update(TESTING=True)

    with app_module.app.test_client() as test_client:
        first = test_client.get("/health")
        second = test_client.get("/health")

    assert first.status_code == 200
    assert second.status_code == 200
    assert TrackingRepository.init_calls == 1
    assert TrackingRepository.check_calls == 2


def test_failed_initialization_retries_and_closes_candidate(monkeypatch):
    app_module.repository = None
    app_module.repository_initialization_error = None

    class FailingRepository(MemoryRepository):
        attempts = 0
        stopped = 0

        def __init__(self):
            super().__init__()
            self.driver = self
            type(self).attempts += 1

        def init(self):
            raise RuntimeError("YDB unavailable")

        def stop(self):
            type(self).stopped += 1

    monkeypatch.setattr(app_module, "YdbTaskRepository", FailingRepository)
    app_module.app.config.update(TESTING=True)

    with app_module.app.test_client() as test_client:
        first = test_client.get("/health")
        second = test_client.get("/health")

    assert first.status_code == 503
    assert second.status_code == 503
    assert FailingRepository.attempts == 2
    assert FailingRepository.stopped == 2


def test_create_list_update_delete(client):
    created = client.post("/api/tasks", json={"title": "Deploy app"})
    assert created.status_code == 201
    task = created.get_json()
    assert task["completed"] is False

    listing = client.get("/api/tasks")
    assert listing.status_code == 200
    assert listing.get_json()[0]["title"] == "Deploy app"

    updated = client.put(f"/api/tasks/{task['id']}", json={"completed": True})
    assert updated.status_code == 200
    assert updated.get_json()["completed"] is True

    deleted = client.delete(f"/api/tasks/{task['id']}")
    assert deleted.status_code == 204
    assert client.get("/api/tasks").get_json() == []


@pytest.mark.parametrize(
    ("payload", "status"),
    [
        ({}, 400),
        ({"title": "   "}, 400),
        ({"title": 42}, 400),
    ],
)
def test_create_validation(client, payload, status):
    assert client.post("/api/tasks", json=payload).status_code == status


def test_update_and_delete_missing_task(client):
    assert client.put("/api/tasks/missing", json={"completed": True}).status_code == 404
    assert client.delete("/api/tasks/missing").status_code == 404


@pytest.mark.parametrize(
    "payload",
    [
        {"title": ""},
        {"title": "   "},
        {"completed": "yes"},
    ],
)
def test_update_validation(client, payload):
    created = client.post("/api/tasks", json={"title": "Valid task"})
    task_id = created.get_json()["id"]
    assert client.put(f"/api/tasks/{task_id}", json=payload).status_code == 400


def test_local_frontend(client, monkeypatch):
    monkeypatch.delenv("STATIC_BASE_URL", raising=False)
    html = client.get("/").get_data(as_text=True)
    for path in ("/static/css/app.css", "/static/js/app.js", "/static/images/cloud.svg"):
        assert path in html
        with client.get(path) as response:
            assert response.status_code == 200
            assert response.data


def test_vm_metadata_credentials(monkeypatch):
    from ydb.iam import MetadataUrlCredentials

    monkeypatch.delenv("YDB_SERVICE_ACCOUNT_KEY_FILE_CREDENTIALS", raising=False)
    monkeypatch.delenv("YDB_ANONYMOUS_CREDENTIALS", raising=False)
    monkeypatch.setenv("YDB_METADATA_CREDENTIALS", "1")
    # Exercise SDK initialization without contacting the VM metadata service.
    monkeypatch.setattr(MetadataUrlCredentials, "_refresh", lambda self: None)
    credentials = app_module.ydb.credentials_from_env_variables()
    assert isinstance(credentials, MetadataUrlCredentials)
