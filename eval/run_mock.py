# Copyright 2026 Huiyu Chen
#
# Licensed under the MIT License. See LICENSE in the repository root.

"""Run the TRIAD harness against the mock dev set and score it.

Starts ``serve.py`` as a subprocess (with the caller's environment, so
``OPENAI_BASE_URL`` / ``MODEL_NAME`` / ``HARNESS_TIER`` flow through),
runs each mock task through :class:`mock_evaluator.MockEvaluator`, grades
the deliverables, and writes ``results.json`` plus a kit-layout
``artifacts/`` export.

Usage:
    python eval/run_mock.py [--tasks wind-diaphragm-shear,...]
        [--timeout 1800] [--out runs/<name>] [--no-export]
"""

from __future__ import annotations

import argparse
import asyncio
import json
import os
import shutil
import socket
import subprocess
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(HERE)
TASKS_DIR = os.path.join(HERE, "mock_tasks")

sys.path.insert(0, HERE)
from mock_evaluator import MockEvaluator, export_artifacts, grade_task  # noqa: E402

ALL_TASKS = sorted(
    d for d in os.listdir(TASKS_DIR)
    if os.path.isdir(os.path.join(TASKS_DIR, d))
    and os.path.isfile(os.path.join(TASKS_DIR, d, "grader.py")))


def _free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def _wait_port(port: int, timeout: float = 30.0) -> bool:
    deadline = time.time() + timeout
    while time.time() < deadline:
        try:
            with socket.create_connection(("127.0.0.1", port), timeout=1):
                return True
        except OSError:
            time.sleep(0.5)
    return False


async def _run_all(tasks: list[str], harness_url: str, timeout: int,
                   work_root: str, out_dir: str,
                   done: dict[str, dict]) -> list[dict]:
    results = []
    for task_id in tasks:
        if task_id in done:
            print(f"[{task_id}] already done, skipping", flush=True)
            results.append(done[task_id])
            continue
        task_dir = os.path.join(TASKS_DIR, task_id)
        ev = MockEvaluator(harness_url, task_dir,
                           os.path.join(work_root, task_id),
                           timeout_sec=timeout)
        record = await ev.run()
        score, details = grade_task(task_dir, ev.workdir)
        record["score"] = score
        record["grading"] = details
        in_tok = sum(u.get("input_tokens", 0) for u in record["usage"])
        out_tok = sum(u.get("output_tokens", 0) for u in record["usage"])
        record["tokens"] = {"input": in_tok, "output": out_tok,
                            "total": in_tok + out_tok}
        results.append(record)
        done[task_id] = record
        _save_partial(out_dir, results)
        print(f"[{task_id}] score={score:.3f} ended={record['ended']} "
              f"{record['seconds']}s tokens={in_tok + out_tok} "
              f"requests={record['n_requests']}", flush=True)
    return results


def _save_partial(out_dir: str, results: list[dict]) -> None:
    """Write results.json after every task, so a killed run resumes."""
    mean_score = sum(r["score"] for r in results) / len(results)
    summary = {
        "model": os.environ.get("MODEL_NAME", "?"),
        "tier": os.environ.get("HARNESS_TIER", "?"),
        "mean_score": round(mean_score, 4),
        "total_tokens": sum(r["tokens"]["total"] for r in results),
        "total_seconds": round(sum(r["seconds"] for r in results), 1),
        "partial": True,
        "results": results,
    }
    tmp = os.path.join(out_dir, "results.json.tmp")
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump(summary, fh, indent=2)
    os.replace(tmp, os.path.join(out_dir, "results.json"))


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--tasks", default="",
                        help="comma-separated task ids (default: all)")
    parser.add_argument("--timeout", type=int, default=1800,
                        help="per-task agent timeout in seconds")
    parser.add_argument("--out", default="",
                        help="results directory (default: runs/<ts>)")
    parser.add_argument("--no-export", action="store_true",
                        help="skip the artifacts/ export")
    args = parser.parse_args()

    tasks = [t for t in args.tasks.split(",") if t] or ALL_TASKS
    unknown = [t for t in tasks if t not in ALL_TASKS]
    if unknown:
        print(f"unknown tasks: {unknown} (available: {ALL_TASKS})")
        sys.exit(2)
    out_dir = args.out or os.path.join(
        REPO, "runs", time.strftime("%Y%m%d-%H%M%S"))
    os.makedirs(out_dir, exist_ok=True)
    work_root = os.path.join(out_dir, "work")

    # Resume: keep tasks already scored in a previous (possibly killed) run.
    done: dict[str, dict] = {}
    prev = os.path.join(out_dir, "results.json")
    if os.path.isfile(prev):
        try:
            with open(prev, encoding="utf-8") as fh:
                for r in json.load(fh).get("results", []):
                    done[r["task"]] = r
            print(f"resuming {out_dir}: {len(done)} task(s) already done")
        except (ValueError, KeyError):
            pass

    port = _free_port()
    env = dict(os.environ)
    env["PORT"] = str(port)
    env.setdefault("HARNESS_TRAJECTORY_DIR", os.path.join(out_dir, "trajectories"))
    serve = subprocess.Popen(
        [sys.executable, os.path.join(REPO, "serve.py")],
        env=env, stdout=open(os.path.join(out_dir, "serve.log"), "w"),
        stderr=subprocess.STDOUT)
    try:
        if not _wait_port(port):
            print("serve.py did not start; see", out_dir + "/serve.log")
            sys.exit(1)
        results = asyncio.run(_run_all(
            tasks, f"ws://127.0.0.1:{port}", args.timeout, work_root,
            out_dir, done))
    finally:
        serve.terminate()
        try:
            serve.wait(timeout=10)
        except subprocess.TimeoutExpired:
            serve.kill()

    mean_score = sum(r["score"] for r in results) / len(results)
    total_tokens = sum(r["tokens"]["total"] for r in results)
    total_seconds = sum(r["seconds"] for r in results)
    summary = {
        "tasks": tasks,
        "model": os.environ.get("MODEL_NAME", "?"),
        "tier": os.environ.get("HARNESS_TIER", "?"),
        "mean_score": round(mean_score, 4),
        "total_tokens": total_tokens,
        "total_seconds": round(total_seconds, 1),
        "mean_seconds_per_task": round(total_seconds / len(results), 1),
        "partial": False,
        "results": results,
    }
    with open(os.path.join(out_dir, "results.json"), "w",
              encoding="utf-8") as fh:
        json.dump(summary, fh, indent=2)
    if not args.no_export:
        artifacts_root = os.path.join(REPO, "artifacts")
        for record in results:
            task_dir = os.path.join(TASKS_DIR, record["task"])
            export_artifacts(task_dir, record["workdir"], record,
                             artifacts_root, ["/app/output"])
        print(f"artifacts exported to {artifacts_root}")
    print(f"\nMEAN SCORE {mean_score:.3f} over {len(results)} tasks | "
          f"tokens {total_tokens} | {total_seconds:.0f}s total")
    print(f"results in {out_dir}")


if __name__ == "__main__":
    main()
