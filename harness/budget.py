# Copyright 2026 Huiyu Chen
#
# Licensed under the MIT License. See LICENSE in the repository root.

"""Budget controller: three tiers, early stop, wrap-up reserve.

The harness never spends the whole 6-hour task budget by default. Each tier
caps model calls and verifier rounds; the run stops early when the verifier
passes twice in a row, and the last slice of time is always reserved for
writing the final message. The tier is chosen from the environment
(``HARNESS_TIER``) or from the time the task allows.
"""

from __future__ import annotations

import os
from dataclasses import dataclass


@dataclass
class Tier:
    name: str
    max_planner_calls: int = 2
    max_solver_turns: int = 14
    verifier_rounds: int = 1
    max_fix_turns: int = 6
    max_tokens_per_call: int = int(
        os.environ.get("HARNESS_MAX_TOKENS", "1024"))
    # The planner writes a full structured plan (deliverables, gates, key
    # numbers, steps, risks) and must not be truncated: a 256-token cap cut
    # the cooling-water plan off mid-sentence. Solver/verifier turns only
    # need one tool call or a short verdict, so they use the smaller cap.
    max_planner_tokens: int = int(
        os.environ.get("HARNESS_PLANNER_TOKENS", "1024"))


TIERS = {
    "scout": Tier("scout", max_solver_turns=6, verifier_rounds=0, max_fix_turns=0),
    "standard": Tier("standard", max_solver_turns=14, verifier_rounds=1,
                     max_fix_turns=6),
    "deep": Tier("deep", max_solver_turns=20, verifier_rounds=2,
                 max_fix_turns=8, max_tokens_per_call=1536),
}

WRAP_UP_SEC = 240  # reserve this long before the deadline for the summary


def choose_tier(time_left: float | None) -> Tier:
    """Pick a tier from the environment, or from the time available."""
    name = os.environ.get("HARNESS_TIER", "").lower()
    if name in TIERS:
        return TIERS[name]
    if time_left is None:
        return TIERS["standard"]
    if time_left < 1800:
        return TIERS["scout"]
    if time_left > 3 * 3600:
        return TIERS["deep"]
    return TIERS["standard"]


def wrap_up_deadline(time_left: float | None) -> float | None:
    """Seconds the agent may still spend before wrap-up starts."""
    if time_left is None:
        return None
    return max(60.0, time_left - WRAP_UP_SEC)
