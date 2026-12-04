# Grader for mock task cooling-water-flush-plan.
import json
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import close, score_checks  # noqa: E402

HEADINGS = ["## System volume", "## Flush flow & velocity",
            "## Chemical quantities", "## Sequence", "## Hold points"]


def _numbers_near(text, keyword, unit_pat):
    """Numbers (with unit) on lines mentioning `keyword`, else anywhere."""
    hits = []
    for line in text.splitlines():
        if keyword.lower() in line.lower():
            hits += [float(m) for m in re.findall(r"(\d+(?:\.\d+)?)\s*" + unit_pat, line)]
    return hits


def _any_close(values, want, tol):
    return any(close(v, want, tol) for v in values)


def grade(task_dir, workdir):
    ref = json.load(open(os.path.join(task_dir, "reference.json")))
    path = os.path.join(workdir, "app", "output", "flush_plan.md")
    gates = [("deliverable exists", os.path.isfile(path))]
    if not os.path.isfile(path):
        return score_checks([], gates)
    text = open(path, encoding="utf-8").read()
    idx = [text.find(h) for h in HEADINGS]
    gates.append(("all 5 sections present", all(i >= 0 for i in idx)))
    gates.append(("sections in order", idx == sorted(idx) and all(i >= 0 for i in idx)))
    vol_m3 = _numbers_near(text, "volume", r"m3|m³")
    flow = _numbers_near(text, "flow", r"m3/h")
    pas = _numbers_near(text, "passivator", r"L|litres?|liters?")
    cleaner = (_numbers_near(text, "cleaner", r"L|litres?|liters?")
               or _numbers_near(text, "pre-clean", r"L|litres?|liters?"))
    checks = [
        ("system volume m3", _any_close(vol_m3, ref["system_volume_m3"], 0.05)),
        ("flush flow m3/h", _any_close(flow, ref["flush_flow_m3h"], 0.05)),
        ("passivator L", _any_close(pas, ref["passivator_L"], 0.05)),
        ("cleaner L", _any_close(cleaner, ref["cleaner_L"], 0.05)),
    ]
    return score_checks(checks, gates)
