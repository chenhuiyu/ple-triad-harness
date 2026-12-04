# Copyright 2026 Huiyu Chen
#
# Licensed under the MIT License. See LICENSE in the repository root.

"""Mock evaluator: the evaluator side of the PLE serve protocol.

Speaks the same wire format as the real evaluator (see the competition's
protocol documentation): it opens one WebSocket connection per task, sends
the ``task`` frame, executes the harness's ``exec`` / ``read_file`` /
``write_file`` / ``http`` requests inside a plain directory that stands in
for the task container, collects ``log`` / ``usage`` / ``done`` frames, and
then grades the deliverables with the task's ``grader.py``.

Differences from the real evaluator, by design:
- no Docker: the "task container" is a directory on this machine;
- no MCP servers: ``http`` requests fail with a clear error;
- no LLM judge: rubric-style tasks are graded by deterministic checks in
  their graders;
- no time pressure beyond ``agent_timeout_sec`` in the task frame.

The harness under test cannot tell the difference: it only ever sees
protocol frames.
"""

from __future__ import annotations

import asyncio
import base64
import importlib.util
import json
import os
import shutil
import subprocess
import sys
import time

import websockets

MAX_FRAME = 16 << 20


class MockEvaluator:
    """Runs one task against a harness WebSocket server."""

    def __init__(self, harness_url: str, task_dir: str, work_root: str,
                 timeout_sec: int = 3600):
        self.harness_url = harness_url
        self.task_dir = task_dir
        self.work_root = work_root
        self.timeout_sec = timeout_sec
        # The "task container" is a directory; /app inside it is the workdir.
        self.workdir = os.path.join(work_root, "work")
        self.appdir = os.path.join(self.workdir, "app")
        self.log_lines: list[str] = []
        self.usage: list[dict] = []
        self.final_message = ""
        self.requests: list[dict] = []
        self.ended = ""

    def _container_path(self, path: str) -> str:
        """Map a container path to a local path (workdir is /app)."""
        if path.startswith("/app/"):
            return os.path.join(self.appdir, os.path.relpath(path, "/app"))
        if path.startswith("/"):
            return os.path.join(self.workdir, path.lstrip("/"))
        return os.path.join(self.appdir, path)

    def _prepare_workdir(self) -> None:
        if os.path.exists(self.work_root):
            shutil.rmtree(self.work_root)
        shutil.copytree(os.path.join(self.task_dir, "files"), self.appdir)

    async def _handle_request(self, ws, msg: dict) -> None:
        kind = msg.get("type")
        rid = msg.get("id")
        result: dict = {"type": "result", "id": rid}
        try:
            if kind == "exec":
                proc = subprocess.run(
                    msg["command"], shell=True, cwd=self.appdir,
                    executable="/bin/bash", capture_output=True, text=True,
                    timeout=min(int(msg.get("timeout_sec") or 120), 600))
                result.update({"ok": True, "exit_code": proc.returncode,
                               "output": proc.stdout + proc.stderr,
                               "truncated": False, "timed_out": False})
            elif kind == "read_file":
                path = self._container_path(msg["path"])
                with open(path, "rb") as fh:
                    raw = fh.read()
                result.update({"ok": True,
                               "content_b64": base64.b64encode(raw).decode(),
                               "size": len(raw), "truncated": False})
            elif kind == "write_file":
                path = self._container_path(msg["path"])
                os.makedirs(os.path.dirname(path), exist_ok=True)
                data = base64.b64decode(msg["content_b64"])
                mode = "ab" if msg.get("append") else "wb"
                with open(path, mode) as fh:
                    fh.write(data)
                result.update({"ok": True, "size": os.path.getsize(path)})
            elif kind == "http":
                result.update({"ok": False,
                               "error": "no MCP servers in mock tasks"})
            else:
                result.update({"ok": False,
                               "error": f"unknown request type {kind!r}"})
        except FileNotFoundError as exc:
            result.update({"ok": False, "error": f"not found: {exc}"})
        except subprocess.TimeoutExpired:
            result.update({"ok": True, "exit_code": 124, "output": "",
                           "truncated": False, "timed_out": True})
        except Exception as exc:  # noqa: BLE001 - report, don't crash
            result.update({"ok": False, "error": f"{type(exc).__name__}: {exc}"})
        self.requests.append({"type": kind, "at": time.time()})
        await ws.send(json.dumps(result))

    async def run(self) -> dict:
        """Run the task; return the run record (score filled in by caller)."""
        self._prepare_workdir()
        instruction = open(os.path.join(self.task_dir, "instruction.md"),
                           encoding="utf-8").read()
        started = time.time()
        try:
            async with websockets.connect(
                    self.harness_url, max_size=MAX_FRAME,
                    ping_interval=None) as ws:
                await ws.send(json.dumps({
                    "type": "task", "protocol": 1,
                    "session": os.path.basename(self.task_dir),
                    "instruction": instruction,
                    "workdir": "/app",
                    "limits": {"agent_timeout_sec": self.timeout_sec,
                               "exec_timeout_sec": 600,
                               "max_output_bytes": 100000,
                               "max_write_bytes": 10000000},
                    "mcp_servers": [],
                }))
                while True:
                    try:
                        frame = await asyncio.wait_for(
                            ws.recv(), timeout=self.timeout_sec)
                    except asyncio.TimeoutError:
                        self.ended = "timeout"
                        break
                    msg = json.loads(frame)
                    mtype = msg.get("type")
                    if mtype == "result":
                        continue  # mock evaluator never sends requests
                    if mtype == "log":
                        self.log_lines.append(msg.get("text", ""))
                    elif mtype == "usage":
                        self.usage.append(msg)
                    elif mtype == "done":
                        self.final_message = msg.get("final_message", "")
                        self.ended = "done"
                        break
                    elif mtype == "error":
                        self.ended = f"error: {msg.get('message', '')}"
                        break
                    elif mtype in ("exec", "read_file", "write_file", "http"):
                        await self._handle_request(ws, msg)
                    else:
                        self.log_lines.append(f"ignored frame type {mtype}")
        except Exception as exc:  # noqa: BLE001
            self.ended = f"connection failed: {type(exc).__name__}: {exc}"
        elapsed = time.time() - started
        return {
            "task": os.path.basename(self.task_dir),
            "ended": self.ended,
            "seconds": round(elapsed, 1),
            "final_message": self.final_message,
            "log": self.log_lines,
            "usage": self.usage,
            "n_requests": len(self.requests),
            "workdir": self.workdir,
        }


def load_grader(task_dir: str):
    """Load a task's grader.py as a module."""
    # graders do `from common import ...`; common.py lives next to the tasks.
    parent = os.path.dirname(os.path.abspath(task_dir))
    if parent not in sys.path:
        sys.path.insert(0, parent)
    path = os.path.join(task_dir, "grader.py")
    spec = importlib.util.spec_from_file_location(
        f"grader_{os.path.basename(task_dir)}", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def grade_task(task_dir: str, workdir: str) -> tuple[float, dict]:
    """Run the task grader; returns (score, details)."""
    return load_grader(task_dir).grade(task_dir, workdir)


def export_artifacts(task_dir: str, workdir: str, run_record: dict,
                     artifacts_root: str, deliverable_roots: list[str]) -> None:
    """Export a task's deliverables in the kit's artifacts/ layout.

    ``deliverable_roots`` are container paths (e.g. ``/app/output``) whose
    new/changed files are exported under ``files/<path-without-leading-/>``.
    """
    task_id = os.path.basename(task_dir)
    dest = os.path.join(artifacts_root, task_id)
    os.makedirs(os.path.join(dest, "files"), exist_ok=True)
    for root in deliverable_roots:
        src = os.path.join(workdir, root.lstrip("/"))
        if not os.path.isdir(src):
            continue
        for dirpath, _, filenames in os.walk(src):
            for name in filenames:
                src_path = os.path.join(dirpath, name)
                rel_path = os.path.relpath(src_path, workdir)
                dst_path = os.path.join(dest, "files", rel_path)
                os.makedirs(os.path.dirname(dst_path), exist_ok=True)
                shutil.copyfile(src_path, dst_path)
    with open(os.path.join(dest, "final_message.md"), "w",
              encoding="utf-8") as fh:
        fh.write(run_record.get("final_message") or "")
    with open(os.path.join(dest, "trajectory.json"), "w",
              encoding="utf-8") as fh:
        json.dump({k: v for k, v in run_record.items()
                   if k not in ("workdir",)}, fh, indent=2, default=str)
