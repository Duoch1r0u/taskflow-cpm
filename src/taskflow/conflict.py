"""Assignee daily workload aggregation and conflict detection."""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Sequence
from decimal import Decimal

from taskflow.models import DayConflict, TaskSchedule, ValidationError


def detect_conflicts(
    schedules: Sequence[TaskSchedule],
    daily_capacity_hours: float = 8.0,
) -> list[DayConflict]:
    """Detect assignee-day windows where scheduled parallel hours exceed capacity."""
    if daily_capacity_hours <= 0:
        raise ValidationError("daily_capacity_hours must be > 0")

    capacity_dec = Decimal(str(round(daily_capacity_hours, 2)))
    buckets: dict[tuple[int, str], list[tuple[str, Decimal]]] = defaultdict(list)

    for task in schedules:
        hours_dec = Decimal(str(round(task.daily_hours, 2)))
        for day in range(task.es, task.ef):
            buckets[(day, task.assignee)].append((task.id, hours_dec))

    conflicts: list[DayConflict] = []
    for (day, assignee) in sorted(buckets.keys()):
        entries = buckets[(day, assignee)]
        total_dec = sum((h for _, h in entries), Decimal("0"))
        if total_dec > capacity_dec:
            excess_dec = total_dec - capacity_dec
            conflicts.append(
                DayConflict(
                    assignee=assignee,
                    day=day,
                    total_hours=float(total_dec.quantize(Decimal("0.01"))),
                    capacity_hours=float(capacity_dec.quantize(Decimal("0.01"))),
                    excess_hours=float(excess_dec.quantize(Decimal("0.01"))),
                    task_ids=sorted(tid for tid, _ in entries),
                )
            )
    return conflicts
