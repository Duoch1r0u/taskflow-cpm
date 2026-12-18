"""Zero-dependency local HTTP server and REST API for TaskFlow-CPM."""

from __future__ import annotations

import json
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, unquote, urlparse

from pydantic import ValidationError as PydanticValidationError

from taskflow.exporter import export_json, export_markdown
from taskflow.models import ProjectSpec, TaskFlowError, TaskInput, TaskPatch
from taskflow.service import ProjectService
from taskflow.storage import SQLiteRepository

STATIC_INDEX = Path(__file__).parent / "static" / "index.html"
MAX_BODY_BYTES = 1024 * 1024


def create_handler(service: ProjectService) -> type[BaseHTTPRequestHandler]:
    """Create a request handler bound to a ProjectService instance."""

    class TaskFlowHandler(BaseHTTPRequestHandler):
        def log_message(self, format: str, *args: Any) -> None:
            return  # Keep test and CLI output clean

        def _send_json(self, status: int, payload: Any) -> None:
            body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def _send_text(self, status: int, content: str, content_type: str) -> None:
            body = content.encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def _read_json_body(self) -> dict[str, Any]:
            length_raw = self.headers.get("Content-Length")
            if length_raw is None:
                return {}
            try:
                length = int(length_raw)
            except ValueError as exc:
                raise ValueError("Invalid Content-Length header") from exc
            if length < 0 or length > MAX_BODY_BYTES:
                raise ValueError("Request body size out of bounds")
            raw = self.rfile.read(length).decode("utf-8")
            parsed = json.loads(raw) if raw else {}
            if not isinstance(parsed, dict):
                raise ValueError("JSON body must be an object")
            return parsed

        def _handle_error(self, exc: Exception) -> None:
            if isinstance(exc, TaskFlowError):
                self._send_json(exc.status_code, {"error": exc.message, "code": exc.code})
            elif isinstance(exc, (PydanticValidationError, ValueError, json.JSONDecodeError)):
                self._send_json(HTTPStatus.BAD_REQUEST, {"error": str(exc), "code": "BAD_REQUEST"})
            else:
                self._send_json(
                    HTTPStatus.INTERNAL_SERVER_ERROR,
                    {"error": "Internal server error", "code": "INTERNAL_ERROR"},
                )

        def do_GET(self) -> None:  # noqa: N802
            parsed = urlparse(self.path)
            parts = [unquote(p) for p in parsed.path.strip("/").split("/") if p]
            query = parse_qs(parsed.query)
            try:
                if parsed.path == "/":
                    html = STATIC_INDEX.read_text(encoding="utf-8")
                    self._send_text(HTTPStatus.OK, html, "text/html; charset=utf-8")
                elif parts == ["api", "health"]:
                    self._send_json(HTTPStatus.OK, {"status": "ok"})
                elif parts == ["api", "projects"]:
                    projects = [p.model_dump() for p in service.list_projects()]
                    self._send_json(HTTPStatus.OK, {"projects": projects})
                elif len(parts) == 4 and parts[:2] == ["api", "projects"] and parts[3] == "schedule":
                    result = service.get_schedule(parts[2])
                    self._send_json(HTTPStatus.OK, result.model_dump())
                elif len(parts) == 4 and parts[:2] == ["api", "projects"] and parts[3] == "export":
                    fmt = query.get("format", ["md"])[0].lower()
                    result = service.get_schedule(parts[2])
                    if fmt == "json":
                        self._send_text(HTTPStatus.OK, export_json(result), "application/json; charset=utf-8")
                    elif fmt == "md":
                        self._send_text(HTTPStatus.OK, export_markdown(result), "text/markdown; charset=utf-8")
                    else:
                        raise ValueError(f"Unsupported export format: {fmt!r}")
                else:
                    self._send_json(HTTPStatus.NOT_FOUND, {"error": "Endpoint not found", "code": "NOT_FOUND"})
            except Exception as exc:
                self._handle_error(exc)

        def do_POST(self) -> None:  # noqa: N802
            parsed = urlparse(self.path)
            parts = [unquote(p) for p in parsed.path.strip("/").split("/") if p]
            query = parse_qs(parsed.query)
            try:
                body = self._read_json_body()
                if parts == ["api", "projects"]:
                    name = body.get("name", "")
                    cap = body.get("daily_capacity_hours", 8.0)
                    info = service.create_project(name, daily_capacity_hours=cap)
                    self._send_json(HTTPStatus.CREATED, info.model_dump())
                elif len(parts) == 4 and parts[:2] == ["api", "projects"] and parts[3] == "tasks":
                    task = TaskInput.model_validate(body)
                    result = service.add_task(parts[2], task)
                    self._send_json(HTTPStatus.CREATED, result.model_dump())
                elif parts == ["api", "import"]:
                    overwrite = query.get("overwrite", ["false"])[0].lower() == "true"
                    spec = ProjectSpec.model_validate(body)
                    result = service.import_spec(spec, overwrite=overwrite)
                    self._send_json(HTTPStatus.OK, result.model_dump())
                else:
                    self._send_json(HTTPStatus.NOT_FOUND, {"error": "Endpoint not found", "code": "NOT_FOUND"})
            except Exception as exc:
                self._handle_error(exc)

        def do_PATCH(self) -> None:  # noqa: N802
            parsed = urlparse(self.path)
            parts = [unquote(p) for p in parsed.path.strip("/").split("/") if p]
            try:
                body = self._read_json_body()
                if len(parts) == 5 and parts[:2] == ["api", "projects"] and parts[3] == "tasks":
                    patch = TaskPatch.model_validate(body)
                    result = service.update_task(parts[2], parts[4], patch)
                    self._send_json(HTTPStatus.OK, result.model_dump())
                else:
                    self._send_json(HTTPStatus.NOT_FOUND, {"error": "Endpoint not found", "code": "NOT_FOUND"})
            except Exception as exc:
                self._handle_error(exc)

        def do_DELETE(self) -> None:  # noqa: N802
            parsed = urlparse(self.path)
            parts = [unquote(p) for p in parsed.path.strip("/").split("/") if p]
            try:
                if len(parts) == 3 and parts[:2] == ["api", "projects"]:
                    service.delete_project(parts[2])
                    self._send_json(HTTPStatus.OK, {"deleted": parts[2]})
                elif len(parts) == 5 and parts[:2] == ["api", "projects"] and parts[3] == "tasks":
                    result = service.delete_task(parts[2], parts[4])
                    self._send_json(HTTPStatus.OK, result.model_dump())
                else:
                    self._send_json(HTTPStatus.NOT_FOUND, {"error": "Endpoint not found", "code": "NOT_FOUND"})
            except Exception as exc:
                self._handle_error(exc)

    return TaskFlowHandler


def create_server(
    db_path: str | Path = "taskflow.db",
    host: str = "127.0.0.1",
    port: int = 8765,
) -> ThreadingHTTPServer:
    """Create a configured ThreadingHTTPServer without starting the blocking loop."""
    service = ProjectService(SQLiteRepository(db_path))
    return ThreadingHTTPServer((host, port), create_handler(service))


def run_server(
    db_path: str | Path = "taskflow.db",
    host: str = "127.0.0.1",
    port: int = 8765,
) -> None:
    """Start the local TaskFlow-CPM web dashboard and REST API."""
    server = create_server(db_path=db_path, host=host, port=port)
    actual_host, actual_port = server.server_address[:2]
    print(f"TaskFlow-CPM running at http://{actual_host}:{actual_port} (DB: {db_path})")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
