# Copyright 2026 Huiyu Chen
#
# Licensed under the MIT License. See LICENSE in the repository root.

"""TRIAD harness entry point: a WebSocket server speaking the PLE protocol.

Run with ``python serve.py`` (listens on ``$PORT``, default 8765). The
evaluator opens one connection per task; :func:`harness.solver.solve`
drives that task to completion. For local runs, set
``HARNESS_TRAJECTORY_DIR`` to a directory and each task's telemetry record
(model calls, tool calls, verifier verdicts, timings) is written there as
``<session>.json``.
"""

import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from harness import bridge, solver  # noqa: E402


async def handle(session: bridge.Session) -> str:
    """Solve one task; stash the telemetry record for local inspection."""
    try:
        return await solver.solve(session)
    finally:
        record = getattr(session, "record", None)
        out_dir = os.environ.get("HARNESS_TRAJECTORY_DIR")
        if record and out_dir:
            try:
                os.makedirs(out_dir, exist_ok=True)
                path = os.path.join(out_dir, f"{session.session_id}.json")
                with open(path, "w", encoding="utf-8") as fh:
                    json.dump(record, fh, indent=2, default=str)
            except OSError:
                pass


if __name__ == "__main__":
    bridge.run(handle)
