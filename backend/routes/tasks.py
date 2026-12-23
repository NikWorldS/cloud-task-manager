from flask import Blueprint, abort, jsonify, request
from pydantic import ValidationError
from werkzeug.exceptions import BadRequest

from backend.repositories import get_repository
from backend.schemas.task import TaskCreate, TaskResponse, TaskUpdate

tasks = Blueprint("tasks", __name__, url_prefix="/api/tasks")


class InvalidTask(BadRequest):
    def __init__(self, error):
        super().__init__("Validation failed")
        self.details = error.errors(include_url=False, include_input=False, include_context=False)


def parse_body(schema):
    try:
        return schema.model_validate(request.get_json())
    except ValidationError as exc:
        raise InvalidTask(exc) from exc


def serialize(task):
    return TaskResponse.model_validate(task).model_dump(mode="json")


@tasks.get("")
def list_tasks():
    return jsonify([serialize(task) for task in get_repository().list()])


@tasks.post("")
def create_task():
    data = parse_body(TaskCreate)
    return jsonify(serialize(get_repository().create(data.title))), 201


@tasks.put("/<task_id>")
def update_task(task_id):
    data = parse_body(TaskUpdate)
    task = get_repository().update(task_id, **data.model_dump(exclude_unset=True))
    if task is None:
        abort(404, description="task not found")
    return jsonify(serialize(task))


@tasks.delete("/<task_id>")
def delete_task(task_id):
    if not get_repository().delete(task_id):
        abort(404, description="task not found")
    return "", 204
