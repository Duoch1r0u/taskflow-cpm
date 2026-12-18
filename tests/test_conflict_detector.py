"""Tests for AC-5: Assignee daily workload conflict detection."""

from taskflow.conflict import detect_conflicts
from taskflow.engine import solve_cpm
from taskflow.models import TaskInput


def test_exact_capacity_produces_no_conflict() -> None:
    tasks = [
        TaskInput(id="T1", title="A", duration_days=3, assignee="alice", daily_hours=5.33),
        TaskInput(id="T2", title="B", duration_days=3, assignee="alice", daily_hours=2.67),
    ]
    _, schedules, _, _ = solve_cpm(tasks)
    assert detect_conflicts(schedules, daily_capacity_hours=8.0) == []


def test_parallel_overload_detected_with_exact_excess() -> None:
    tasks = [
        TaskInput(id="T1", title="A", duration_days=2, assignee="alice", daily_hours=6.0),
        TaskInput(id="T2", title="B", duration_days=3, assignee="alice", daily_hours=4.0),
        TaskInput(id="T3", title="C", duration_days=2, assignee="bob", daily_hours=7.5),
    ]
    _, schedules, _, _ = solve_cpm(tasks)
    conflicts = detect_conflicts(schedules, daily_capacity_hours=8.0)
    assert len(conflicts) == 2
    assert [(c.day, c.assignee, c.total_hours, c.excess_hours, c.task_ids) for c in conflicts] == [
        (0, "alice", 10.0, 2.0, ["T1", "T2"]),
        (1, "alice", 10.0, 2.0, ["T1", "T2"]),
    ]


def test_sequential_tasks_for_same_assignee_have_no_conflict() -> None:
    tasks = [
        TaskInput(id="T1", title="A", duration_days=2, assignee="alice", daily_hours=6.0),
        TaskInput(id="T2", title="B", duration_days=2, assignee="alice", daily_hours=6.0, dependencies=["T1"]),
    ]
    _, schedules, _, _ = solve_cpm(tasks)
    assert detect_conflicts(schedules, daily_capacity_hours=8.0) == []
