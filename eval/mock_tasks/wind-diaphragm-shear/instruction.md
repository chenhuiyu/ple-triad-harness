# Task: Roof diaphragm shears and shear-wall loads for wind

You are the structural engineer of record for a 3-storey office building.
Produce the wind diaphragm shear and shear-wall load calculation.

## Building
- Plan: 36 m (wind face length) x 24 m (diaphragm span between shear walls).
- 3 levels: Roof, L2, L1. Storey height 3.6 m.
- Two shear walls, one at each end of the 24 m diaphragm span.

## Method (ASCE 7, as directed by the project criteria)
- Wind force at level i: F_i = q_i x h_trib,i x 36 m, where q_i is the design
  wind pressure and h_trib,i the tributary height from wind_schedule.csv.
- Diaphragm unit shear at level i: v_i = F_i / (2 x 24 m).
- Shear-wall story shear at level i: V_wall,i = (sum of F_j for all levels j
  at or above i) / 2 (the two walls share the load equally).

## Inputs
- wind_schedule.csv — q_i and tributary height per level.
- drawing.pdf — plan and elevation with the geometry callouts.
- code_excerpt.md — the project criteria note.

## Deliverable
Write /app/output/diaphragm_shear.csv with exactly these columns:
level,q_kPa,trib_height_m,F_kN,v_kN_per_m,V_wall_kN
One row per level in this order: Roof, L2, L1. Round to 2 decimals
(3 for v_kN_per_m).

Do all arithmetic with code and show the calculation in your final message.
