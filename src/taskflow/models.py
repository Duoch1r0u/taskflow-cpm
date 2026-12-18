"""Domain models, input validation, and structured exceptions for TaskFlow-CPM."""

from __future__ import annotations

import math
import re
from typing import Optional

from pydantic import BaseModel, ConfigDict, Field, field_validator

TASK_ID_PATTERN = re.compile(r"^[A-Za-z0-9_-]{1,32}$")
PROJECT_NAME_PATTERN = re.compile(r"^[A-Za-z0-9_.\-\u4e00-\u9fff ]{1,64}$")


class TaskFlowError(Exception):
    """Base domain error carrying a machine-readable error code."""

    def __init__(self, message: str, *, code: str = "TASKFLOW_ERROR", status_code: int = 400) -> None:
        super().__init__(message)
        self.message = message
        self.code = code
        self.status_code = status_code


class ValidationError(TaskFlowError):
    """Raised when user input violates field constraints."""

    def __init__(self, message: str, *, code: str = "VALIDATION_ERROR") -> None:
        super().__init__(message, code=code, status_code=400)


class NotFoundError(TaskFlowError):
    """Raised when a referenced project, task, or dependency does not exist."""

    def __init__(self, message: str, *, code: str = "NOT_FOUND") -> None:
        super().__init__(message, code=code, status_code=404)


class ConflictError(TaskFlowError):
    """Raised when creating an already existing resource."""

    def __init__(self, message: str, *, code: str = "CONFLICT") -> None:
        super().__init__(message, code=code, status_code=409)


class CycleDetectedError(TaskFlowError):
    """Raised when task dependencies form a directed cycle."""

    def __init__(self, cycle: list[str]) -> None:
        self.cycle = cycle
        cycle_str = " -> ".join(cycle)
        super().__init__(
            f"Dependency cycle detected: {cycle_str}",
            code="CYCLE_DETECTED",
            status_code=422,
        )


def _validate_non_empty_text(value: str, field_name: str, max_len: int) -> str:
    cleaned = value.strip()
    if not cleaned:
        raise ValueError(f"{field_name} must not be empty")
    if len(cleaned) > max_len:
        raise ValueError(f"{field_name} exceeds maximum length of {max_len}")
    return cleaned


def _validate_finite_hours(value: float, field_name: str, max_hours: float = 24.0) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError(f"{field_name} must be a number")
    num = float(value)
    if not math.isfinite(num):
        raise ValueError(f"{field_name} must be finite")
    if num <= 0 or num > max_hours:
        raise ValueError(f"{field_name} must be in (0, {max_hours}]")
    return round(num, 2)


class TaskInput(BaseModel):
    """Input specification for creating or storing a project task."""

    model_config = ConfigDict(extra="forbid")

    id: str
    title: str
    duration_days: int
    assignee: str = "unassigned"
    daily_hours: float = 4.0
    dependencies: list[str] = Field(default_factory=list)

    @field_validator("id")
    @classmethod
    def check_id(cls, v: str) -> str:
        cleaned = v.strip()
        if not TASK_ID_PATTERN.match(cleaned):
            raise ValueError("id must be 1-32 chars matching [A-Za-z0-9_-]")
        return cleaned

    @field_validator("title")
    @classmethod
    def check_title(cls, v: str) -> str:
        return _validate_non_empty_text(v, "title", 120)

    @field_validator("duration_days", mode="before")
    @classmethod
    def check_duration(cls, v: object) -> int:
        if isinstance(v, bool) or not isinstance(v, int):
            raise ValueError("duration_days must be a positive integer")
        if v < 1 or v > 3650:
            raise ValueError("duration_days must be between 1 and 3650")
        return v

    @field_validator("assignee")
    @classmethod
    def check_assignee(cls, v: str) -> str:
        return _validate_non_empty_text(v, "assignee", 64)

    @field_validator("daily_hours", mode="before")
    @classmethod
    def check_daily_hours(cls, v: object) -> float:
        return _validate_finite_hours(v, "daily_hours", 24.0)  # type: ignore[arg-type]

    @field_validator("dependencies")
    @classmethod
    def check_dependencies(cls, v: list[str]) -> list[str]:
        seen: set[str] = set()
        deduped: list[str] = []
        for raw in v:
            dep = raw.strip()
            if not TASK_ID_PATTERN.match(dep):
                raise ValueError(f"invalid dependency id: {raw!r}")
            if dep not in seen:
                seen.add(dep)
                deduped.append(dep)
        return deduped


class TaskPatch(BaseModel):
    """Partial update payload for modifying an existing task."""

    model_config = ConfigDict(extra="forbid")

    title: Optional[str] = None
    duration_days: Optional[int] = None
    assignee: Optional[str] = None
    daily_hours: Optional[float] = None
    dependencies: Optional[list[str]] = None

    @field_validator("title")
    @classmethod
    def check_title(cls, v: Optional[str]) -> Optional[str]:
        if v is None:
            return None
        return _validate_non_empty_text(v, "title", 120)

    @field_validator("duration_days", mode="before")
    @classmethod
    def check_duration(cls, v: object) -> Optional[int]:
        if v is None:
            return None
        if isinstance(v, bool) or not isinstance(v, int):
            raise ValueError("duration_days must be a positive integer")
        if v < 1 or v > 3650:
            raise ValueError("duration_days must be between 1 and 3650")
        return v

    @field_validator("assignee")
    @classmethod
    def check_assignee(cls, v: Optional[str]) -> Optional[str]:
        if v is None:
            return None
        return _validate_non_empty_text(v, "assignee", 64)

    @field_validator("daily_hours", mode="before")
    @classmethod
    def check_daily_hours(cls, v: object) -> Optional[float]:
        if v is None:
            return None
        return _validate_finite_hours(v, "daily_hours", 24.0)  # type: ignore[arg-type]

    @field_validator("dependencies")
    @classmethod
    def check_dependencies(cls, v: Optional[list[str]]) -> Optional[list[str]]:
        if v is None:
            return None
        return TaskInput.check_dependencies(v)


class TaskSchedule(BaseModel):
    """Computed CPM timing values for a single task."""

    id: str
    title: str
    duration_days: int
    assignee: str
    daily_hours: float
    dependencies: list[str]
    es: int
    ef: int
    ls: int
    lf: int
    slack: int
    is_critical: bool


class DayConflict(BaseModel):
    """Assignee workload overload detected on a specific workday."""

    assignee: str
    day: int
    total_hours: float
    capacity_hours: float
    excess_hours: float
    task_ids: list[str]


class ProjectSpec(BaseModel):
    """Portable JSON specification for importing and exporting a project."""

    model_config = ConfigDict(extra="forbid")

    project_name: str
    daily_capacity_hours: float = 8.0
    tasks: list[TaskInput] = Field(default_factory=list)

    @field_validator("project_name")
    @classmethod
    def check_project_name(cls, v: str) -> str:
        cleaned = _validate_non_empty_text(v, "project_name", 64)
        if not PROJECT_NAME_PATTERN.match(cleaned):
            raise ValueError("project_name contains unsupported characters")
        return cleaned

    @field_validator("daily_capacity_hours", mode="before")
    @classmethod
    def check_capacity(cls, v: object) -> float:
        return _validate_finite_hours(v, "daily_capacity_hours", 24.0)  # type: ignore[arg-type]


class ScheduleResult(BaseModel):
    """Complete scheduling output including CPM timings, critical paths, and conflicts."""

    project_name: str
    daily_capacity_hours: float
    makespan: int
    tasks: list[TaskSchedule]
    critical_tasks: list[str]
    critical_paths: list[list[str]]
    topological_order: list[str]
    conflicts: list[DayConflict]


class ProjectInfo(BaseModel):
    """Metadata summary of a stored project."""

    name: str
    daily_capacity_hours: float
    task_count: int
    created_at: str
