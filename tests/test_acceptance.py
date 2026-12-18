"""Acceptance tests for AC-4: Benchmark datasets verified against hand-computed reference answers."""

import json
from pathlib import Path

from taskflow.models import ProjectSpec, TaskInput
from taskflow.service import ProjectService
from taskflow.storage import SQLiteRepository

EXAMPLES_DIR = Path(__file__).resolve().parent.parent / "examples"


def test_diamond_benchmark_matches_reference(tmp_path) -> None:
    spec = ProjectSpec.model_validate(
        json.loads((EXAMPLES_DIR / "diamond_benchmark.json").read_text(encoding="utf-8"))
    )
    service = ProjectService(SQLiteRepository(tmp_path / "bench.db"))
    result = service.import_spec(spec)

    assert result.makespan == 13
    assert result.critical_paths == [["A", "D", "E", "F"]]
    assert result.critical_tasks == ["A", "D", "E", "F"]

    expected_timings = {
        "A": (0, 3, 0, 3, 0),
        "B": (3, 7, 4, 8, 1),
        "C": (3, 5, 6, 8, 3),
        "D": (3, 8, 3, 8, 0),
        "E": (8, 11, 8, 11, 0),
        "F": (11, 13, 11, 13, 0),
    }
    for sched in result.tasks:
        assert (sched.es, sched.ef, sched.ls, sched.lf, sched.slack) == expected_timings[sched.id]

    assert [(c.day, c.assignee, c.total_hours, c.task_ids) for c in result.conflicts] == [
        (3, "u2", 10.0, ["B", "D"]),
        (4, "u2", 10.0, ["B", "D"]),
        (5, "u2", 10.0, ["B", "D"]),
        (6, "u2", 10.0, ["B", "D"]),
    ]


def test_software_release_benchmark_matches_reference(tmp_path) -> None:
    spec = ProjectSpec.model_validate(
        json.loads((EXAMPLES_DIR / "software_release.json").read_text(encoding="utf-8"))
    )
    service = ProjectService(SQLiteRepository(tmp_path / "bench2.db"))
    result = service.import_spec(spec)

    assert result.makespan == 14
    assert result.critical_paths == [["T1", "T2", "T3", "T5", "T7", "T8"]]
    assert result.critical_tasks == ["T1", "T2", "T3", "T5", "T7", "T8"]

    t4 = next(t for t in result.tasks if t.id == "T4")
    t6 = next(t for t in result.tasks if t.id == "T6")
    assert (t4.es, t4.ef, t4.ls, t4.lf, t4.slack) == (4, 7, 5, 8, 1)
    assert (t6.es, t6.ef, t6.ls, t6.lf, t6.slack) == (7, 9, 8, 10, 1)

    assert [(c.day, c.assignee, c.total_hours) for c in result.conflicts] == [
        (4, "alice", 10.0),
        (5, "alice", 10.0),
        (6, "alice", 10.0),
        (8, "carol", 9.0),
    ]


def test_disconnected_components_benchmark(tmp_path) -> None:
    spec = ProjectSpec(
        project_name="multi-track",
        daily_capacity_hours=8.0,
        tasks=[
            TaskInput(id="W1", title="Track 1 Step 1", duration_days=3),
            TaskInput(id="W2", title="Track 1 Step 2", duration_days=4, dependencies=["W1"]),
            TaskInput(id="M1", title="Track 2 Step 1", duration_days=5),
        ],
    )
    service = ProjectService(SQLiteRepository(tmp_path / "multi.db"))
    result = service.import_spec(spec)

    assert result.makespan == 7
    assert result.critical_paths == [["W1", "W2"]]
    m1 = next(t for t in result.tasks if t.id == "M1")
    assert (m1.es, m1.ef, m1.ls, m1.lf, m1.slack, m1.is_critical) == (0, 5, 2, 7, 2, False)
