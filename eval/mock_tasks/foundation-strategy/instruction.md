# Task: Spread footings or aggregate piers for six building pads

For each of six building pads, decide between spread footings and aggregate
piers, with the bearing-capacity and settlement calculations to back it.

## Method (Terzaghi, general shear)
- N_q = e^(pi tan phi) x tan^2(45 + phi/2); N_c = (N_q - 1) / tan phi;
  N_gamma = 2 (N_q - 1) tan phi.
- q_ult = c N_c + gamma D_f N_q + 0.5 gamma B N_gamma.
- q_allow = q_ult / 3.0 (factor of safety 3).
- Applied pressure q = load / B^2.
- Consolidation settlement: s = H0 / (1 + e0) x C_c x log10((sigma'_v0 +
  delta_sigma) / sigma'_v0). Report in mm.
- Decision: "spread footing" when q_allow >= q AND settlement <= 25 mm;
  otherwise "aggregate piers".

## Inputs
- pads.csv — loads, footing geometry and soil parameters per pad.
- geotech_notes.md — the method and the acceptance criteria.

## Deliverables
1. /app/output/foundation_strategy.json with exactly:
   {"pads": [{"pad", "q_allow_kPa", "applied_kPa", "settlement_mm",
   "decision"}]} — one entry per pad, P1..P6, decisions as the exact
   strings "spread footing" or "aggregate piers".
2. /app/output/foundation_memo.md — a short memo naming the decision per
   pad with its governing check (bearing or settlement).

Do all arithmetic with code and show the calculation in your final message.
