"""Pure-function DAG validation and Critical Path Method (CPM) scheduling engine."""

from __future__ import annotations

import heapq
from collections.abc import Sequence

from taskflow.models import ConflictError, CycleDetectedError, NotFoundError, TaskInput, TaskSchedule


def _find_cycle(task_ids: Sequence[str], adj: dict[str, list[str]]) -> list[str]:
    """Return a concrete directed cycle [v0, v1, ..., v0] using 3-color DFS."""
    state: dict[str, int] = {tid: 0 for tid in task_ids}  # 0=unvisited, 1=visiting, 2=done
    parent: dict[str, str | None] = {}

    def dfs(node: str) -> list[str] | None:
        state[node] = 1
        for nxt in adj[node]:
            if state[nxt] == 1:
                cycle = [nxt, node]
                cur = node
                while cur != nxt:
                    prev = parent.get(cur)
                    if prev is None:
                        break
                    cycle.append(prev)
                    cur = prev
                cycle.reverse()
                return cycle
            if state[nxt] == 0:
                parent[nxt] = node
                found = dfs(nxt)
                if found is not None:
                    return found
        state[node] = 2
        return None

    for tid in sorted(task_ids):
        if state[tid] == 0:
            parent[tid] = None
            found = dfs(tid)
            if found is not None:
                return found
    return []


def validate_dag(tasks: Sequence[TaskInput]) -> list[str]:
    """Validate task uniqueness, dependency existence, and acyclicity.

    Returns a deterministic topological order of task IDs.
    """
    task_map: dict[str, TaskInput] = {}
    for task in tasks:
        if task.id in task_map:
            raise ConflictError(f"Duplicate task id: {task.id!r}")
        task_map[task.id] = task

    succs: dict[str, list[str]] = {tid: [] for tid in task_map}
    in_degree: dict[str, int] = {tid: 0 for tid in task_map}

    for task in tasks:
        for dep in task.dependencies:
            if dep not in task_map:
                raise NotFoundError(f"Task {task.id!r} references unknown dependency {dep!r}")
            if dep == task.id:
                raise CycleDetectedError([task.id, task.id])
            succs[dep].append(task.id)
            in_degree[task.id] += 1

    for tid in succs:
        succs[tid].sort()

    heap = [tid for tid, deg in in_degree.items() if deg == 0]
    heapq.heapify(heap)

    topo_order: list[str] = []
    while heap:
        node = heapq.heappop(heap)
        topo_order.append(node)
        for nxt in succs[node]:
            in_degree[nxt] -= 1
            if in_degree[nxt] == 0:
                heapq.heappush(heap, nxt)

    if len(topo_order) != len(tasks):
        cycle = _find_cycle(list(task_map.keys()), succs)
        raise CycleDetectedError(cycle)

    return topo_order


def _extract_critical_paths(
    schedules_map: dict[str, TaskSchedule],
    succs: dict[str, list[str]],
    makespan: int,
    max_paths: int = 20,
) -> list[list[str]]:
    """Extract critical paths where every node has slack==0 and edges are tight (EF[u]==ES[v])."""
    if makespan == 0 or not schedules_map:
        return []

    starts = sorted(
        tid for tid, s in schedules_map.items() if s.is_critical and s.es == 0
    )
    paths: list[list[str]] = []

    def dfs(node: str, current: list[str]) -> None:
        if len(paths) >= max_paths:
            return
        sched = schedules_map[node]
        tight_next = [
            nxt
            for nxt in succs[node]
            if schedules_map[nxt].is_critical and schedules_map[nxt].es == sched.ef
        ]
        if sched.ef == makespan and not tight_next:
            paths.append(list(current))
            return
        for nxt in tight_next:
            current.append(nxt)
            dfs(nxt, current)
            current.pop()
        if sched.ef == makespan and tight_next and len(paths) < max_paths:
            # All durations are >= 1, so tight_next from ef == makespan cannot exist in a valid DAG.
            paths.append(list(current))

    for start in starts:
        dfs(start, [start])
        if len(paths) >= max_paths:
            break
    return paths


def solve_cpm(
    tasks: Sequence[TaskInput],
) -> tuple[int, list[TaskSchedule], list[list[str]], list[str]]:
    """Compute CPM forward/backward pass, critical tasks, and critical paths.

    Returns (makespan, ordered_schedules, critical_paths, topological_order).
    """
    if not tasks:
        return 0, [], [], []

    topo_order = validate_dag(tasks)
    task_map = {t.id: t for t in tasks}
    succs: dict[str, list[str]] = {t.id: [] for t in tasks}
    for t in tasks:
        for dep in t.dependencies:
            succs[dep].append(t.id)
    for tid in succs:
        succs[tid].sort()

    es: dict[str, int] = {}
    ef: dict[str, int] = {}
    for tid in topo_order:
        task = task_map[tid]
        start = max((ef[dep] for dep in task.dependencies), default=0)
        es[tid] = start
        ef[tid] = start + task.duration_days

    makespan = max(ef.values(), default=0)

    ls: dict[str, int] = {}
    lf: dict[str, int] = {}
    for tid in reversed(topo_order):
        task = task_map[tid]
        finish = min((ls[nxt] for nxt in succs[tid]), default=makespan)
        lf[tid] = finish
        ls[tid] = finish - task.duration_days

    schedules_map: dict[str, TaskSchedule] = {}
    ordered_schedules: list[TaskSchedule] = []
    for tid in topo_order:
        task = task_map[tid]
        slack = ls[tid] - es[tid]
        sched = TaskSchedule(
            id=task.id,
            title=task.title,
            duration_days=task.duration_days,
            assignee=task.assignee,
            daily_hours=task.daily_hours,
            dependencies=list(task.dependencies),
            es=es[tid],
            ef=ef[tid],
            ls=ls[tid],
            lf=lf[tid],
            slack=slack,
            is_critical=(slack == 0),
        )
        schedules_map[tid] = sched
        ordered_schedules.append(sched)

    critical_paths = _extract_critical_paths(schedules_map, succs, makespan)
    return makespan, ordered_schedules, critical_paths, topo_order
