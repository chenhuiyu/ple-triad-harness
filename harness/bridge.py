# Copyright 2026 Huiyu Chen
#
# Licensed under the MIT License. See LICENSE in the repository root.

"""Minimal WebSocket client for the PLE serve protocol (version 1).

Implements the wire format described in the competition's protocol
documentation: a `task` frame arrives first, then the harness sends
`exec` / `read_file` / `write_file` / `http` requests and one-way `log`,
`usage`, `done` and `error` messages. This module is an independent
implementation written from that specification; it vendors no kit code.

Only the Python standard library plus `websockets` is required.
"""

from __future__ import annotations

import asyncio
import base64
import json
import os
import sys
import time
from typing import Any

from websockets.asyncio.server import serve as _ws_serve
from websockets.exceptions import ConnectionClosed

MAX_FRAME = 16 << 20          # one message, in either direction
MAX_TIMEOUT_SEC = 600         # evaluator cap on exec / http timeouts
MAX_FINAL_CHARS = 1_000_000   # done.final_message is cut past this
WRITE_CHUNK = 4 << 20         # write_file sends a big file in parts


class Cancelled(Exception):
    """Raised when the evaluator cancels the task or closes the connection."""


class TaskError(Exception):
    """Raised when the evaluator returns ``ok: false`` for a request."""


class Session:
    """One task session: the harness side of a single evaluator connection."""

    def __init__(self, ws: Any, task: dict[str, Any]):
        self.ws = ws
        self.task = task
        self.session_id: str = str(task.get("session") or "local")
        self.instruction: str = task["instruction"]
        self.workdir: str = task.get("workdir") or "/app"
        limits = task.get("limits")
        self.limits: dict[str, Any] = limits if isinstance(limits, dict) else {}
        servers = task.get("mcp_servers")
        self.mcp_servers: list[dict[str, Any]] = (
            [s for s in servers if isinstance(s, dict)]
            if isinstance(servers, list)
            else []
        )
        budget = self.limits.get("agent_timeout_sec")
        self.deadline: float | None = (
            time.monotonic() + budget
            if isinstance(budget, (int, float)) and budget > 0
            else None
        )
        self.final_message = ""
        self.cancelled = asyncio.Event()
        self._next_id = 0
        self._waiting: dict[str, asyncio.Future[dict[str, Any]]] = {}
        self._lock = asyncio.Lock()
        # Every protocol frame this session sent or received, for telemetry.
        self.events: list[dict[str, Any]] = []

    def time_left(self) -> float | None:
        """Remaining seconds before the task deadline, or ``None``."""
        return None if self.deadline is None else self.deadline - time.monotonic()

    async def send(self, message: dict[str, Any]) -> None:
        """Send one JSON frame (one-way message)."""
        frame = json.dumps(message)
        if len(frame) > MAX_FRAME:
            raise TaskError(f"{message.get('type')}: frame over {MAX_FRAME} bytes")
        self.events.append({"dir": "out", "t": time.time(), "msg": message})
        async with self._lock:
            await self.ws.send(frame)

    async def _read_loop(self) -> None:
        """Dispatch result frames to waiting requests; watch for `cancel`."""
        try:
            async for frame in self.ws:
                try:
                    msg = json.loads(frame)
                except ValueError:
                    continue
                if not isinstance(msg, dict):
                    continue
                self.events.append({"dir": "in", "t": time.time(), "msg": msg})
                rid = msg.get("id")
                if (
                    msg.get("type") == "result"
                    and isinstance(rid, str)
                    and rid in self._waiting
                ):
                    fut = self._waiting.pop(rid)
                    if not fut.done():
                        fut.set_result(msg)
                elif msg.get("type") == "cancel":
                    break
        except ConnectionClosed:
            pass
        except Exception as exc:  # never let the reader die silently
            print(f"bridge: reader stopped: {type(exc).__name__}: {exc}",
                  file=sys.stderr, flush=True)
        finally:
            self.cancelled.set()
            for fut in self._waiting.values():
                if not fut.done():
                    fut.set_exception(Cancelled())
            self._waiting.clear()

    async def request(self, kind: str, **fields: Any) -> dict[str, Any]:
        """Send one request and await its matching ``result`` frame."""
        if self.cancelled.is_set():
            raise Cancelled()
        self._next_id += 1
        rid = str(self._next_id)
        message = {"type": kind, "id": rid,
                   **{k: v for k, v in fields.items() if v is not None}}
        frame = json.dumps(message)
        if len(frame) > MAX_FRAME:
            raise TaskError(f"{kind}: frame over {MAX_FRAME} bytes")
        loop = asyncio.get_running_loop()
        fut = loop.create_future()
        self._waiting[rid] = fut
        self.events.append({"dir": "out", "t": time.time(), "msg": message})
        try:
            try:
                async with self._lock:
                    await self.ws.send(frame)
            except ConnectionClosed:
                self.cancelled.set()
                raise Cancelled() from None
            return await fut
        finally:
            self._waiting.pop(rid, None)

    async def exec(self, command: str, timeout_sec: int = 120) -> dict[str, Any]:
        """Run ``bash -c <command>`` in the task container; return its result."""
        if not command or "\x00" in command:
            raise TaskError("exec: the command is empty or holds a NUL byte")
        result = await self.request(
            "exec", command=command,
            timeout_sec=max(1, min(int(timeout_sec), MAX_TIMEOUT_SEC)),
        )
        if not result.get("ok", True):
            raise TaskError(str(result.get("error") or "exec failed"))
        return result

    async def read_file(self, path: str) -> bytes:
        """Read a whole file from the task container (≤ 10 MB per read)."""
        result = await self.request("read_file", path=path)
        if not result.get("ok"):
            raise TaskError(str(result.get("error") or f"cannot read {path}"))
        if result.get("truncated"):
            raise TaskError(f"{path} is over the 10 MB a single read returns")
        return base64.b64decode(result["content_b64"])

    async def read_text(self, path: str, limit: int = 200_000) -> str:
        """Read a file as UTF-8 text, middle-clipped past ``limit`` chars."""
        raw = await self.read_file(path)
        text = raw.decode("utf-8", "replace")
        if len(text) <= limit:
            return text
        half = limit // 2
        return (text[:half] + f"\n[... {len(text) - limit} chars cut ...]\n"
                + text[-half:])

    async def write_file(self, path: str, data: bytes | str,
                         append: bool = False) -> int:
        """Write ``data`` to ``path`` in the task container; return new size."""
        if isinstance(data, str):
            data = data.encode()
        size = 0
        for start in range(0, max(len(data), 1), WRITE_CHUNK):
            chunk = data[start:start + WRITE_CHUNK]
            result = await self.request(
                "write_file", path=path,
                append=bool(append) or start > 0,
                content_b64=base64.b64encode(chunk).decode(),
            )
            if not result.get("ok"):
                raise TaskError(str(result.get("error") or "write failed"))
            size = result.get("size", size)
        return size

    async def http(self, url: str, method: str = "POST",
                   headers: dict[str, str] | None = None,
                   body: bytes = b"", timeout_sec: int = 120) -> dict[str, Any]:
        """HTTP request from inside the task container to an MCP server URL."""
        result = await self.request(
            "http", url=url, method=method, headers=headers or {},
            timeout_sec=max(1, min(int(timeout_sec), MAX_TIMEOUT_SEC)),
            body_b64=base64.b64encode(body).decode(),
        )
        if not result.get("ok", True):
            raise TaskError(str(result.get("error") or "http failed"))
        return {
            "status": result["status"],
            "headers": result.get("headers") or {},
            "body": base64.b64decode(result.get("body_b64") or ""),
            "truncated": bool(result.get("truncated")),
        }

    async def log(self, text: str) -> None:
        """Append a line to the run log (one-way, best effort)."""
        try:
            await self.send({"type": "log", "text": text[:20000]})
        except (ConnectionClosed, asyncio.CancelledError):
            pass

    async def usage(self, model: str, input_tokens: int = 0,
                    output_tokens: int = 0, cache_read_tokens: int = 0) -> None:
        """Report token usage for one model call (one-way, best effort)."""
        try:
            await self.send({
                "type": "usage", "model": model,
                "input_tokens": max(0, int(input_tokens)),
                "output_tokens": max(0, int(output_tokens)),
                "cache_read_tokens": max(0, int(cache_read_tokens)),
            })
        except (ConnectionClosed, asyncio.CancelledError):
            pass


async def _handle_connection(ws: Any, handler: Any) -> None:
    """Serve one evaluator connection: task frame -> handler -> done/error."""
    try:
        task = json.loads(await ws.recv())
    except (ConnectionClosed, ValueError):
        return
    if (not isinstance(task, dict) or task.get("type") != "task"
            or not isinstance(task.get("instruction"), str)):
        try:
            await ws.send(json.dumps(
                {"type": "error", "message": "expected a task message first"}))
        except ConnectionClosed:
            pass
        return
    session = Session(ws, task)
    reader = asyncio.create_task(session._read_loop())
    work = asyncio.create_task(handler(session))
    stop = asyncio.create_task(session.cancelled.wait())
    try:
        done, _ = await asyncio.wait({work, stop},
                                     return_when=asyncio.FIRST_COMPLETED)
        if work in done and not work.cancelled() and work.exception() is None:
            answer = work.result()
            final = (answer if isinstance(answer, str) and answer
                     else session.final_message)
            await session.send({"type": "done",
                                "final_message": final[:MAX_FINAL_CHARS]})
        elif work in done and work.exception() is not None \
                and not isinstance(work.exception(), Cancelled):
            exc = work.exception()
            print(f"harness error: {type(exc).__name__}: {exc}",
                  file=sys.stderr, flush=True)
            if session.final_message:
                await session.log(
                    f"harness error after summary: {type(exc).__name__}: {exc}"[:2000])
                await session.send({"type": "done", "final_message":
                                    session.final_message[:MAX_FINAL_CHARS]})
            else:
                await session.send({"type": "error",
                                    "message": f"{type(exc).__name__}: {exc}"[:2000]})
        else:
            # Cancelled (timeout): give the handler a brief chance to finish,
            # then report whatever summary exists.
            await asyncio.wait({work}, timeout=2)
            if not work.done():
                work.cancel()
                await asyncio.wait({work}, timeout=6)
            final = ""
            if work.done() and not work.cancelled() \
                    and work.exception() is None:
                final = work.result() or ""
            final = final or session.final_message or "(stopped: time is up)"
            await session.send({"type": "done",
                                "final_message": final[:MAX_FINAL_CHARS]})
    except ConnectionClosed:
        pass
    finally:
        for t in (work, stop, reader):
            t.cancel()


async def serve_forever(handler: Any, port: int | None = None) -> None:
    """Listen for evaluator connections on ``$PORT`` (default 8765)."""
    port = int(port or os.environ.get("PORT", 8765))

    async def on_connect(ws: Any) -> None:
        await _handle_connection(ws, handler)

    async with _ws_serve(on_connect, "0.0.0.0", port,
                         max_size=MAX_FRAME, ping_interval=None):
        print(f"triad harness listening on {port}", flush=True)
        await asyncio.Future()


def run(handler: Any, port: int | None = None) -> None:
    """Serve ``handler(session)`` until interrupted."""
    try:
        asyncio.run(serve_forever(handler, port))
    except KeyboardInterrupt:
        pass
