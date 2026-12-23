"""Give each Gunicorn master a fresh metrics directory before workers import Flask."""
import os
import shutil
import tempfile


def on_starting(server):
    server.metrics_dir = tempfile.mkdtemp(prefix="task-manager-metrics-")
    os.environ["PROMETHEUS_MULTIPROC_DIR"] = server.metrics_dir


def on_exit(server):
    shutil.rmtree(server.metrics_dir, ignore_errors=True)
