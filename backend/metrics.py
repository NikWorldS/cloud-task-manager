import os
from contextlib import contextmanager
from time import perf_counter

from flask import Response, abort, g, request
from prometheus_client import (
    CONTENT_TYPE_LATEST, CollectorRegistry, Counter, Histogram, generate_latest, multiprocess,
)


class Metrics:
    def __init__(self):
        self.registry = CollectorRegistry()
        self.requests = Counter(
            "http_requests_total", "HTTP responses by route and status.",
            ["method", "route", "status"], registry=self.registry,
        )
        self.latency = Histogram(
            "http_request_duration_seconds", "Time until Flask returns a response.",
            ["method", "route"], registry=self.registry,
        )
        self.ydb_requests = Counter(
            "ydb_requests_total", "Logical YDB operations including failures.",
            ["operation"], registry=self.registry,
        )
        self.ydb_errors = Counter(
            "ydb_errors_total", "Failed logical YDB operations.",
            ["operation"], registry=self.registry,
        )
        self.ydb_latency = Histogram(
            "ydb_request_duration_seconds", "YDB latency including retries.",
            ["operation"], registry=self.registry,
        )
        self.created = Counter("tasks_created_total", "Tasks created.", registry=self.registry)
        self.completed = Counter("tasks_completed_total", "Transitions to completed.", registry=self.registry)
        self.deleted = Counter("tasks_deleted_total", "Tasks deleted.", registry=self.registry)

    @contextmanager
    def observe_ydb(self, operation):
        self.ydb_requests.labels(operation).inc()
        with self.ydb_latency.labels(operation).time(), self.ydb_errors.labels(operation).count_exceptions():
            yield

    def render(self):
        registry = self.registry
        if "PROMETHEUS_MULTIPROC_DIR" in os.environ:
            registry = CollectorRegistry()
            multiprocess.MultiProcessCollector(registry)
        return generate_latest(registry)


def register_metrics(app):
    metrics = Metrics()
    app.extensions["metrics"] = metrics

    @app.before_request
    def start_timer():
        g.request_started = perf_counter()
        # Trust only the socket peer, never forwarding headers from clients.
        if request.endpoint == "prometheus_metrics" and request.remote_addr not in {"127.0.0.1", "::1"}:
            abort(404)

    @app.after_request
    def record_response(response):
        if request.endpoint != "prometheus_metrics":
            route = request.url_rule.rule if request.url_rule else "unmatched"
            method = request.method
            if method not in {"GET", "POST", "PUT", "DELETE", "PATCH", "HEAD", "OPTIONS"}:
                method = "OTHER"
            metrics.requests.labels(method, route, str(response.status_code)).inc()
            metrics.latency.labels(method, route).observe(perf_counter() - g.request_started)
        return response

    @app.get("/metrics")
    def prometheus_metrics():
        return Response(metrics.render(), content_type=CONTENT_TYPE_LATEST)

    return metrics
