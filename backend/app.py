import os
import socket
from hashlib import sha256

from flask import Flask, jsonify, request
from werkzeug.exceptions import HTTPException

# PyCharm can launch this file directly instead of using python -m backend.app.
if __name__ == "__main__" and not __package__:
    import sys
    from pathlib import Path

    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from backend.audit import audit_tasks
from backend.config import FRONTEND, ROOT, settings
from backend.metrics import register_metrics
from backend.repositories import register_repository
from backend.repositories.task_repository import YdbTaskRepository
from backend.routes.health import health
from backend.routes.tasks import InvalidTask, tasks


def create_app(repository_factory=None):
    app = Flask(__name__, static_folder=str(FRONTEND), static_url_path="/static")
    app.config.update(settings())

    # All workers on the same VM share an opaque identifier.
    instance_id = sha256(socket.gethostname().encode()).hexdigest()[:12]

    @app.after_request
    def identify_instance(response):
        response.headers["X-Backend-Instance"] = instance_id
        return response

    metrics = register_metrics(app)

    def connect():
        with metrics.observe_ydb("connect"):
            return YdbTaskRepository(app.config["YDB_ENDPOINT"], app.config["YDB_DATABASE"], metrics=metrics)

    register_repository(app, repository_factory or connect)
    app.cli.add_command(audit_tasks)
    app.register_blueprint(tasks)
    app.register_blueprint(health)

    @app.get("/")
    def index():
        html = (FRONTEND / "index.html").read_text(encoding="utf-8")
        return html.replace("__STATIC_BASE_URL__", app.config["STATIC_BASE_URL"])

    @app.errorhandler(HTTPException)
    def http_error(error):
        if not request.path.startswith("/api/"):
            return error
        response = error.get_response()
        body = {"error": error.description}
        if isinstance(error, InvalidTask):
            body["details"] = error.details
        response.data = app.json.dumps(body)
        response.content_type = "application/json"
        return response

    @app.errorhandler(Exception)
    def internal_error(error):
        app.logger.exception("Request failed")
        return jsonify(error="Internal server error"), 500

    return app


if __name__ == "__main__":
    from flask.cli import load_dotenv

    load_dotenv(ROOT / ".env", load_defaults=False)
    create_app().run(host="127.0.0.1", port=int(os.environ.get("PORT", "8080")), load_dotenv=False)
else:
    app = create_app()
