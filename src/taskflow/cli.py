"""Typer-based CLI interface for TaskFlow-CPM."""

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Optional

import typer
from pydantic import ValidationError as PydanticValidationError

from taskflow.exporter import export_json, export_markdown
from taskflow.models import ProjectSpec, TaskFlowError, TaskInput, TaskPatch
from taskflow.service import ProjectService
from taskflow.storage import SQLiteRepository

app = typer.Typer(
    name="taskflow",
    help="TaskFlow-CPM: 轻量级任务依赖排期与关键路径分析 CLI",
    no_args_is_help=True,
)


def _get_db_path(db: Optional[Path]) -> Path:
    if db is not None:
        return db
    return Path(os.environ.get("TASKFLOW_DB_PATH", "taskflow.db"))


def _get_service(db: Optional[Path]) -> ProjectService:
    repo = SQLiteRepository(_get_db_path(db))
    return ProjectService(repo)


def _fail(message: str, code: int = 1) -> None:
    typer.secho(f"Error: {message}", fg=typer.colors.RED, err=True)
    raise typer.Exit(code=code)


@app.command("init")
def init_project(
    project: str = typer.Argument(..., help="项目名称"),
    capacity: float = typer.Option(8.0, "--capacity", "-c", help="每位成员每日工时上限"),
    db: Optional[Path] = typer.Option(None, "--db", help="SQLite 数据库路径"),
) -> None:
    """创建一个新项目。"""
    try:
        info = _get_service(db).create_project(project, daily_capacity_hours=capacity)
        typer.echo(f"Created project '{info.name}' (daily capacity: {info.daily_capacity_hours}h)")
    except (TaskFlowError, PydanticValidationError) as exc:
        _fail(str(exc), code=2 if isinstance(exc, PydanticValidationError) else 1)


@app.command("projects")
def list_projects(
    db: Optional[Path] = typer.Option(None, "--db", help="SQLite 数据库路径"),
) -> None:
    """列出所有项目。"""
    projects = _get_service(db).list_projects()
    if not projects:
        typer.echo("No projects found.")
        return
    for p in projects:
        typer.echo(f"- {p.name} (tasks={p.task_count}, capacity={p.daily_capacity_hours}h/day)")


@app.command("add-task")
def add_task(
    project: str = typer.Argument(..., help="项目名称"),
    task_id: str = typer.Option(..., "--id", help="任务唯一 ID"),
    title: str = typer.Option(..., "--title", help="任务标题"),
    duration: int = typer.Option(..., "--duration", "-d", help="任务工期（正整数天）"),
    assignee: str = typer.Option("unassigned", "--assignee", "-a", help="负责人"),
    hours: float = typer.Option(4.0, "--hours", "-H", help="每日投入工时"),
    dep: list[str] = typer.Option([], "--dep", help="前置依赖任务 ID（可多次指定）"),
    db: Optional[Path] = typer.Option(None, "--db", help="SQLite 数据库路径"),
) -> None:
    """向项目添加一个任务并实时校验 DAG 无环约束。"""
    try:
        task = TaskInput(
            id=task_id,
            title=title,
            duration_days=duration,
            assignee=assignee,
            daily_hours=hours,
            dependencies=dep,
        )
        result = _get_service(db).add_task(project, task)
        typer.echo(
            f"Added task '{task.id}'. Makespan={result.makespan}d, "
            f"Critical={','.join(result.critical_tasks)}, Conflicts={len(result.conflicts)}"
        )
    except (TaskFlowError, PydanticValidationError) as exc:
        _fail(str(exc), code=2 if isinstance(exc, PydanticValidationError) else 1)


@app.command("update-task")
def update_task(
    project: str = typer.Argument(..., help="项目名称"),
    task_id: str = typer.Argument(..., help="要修改的任务 ID"),
    title: Optional[str] = typer.Option(None, "--title", help="新标题"),
    duration: Optional[int] = typer.Option(None, "--duration", "-d", help="新工期（天）"),
    assignee: Optional[str] = typer.Option(None, "--assignee", "-a", help="新负责人"),
    hours: Optional[float] = typer.Option(None, "--hours", "-H", help="新每日工时"),
    dep: Optional[list[str]] = typer.Option(None, "--dep", help="替换前置依赖列表"),
    clear_deps: bool = typer.Option(False, "--clear-deps", help="清空所有前置依赖"),
    db: Optional[Path] = typer.Option(None, "--db", help="SQLite 数据库路径"),
) -> None:
    """修改已有任务并全量重算排期与冲突。"""
    try:
        deps_value = [] if clear_deps else (dep if dep is not None else None)
        patch = TaskPatch(
            title=title,
            duration_days=duration,
            assignee=assignee,
            daily_hours=hours,
            dependencies=deps_value,
        )
        result = _get_service(db).update_task(project, task_id, patch)
        typer.echo(
            f"Updated task '{task_id}'. Makespan={result.makespan}d, "
            f"Critical={','.join(result.critical_tasks)}, Conflicts={len(result.conflicts)}"
        )
    except (TaskFlowError, PydanticValidationError) as exc:
        _fail(str(exc), code=2 if isinstance(exc, PydanticValidationError) else 1)


@app.command("delete-task")
def delete_task(
    project: str = typer.Argument(..., help="项目名称"),
    task_id: str = typer.Argument(..., help="要删除的任务 ID"),
    db: Optional[Path] = typer.Option(None, "--db", help="SQLite 数据库路径"),
) -> None:
    """删除任务，清理关联依赖引用并重算排期。"""
    try:
        result = _get_service(db).delete_task(project, task_id)
        typer.echo(
            f"Deleted task '{task_id}'. Remaining={len(result.tasks)}, Makespan={result.makespan}d"
        )
    except TaskFlowError as exc:
        _fail(str(exc))


@app.command("schedule")
def show_schedule(
    project: str = typer.Argument(..., help="项目名称"),
    as_json: bool = typer.Option(False, "--json", help="以 JSON 格式输出"),
    db: Optional[Path] = typer.Option(None, "--db", help="SQLite 数据库路径"),
) -> None:
    """计算并展示项目的 CPM 排期与关键路径。"""
    try:
        result = _get_service(db).get_schedule(project)
        if as_json:
            typer.echo(export_json(result))
        else:
            typer.echo(export_markdown(result))
    except TaskFlowError as exc:
        _fail(str(exc))


@app.command("conflicts")
def show_conflicts(
    project: str = typer.Argument(..., help="项目名称"),
    as_json: bool = typer.Option(False, "--json", help="以 JSON 格式输出"),
    db: Optional[Path] = typer.Option(None, "--db", help="SQLite 数据库路径"),
) -> None:
    """检测并展示负责人每日工时过载冲突。"""
    try:
        result = _get_service(db).get_schedule(project)
        if as_json:
            typer.echo(json.dumps([c.model_dump() for c in result.conflicts], indent=2, ensure_ascii=False))
            return
        if not result.conflicts:
            typer.echo("No workload conflicts detected.")
            return
        for c in result.conflicts:
            typer.echo(
                f"Day {c.day} | {c.assignee}: {c.total_hours:.2f}h / {c.capacity_hours:.2f}h "
                f"(+{c.excess_hours:.2f}h) -> tasks: {', '.join(c.task_ids)}"
            )
    except TaskFlowError as exc:
        _fail(str(exc))


@app.command("import")
def import_project(
    json_file: Path = typer.Argument(..., help="项目 JSON 配置文件路径"),
    overwrite: bool = typer.Option(False, "--overwrite", help="若项目已存在则覆盖"),
    db: Optional[Path] = typer.Option(None, "--db", help="SQLite 数据库路径"),
) -> None:
    """从 JSON 文件导入完整项目并验证排期。"""
    if not json_file.exists():
        _fail(f"File not found: {json_file}")
    try:
        raw = json.loads(json_file.read_text(encoding="utf-8"))
        spec = ProjectSpec.model_validate(raw)
        result = _get_service(db).import_spec(spec, overwrite=overwrite)
        typer.echo(
            f"Imported '{result.project_name}' ({len(result.tasks)} tasks, "
            f"makespan={result.makespan}d, conflicts={len(result.conflicts)})"
        )
    except json.JSONDecodeError as exc:
        _fail(f"Invalid JSON file: {exc}", code=2)
    except (TaskFlowError, PydanticValidationError) as exc:
        _fail(str(exc), code=2 if isinstance(exc, PydanticValidationError) else 1)


@app.command("export")
def export_project(
    project: str = typer.Argument(..., help="项目名称"),
    fmt: str = typer.Option("md", "--format", "-f", help="导出格式：md 或 json"),
    output: Optional[Path] = typer.Option(None, "--output", "-o", help="输出文件路径"),
    db: Optional[Path] = typer.Option(None, "--db", help="SQLite 数据库路径"),
) -> None:
    """导出排期报告（Markdown 或 JSON）。"""
    try:
        result = _get_service(db).get_schedule(project)
        fmt_lower = fmt.lower()
        if fmt_lower == "md":
            content = export_markdown(result)
        elif fmt_lower == "json":
            content = export_json(result)
        else:
            _fail(f"Unsupported format: {fmt!r} (expected 'md' or 'json')", code=2)
            return

        if output is not None:
            output.parent.mkdir(parents=True, exist_ok=True)
            output.write_text(content, encoding="utf-8")
            typer.echo(f"Exported {fmt_lower} report to {output}")
        else:
            typer.echo(content)
    except TaskFlowError as exc:
        _fail(str(exc))


@app.command("serve")
def serve_web(
    host: str = typer.Option(os.environ.get("TASKFLOW_HOST", "127.0.0.1"), "--host", help="监听地址"),
    port: int = typer.Option(int(os.environ.get("TASKFLOW_PORT", "8765")), "--port", help="监听端口"),
    db: Optional[Path] = typer.Option(None, "--db", help="SQLite 数据库路径"),
) -> None:
    """启动本地 Web 看板与 REST API 服务。"""
    from taskflow.web import run_server

    run_server(db_path=_get_db_path(db), host=host, port=port)


if __name__ == "__main__":
    app()
