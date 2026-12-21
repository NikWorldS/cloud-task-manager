from typing import Annotated

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, StrictBool, StringConstraints, model_validator

Title = Annotated[str, Field(min_length=1, max_length=200)]


class TaskInput(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True, strict=True)


class TaskCreate(TaskInput):
    title: Title


class TaskUpdate(TaskInput):
    title: Title | None = None
    completed: StrictBool | None = None

    @model_validator(mode="after")
    def validate_changes(self):
        if not self.model_fields_set:
            raise ValueError("Provide at least one field")
        if any(getattr(self, key) is None for key in self.model_fields_set):
            raise ValueError("Task fields cannot be null")
        return self


class TaskResponse(BaseModel):
    id: str = Field(min_length=1)
    title: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)]
    completed: StrictBool
    created_at: AwareDatetime
    updated_at: AwareDatetime
