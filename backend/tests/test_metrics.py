import os
import subprocess
import sys
from types import SimpleNamespace

from prometheus_client.parser import text_string_to_metric_families

from backend import gunicorn_conf
from backend.app import create_app


def samples(body, name):
    return [s for family in text_string_to_metric_families(body)
            for s in family.samples if s.name == name]


def test_metrics_are_local_and_do_not_query_storage():
    def unavailable():
        raise AssertionError("scrape accessed storage")

    client = create_app(unavailable).test_client()
    response = client.get("/metrics")
    assert response.status_code == 200
    assert response.mimetype == "text/plain"
    assert not samples(client.get("/metrics").text, "http_requests_total")
    for method in ("GET", "HEAD", "OPTIONS"):
        response = client.open("/metrics", method=method,
                               environ_overrides={"REMOTE_ADDR": "10.20.10.5"},
                               headers={"X-Forwarded-For": "127.0.0.1"})
        assert response.status_code == 404


def test_http_labels_are_bounded_and_registries_are_isolated():
    client = create_app().test_client()
    for task_id in ("private-id", "another-id"):
        assert client.put("/api/tasks/" + task_id, json={"title": ""}).status_code == 400
    client.open("/secret-url", method="CUSTOM")
    body = client.get("/metrics").text
    assert "private-id" not in body and "secret-url" not in body and "CUSTOM" not in body
    counts = samples(body, "http_requests_total")
    assert any(s.labels == {"method": "PUT", "route": "/api/tasks/<task_id>", "status": "400"}
               and s.value == 2 for s in counts)
    assert sum(s.value for s in samples(body, "http_request_duration_seconds_count")) == 3
    assert not samples(create_app().test_client().get("/metrics").text, "http_requests_total")


def test_failed_connection_is_observable():
    app = create_app()
    app.config["YDB_ENDPOINT"] = ""
    client = app.test_client()
    assert client.get("/health").status_code == 503
    body = client.get("/metrics").text
    assert samples(body, "ydb_errors_total")[0].value == 1
    assert samples(body, "http_requests_total")[0].labels["status"] == "503"


def test_shared_worker_counters_and_clean_restart(monkeypatch):
    monkeypatch.setenv("PROMETHEUS_MULTIPROC_DIR", "")
    server = SimpleNamespace()
    worker = """
from backend.app import app
client = app.test_client()
client.get("/")
print(client.get("/metrics").text)
"""
    for expected in ((1, 2), (1,)):
        gunicorn_conf.on_starting(server)
        try:
            for count in expected:
                body = subprocess.check_output([sys.executable, "-c", worker], text=True, timeout=30)
                counters = samples(body, "http_requests_total")
                assert len(counters) == 1 and counters[0].value == count
        finally:
            gunicorn_conf.on_exit(server)
        assert not os.path.exists(server.metrics_dir)
