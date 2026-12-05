# Grader for mock task lv-cable-sizing.
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import close, read_csv, score_checks, to_float  # noqa: E402


def grade(task_dir, workdir):
    ref = json.load(open(os.path.join(task_dir, "reference.json")))
    path = os.path.join(workdir, "app", "output", "cable_schedule.csv")
    gates = [("deliverable exists", os.path.isfile(path))]
    if not os.path.isfile(path):
        return score_checks([], gates)
    rows = read_csv(path)
    header = open(path).readline().strip()
    gates.append(("header exact", header == "circuit,load_kVA,length_m,current_A,cable_mm2,vd_pct,pass"))
    gates.append(("6 rows in order", [r["circuit"] for r in rows] == ["C1", "C2", "C3", "C4", "C5", "C6"]))
    checks = []
    for want, got in zip(ref["rows"], rows):
        checks.append((f"{want['circuit']} current_A", close(to_float(got.get("current_A")), want["current_A"], 0.02)))
        checks.append((f"{want['circuit']} cable_mm2", to_float(got.get("cable_mm2")) == want["cable_mm2"]))
        checks.append((f"{want['circuit']} vd_pct", close(to_float(got.get("vd_pct")), want["vd_pct"], 0.05)))
        checks.append((f"{want['circuit']} pass", str(got.get("pass", "")).strip().lower() == str(want["pass"]).lower()))
    return score_checks(checks, gates)
