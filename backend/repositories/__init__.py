from threading import Lock

from flask import current_app
from werkzeug.exceptions import ServiceUnavailable


def register_repository(app, factory):
    """Initialize one repository per app on first use, retrying after failure."""
    lock = Lock()

    def resolve():
        with lock:
            if "task_repository" not in app.extensions:
                candidate = factory()
                try:
                    candidate.init()
                except Exception:
                    candidate.close()
                    raise
                app.extensions["task_repository"] = candidate
            return app.extensions["task_repository"]

    app.extensions["resolve_task_repository"] = resolve


def get_repository():
    try:
        return current_app.extensions["resolve_task_repository"]()
    except Exception as exc:
        current_app.logger.exception("Task repository unavailable")
        raise ServiceUnavailable("Task storage unavailable") from exc
