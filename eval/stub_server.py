# Copyright 2026 Huiyu Chen
#
# Licensed under the MIT License. See LICENSE in the repository root.

"""Scripted stand-in for a model server (tests only, never for scoring).

Implements just enough of the OpenAI Chat Completions API
(``POST /v1/chat/completions``) to drive the TRIAD harness end-to-end
against the mock evaluator with a *known-good* scripted agent for the
``wind-diaphragm-shear`` task. It lets us verify the protocol plumbing,
the digest/plan/solve/verify phases, the artifact export and the graders
before the real local models finish downloading.

The stand-in classifies each conversation by its system prompt (planner /
solver / verifier) and plays a fixed script:
- planner: returns a canned plan with KEY NUMBERS (incl. units);
- solver: reads the digest, runs calc, writes the deliverable CSV,
  reads it back, then finishes with a summary;
- verifier: returns a PASS verdict JSON with the re-derived numbers.

Run:  python eval/stub_server.py --port 8123
Then:  OPENAI_BASE_URL=http://127.0.0.1:8123/v1 OPENAI_API_KEY=dummy
       MODEL_NAME=stub-model python eval/run_mock.py --tasks wind-diaphragm-shear
"""

from __future__ import annotations

import argparse
import json
import math
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

PLAN = """1. DELIVERABLES
- /app/output/diaphragm_shear.csv (CSV, columns level,q_kPa,trib_height_m,F_kN,v_kN_per_m,V_wall_kN; rows Roof, L2, L1)
2. HARD GATES
- File exists at /app/output/diaphragm_shear.csv; header exact; 3 rows in order Roof, L2, L1.
3. KEY NUMBERS
- diaphragm shear: kN/m
- wind force: kN
- shear-wall load: kN
4. SOURCES
- wind_schedule.csv holds q_i and tributary heights; drawing.pdf holds geometry (36 m face, 24 m span, 2 walls).
5. STEPS
- Read digest and wind_schedule.csv; calc F_i = q_i x h_trib x 36; calc v_i = F_i / 48; calc V_wall cumulative / 2; write CSV; read it back.
6. RISKS
- Using the full storey height for the roof (it is 1.8 m, not 3.6 m); forgetting the /2 wall share; writing the CSV to the wrong path.
"""

CALC_CODE = """q = {'Roof': 1.10, 'L2': 0.95, 'L1': 0.85}
h = {'Roof': 1.8, 'L2': 3.6, 'L1': 3.6}
F = {lv: q[lv] * h[lv] * 36.0 for lv in q}
v = {lv: F[lv] / 48.0 for lv in q}
cum = 0.0
V = {}
for lv in ['Roof', 'L2', 'L1']:
    cum += F[lv]
    V[lv] = cum / 2.0
for lv in ['Roof', 'L2', 'L1']:
    print(lv, 'F=%.2f kN' % F[lv], 'v=%.3f kN/m' % v[lv], 'V_wall=%.2f kN' % V[lv])
"""

CSV_CONTENT = ("level,q_kPa,trib_height_m,F_kN,v_kN_per_m,V_wall_kN\n"
               "Roof,1.10,1.8,71.28,1.485,35.64\n"
               "L2,0.95,3.6,123.12,2.565,97.20\n"
               "L1,0.85,3.6,110.16,2.295,152.28\n")

FINAL = ("Wrote /app/output/diaphragm_shear.csv: Roof F=71.28 kN, v=1.485 kN/m, "
         "V_wall=35.64 kN; L2 F=123.12 kN, v=2.565 kN/m, V_wall=97.20 kN; "
         "L1 F=110.16 kN, v=2.295 kN/m, V_wall=152.28 kN. "
         "All values computed with code and read back from the file.")

VERDICT = json.dumps({
    "verdict": "PASS",
    "gate_failures": [],
    "number_checks": [
        {"name": "Roof F", "solver_value": 71.28, "rederived_value": 71.28,
         "unit": "kN", "match": True, "note": "1.10*1.8*36"},
        {"name": "L2 v", "solver_value": 2.565, "rederived_value": 2.565,
         "unit": "kN/m", "match": True, "note": "123.12/48"},
        {"name": "L1 V_wall", "solver_value": 152.28,
         "rederived_value": 152.28, "unit": "kN", "match": True,
         "note": "(71.28+123.12+110.16)/2"}],
    "quantities": [
        {"name": "diaphragm shear", "value": 1.485, "unit": "kN/m"},
        {"name": "wind force", "value": 71.28, "unit": "kN"},
        {"name": "shear-wall load", "value": 152.28, "unit": "kN"}],
    "issues": [],
    "summary": "Deliverable matches an independent re-derivation; gates pass."
})


def _tool_call(call_id, name, args):
    return {"id": call_id, "type": "function",
            "function": {"name": name, "arguments": json.dumps(args)}}


def _reply(content, tool_calls, n_in, n_out):
    msg = {"role": "assistant", "content": content}
    if tool_calls:
        msg["tool_calls"] = tool_calls
    return {"id": "stub-1", "object": "chat.completion",
            "created": 0, "model": "stub-model",
            "choices": [{"index": 0, "message": msg,
                         "finish_reason": "tool_calls" if tool_calls else "stop"}],
            "usage": {"prompt_tokens": n_in, "completion_tokens": n_out,
                      "total_tokens": n_in + n_out}}


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):  # keep the test output clean
        pass

    def do_POST(self):
        if not self.path.endswith("/chat/completions"):
            self.send_error(404)
            return
        length = int(self.headers.get("Content-Length") or 0)
        body = json.loads(self.rfile.read(length) or b"{}")
        messages = body.get("messages", [])
        system = ""
        for m in messages:
            if m.get("role") == "system":
                system = m.get("content", "")
                break
        n_in = sum(len(str(m.get("content", ""))) // 4 for m in messages) + 50
        if "planning a task" in system:
            phase = "planner"
        elif "independent checking engineer" in system:
            phase = "verifier"
        else:
            phase = "solver"
        # Stateless script step: how many assistant turns this conversation
        # already has (the harness appends one per tool round).
        step = sum(1 for m in messages if m.get("role") == "assistant")
        if phase == "planner":
            reply = _reply(PLAN, [], n_in, 120)
        elif phase == "verifier":
            reply = _reply(VERDICT, [], n_in, 150)
        else:
            script = [
                ("", [_tool_call("c1", "read_file",
                                 {"path": "_harness/digest.md"})]),
                ("", [_tool_call("c2", "read_file",
                                 {"path": "wind_schedule.csv"})]),
                ("", [_tool_call("c3", "calc", {"code": CALC_CODE})]),
                ("", [_tool_call("c4", "write_file",
                                 {"path": "/app/output/diaphragm_shear.csv",
                                  "content": CSV_CONTENT})]),
                ("", [_tool_call("c5", "read_file",
                                 {"path": "/app/output/diaphragm_shear.csv"})]),
                (FINAL, []),
            ]
            content, calls = script[min(step, len(script) - 1)]
            reply = _reply(content, calls, n_in, 60)
        data = json.dumps(reply).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--port", type=int, default=8123)
    args = parser.parse_args()
    print(f"stub model server on http://127.0.0.1:{args.port}", flush=True)
    ThreadingHTTPServer(("127.0.0.1", args.port), Handler).serve_forever()
