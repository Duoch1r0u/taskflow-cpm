"""Integration tests for AC-7: End-to-end CLI, SQLite persistence, and HTTP Web API."""

import json
import threading
import urllib.error
import urllib.request
from pathlib import Path

from typer.testing import CliRunner

from taskflow.cli import app
from taskflow.web import create_server

runner = CliRunner()


def test_cli_end_to_end_and_persistence(tmp_path) -> None:
    db_path = tmp_path / "e2e.db"
    md_out = tmp_path / "report.md"

    assert runner.invoke(app, ["init", "sprint1", "--capacity", "8", "--db", str(db_path)]).exit_code == 0
    assert (
        runner.invoke(
            app,
            ["add-task", "sprint1", "--id", "T1", "--title", "Design", "--duration", "2", "--assignee", "alice", "--hours", "5", "--db", str(db_path)],
        ).exit_code
        == 0
    )
    assert (
        runner.invoke(
            app,
            ["add-task", "sprint1", "--id", "T2", "--title", "Build", "--duration", "3", "--assignee", "alice", "--hours", "6", "--dep", "T1", "--db", str(db_path)],
        ).exit_code
        == 0
    )
    assert (
        runner.invoke(
            app,
            ["add-task", "sprint1", "--id", "T3", "--title", "Docs", "--duration", "2", "--assignee", "alice", "--hours", "4", "--db", str(db_path)],
        ).exit_code
        == 0
    )

    # Check conflicts output
    res_conf = runner.invoke(app, ["conflicts", "sprint1", "--json", "--db", str(db_path)])
    assert res_conf.exit_code == 0
    conflicts = json.loads(res_conf.output)
    assert len(conflicts) == 2
    assert conflicts[0]["total_hours"] == 9.0

    # Update T3 duration and verify export
    assert (
        runner.invoke(
            app,
            ["update-task", "sprint1", "T3", "--duration", "6", "--db", str(db_path)],
        ).exit_code
        == 0
    )
    assert (
        runner.invoke(
            app,
            ["export", "sprint1", "--format", "md", "--output", str(md_out), "--db", str(db_path)],
        ).exit_code
        == 0
    )
    md_text = md_out.read_text(encoding="utf-8")
    assert "最短总工期 (Makespan)**：6 天" in md_text
    assert "`T3`" in md_text

    # Delete T3 and verify recomputation
    assert runner.invoke(app, ["delete-task", "sprint1", "T3", "--db", str(db_path)]).exit_code == 0
    res_sched = runner.invoke(app, ["schedule", "sprint1", "--json", "--db", str(db_path)])
    assert res_sched.exit_code == 0
    sched_json = json.loads(res_sched.output)
    assert sched_json["makespan"] == 5
    assert sched_json["conflicts"] == []


def _http_request(url: str, method: str = "GET", payload: dict | None = None) -> tuple[int, str]:
    data = json.dumps(payload).encode("utf-8") if payload is not None else None
    headers = {"Content-Type": "application/json"} if payload is not None else {}
    req = urllib.request.Request(url, data=data, headers=headers, method=method)
    try:
        with urllib.request.urlopen(req, timeout=5) as resp:
            return resp.status, resp.read().decode("utf-8")
    except urllib.error.HTTPError as exc:
        return exc.code, exc.read().decode("utf-8")


def test_web_api_and_dashboard_end_to_end(tmp_path) -> None:
    server = create_server(db_path=tmp_path / "web.db", host="127.0.0.1", port=0)
    port = server.server_address[1]
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    base = f"http://127.0.0.1:{port}"

    try:
        status, html = _http_request(f"{base}/")
        assert status == 200
        assert "TaskFlow-CPM" in html

        status, health = _http_request(f"{base}/api/health")
        assert status == 200
        assert json.loads(health)["status"] == "ok"

        status, _ = _http_request(f"{base}/api/projects", "POST", {"name": "webproj", "daily_capacity_hours": 8})
        assert status == 201

        status, _ = _http_request(
            f"{base}/api/projects/webproj/tasks",
            "POST",
            {"id": "A", "title": "Init", "duration_days": 2, "assignee": "u1", "daily_hours": 4},
        )
        assert status == 201

        status, body = _http_request(
            f"{base}/api/projects/webproj/tasks",
            "POST",
            {"id": "B", "title": "Next", "duration_days": 3, "assignee": "u2", "daily_hours": 5, "dependencies": ["A"]},
        )
        assert status == 201
        assert json.loads(body)["makespan"] == 5

        # Introducing a cycle via PATCH must return HTTP 422
        status, err_body = _http_request(
            f"{base}/api/projects/webproj/tasks/A",
            "PATCH",
            {"dependencies": ["B"]},
        )
        assert status == 422
        assert json.loads(err_body)["code"] == "CYCLE_DETECTED"

        # Export Markdown endpoint
        status, md_export = _http_request(f"{base}/api/projects/webproj/export?format=md")
        assert status == 200
        assert "排期分析报告：webproj" in md_export
    finally:
        server.shutdown()
        server.server_close()
