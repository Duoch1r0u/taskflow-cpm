"""Acceptance tests for AC-1: DAG validation, cycle detection, and atomic rollback."""

import pytest

from taskflow.engine import validate_dag
from taskflow.models import ConflictError, CycleDetectedError, NotFoundError, TaskInput, TaskPatch
from taskflow.service import ProjectService
from taskflow.storage import SQLiteRepository


def test_self_loop_rejected() -> None:
    tasks = [TaskInput(id="A", title="Self", duration_days=2, dependencies=["A"])]
    with pytest.raises(CycleDetectedError) as exc_info:
        validate_dag(tasks)
    assert exc_info.value.cycle == ["A", "A"]


def test_two_node_cycle_rejected() -> None:
    tasks = [
        TaskInput(id="A", title="Task A", duration_days=2, dependencies=["B"]),
        TaskInput(id="B", title="Task B", duration_days=3, dependencies=["A"]),
    ]
    with pytest.raises(CycleDetectedError) as exc_info:
        validate_dag(tasks)
    assert len(exc_info.value.cycle) >= 3
    assert exc_info.value.cycle[0] == exc_info.value.cycle[-1]


def test_deep_cycle_with_prefix_chain_rejected() -> None:
    tasks = [
        TaskInput(id="ROOT", title="Root", duration_days=1),
        TaskInput(id="A", title="A", duration_days=2, dependencies=["ROOT", "C"]),
        TaskInput(id="B", title="B", duration_days=2, dependencies=["A"]),
        TaskInput(id="C", title="C", duration_days=2, dependencies=["B"]),
    ]
    with pytest.raises(CycleDetectedError) as exc_info:
        validate_dag(tasks)
    cycle = exc_info.value.cycle
    assert cycle[0] == cycle[-1]
    assert set(cycle) == {"A", "B", "C"}


def test_unknown_dependency_rejected() -> None:
    tasks = [TaskInput(id="T1", title="Task 1", duration_days=2, dependencies=["MISSING"])]
    with pytest.raises(NotFoundError):
        validate_dag(tasks)


def test_duplicate_task_id_rejected() -> None:
    tasks = [
        TaskInput(id="T1", title="First", duration_days=1),
        TaskInput(id="T1", title="Second", duration_days=2),
    ]
    with pytest.raises(ConflictError):
        validate_dag(tasks)


def test_service_atomic_rollback_on_cycle(tmp_path) -> None:
    service = ProjectService(SQLiteRepository(tmp_path / "test.db"))
    service.create_project("demo")
    service.add_task("demo", TaskInput(id="A", title="A", duration_days=2))
    service.add_task("demo", TaskInput(id="B", title="B", duration_days=3, dependencies=["A"]))

    # Attempting to make A depend on B must fail and leave A unmodified.
    with pytest.raises(CycleDetectedError):
        service.update_task("demo", "A", TaskPatch(dependencies=["B"]))

    sched = service.get_schedule("demo")
    assert sched.makespan == 5
    a_task = next(t for t in sched.tasks if t.id == "A")
    assert a_task.dependencies == []
