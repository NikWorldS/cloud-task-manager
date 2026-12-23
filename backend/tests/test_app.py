import pytest

import ydb

from backend.app import create_app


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
def memory():
    return MemoryRepository()


@pytest.fixture
def client(memory, monkeypatch):
    monkeypatch.delenv("STATIC_BASE_URL", raising=False)
    app = create_app(lambda: memory)
    app.config.update(TESTING=True)
    with app.test_client() as test_client:
        yield test_client


def test_health(client):
    response = client.get("/health")
    assert response.status_code == 200
    assert response.get_json() == {"status": "ok", "database": "ready"}


def test_root_replaces_static_base(monkeypatch):
    monkeypatch.setenv("STATIC_BASE_URL", "https://assets.example")
    with create_app().test_client() as test_client:
        response = test_client.get("/")
    assert response.status_code == 200
    assert "https://assets.example/css/app.css" in response.get_data(as_text=True)
    assert "__STATIC_BASE_URL__" not in response.get_data(as_text=True)


def test_degraded_health_without_database(client, memory):
    memory.ready = False
    response = client.get("/health")
    assert response.status_code == 503
    assert response.get_json() == {"status": "degraded", "database": "unavailable"}


def test_repeated_health_reuses_initialized_repository():
    class TrackingRepository(MemoryRepository):
        init_calls = 0
        check_calls = 0

        def init(self):
            type(self).init_calls += 1

        def check(self):
            type(self).check_calls += 1
            return True

    with create_app(TrackingRepository).test_client() as test_client:
        first = test_client.get("/health")
        second = test_client.get("/health")

    assert first.status_code == 200
    assert second.status_code == 200
    assert TrackingRepository.init_calls == 1
    assert TrackingRepository.check_calls == 2


def test_failed_initialization_retries_and_closes_candidate():
    class FailingRepository(MemoryRepository):
        attempts = 0
        stopped = 0

        def __init__(self):
            super().__init__()
            type(self).attempts += 1

        def init(self):
            raise RuntimeError("YDB unavailable")

        def close(self):
            type(self).stopped += 1

    with create_app(FailingRepository).test_client() as test_client:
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


def test_local_frontend(client):
    html = client.get("/").get_data(as_text=True)
    for path in (
        "/static/css/app.css",
        "/static/js/api.js",
        "/static/js/tasks.js",
        "/static/js/app.js",
        "/static/images/cloud.svg",
    ):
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
    credentials = ydb.credentials_from_env_variables()
    assert isinstance(credentials, MetadataUrlCredentials)


@pytest.mark.parametrize("method,path", [("POST", "/api/tasks"), ("PUT", "/api/tasks/id")])
@pytest.mark.parametrize("body", ["[1]", "true", "null", "{}", "{", '{"title":null}', '{"x":1}'])
def test_bad_input_does_not_connect_to_storage(method, path, body):
    def unexpected_connection():
        pytest.fail("Unexpected database access")

    with create_app(unexpected_connection).test_client() as client:
        response = client.open(path, method=method, data=body, content_type="application/json")
    assert response.status_code == 400
    assert response.get_json()["error"]


def test_api_errors(client):
    assert client.post("/api/tasks", data="hi").status_code == 415
    response = client.patch("/api/tasks")
    assert response.status_code == 405
    assert "POST" in response.headers["Allow"]
    assert response.is_json
    response = client.post("/api/tasks", json={"title": " "})
    assert response.json["details"][0]["loc"] == ["title"]
    assert "input" not in response.json["details"][0]


def test_invalid_storage_response_is_server_error(client, memory):
    memory.tasks["1"] = {"title": "private"}
    response = client.get("/api/tasks")
    assert response.status_code == 500
    assert response.json == {"error": "Internal server error"}


def test_partial_update(client):
    task = client.post("/api/tasks", json={"title": "  Start "}).json
    assert task["title"] == "Start"
    path = f"/api/tasks/{task['id']}"
    assert client.put(path, json={"completed": True}).json["title"] == "Start"
    assert client.put(path, json={"title": "End"}).json["completed"] is True
    assert client.put(path, json={"completed": False}).json["completed"] is False


def test_unavailable_storage():
    def unavailable():
        raise RuntimeError("private database details")

    with create_app(unavailable).test_client() as client:
        response = client.get("/api/tasks")
    assert response.status_code == 503
    assert response.json == {"error": "Task storage unavailable"}


def test_liveness_does_not_initialize_storage():
    calls = []

    def unavailable():
        calls.append(1)
        raise RuntimeError("YDB offline")

    client = create_app(unavailable).test_client()
    assert client.get("/live").status_code == 200
    assert not calls
    assert client.get("/health").status_code == 503
    assert client.get("/live").status_code == 200
    assert calls == [1]


def test_instance_header_identifies_host(monkeypatch, memory):
    def probe(host):
        monkeypatch.setattr("socket.gethostname", lambda: host)
        client = create_app(lambda: memory).test_client()
        instance = client.get("/health").headers["X-Backend-Instance"]
        assert instance == client.get("/api/tasks").headers["X-Backend-Instance"]
        assert host not in instance
        return instance

    assert probe("backend-a") == probe("backend-a") != probe("backend-b")
