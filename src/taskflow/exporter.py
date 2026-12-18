"""Export scheduling and conflict analysis results to JSON or Markdown."""

from __future__ import annotations

from taskflow.models import ScheduleResult


def export_json(result: ScheduleResult) -> str:
    """Serialize a ScheduleResult into formatted JSON."""
    return result.model_dump_json(indent=2)


def export_markdown(result: ScheduleResult) -> str:
    """Render a ScheduleResult as a readable Markdown report."""
    lines: list[str] = [
        f"# 排期分析报告：{result.project_name}",
        "",
        f"- **最短总工期 (Makespan)**：{result.makespan} 天",
        f"- **任务总数**：{len(result.tasks)}",
        f"- **关键任务**：{', '.join(result.critical_tasks) if result.critical_tasks else '无'}",
        f"- **每日工时上限**：{result.daily_capacity_hours} 小时/人",
        f"- **检测到的工时冲突数**：{len(result.conflicts)}",
        "",
        "## 关键路径",
        "",
    ]

    if result.critical_paths:
        for idx, path in enumerate(result.critical_paths, start=1):
            lines.append(f"{idx}. `{' -> '.join(path)}`")
    else:
        lines.append("暂无任务。")

    lines.extend(
        [
            "",
            "## 任务排期明细 (CPM)",
            "",
            "| ID | 任务名称 | 负责人 | 工期(天) | 日工时 | 前置依赖 | ES | EF | LS | LF | Slack | 关键 |",
            "| --- | --- | --- | ---: | ---: | --- | ---: | ---: | ---: | ---: | ---: | :---: |",
        ]
    )

    for t in result.tasks:
        deps = ", ".join(t.dependencies) if t.dependencies else "-"
        crit = "是" if t.is_critical else "否"
        lines.append(
            f"| {t.id} | {t.title} | {t.assignee} | {t.duration_days} | {t.daily_hours:.2f} | "
            f"{deps} | {t.es} | {t.ef} | {t.ls} | {t.lf} | {t.slack} | {crit} |"
        )

    lines.extend(["", "## 负责人每日工时冲突", ""])
    if not result.conflicts:
        lines.append("未检测到超载冲突。")
    else:
        lines.extend(
            [
                "| 工作日 (Day) | 负责人 | 累计工时 | 上限 | 超出工时 | 冲突任务 |",
                "| ---: | --- | ---: | ---: | ---: | --- |",
            ]
        )
        for c in result.conflicts:
            lines.append(
                f"| Day {c.day} | {c.assignee} | {c.total_hours:.2f}h | "
                f"{c.capacity_hours:.2f}h | +{c.excess_hours:.2f}h | {', '.join(c.task_ids)} |"
            )

    lines.append("")
    return "\n".join(lines)
