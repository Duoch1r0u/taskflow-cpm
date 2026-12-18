"""Application service orchestrating storage, DAG validation, CPM solving, and conflict detection."""

from __future__ import annotations

from taskflow.conflict import detect_conflicts
from taskflow.engine import solve_cpm, validate_dag
from taskflow.models import (
    ConflictError,
    NotFoundError,
    ProjectInfo,
    ProjectSpec,
    ScheduleResult,
    TaskInput,
    TaskPatch,
)
from taskflow.storage import SQLiteRepository


class ProjectService:
    """High-level use-case coordinator for TaskFlow-CPM."""

    def __init__(self, repo: SQLiteRepository) -> None:
        self.repo = repo

    def create_project(self, name: str, daily_capacity_hours: float = 8.0) -> ProjectInfo:
        spec = ProjectSpec(project_name=name, daily_capacity_hours=daily_capacity_hours, tasks=[])
        return self.repo.create_project(spec.project_name, spec.daily_capacity_hours)

    def list_projects(self) -> list[ProjectInfo]:
        return self.repo.list_projects()

    def delete_project(self, name: str) -> None:
        self.repo.delete_project(name)

    def add_task(self, project_name: str, task: TaskInput) -> ScheduleResult:
        info, tasks = self.repo.load_tasks(project_name)
        if any(existing.id == task.id for existing in tasks):
            raise ConflictError(f"Task {task.id!r} already exists in project {project_name!r}")
        candidate = [*tasks, task]
        validate_dag(candidate)
        self.repo.replace_tasks(project_name, candidate)
        return self._build_schedule(info, candidate)

    def update_task(self, project_name: str, task_id: str, patch: TaskPatch) -> ScheduleResult:
        info, tasks = self.repo.load_tasks(project_name)
        idx = next((i for i, t in enumerate(tasks) if t.id == task_id), None)
        if idx is None:
            raise NotFoundError(f"Task {task_id!r} not found in project {project_name!r}")

        current = tasks[idx]
        updated = TaskInput(
            id=current.id,
            title=patch.title if patch.title is not None else current.title,
            duration_days=patch.duration_days if patch.duration_days is not None else current.duration_days,
            assignee=patch.assignee if patch.assignee is not None else current.assignee,
            daily_hours=patch.daily_hours if patch.daily_hours is not None else current.daily_hours,
            dependencies=patch.dependencies if patch.dependencies is not None else list(current.dependencies),
        )
        candidate = list(tasks)
        candidate[idx] = updated
        validate_dag(candidate)
        self.repo.replace_tasks(project_name, candidate)
        return self._build_schedule(info, candidate)

    def delete_task(self, project_name: str, task_id: str) -> ScheduleResult:
        info, tasks = self.repo.load_tasks(project_name)
        if not any(t.id == task_id for t in tasks):
            raise NotFoundError(f"Task {task_id!r} not found in project {project_name!r}")

        remaining: list[TaskInput] = []
        for task in tasks:
            if task.id == task_id:
                continue
            remaining.append(
                TaskInput(
                    id=task.id,
                    title=task.title,
                    duration_days=task.duration_days,
                    assignee=task.assignee,
                    daily_hours=task.daily_hours,
                    dependencies=[d for d in task.dependencies if d != task_id],
                )
            )
        validate_dag(remaining)
        self.repo.replace_tasks(project_name, remaining)
        return self._build_schedule(info, remaining)

    def get_schedule(self, project_name: str) -> ScheduleResult:
        info, tasks = self.repo.load_tasks(project_name)
        return self._build_schedule(info, tasks)

    def import_spec(self, spec: ProjectSpec, *, overwrite: bool = False) -> ScheduleResult:
        validate_dag(spec.tasks)
        existing = [p for p in self.repo.list_projects() if p.name == spec.project_name]
        if existing:
            if not overwrite:
                raise ConflictError(f"Project {spec.project_name!r} already exists (use overwrite to replace)")
            self.repo.replace_tasks(
                spec.project_name,
                list(spec.tasks),
                daily_capacity_hours=spec.daily_capacity_hours,
            )
        else:
            self.repo.create_project(spec.project_name, spec.daily_capacity_hours)
            self.repo.replace_tasks(spec.project_name, list(spec.tasks))
        return self.get_schedule(spec.project_name)

    def export_spec(self, project_name: str) -> ProjectSpec:
        info, tasks = self.repo.load_tasks(project_name)
        return ProjectSpec(
            project_name=info.name,
            daily_capacity_hours=info.daily_capacity_hours,
            tasks=tasks,
        )

    @staticmethod
    def _build_schedule(info: ProjectInfo, tasks: list[TaskInput]) -> ScheduleResult:
        makespan, ordered_schedules, critical_paths, topo_order = solve_cpm(tasks)
        conflicts = detect_conflicts(ordered_schedules, info.daily_capacity_hours)
        critical_tasks = [s.id for s in ordered_schedules if s.is_critical]
        return ScheduleResult(
            project_name=info.name,
            daily_capacity_hours=info.daily_capacity_hours,
            makespan=makespan,
            tasks=ordered_schedules,
            critical_tasks=critical_tasks,
            critical_paths=critical_paths,
            topological_order=topo_order,
            conflicts=conflicts,
        )
