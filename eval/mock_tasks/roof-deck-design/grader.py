# Grader for mock task roof-deck-design.
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import close, score_checks  # noqa: E402


def grade(task_dir, workdir):
    ref = json.load(open(os.path.join(task_dir, "reference.json")))
    path = os.path.join(workdir, "app", "output", "roof_deck.json")
    gates = [("deliverable exists", os.path.isfile(path))]
    if not os.path.isfile(path):
        return score_checks([], gates)
    got = json.load(open(path))
    keys = {"selected_profile", "gauge", "span_m", "gravity_demand_kPa",
            "gravity_capacity_kPa", "gravity_dc_ratio", "uplift_demand_kPa",
            "uplift_capacity_kPa", "uplift_dc_ratio", "weight_kg_m2"}
    gates.append(("all keys present", keys <= set(got)))
    checks = [
        ("selected_profile", got.get("selected_profile") == ref["selected_profile"]),
        ("gauge", got.get("gauge") == ref["gauge"]),
        ("gravity_demand_kPa", close(float(got.get("gravity_demand_kPa", -1)), ref["gravity_demand_kPa"], 0.02)),
        ("gravity_capacity_kPa", close(float(got.get("gravity_capacity_kPa", -1)), ref["gravity_capacity_kPa"], 0.02)),
        ("gravity_dc_ratio", close(float(got.get("gravity_dc_ratio", -1)), ref["gravity_dc_ratio"], 0.02)),
        ("uplift_demand_kPa", close(float(got.get("uplift_demand_kPa", -1)), ref["uplift_demand_kPa"], 0.02)),
        ("uplift_capacity_kPa", close(float(got.get("uplift_capacity_kPa", -1)), ref["uplift_capacity_kPa"], 0.02)),
        ("uplift_dc_ratio", close(float(got.get("uplift_dc_ratio", -1)), ref["uplift_dc_ratio"], 0.02)),
        ("weight_kg_m2", close(float(got.get("weight_kg_m2", -1)), ref["weight_kg_m2"], 0.02)),
    ]
    return score_checks(checks, gates)
