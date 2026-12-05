# Grader for mock task wind-diaphragm-shear.
# Reads reference.json (ground truth) and the deliverable CSV.
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import close, read_csv, score_checks, to_float  # noqa: E402


def grade(task_dir, workdir):
    ref = json.load(open(os.path.join(task_dir, "reference.json")))
    path = os.path.join(workdir, "app", "output", "diaphragm_shear.csv")
    gates = [("deliverable exists", os.path.isfile(path))]
    if not os.path.isfile(path):
        return score_checks([], gates)
    rows = read_csv(path)
    header = open(path).readline().strip()
    gates.append(("header exact", header == "level,q_kPa,trib_height_m,F_kN,v_kN_per_m,V_wall_kN"))
    gates.append(("3 rows in order", [r["level"] for r in rows] == ["Roof", "L2", "L1"]))
    checks = []
    for want, got in zip(ref["rows"], rows):
        checks.append((f"{want['level']} F_kN", close(to_float(got.get("F_kN")), want["F_kN"], 0.02)))
        checks.append((f"{want['level']} v_kN_per_m", close(to_float(got.get("v_kN_per_m")), want["v_kN_per_m"], 0.02)))
        checks.append((f"{want['level']} V_wall_kN", close(to_float(got.get("V_wall_kN")), want["V_wall_kN"], 0.02)))
    return score_checks(checks, gates)
