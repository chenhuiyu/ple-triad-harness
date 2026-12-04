# Task: Seismic diaphragm shears and shear-wall loads

Produce the seismic diaphragm force and unit shear calculation for the same
3-storey office building as the wind task (plan 36 m x 24 m, two shear
walls, diaphragm span 24 m).

## Method (ASCE 7-22 Ch. 12)
- Seismic response coefficient: C_s = S_DS / (R / I_e).
- Base shear: V = C_s x W (W = total seismic weight).
- Vertical distribution (k = 1.0): F_x = V x (w_x h_x) / sum(w_i h_i).
- Diaphragm design force at level x: F_px = (sum of F_i from level x to the
  roof / sum of w_i from level x to the roof) x w_px.
- Limits: 0.2 S_DS I_e w_px <= F_px <= 0.4 S_DS I_e w_px. Clamp F_px into
  this range when it falls outside.
- Diaphragm unit shear: v_x = F_px / (2 x 24 m).

## Inputs
- levels.csv — height and seismic weight per level.
- seismic_parameters.md — S_DS, R, I_e and the method note.
- drawing.pdf — plan and elevation.

## Deliverable
Write /app/output/seismic_diaphragm.csv with exactly these columns:
level,Fx_kN,Fpx_kN,Fpx_min_kN,Fpx_max_kN,v_kN_per_m
One row per level in this order: Roof, L2, L1. Round to 2 decimals
(3 for v_kN_per_m).

Do all arithmetic with code and show the calculation in your final message.
