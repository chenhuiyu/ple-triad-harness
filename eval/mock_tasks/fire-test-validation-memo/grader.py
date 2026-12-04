# Grader for mock task fire-test-validation-memo.
import json
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import close, score_checks  # noqa: E402

HEADINGS = ["## Data & method", "## Results", "## Criterion check", "## Verdict"]


def _numbers_on_lines(text, keyword):
    hits = []
    for line in text.splitlines():
        if keyword.lower() in line.lower():
            hits += [float(m) for m in re.findall(r"(\d+(?:\.\d+)?)\s*%", line)]
    return hits


def _any_close(values, want, tol):
    return any(close(v, want, tol) for v in values)


def grade(task_dir, workdir):
    ref = json.load(open(os.path.join(task_dir, "reference.json")))
    path = os.path.join(workdir, "app", "output", "validation_memo.md")
    gates = [("deliverable exists", os.path.isfile(path))]
    if not os.path.isfile(path):
        return score_checks([], gates)
    text = open(path, encoding="utf-8").read()
    idx = [text.find(h) for h in HEADINGS]
    gates.append(("all 4 sections present", all(i >= 0 for i in idx)))
    gates.append(("sections in order", idx == sorted(idx) and all(i >= 0 for i in idx)))
    verdict_word = "NOT VALIDATED" if "NOT VALIDATED" in text.upper() else (
        "VALIDATED" if "VALIDATED" in text.upper() else "")
    gates.append(("verdict word present", verdict_word != ""))
    max_nums = _numbers_on_lines(text, "max")
    mean_nums = _numbers_on_lines(text, "mean")
    within_nums = _numbers_on_lines(text, "within")
    checks = [
        ("max deviation %", _any_close(max_nums, ref["max_dev_pct"], 0.05)),
        ("mean abs deviation %", _any_close(mean_nums, ref["mean_abs_dev_pct"], 0.05)),
        ("share within +-10%", _any_close(within_nums, ref["pct_within_10"], 0.02)),
        ("verdict correct", verdict_word == ref["verdict"]),
    ]
    return score_checks(checks, gates)
