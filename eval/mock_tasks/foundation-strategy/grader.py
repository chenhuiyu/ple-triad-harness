# Grader for mock task foundation-strategy.
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import close, read_json_safe, score_checks, to_float  # noqa: E402


def grade(task_dir, workdir):
    ref = json.load(open(os.path.join(task_dir, "reference.json")))
    jpath = os.path.join(workdir, "app", "output", "foundation_strategy.json")
    mpath = os.path.join(workdir, "app", "output", "foundation_memo.md")
    gates = [("json exists", os.path.isfile(jpath)),
             ("memo exists", os.path.isfile(mpath))]
    if not os.path.isfile(jpath):
        return score_checks([], gates)
    got = read_json_safe(jpath)
    gates.append(("valid JSON", got is not None))
    if got is None:
        return score_checks([], gates)
    pads = got.get("pads", [])
    gates.append(("6 pads", len(pads) == 6))
    if os.path.isfile(mpath):
        memo = open(mpath, encoding="utf-8").read()
        gates.append(("memo names all pads",
                      all(p in memo for p in ("P1", "P2", "P3", "P4", "P5", "P6"))))
    by_pad = {p.get("pad"): p for p in pads if isinstance(p, dict)}
    checks = []
    for want in ref["pads"]:
        g = by_pad.get(want["pad"], {})
        checks.append((f"{want['pad']} decision",
                       str(g.get("decision", "")).strip().lower() == want["decision"]))
        checks.append((f"{want['pad']} q_allow_kPa",
                       close(to_float(g.get("q_allow_kPa"), -1), want["q_allow_kPa"], 0.05)))
        checks.append((f"{want['pad']} settlement_mm",
                       close(to_float(g.get("settlement_mm"), -1), want["settlement_mm"], 0.10)))
    return score_checks(checks, gates)
