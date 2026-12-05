# Copyright 2026 Huiyu Chen
#
# Licensed under the MIT License. See LICENSE in the repository root.

"""Shared grading helpers for the mock dev set.

Mirrors the real PLE reward shape: ``0.4 * partial + 0.6 * [all hard gates
pass] * objective`` where ``partial`` is the fraction of numeric/section
checks passed and ``objective`` is 1 when every check passes. A deliverable
at the wrong path, or with a wrong header, fails its hard gates and scores
near zero — exactly the failure mode the harness is built to prevent.
"""

from __future__ import annotations

import csv
import json
import math
import os


def to_float(value, default=None):
    """Parse a number from a deliverable cell; None (or ``default``) when
    the cell is missing, empty or not a number. A malformed deliverable
    must fail its checks, never crash the grader (Qwen wrote an empty CSV
    cell and invalid JSON in the matrix runs and both crashed run_mock)."""
    if value is None:
        return default
    if isinstance(value, (int, float)):
        return float(value)
    try:
        return float(str(value).strip())
    except (ValueError, TypeError):
        return default


def close(actual: float, expected: float, tol: float) -> bool:
    """Relative-tolerance comparison (``tol`` as a fraction, e.g. 0.02).
    Unparseable actual values (None) fail the check."""
    if actual is None:
        return False
    if isinstance(actual, float) and math.isnan(actual):
        return False
    if expected == 0:
        return abs(actual) <= 1e-9
    return abs(actual - expected) / abs(expected) <= tol


def read_json_safe(path: str):
    """Parse a JSON deliverable; None when the file is missing or invalid.
    Callers add a ('valid JSON', False) gate in that case."""
    try:
        with open(path, encoding="utf-8") as fh:
            return json.load(fh)
    except (OSError, ValueError):
        return None


def read_csv(path: str) -> list[dict[str, str]]:
    with open(path, newline="", encoding="utf-8") as fh:
        return list(csv.DictReader(fh))


def read_json(path: str) -> dict:
    with open(path, encoding="utf-8") as fh:
        return json.load(fh)


def score_checks(checks: list[tuple[str, bool]],
                 gates: list[tuple[str, bool]]) -> tuple[float, dict]:
    """Aggregate per-check results into a PLE-style reward.

    Returns ``(reward, details)`` where details lists every check outcome.
    """
    passed = sum(1 for _, ok in checks if ok)
    partial = passed / len(checks) if checks else 0.0
    gates_ok = all(ok for _, ok in gates)
    objective = 1.0 if (passed == len(checks) and gates_ok) else 0.0
    reward = 0.4 * partial + 0.6 * gates_ok * objective
    details = {
        "partial": round(partial, 3),
        "gates_ok": gates_ok,
        "objective": objective,
        "reward": round(reward, 3),
        "checks": [{"name": name, "pass": bool(ok)} for name, ok in checks],
        "gates": [{"name": name, "pass": bool(ok)} for name, ok in gates],
    }
    return round(reward, 3), details


def missing(path: str) -> bool:
    return not os.path.isfile(path)
