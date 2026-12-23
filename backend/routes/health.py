from flask import Blueprint, current_app, jsonify

from backend.repositories import get_repository

health = Blueprint("health", __name__)


@health.get("/live")
def check_liveness():
    return jsonify(status="ok")


@health.get("/health")
def check_health():
    try:
        if get_repository().check():
            return jsonify(status="ok", database="ready")
    except Exception:
        current_app.logger.exception("Database health check failed")
    return jsonify(status="degraded", database="unavailable"), 503
