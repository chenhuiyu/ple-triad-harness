# Grader for mock task seismic-diaphragm-shear.
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import close, read_csv, score_checks, to_float  # noqa: E402


def grade(task_dir, workdir):
    ref = json.load(open(os.path.join(task_dir, "reference.json")))
    path = os.path.join(workdir, "app", "output", "seismic_diaphragm.csv")
    gates = [("deliverable exists", os.path.isfile(path))]
    if not os.path.isfile(path):
        return score_checks([], gates)
    rows = read_csv(path)
    header = open(path).readline().strip()
    gates.append(("header exact", header == "level,Fx_kN,Fpx_kN,Fpx_min_kN,Fpx_max_kN,v_kN_per_m"))
    gates.append(("3 rows in order", [r["level"] for r in rows] == ["Roof", "L2", "L1"]))
    checks = []
    for want, got in zip(ref["rows"], rows):
        for key in ("Fx_kN", "Fpx_kN", "Fpx_min_kN", "Fpx_max_kN", "v_kN_per_m"):
            checks.append((f"{want['level']} {key}",
                           close(to_float(got.get(key)), want[key], 0.02)))
    return score_checks(checks, gates)
