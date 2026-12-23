import pytest
from pydantic import ValidationError

from backend.schemas.task import TaskCreate, TaskUpdate


@pytest.mark.parametrize("schema", [TaskCreate, TaskUpdate])
@pytest.mark.parametrize("title", ["", "  ", "a" * 201, None, False, 12])
def test_invalid_title(schema, title):
    with pytest.raises(ValidationError):
        schema(title=title)


@pytest.mark.parametrize("schema", [TaskCreate, TaskUpdate])
def test_title_boundary_and_extra_fields(schema):
    assert schema(title=" " + "a" * 200).title == "a" * 200
    with pytest.raises(ValidationError):
        schema(title="Task", extra_field=True)


@pytest.mark.parametrize("value", [None, 0, 1, "true", [], {}])
def test_strict_status(value):
    with pytest.raises(ValidationError):
        TaskUpdate(title="Task", completed=value)
