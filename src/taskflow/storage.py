"""SQLite persistence repository for TaskFlow-CPM."""

from __future__ import annotations

import sqlite3
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path

from taskflow.models import ConflictError, NotFoundError, ProjectInfo, TaskInput


class SQLiteRepository:
    """Thread-safe SQLite repository storing projects, tasks, and dependencies."""

    def __init__(self, db_path: str | Path) -> None:
        self.db_path = str(db_path)
        if self.db_path != ":memory:":
            Path(self.db_path).parent.mkdir(parents=True, exist_ok=True)
        self._init_schema()

    @contextmanager
    def _connect(self) -> Iterator[sqlite3.Connection]:
        conn = sqlite3.connect(self.db_path, timeout=10.0)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys = ON")
        try:
            yield conn
            conn.commit()
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()

    def _init_schema(self) -> None:
        with self._connect() as conn:
            conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS projects (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    name TEXT NOT NULL UNIQUE,
                    daily_capacity_hours REAL NOT NULL DEFAULT 8.0,
                    created_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS tasks (
                    project_id INTEGER NOT NULL,
                    id TEXT NOT NULL,
                    title TEXT NOT NULL,
                    duration_days INTEGER NOT NULL,
                    assignee TEXT NOT NULL,
                    daily_hours REAL NOT NULL,
                    PRIMARY KEY (project_id, id),
                    FOREIGN KEY (project_id) REFERENCES projects(id) ON DELETE CASCADE
                );

                CREATE TABLE IF NOT EXISTS dependencies (
                    project_id INTEGER NOT NULL,
                    task_id TEXT NOT NULL,
                    dep_id TEXT NOT NULL,
                    PRIMARY KEY (project_id, task_id, dep_id),
                    FOREIGN KEY (project_id, task_id) REFERENCES tasks(project_id, id) ON DELETE CASCADE,
                    FOREIGN KEY (project_id, dep_id) REFERENCES tasks(project_id, id) ON DELETE CASCADE
                );
                """
            )

    def create_project(self, name: str, daily_capacity_hours: float = 8.0) -> ProjectInfo:
        created_at = datetime.now(timezone.utc).isoformat()
        with self._connect() as conn:
            try:
                conn.execute(
                    "INSERT INTO projects (name, daily_capacity_hours, created_at) VALUES (?, ?, ?)",
                    (name, daily_capacity_hours, created_at),
                )
            except sqlite3.IntegrityError as exc:
                raise ConflictError(f"Project {name!r} already exists") from exc
        return ProjectInfo(
            name=name,
            daily_capacity_hours=daily_capacity_hours,
            task_count=0,
            created_at=created_at,
        )

    def list_projects(self) -> list[ProjectInfo]:
        with self._connect() as conn:
            rows = conn.execute(
                """
                SELECT p.name, p.daily_capacity_hours, p.created_at, COUNT(t.id) AS task_count
                FROM projects p
                LEFT JOIN tasks t ON t.project_id = p.id
                GROUP BY p.id
                ORDER BY p.id ASC
                """
            ).fetchall()
        return [
            ProjectInfo(
                name=r["name"],
                daily_capacity_hours=float(r["daily_capacity_hours"]),
                task_count=int(r["task_count"]),
                created_at=r["created_at"],
            )
            for r in rows
        ]

    def get_project_record(self, name: str) -> tuple[int, ProjectInfo]:
        with self._connect() as conn:
            row = conn.execute(
                """
                SELECT p.id, p.name, p.daily_capacity_hours, p.created_at, COUNT(t.id) AS task_count
                FROM projects p
                LEFT JOIN tasks t ON t.project_id = p.id
                WHERE p.name = ?
                GROUP BY p.id
                """,
                (name,),
            ).fetchone()
        if row is None:
            raise NotFoundError(f"Project {name!r} not found")
        return int(row["id"]), ProjectInfo(
            name=row["name"],
            daily_capacity_hours=float(row["daily_capacity_hours"]),
            task_count=int(row["task_count"]),
            created_at=row["created_at"],
        )

    def delete_project(self, name: str) -> None:
        with self._connect() as conn:
            cur = conn.execute("DELETE FROM projects WHERE name = ?", (name,))
            if cur.rowcount == 0:
                raise NotFoundError(f"Project {name!r} not found")

    def load_tasks(self, project_name: str) -> tuple[ProjectInfo, list[TaskInput]]:
        project_id, info = self.get_project_record(project_name)
        with self._connect() as conn:
            task_rows = conn.execute(
                """
                SELECT id, title, duration_days, assignee, daily_hours
                FROM tasks
                WHERE project_id = ?
                ORDER BY id ASC
                """,
                (project_id,),
            ).fetchall()
            dep_rows = conn.execute(
                """
                SELECT task_id, dep_id
                FROM dependencies
                WHERE project_id = ?
                ORDER BY task_id ASC, dep_id ASC
                """,
                (project_id,),
            ).fetchall()

        deps_by_task: dict[str, list[str]] = {}
        for row in dep_rows:
            deps_by_task.setdefault(row["task_id"], []).append(row["dep_id"])

        tasks = [
            TaskInput(
                id=r["id"],
                title=r["title"],
                duration_days=int(r["duration_days"]),
                assignee=r["assignee"],
                daily_hours=float(r["daily_hours"]),
                dependencies=deps_by_task.get(r["id"], []),
            )
            for r in task_rows
        ]
        return info, tasks

    def replace_tasks(
        self,
        project_name: str,
        tasks: list[TaskInput],
        *,
        daily_capacity_hours: float | None = None,
    ) -> None:
        project_id, _ = self.get_project_record(project_name)
        with self._connect() as conn:
            conn.execute("BEGIN IMMEDIATE")
            if daily_capacity_hours is not None:
                conn.execute(
                    "UPDATE projects SET daily_capacity_hours = ? WHERE id = ?",
                    (daily_capacity_hours, project_id),
                )
            conn.execute("DELETE FROM dependencies WHERE project_id = ?", (project_id,))
            conn.execute("DELETE FROM tasks WHERE project_id = ?", (project_id,))
            conn.executemany(
                """
                INSERT INTO tasks (project_id, id, title, duration_days, assignee, daily_hours)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                [
                    (project_id, t.id, t.title, t.duration_days, t.assignee, t.daily_hours)
                    for t in tasks
                ],
            )
            dep_pairs = [
                (project_id, t.id, dep) for t in tasks for dep in t.dependencies
            ]
            if dep_pairs:
                conn.executemany(
                    "INSERT INTO dependencies (project_id, task_id, dep_id) VALUES (?, ?, ?)",
                    dep_pairs,
                )
