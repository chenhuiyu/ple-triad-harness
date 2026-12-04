# Copyright 2026 Huiyu Chen
#
# Licensed under the MIT License. See LICENSE in the repository root.

"""Regenerate the demo artefacts from mock-dev-set runs.

Reads one or more ``runs/<name>/results.json`` files and writes:
- ``figures/architecture.svg`` — the TRIAD pipeline diagram;
- ``figures/score_vs_cost.png`` — mean score vs mean tokens per task;
- ``figures/failure_breakdown.png`` — failure categories across runs;
- ``demo/dashboard.html`` — a self-contained dashboard (figures embedded).

Usage: python demo/run_demo.py runs/standard-qwen3b [runs/...]
"""

from __future__ import annotations

import base64
import html
import json
import os
import sys
from collections import Counter

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(HERE)
FIGURES = os.path.join(REPO, "figures")

ARCHITECTURE_SVG = """<svg xmlns="http://www.w3.org/2000/svg" width="960" height="420" viewBox="0 0 960 420" font-family="Inter, system-ui, sans-serif">
<defs><marker id="arr" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" orient="auto-start-reverse"><path d="M0 0L10 5L0 10z" fill="#64748b"/></marker></defs>
<rect width="960" height="420" rx="16" fill="#0f172a"/>
<text x="30" y="42" font-size="20" font-weight="700" fill="#f1f5f9">TRIAD — plan · solve · verify</text>
<text x="30" y="66" font-size="13" fill="#94a3b8">One task, four phases. The verifier works from a fresh context and may not write.</text>
<g font-size="13" font-weight="600">
<rect x="30" y="100" width="170" height="86" rx="12" fill="#1e293b" stroke="#38bdf8"/><text x="48" y="130" fill="#38bdf8">1 · DIGEST (code)</text><text x="48" y="152" font-size="11" font-weight="400" fill="#cbd5e1">scan project folder</text><text x="48" y="168" font-size="11" font-weight="400" fill="#cbd5e1">structured summary + BM25</text>
<rect x="230" y="100" width="170" height="86" rx="12" fill="#1e293b" stroke="#a78bfa"/><text x="248" y="130" fill="#a78bfa">2 · PLANNER</text><text x="248" y="152" font-size="11" font-weight="400" fill="#cbd5e1">deliverables + hard gates</text><text x="248" y="168" font-size="11" font-weight="400" fill="#cbd5e1">key numbers with units</text>
<rect x="430" y="100" width="170" height="86" rx="12" fill="#1e293b" stroke="#34d399"/><text x="448" y="130" fill="#34d399">3 · SOLVER</text><text x="448" y="152" font-size="11" font-weight="400" fill="#cbd5e1">tool loop: bash · read · write</text><text x="448" y="168" font-size="11" font-weight="400" fill="#cbd5e1">calc = executed Python only</text>
<rect x="630" y="100" width="170" height="86" rx="12" fill="#1e293b" stroke="#fbbf24"/><text x="648" y="130" fill="#fbbf24">4 · VERIFIER</text><text x="648" y="152" font-size="11" font-weight="400" fill="#cbd5e1">fresh context, no writes</text><text x="648" y="168" font-size="11" font-weight="400" fill="#cbd5e1">re-derives top-3 numbers</text>
<rect x="830" y="100" width="100" height="86" rx="12" fill="#1e293b" stroke="#f472b6"/><text x="848" y="130" fill="#f472b6">DONE</text><text x="848" y="152" font-size="11" font-weight="400" fill="#cbd5e1">deliverables</text><text x="848" y="168" font-size="11" font-weight="400" fill="#cbd5e1">+ final msg</text>
</g>
<g stroke="#64748b" stroke-width="2" fill="none" marker-end="url(#arr)">
<path d="M200 143 H228"/><path d="M400 143 H428"/><path d="M600 143 H628"/><path d="M800 143 H828"/>
</g>
<g font-size="12">
<rect x="30" y="220" width="440" height="150" rx="12" fill="#1e293b"/><text x="48" y="248" font-size="13" font-weight="700" fill="#f1f5f9">Deterministic checks (no model)</text><text x="48" y="272" fill="#cbd5e1">· Unit / dimension checker — kN/m is not kN, mm is not m</text><text x="48" y="294" fill="#cbd5e1">· Hard-gate check — exact paths, headers, required sections</text><text x="48" y="316" fill="#cbd5e1">· Calc scripts saved under _harness/ so the verifier re-runs them</text><text x="48" y="338" fill="#cbd5e1">· BM25 lookup over the digest — evidence by relevance, not re-reads</text>
<rect x="490" y="220" width="440" height="150" rx="12" fill="#1e293b"/><text x="508" y="248" font-size="13" font-weight="700" fill="#f1f5f9">Budget controller</text><text x="508" y="272" fill="#cbd5e1">· Tiers: scout (no verify) · standard (1 round) · deep (2 rounds)</text><text x="508" y="294" fill="#cbd5e1">· Early stop on two consecutive verifier passes</text><text x="508" y="316" fill="#cbd5e1">· Wrap-up reserve: last 240 s are for the final message only</text><text x="508" y="338" fill="#cbd5e1">· Model-agnostic: OpenAI-compatible endpoint, any google-cloud model</text>
</g>
</svg>
"""


def load_runs(run_dirs: list[str]) -> list[dict]:
    runs = []
    for d in run_dirs:
        path = os.path.join(d, "results.json")
        if not os.path.isfile(path):
            print(f"skip {d}: no results.json")
            continue
        with open(path, encoding="utf-8") as fh:
            runs.append(json.load(fh))
    return runs


def categorize(check_name: str, gate: bool = False) -> str:
    name = check_name.lower()
    if gate:
        return "wrong path / format (hard gate)"
    if "decision" in name or "selected" in name or "verdict" in name \
            or "recommended" in name:
        return "wrong selection / decision"
    if "section" in name or "heading" in name or "memo names" in name:
        return "missing section"
    if any(k in name for k in ("npv", "payback", "k_n", "v_k", "current",
                               "vd_", "volume", "flow", "deviation", "ratio",
                               "demand", "capacity", "settlement", "q_allow",
                               "applied", "fpx", "fx_", "passivator",
                               "cleaner", "within", "weight")):
        return "numeric error"
    return "other"


def failure_breakdown(runs: list[dict]) -> Counter:
    counts: Counter = Counter()
    for run in runs:
        for r in run["results"]:
            details = r.get("grading", {})
            for c in details.get("checks", []):
                if not c.get("pass"):
                    counts[categorize(c["name"])] += 1
            for g in details.get("gates", []):
                if not g.get("pass"):
                    counts[categorize(g["name"], gate=True)] += 1
    return counts


def plot_score_vs_cost(runs: list[dict], path: str) -> None:
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    fig, ax = plt.subplots(figsize=(8.5, 5.2))
    fig.patch.set_facecolor("white")
    ax.set_facecolor("white")
    pts = []
    for run in runs:
        n = max(1, len(run["results"]))
        x = run["total_tokens"] / n
        y = run["mean_score"]
        label = f"{run['model']} · {run['tier']}"
        pts.append((x, y, label))
    pts.sort()
    xs = [p[0] for p in pts]
    ys = [p[1] for p in pts]
    # Pareto frontier (max score so far as cost grows)
    frontier_x, frontier_y = [], []
    best = -1.0
    for x, y, _ in pts:
        if y > best:
            frontier_x.append(x)
            frontier_y.append(y)
            best = y
    if len(frontier_x) > 1:
        ax.step(frontier_x, frontier_y, where="post", color="#94a3b8",
                linestyle="--", linewidth=1.2, label="Pareto frontier")
    colors = ["#2563eb", "#059669", "#d97706", "#dc2626", "#7c3aed", "#0891b2"]
    for i, (x, y, label) in enumerate(pts):
        ax.scatter([x], [y], s=110, color=colors[i % len(colors)],
                   zorder=3, edgecolor="white")
        ax.annotate(label, (x, y), textcoords="offset points",
                    xytext=(10, 8), fontsize=10)
    ax.axhline(0.138, color="#dc2626", linestyle=":", linewidth=1.2)
    ax.text(max(xs) * 0.98, 0.145, "PLE Stage-2 qualification bar: 0.138",
            ha="right", fontsize=9, color="#dc2626")
    ax.set_xlabel("Mean tokens per task")
    ax.set_ylabel("Mean mock-dev-set score (0–1)")
    ax.set_title("Score vs cost on the mock dev set (8 tasks)")
    ax.grid(True, alpha=0.25)
    ax.set_ylim(0, 1.02)
    if len(frontier_x) > 1:
        ax.legend(fontsize=9, loc="lower right")
    fig.tight_layout()
    fig.savefig(path, dpi=160)
    plt.close(fig)


def plot_failures(counts: Counter, path: str) -> None:
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    items = counts.most_common()
    if not items:
        items = [("no failures recorded", 0)]
    labels = [i[0] for i in items][::-1]
    values = [i[1] for i in items][::-1]
    fig, ax = plt.subplots(figsize=(8.5, 4.6))
    fig.patch.set_facecolor("white")
    ax.set_facecolor("white")
    bars = ax.barh(labels, values, color="#2563eb", height=0.55)
    for bar, v in zip(bars, values):
        ax.text(bar.get_width() + 0.3, bar.get_y() + bar.get_height() / 2,
                str(v), va="center", fontsize=11)
    ax.set_xlabel("Failed checks / gates (across all runs)")
    ax.set_title("Dev-set failure breakdown")
    ax.grid(axis="x", alpha=0.25)
    ax.set_xlim(0, max(values) * 1.25 + 1)
    fig.tight_layout()
    fig.savefig(path, dpi=160)
    plt.close(fig)


def _b64(path: str) -> str:
    with open(path, "rb") as fh:
        return base64.b64encode(fh.read()).decode()


def build_dashboard(runs: list[dict], counts: Counter) -> str:
    rows = []
    for run in runs:
        for r in run["results"]:
            verdicts = ""
            trajs = r.get("trajectory", {})
            rows.append(
                f"<tr><td>{html.escape(r['task'])}</td>"
                f"<td>{html.escape(run['model'])}</td>"
                f"<td>{html.escape(run['tier'])}</td>"
                f"<td class='num'>{r['score']:.3f}</td>"
                f"<td class='num'>{r['seconds']:.0f}s</td>"
                f"<td class='num'>{r['tokens']['total']:,}</td>"
                f"<td>{html.escape(r['ended'])}</td></tr>")
    mean_all = (sum(r["mean_score"] * len(r["results"]) for r in runs)
                / max(1, sum(len(r["results"]) for r in runs)))
    best = max(runs, key=lambda r: r["mean_score"]) if runs else None
    arch = ARCHITECTURE_SVG
    svc = _b64(os.path.join(FIGURES, "score_vs_cost.png"))
    fb = _b64(os.path.join(FIGURES, "failure_breakdown.png"))
    cards = ""
    if best:
        cards = f"""
        <div class="card"><div class="big">{mean_all:.3f}</div><div class="lbl">mean score, all runs (mock dev set)</div></div>
        <div class="card"><div class="big">{best['mean_score']:.3f}</div><div class="lbl">best config: {html.escape(best['model'])} · {html.escape(best['tier'])}</div></div>
        <div class="card"><div class="big">{sum(len(r['results']) for r in runs)}</div><div class="lbl">task runs, {len(runs)} configs</div></div>
        <div class="card"><div class="big">{sum(r['total_tokens'] for r in runs):,}</div><div class="lbl">total tokens across runs</div></div>"""
    return f"""<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8">
<title>TRIAD — mock dev set dashboard</title>
<style>
body{{margin:0;font-family:Inter,system-ui,sans-serif;background:#0f172a;color:#e2e8f0}}
.wrap{{max-width:1060px;margin:0 auto;padding:32px 20px 60px}}
h1{{font-size:28px;margin:0 0 6px}} p.sub{{color:#94a3b8;margin:0 0 24px}}
.grid{{display:grid;grid-template-columns:repeat(4,1fr);gap:14px;margin-bottom:24px}}
.card{{background:#1e293b;border-radius:14px;padding:18px}}
.big{{font-size:30px;font-weight:800;color:#38bdf8}} .lbl{{color:#94a3b8;font-size:13px;margin-top:4px}}
figure{{background:#1e293b;border-radius:14px;padding:18px;margin:0 0 24px}}
figcaption{{color:#94a3b8;font-size:13px;margin-top:10px}}
img,svg{{max-width:100%;height:auto;display:block;border-radius:8px}}
table{{width:100%;border-collapse:collapse;background:#1e293b;border-radius:14px;overflow:hidden}}
th,td{{text-align:left;padding:10px 14px;border-bottom:1px solid #334155;font-size:14px}}
th{{color:#94a3b8;font-size:12px;text-transform:uppercase;letter-spacing:.04em}}
.num{{text-align:right;font-variant-numeric:tabular-nums}}
.note{{color:#94a3b8;font-size:13px;margin-top:24px;line-height:1.6}}
</style></head><body><div class="wrap">
<h1>TRIAD — mock dev-set dashboard</h1>
<p class="sub">Multi-agent harness for Physical-Engineering's Last Exam · 8-task mock dev set · measured locally, nothing invented</p>
<div class="grid">{cards}</div>
<figure><div>{arch}</div><figcaption>Figure 1 — Architecture. Digest (code) → Planner → Solver → Verifier, with deterministic unit and hard-gate checks and a budget controller.</figcaption></figure>
<figure><img src="data:image/png;base64,{svc}"><figcaption>Figure 2 — Score vs cost. Mean mock-dev-set score against mean tokens per task; the dotted line is the PLE Stage-2 qualification bar (0.138).</figcaption></figure>
<figure><img src="data:image/png;base64,{fb}"><figcaption>Figure 3 — Failure breakdown. Every failed check/gate across all runs, by category.</figcaption></figure>
<h2>Per-task runs</h2>
<table><tr><th>Task</th><th>Model</th><th>Tier</th><th style="text-align:right">Score</th><th style="text-align:right">Time</th><th style="text-align:right">Tokens</th><th>Ended</th></tr>
{''.join(rows)}</table>
<p class="note">Mock dev set: 8 tasks modelled on the public PLE dev-task list (structural, civil, electrical, mechanical), each with a deterministic grader and the PLE reward shape 0.4·partial + 0.6·[gates]·objective. The gated 29-task public dev set needs a Hugging Face token; the harness runs it unchanged once access exists. Models used locally are small open-weight models served on CPU (Qwen2.5-3B-Instruct, Phi-3-mini-4k-instruct); the submission targets google-cloud/gemini-3.1-pro-preview.</p>
</div></body></html>"""


def main() -> None:
    run_dirs = sys.argv[1:]
    if not run_dirs:
        print("usage: python demo/run_demo.py runs/<name> [runs/...]")
        sys.exit(2)
    runs = load_runs(run_dirs)
    if not runs:
        print("no results.json found")
        sys.exit(1)
    os.makedirs(FIGURES, exist_ok=True)
    with open(os.path.join(FIGURES, "architecture.svg"), "w",
              encoding="utf-8") as fh:
        fh.write(ARCHITECTURE_SVG)
    counts = failure_breakdown(runs)
    plot_score_vs_cost(runs, os.path.join(FIGURES, "score_vs_cost.png"))
    plot_failures(counts, os.path.join(FIGURES, "failure_breakdown.png"))
    dashboard = build_dashboard(runs, counts)
    out = os.path.join(HERE, "dashboard.html")
    with open(out, "w", encoding="utf-8") as fh:
        fh.write(dashboard)
    print(f"figures -> {FIGURES}")
    print(f"dashboard -> {out}")
    for run in runs:
        print(f"{run['model']} · {run['tier']}: mean {run['mean_score']:.3f}, "
              f"{run['total_tokens']} tokens, {run['total_seconds']:.0f}s")
    print("failures:", dict(counts))


if __name__ == "__main__":
    main()
