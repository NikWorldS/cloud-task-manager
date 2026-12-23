"""Audit existing tasks without displaying titles or changing data by default."""

import click
from flask.cli import with_appcontext
from pydantic import ValidationError

from backend.repositories import get_repository
from backend.schemas.task import TaskResponse


@click.command("audit-tasks")
@click.option("--repair-id")
@click.option("--title")
@click.option("--completed", type=bool)
@click.option("--created-at")
@with_appcontext
def audit_tasks(repair_id, title, completed, created_at):
    """List invalid records or repair one using explicitly supplied values."""
    values = {"title": title, "completed": completed, "created_at": created_at}
    changes = {k: v for k, v in values.items() if v is not None}
    if changes and not repair_id:
        raise click.UsageError("Supply --repair-id to apply changes")
    repo = get_repository()
    if repair_id:
        try:
            result = repo.repair(repair_id, changes)
        except ValidationError as exc:
            raise click.ClickException("Correct all invalid fields before writing") from exc
        except ValueError as exc:
            raise click.ClickException(str(exc)) from exc
        if result is None:
            raise click.ClickException("Task not found")
        click.echo("Repaired one task")
        return

    errors = 0
    for row in repo.list():
        try:
            TaskResponse.model_validate(row)
        except ValidationError as exc:
            fields = ", ".join(str(e["loc"][0]) for e in exc.errors())
            click.echo(f"Task {row.get('id')!r} has invalid fields: {fields}")
            errors += 1
    if errors:
        raise click.ClickException(f"Invalid tasks: {errors}")
    click.echo("All tasks are valid")
