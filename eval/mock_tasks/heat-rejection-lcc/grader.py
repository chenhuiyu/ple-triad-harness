# Grader for mock task heat-rejection-lcc.
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import close, read_json_safe, score_checks, to_float  # noqa: E402


def grade(task_dir, workdir):
    ref = json.load(open(os.path.join(task_dir, "reference.json")))
    path = os.path.join(workdir, "app", "output", "lcc.json")
    gates = [("deliverable exists", os.path.isfile(path))]
    if not os.path.isfile(path):
        return score_checks([], gates)
    got = read_json_safe(path)
    gates.append(("valid JSON", got is not None))
    if got is None:
        return score_checks([], gates)
    gates.append(("options list present", isinstance(got.get("options"), list)
                  and len(got["options"]) == 3))
    gates.append(("recommended present", "recommended" in got))
    checks = []
    got_opts = {o.get("option"): o for o in got.get("options", []) if isinstance(o, dict)}
    for want in ref["options"]:
        g = got_opts.get(want["option"], {})
        checks.append((f"{want['option']} npv_usd",
                       close(to_float(g.get("npv_usd"), -1), want["npv_usd"], 0.01)))
        checks.append((f"{want['option']} annual_total_usd",
                       close(to_float(g.get("annual_total_usd"), -1), want["annual_total_usd"], 0.01)))
        checks.append((f"{want['option']} annual_energy_kwh",
                       close(to_float(g.get("annual_energy_kwh"), -1), want["annual_energy_kwh"], 0.01)))
    checks.append(("recommended", got.get("recommended") == ref["recommended"]))
    checks.append(("simple_payback_years",
                   close(to_float(got.get("simple_payback_years"), -1),
                         ref["simple_payback_years"], 0.02)))
    return score_checks(checks, gates)
