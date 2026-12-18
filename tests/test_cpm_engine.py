"""Tests for AC-2 & AC-3: CPM mathematical invariants, tight edges, and mutation recomputation."""

import random

from taskflow.engine import solve_cpm
from taskflow.models import TaskInput, TaskPatch
from taskflow.service import ProjectService
from taskflow.storage import SQLiteRepository


def test_empty_and_single_task() -> None:
    makespan, schedules, paths, topo = solve_cpm([])
    assert makespan == 0
    assert schedules == []
    assert paths == []
    assert topo == []

    makespan, schedules, paths, topo = solve_cpm(
        [TaskInput(id="T1", title="Solo", duration_days=4)]
    )
    assert makespan == 4
    assert schedules[0].es == 0
    assert schedules[0].ef == 4
    assert schedules[0].ls == 0
    assert schedules[0].lf == 4
    assert schedules[0].slack == 0
    assert schedules[0].is_critical is True
    assert paths == [["T1"]]


def test_critical_edge_must_be_tight() -> None:
    """Two critical tasks connected by an edge where EF[u] < ES[v] must NOT form a critical path edge."""
    # Critical path 1: S1 (5d) -> E1 (5d), makespan=10
    # Critical path 2: S2 (2d) -> E2 (8d), makespan=10
    # Edge S2 -> E1 has EF[S2]=2 < ES[E1]=5 (not tight!).
    tasks = [
        TaskInput(id="S1", title="S1", duration_days=5),
        TaskInput(id="S2", title="S2", duration_days=2),
        TaskInput(id="E1", title="E1", duration_days=5, dependencies=["S1", "S2"]),
        TaskInput(id="E2", title="E2", duration_days=8, dependencies=["S2"]),
    ]
    makespan, schedules, paths, _ = solve_cpm(tasks)
    assert makespan == 10
    assert all(s.is_critical for s in schedules)
    assert paths == [["S1", "E1"], ["S2", "E2"]]


def test_cpm_invariants_across_random_dags() -> None:
    rng = random.Random(42)
    for trial in range(30):
        n = rng.randint(4, 15)
        tasks: list[TaskInput] = []
        for i in range(n):
            deps = [f"T{j}" for j in range(i) if rng.random() < 0.35]
            tasks.append(
                TaskInput(
                    id=f"T{i}",
                    title=f"Task {trial}-{i}",
                    duration_days=rng.randint(1, 7),
                    dependencies=deps,
                )
            )

        makespan, schedules, paths, topo = solve_cpm(tasks)
        smap = {s.id: s for s in schedules}

        assert len(topo) == n
        assert makespan == max(s.ef for s in schedules)
        assert len(paths) >= 1

        for s in schedules:
            assert s.ef - s.es == s.duration_days
            assert s.lf - s.ls == s.duration_days
            assert s.slack == s.ls - s.es >= 0
            assert s.is_critical == (s.slack == 0)
            for dep in s.dependencies:
                assert smap[s.id].es >= smap[dep].ef
                assert smap[dep].lf <= smap[s.id].ls

        for path in paths:
            assert sum(smap[tid].duration_days for tid in path) == makespan
            assert all(smap[tid].is_critical for tid in path)


def test_recompute_consistency_after_update_and_delete(tmp_path) -> None:
    service = ProjectService(SQLiteRepository(tmp_path / "recompute.db"))
    service.create_project("proj")
    for task in [
        TaskInput(id="T1", title="Init", duration_days=2),
        TaskInput(id="T2", title="Mid", duration_days=5, dependencies=["T1"]),
        TaskInput(id="T3", title="Alt", duration_days=3, dependencies=["T1"]),
        TaskInput(id="T4", title="End", duration_days=2, dependencies=["T2", "T3"]),
    ]:
        service.add_task("proj", task)

    # Shortening T2 from 5 to 1 flips the critical path from T2 to T3.
    updated = service.update_task("proj", "T2", TaskPatch(duration_days=1))
    assert updated.makespan == 7
    assert updated.critical_paths == [["T1", "T3", "T4"]]

    # Deleting T3 cleans T4's dependencies and recomputes cleanly.
    after_delete = service.delete_task("proj", "T3")
    assert after_delete.makespan == 5
    t4 = next(t for t in after_delete.tasks if t.id == "T4")
    assert t4.dependencies == ["T2"]
    assert after_delete.critical_paths == [["T1", "T2", "T4"]]
