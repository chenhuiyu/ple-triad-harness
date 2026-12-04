# Task: Low-voltage wire schedule with voltage drop and duct-bank ampacity

Size the cables for six 400 V three-phase circuits and produce the wire
schedule.

## Method
- Current: I = S x 1000 / (sqrt(3) x 400), S in kVA.
- Ampacity: pick the smallest cable whose derated ampacity >= I.
  Derating: grouping 0.80 x temperature 0.91 = 0.728 applied to the base
  ampacity in cable_table.csv.
- Voltage drop: dV% = sqrt(3) x I x L_km x (R cos(phi) + X sin(phi)) / 400
  x 100, with R and X from cable_table.csv for the selected size.
- Pass when dV% <= 3.0%.

## Inputs
- circuits.csv — load, length and power factor per circuit.
- cable_table.csv — base ampacity, R and X per size.
- design_notes.md — method note and the 3% limit.

## Deliverable
Write /app/output/cable_schedule.csv with exactly these columns:
circuit,load_kVA,length_m,current_A,cable_mm2,vd_pct,pass
One row per circuit in order C1..C6. current_A to 2 decimals, vd_pct to
3 decimals, pass as true/false.

Do all arithmetic with code and show the calculation in your final message.
