"""Tests for AC-6: Input validation and exception handling across domain and CLI."""

import math
import pytest
from pydantic import ValidationError as PydanticValidationError
from typer.testing import CliRunner

from taskflow.cli import app
from taskflow.models import NotFoundError, ProjectSpec, TaskInput
from taskflow.service import ProjectService
from taskflow.storage import SQLiteRepository

runner = CliRunner()


@pytest.mark.parametrize("bad_duration", [0, -3, 1.5, True, False, 5000])
def test_invalid_duration_rejected(bad_duration) -> None:
    with pytest.raises(PydanticValidationError):
        TaskInput(id="T1", title="Bad Dur", duration_days=bad_duration)


@pytest.mark.parametrize("bad_hours", [0, -1.0, 24.5, math.nan, math.inf, True])
def test_invalid_daily_hours_rejected(bad_hours) -> None:
    with pytest.raises(PydanticValidationError):
        TaskInput(id="T1", title="Bad Hours", duration_days=2, daily_hours=bad_hours)


@pytest.mark.parametrize("bad_id", ["", " ", "bad id", "a/b", "x" * 33])
def test_invalid_task_id_rejected(bad_id: str) -> None:
    with pytest.raises(PydanticValidationError):
        TaskInput(id=bad_id, title="Valid Title", duration_days=2)


@pytest.mark.parametrize("bad_title", ["", "   ", "t" * 121])
def test_invalid_title_rejected(bad_title: str) -> None:
    with pytest.raises(PydanticValidationError):
        TaskInput(id="T1", title=bad_title, duration_days=2)


def test_unknown_project_raises_not_found(tmp_path) -> None:
    service = ProjectService(SQLiteRepository(tmp_path / "err.db"))
    with pytest.raises(NotFoundError):
        service.get_schedule("ghost")


def test_cli_rejects_corrupted_json_and_missing_file(tmp_path) -> None:
    db_file = tmp_path / "cli.db"
    bad_json = tmp_path / "broken.json"
    bad_json.write_text("{not valid json", encoding="utf-8")

    res_missing = runner.invoke(app, ["import", str(tmp_path / "none.json"), "--db", str(db_file)])
    assert res_missing.exit_code != 0

    res_broken = runner.invoke(app, ["import", str(bad_json), "--db", str(db_file)])
    assert res_broken.exit_code != 0
    assert "Invalid JSON" in res_broken.output


def test_project_spec_rejects_extra_fields() -> None:
    with pytest.raises(PydanticValidationError):
        ProjectSpec.model_validate({"project_name": "ok", "unexpected": 123, "tasks": []})
