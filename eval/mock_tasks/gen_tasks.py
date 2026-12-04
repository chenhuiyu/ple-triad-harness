# Copyright 2026 Huiyu Chen
#
# Licensed under the MIT License. See LICENSE in the repository root.

"""Generate the mock dev set: 8 engineering tasks modelled on the public
PLE dev-task list (see ple-kit/eval/dev_set.yaml).

Each task folder has:
- ``instruction.md`` — the task text the evaluator sends verbatim;
- ``files/`` — the project folder the harness sees in its container;
- ``reference.json`` — ground-truth values computed here from the same
  inputs (never copied into ``files/``; the harness cannot see it).

The mock evaluator copies only ``files/`` into the task container and
grades with the task's ``grader.py`` against ``reference.json``.
"""

from __future__ import annotations

import csv
import io
import json
import math
import os
import random

HERE = os.path.dirname(os.path.abspath(__file__))


def draw_pdf(path: str, title: str, lines: list[str],
             table: list[list[str]] | None = None) -> None:
    """One-page schematic 'drawing' PDF (title, notes, optional table)."""
    from reportlab.lib.pagesizes import A4
    from reportlab.pdfgen import canvas

    c = canvas.Canvas(path, pagesize=A4)
    width, height = A4
    c.setFont("Helvetica-Bold", 16)
    c.drawString(50, height - 60, title)
    c.setStrokeColorRGB(0.2, 0.2, 0.2)
    c.line(50, height - 70, width - 50, height - 70)
    # schematic: a plan rectangle with dimension callouts
    c.setStrokeColorRGB(0.1, 0.3, 0.6)
    c.setLineWidth(1.5)
    c.rect(120, height - 320, 320, 150)
    c.setFont("Helvetica", 9)
    c.drawString(250, height - 335, "PLAN — not to scale")
    c.setLineWidth(1)
    y = height - 360
    c.setFont("Helvetica", 11)
    for line in lines:
        c.drawString(50, y, line)
        y -= 18
    if table:
        y -= 10
        c.setFont("Helvetica-Bold", 10)
        for row in table:
            c.drawString(50, y, "  |  ".join(row))
            y -= 16
            c.setFont("Helvetica", 10)
    c.setFont("Helvetica-Oblique", 9)
    c.drawString(50, 50, "Mock drawing generated for the TRIAD mock dev set. "
                 "All values also appear in the CSV/MD sources.")
    c.save()


def write_csv(path: str, header: list[str], rows: list[list]) -> None:
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", newline="", encoding="utf-8") as fh:
        writer = csv.writer(fh)
        writer.writerow(header)
        writer.writerows(rows)


def write_text(path: str, text: str) -> None:
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(text)


def make_task(task_id: str, instruction: str, files: dict[str, str],
              reference: dict) -> None:
    """Write one task folder (instruction, files/, reference.json)."""
    root = os.path.join(HERE, task_id)
    os.makedirs(os.path.join(root, "files"), exist_ok=True)
    write_text(os.path.join(root, "instruction.md"), instruction)
    for rel, content in files.items():
        write_text(os.path.join(root, "files", rel), content)
    with open(os.path.join(root, "reference.json"), "w", encoding="utf-8") as fh:
        json.dump(reference, fh, indent=2)


# ---------------------------------------------------------------- task 1
def task_wind() -> None:
    rows = [["Roof", 1.10, 1.8], ["L2", 0.95, 3.6], ["L1", 0.85, 3.6]]
    ref_rows = []
    forces = {}
    for level, q, h in rows:
        f = q * h * 36.0
        forces[level] = f
        ref_rows.append({"level": level, "q_kPa": q, "trib_height_m": h,
                         "F_kN": round(f, 2),
                         "v_kN_per_m": round(f / 48.0, 3)})
    cum = 0.0
    for row in ref_rows:  # Roof first: V_wall,i = (sum of F at/above i) / 2
        cum += forces[row["level"]]
        row["V_wall_kN"] = round(cum / 2.0, 2)
    schedule = io.StringIO()
    w = csv.writer(schedule)
    w.writerow(["level", "q_kPa", "trib_height_m"])
    w.writerows(rows)
    instruction = """# Task: Roof diaphragm shears and shear-wall loads for wind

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
"""
    make_task(
        "wind-diaphragm-shear", instruction,
        {
            "wind_schedule.csv": schedule.getvalue(),
            "code_excerpt.md": (
                "# Project criteria — wind (excerpt)\n\n"
                "- Design per ASCE 7-22, Chapters 26–27 (directional procedure).\n"
                "- Diaphragm: flexible, spans 24 m between shear walls.\n"
                "- Two shear walls share lateral load equally; no torsion.\n"
                "- Tributary heights: Roof 1.8 m (half-storey + parapet zone), "
                "L2 and L1 3.6 m each.\n"
                "- Report shears in kN/m and wall loads in kN.\n"),
        },
        {"rows": ref_rows})
    draw_pdf(
        os.path.join(HERE, "wind-diaphragm-shear", "files", "drawing.pdf"),
        "WIND — PLAN & ELEVATION",
        ["Plan 36.0 m x 24.0 m; diaphragm spans 24 m between shear walls.",
         "Storey height 3.6 m; Roof tributary height 1.8 m.",
         "Wind acts on the 36 m face. Two shear walls, equal share."],
        [["Level", "q (kPa)", "h_trib (m)"],
         ["Roof", "1.10", "1.8"], ["L2", "0.95", "3.6"], ["L1", "0.85", "3.6"]])


# ---------------------------------------------------------------- task 2
def task_seismic() -> None:
    levels = [("Roof", 10.8, 4200.0), ("L2", 7.2, 5200.0), ("L1", 3.6, 5200.0)]
    s_ds, i_e, r = 0.9, 1.0, 5.0
    c_s = s_ds / (r / i_e)
    w_total = sum(w for _, _, w in levels)
    v_base = c_s * w_total
    sum_wh = sum(w * h for _, h, w in levels)
    fx = {lv: v_base * w * h / sum_wh for lv, h, w in levels}
    rows = []
    cum_f = 0.0
    cum_w = 0.0
    for lv, h, w in levels:
        cum_f += fx[lv]
        cum_w += w
        fpx_raw = cum_f / cum_w * w
        fpx_min, fpx_max = 0.2 * s_ds * i_e * w, 0.4 * s_ds * i_e * w
        fpx = min(max(fpx_raw, fpx_min), fpx_max)
        rows.append({"level": lv, "Fx_kN": round(fx[lv], 2),
                     "Fpx_kN": round(fpx, 2),
                     "Fpx_min_kN": round(fpx_min, 2),
                     "Fpx_max_kN": round(fpx_max, 2),
                     "v_kN_per_m": round(fpx / 48.0, 3)})
    buf = io.StringIO()
    wcsv = csv.writer(buf)
    wcsv.writerow(["level", "height_m", "weight_kN"])
    wcsv.writerows(levels)
    instruction = """# Task: Seismic diaphragm shears and shear-wall loads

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
"""
    make_task(
        "seismic-diaphragm-shear", instruction,
        {
            "levels.csv": buf.getvalue(),
            "seismic_parameters.md": (
                "# Seismic parameters\n\n"
                "- S_DS = 0.90, I_e = 1.0, R = 5.0 (special reinforced "
                "concrete shear walls).\n"
                "- k = 1.0 (short period structure).\n"
                "- Total seismic weight W = 14,600 kN.\n"
                "- Diaphragm: flexible, 24 m span, two walls, equal share.\n"),
        },
        {"rows": rows, "V_kN": round(v_base, 2), "Cs": round(c_s, 4)})
    draw_pdf(
        os.path.join(HERE, "seismic-diaphragm-shear", "files", "drawing.pdf"),
        "SEISMIC — PLAN & ELEVATION",
        ["Plan 36.0 m x 24.0 m; diaphragm spans 24 m between shear walls.",
         "Heights: Roof 10.8 m, L2 7.2 m, L1 3.6 m.",
         "S_DS 0.90, R 5.0, I_e 1.0, k 1.0. Clamp F_px to [0.2, 0.4] S_DS I_e w_px."],
        [["Level", "h (m)", "w (kN)"],
         ["Roof", "10.8", "4200"], ["L2", "7.2", "5200"], ["L1", "3.6", "5200"]])


# ---------------------------------------------------------------- task 3
def task_roof_deck() -> None:
    decks = [
        ["D1", 22, 8.2, 2.10, 1.35],
        ["D2", 20, 9.8, 2.85, 1.80],
        ["D3", 18, 12.4, 3.60, 2.30],
        ["D4", 20, 11.2, 2.60, 1.55],
    ]
    d_dead, d_live, d_wind, d_snow = 0.45, 1.0, 1.2, 0.5
    grav = max(1.2 * d_dead + 1.6 * d_live,
               1.2 * d_dead + 1.6 * d_snow + 0.5 * d_live, 1.4 * d_dead)
    uplift = 1.0 * d_wind - 0.9 * d_dead
    passing = [d for d in decks if d[3] >= grav and d[4] >= uplift]
    best = min(passing, key=lambda d: d[2])
    buf = io.StringIO()
    wcsv = csv.writer(buf)
    wcsv.writerow(["profile", "gauge", "weight_kg_m2", "allow_gravity_kPa",
                   "allow_uplift_kPa"])
    wcsv.writerows(decks)
    instruction = """# Task: Roof deck design for gravity and lateral loads

Select the lightest steel roof deck profile for a 2.4 m span that satisfies
both gravity and wind-uplift demand.

## Loads (kPa)
- Dead D = 0.45, Live L = 1.00, Wind uplift W = 1.20, Snow S = 0.50.

## Load combinations (ASCE 7)
- Gravity demand = max(1.2D + 1.6L, 1.2D + 1.6S + 0.5L, 1.4D).
- Net uplift demand = 1.0W - 0.9D.
- A profile passes when its allowable gravity capacity >= gravity demand
  AND its allowable uplift capacity >= net uplift demand.
- Among passing profiles, select the lightest (lowest weight_kg_m2).

## Inputs
- deck_table.csv — allowable capacities at 2.4 m span.
- loads.md — the load and combination note.

## Deliverable
Write /app/output/roof_deck.json with exactly these keys:
selected_profile, gauge, span_m, gravity_demand_kPa, gravity_capacity_kPa,
gravity_dc_ratio, uplift_demand_kPa, uplift_capacity_kPa, uplift_dc_ratio,
weight_kg_m2.
Ratios are demand / capacity, rounded to 3 decimals; pressures to 3 decimals.

Do all arithmetic with code and show the calculation in your final message.
"""
    make_task(
        "roof-deck-design", instruction,
        {
            "deck_table.csv": buf.getvalue(),
            "loads.md": (
                "# Roof deck loads\n\n"
                "- Span 2.4 m, single span, deck spanning between joists.\n"
                "- D 0.45 kPa, L 1.00 kPa, W (uplift) 1.20 kPa, S 0.50 kPa.\n"
                "- Combos: gravity = max(1.2D+1.6L, 1.2D+1.6S+0.5L, 1.4D); "
                "uplift = 1.0W - 0.9D.\n"
                "- Select the lightest passing profile.\n"),
        },
        {"selected_profile": best[0], "gauge": best[1],
         "span_m": 2.4, "gravity_demand_kPa": round(grav, 3),
         "gravity_capacity_kPa": best[3],
         "gravity_dc_ratio": round(grav / best[3], 3),
         "uplift_demand_kPa": round(uplift, 3),
         "uplift_capacity_kPa": best[4],
         "uplift_dc_ratio": round(uplift / best[4], 3),
         "weight_kg_m2": best[2]})
    draw_pdf(
        os.path.join(HERE, "roof-deck-design", "files", "drawing.pdf"),
        "ROOF DECK — SECTION",
        ["Single-span deck, 2.4 m between joists.",
         "D 0.45, L 1.00, W uplift 1.20, S 0.50 kPa.",
         "Select the lightest profile passing gravity AND uplift."],
        [["Profile", "Gauge", "kg/m2", "Grav kPa", "Uplift kPa"]] +
        [[str(c) for c in d] for d in decks])


# ---------------------------------------------------------------- task 4
def task_lv_cable() -> None:
    circuits = [["C1", 45, 38, 0.90], ["C2", 75, 62, 0.85],
                ["C3", 30, 25, 0.92], ["C4", 120, 85, 0.88],
                ["C5", 55, 48, 0.90], ["C6", 90, 70, 0.87]]
    cables = [[16, 76, 1.15, 0.100], [25, 96, 0.73, 0.100],
              [35, 117, 0.524, 0.099], [50, 145, 0.387, 0.099],
              [70, 183, 0.268, 0.098], [95, 220, 0.193, 0.097],
              [120, 258, 0.153, 0.096]]
    derate = 0.80 * 0.91
    rows = []
    for name, s, length, pf in circuits:
        current = s * 1000 / (math.sqrt(3) * 400)
        sinphi = math.sqrt(1 - pf * pf)
        chosen = None
        for size, base, r, x in cables:
            if base * derate >= current:
                chosen = (size, r, x)
                break
        size, r, x = chosen
        vd_v = (math.sqrt(3) * current * (length / 1000.0)
                * (r * pf + x * sinphi))
        vd_pct = vd_v / 400 * 100
        rows.append({"circuit": name, "load_kVA": s, "length_m": length,
                     "current_A": round(current, 2), "cable_mm2": size,
                     "vd_pct": round(vd_pct, 3),
                     "pass": bool(vd_pct <= 3.0)})
    cbuf, tbuf = io.StringIO(), io.StringIO()
    w = csv.writer(cbuf)
    w.writerow(["circuit", "load_kVA", "length_m", "pf"])
    w.writerows(circuits)
    w = csv.writer(tbuf)
    w.writerow(["size_mm2", "base_ampacity_A", "R_ohm_per_km", "X_ohm_per_km"])
    w.writerows(cables)
    instruction = """# Task: Low-voltage wire schedule with voltage drop and duct-bank ampacity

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
"""
    make_task(
        "lv-cable-sizing", instruction,
        {
            "circuits.csv": cbuf.getvalue(),
            "cable_table.csv": tbuf.getvalue(),
            "design_notes.md": (
                "# LV cable sizing notes\n\n"
                "- 400 V three-phase, copper XLPE, duct-bank installation.\n"
                "- Derating: grouping 0.80, temperature 0.91 (combined 0.728).\n"
                "- Voltage-drop limit 3.0% at the load end.\n"
                "- Select the smallest size that meets ampacity; report the "
                "drop for that size.\n"),
        },
        {"rows": rows})
    draw_pdf(
        os.path.join(HERE, "lv-cable-sizing", "files", "drawing.pdf"),
        "LV SINGLE-LINE DIAGRAM",
        ["400 V three-phase distribution, 6 circuits C1..C6.",
         "Derating 0.80 x 0.91 = 0.728. Voltage-drop limit 3.0%.",
         "Select the smallest cable meeting ampacity; report its drop."],
        [["Circuit", "kVA", "Length m", "pf"]] +
        [[str(c) for c in row] for row in circuits])


# ---------------------------------------------------------------- task 5
def task_lcc() -> None:
    options = [
        ["A", 185000, 22, 15, 4200, 9500],
        ["B", 264000, 15, 11, 4200, 7200],
        ["C", 340000, 12, 9, 4200, 11000],
    ]
    price, esc, disc, life = 0.18, 0.03, 0.05, 20
    factor = sum(((1 + esc) / (1 + disc)) ** t for t in range(1, life + 1))
    out = []
    for name, capex, fan, pump, hours, maint in options:
        energy_kwh = (fan + pump) * hours
        energy_usd = energy_kwh * price
        annual = energy_usd + maint
        npv = capex + annual * factor
        out.append({"option": name, "capex_usd": capex,
                    "annual_energy_kwh": energy_kwh,
                    "annual_energy_usd": round(energy_usd, 2),
                    "annual_maintenance_usd": maint,
                    "annual_total_usd": round(annual, 2),
                    "npv_usd": round(npv, 2)})
    best = min(out, key=lambda o: o["npv_usd"])
    base = out[0]
    payback = round((best["capex_usd"] - base["capex_usd"])
                    / (base["annual_total_usd"] - best["annual_total_usd"]), 2)
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(["option", "capex_usd", "fan_kw", "pump_kw", "annual_hours",
                "maintenance_usd_per_yr"])
    w.writerows(options)
    instruction = """# Task: Life-cycle cost of a condenser-water heat rejection replacement

Compare three condenser-water heat-rejection options over 20 years and
recommend one.

## Method
- Annual energy: (fan kW + pump kW) x annual hours; cost at $0.18/kWh.
- Annual total = annual energy cost + annual maintenance.
- NPV = capex + annual total x sum_{t=1..20} ((1+0.03)/(1+0.05))^t
  (3% cost escalation, 5% discount rate, 20-year life).
- Recommend the lowest-NPV option.
- Simple payback of the recommendation vs Option A (baseline):
  (capex_rec - capex_A) / (annual_A - annual_rec), in years.

## Inputs
- options.csv — capex, fan/pump kW, hours, maintenance per option.
- tariffs.md — electricity price, escalation, discount rate, life.

## Deliverable
Write /app/output/lcc.json with exactly these keys:
options (list of option, capex_usd, annual_energy_kwh, annual_energy_usd,
annual_maintenance_usd, annual_total_usd, npv_usd),
recommended, simple_payback_years.
Round money to 2 decimals.

Do all arithmetic with code and show the calculation in your final message.
"""
    make_task(
        "heat-rejection-lcc", instruction,
        {
            "options.csv": buf.getvalue(),
            "tariffs.md": (
                "# Tariffs and financial assumptions\n\n"
                "- Electricity $0.18/kWh, flat.\n"
                "- Cost escalation 3% per year; discount rate 5% per year.\n"
                "- Study life 20 years; no residual value; no replacement.\n"
                "- Baseline for payback is Option A (like-for-like).\n"),
        },
        {"options": out, "recommended": best["option"],
         "simple_payback_years": payback, "npv_factor": round(factor, 4)})
    draw_pdf(
        os.path.join(HERE, "heat-rejection-lcc", "files", "drawing.pdf"),
        "HEAT REJECTION — PLANT SCHEMATIC",
        ["Three options: A like-for-like, B high-efficiency, C hybrid dry/wet.",
         "Electricity $0.18/kWh; escalation 3%; discount 5%; life 20 years.",
         "Recommend the lowest NPV; payback vs Option A."],
        [["Option", "Capex $", "Fan kW", "Pump kW", "Maint $/yr"]] +
        [[str(c) for c in o] for o in options])


# ---------------------------------------------------------------- task 6
def task_flush() -> None:
    pipes = [["P1", 150, 42], ["P2", 150, 38], ["P3", 100, 55],
             ["P4", 100, 47], ["P5", 80, 63], ["P6", 80, 51],
             ["P7", 65, 44], ["P8", 50, 36]]
    vol_pipes = sum(math.pi / 4 * (d / 1000) ** 2 * L for _, d, L in pipes)
    vol_equip = 2 * 0.45 + 0.30
    total_m3 = vol_pipes + vol_equip
    total_L = total_m3 * 1000
    area_main = math.pi / 4 * 0.15 ** 2
    flow_m3s = area_main * 1.0
    flow_m3h = flow_m3s * 3600
    passivator_L = total_L * 500e-6
    cleaner_L = total_L * 0.02
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(["segment", "diameter_mm", "length_m"])
    w.writerows(pipes)
    instruction = """# Task: Flushing and passivation of a data hall's process cooling water

Write the flushing and passivation plan (method statement) for a data hall
process cooling water (PCW) loop, with the quantities computed from the
pipe schedule.

## Method
- Pipe volume per segment: pi/4 x d^2 x L (d in metres).
- System volume = sum of pipe volumes + equipment: 2 heat exchangers at
  0.45 m3 each + pump skid 0.30 m3.
- Flush flow: achieve 1.0 m/s in the largest main (150 mm):
  Q = (pi/4 x 0.150^2) x 1.0 m/s. Report in m3/h.
- Chemicals (based on system volume): passivator at 500 ppm
  (volume x 500e-6, in litres); pre-cleaner at 2% by volume (in litres).

## Inputs
- pipes.csv — pipe segments, diameters, lengths.
- system_notes.md — equipment volumes, velocity and dosing criteria.

## Deliverable
Write /app/output/flush_plan.md, a method-statement memo with exactly
these five sections (level-2 headings, in this order):
## System volume, ## Flush flow & velocity, ## Chemical quantities,
## Sequence, ## Hold points.
State the system volume (m3 and litres), the flush flow (m3/h and m/s),
and both chemical quantities (litres) with their basis. The Sequence must
list the flush steps in order; Hold points must name the hold points
(velocity verification, water-quality sample, passivator dosing check).

Do all arithmetic with code and show the calculation in your final message.
"""
    make_task(
        "cooling-water-flush-plan", instruction,
        {
            "pipes.csv": buf.getvalue(),
            "system_notes.md": (
                "# PCW system notes\n\n"
                "- Equipment: 2 plate heat exchangers, 0.45 m3 each; "
                "pump skid 0.30 m3.\n"
                "- Flush velocity target 1.0 m/s in the 150 mm main.\n"
                "- Passivator 500 ppm of system volume; pre-cleaner 2% v/v.\n"
                "- Hold points: velocity verification, water-quality sample, "
                "passivator dosing check.\n"),
        },
        {"system_volume_m3": round(total_m3, 4),
         "system_volume_L": round(total_L, 1),
         "flush_flow_m3h": round(flow_m3h, 2),
         "flush_velocity_ms": 1.0,
         "passivator_L": round(passivator_L, 2),
         "cleaner_L": round(cleaner_L, 2)})
    draw_pdf(
        os.path.join(HERE, "cooling-water-flush-plan", "files", "drawing.pdf"),
        "PCW LOOP — SCHEMATIC",
        ["Process cooling water loop, 8 pipe segments, 2 heat exchangers.",
         "Flush at 1.0 m/s in the 150 mm main.",
         "Passivator 500 ppm; pre-cleaner 2% v/v of system volume."],
        [["Segment", "Diameter mm", "Length m"]] +
        [[str(c) for c in p] for p in pipes])


# ---------------------------------------------------------------- task 7
def task_foundation() -> None:
    pads = [
        # pad, load, B, Df, c, phi, gamma, H0, e0, Cc, sigma_v0, delta_sigma
        ["P1", 1800, 2.5, 1.2, 25, 28, 18.0, 3.0, 0.85, 0.18, 65, 45],
        ["P2", 1200, 2.0, 1.0, 40, 30, 19.0, 2.0, 0.70, 0.12, 80, 30],
        ["P3", 2400, 2.5, 1.5, 10, 24, 17.0, 4.0, 1.00, 0.25, 55, 60],
        ["P4", 900, 1.8, 1.0, 35, 32, 18.5, 1.5, 0.60, 0.08, 90, 25],
        ["P5", 1500, 2.2, 1.2, 15, 26, 17.5, 2.5, 0.90, 0.22, 70, 40],
        ["P6", 1000, 2.0, 1.0, 30, 29, 18.0, 2.0, 0.75, 0.10, 75, 28],
    ]

    def n_factors(phi_deg: float):
        phi = math.radians(phi_deg)
        nq = math.exp(math.pi * math.tan(phi)) * math.tan(math.radians(45 + phi_deg / 2)) ** 2
        nc = (nq - 1) / math.tan(phi) if phi_deg else 0
        ng = 2 * (nq - 1) * math.tan(phi)
        return nc, nq, ng

    out = []
    for pad, load, b, df, c, phi, gamma, h0, e0, cc, sv0, ds in pads:
        nc, nq, ng = n_factors(phi)
        q_ult = c * nc + gamma * df * nq + 0.5 * gamma * b * ng
        q_allow = q_ult / 3.0
        applied = load / (b * b)
        s_m = h0 / (1 + e0) * cc * math.log10((sv0 + ds) / sv0)
        s_mm = s_m * 1000
        decision = ("spread footing" if (q_allow >= applied and s_mm <= 25)
                    else "aggregate piers")
        out.append({"pad": pad, "q_allow_kPa": round(q_allow, 1),
                    "applied_kPa": round(applied, 1),
                    "settlement_mm": round(s_mm, 1),
                    "decision": decision})
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(["pad", "load_kN", "footing_B_m", "Df_m", "c_kPa", "phi_deg",
                "gamma_kN_m3", "H0_m", "e0", "Cc", "sigma_v0_kPa",
                "delta_sigma_kPa"])
    w.writerows(pads)
    instruction = """# Task: Spread footings or aggregate piers for six building pads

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
"""
    make_task(
        "foundation-strategy", instruction,
        {
            "pads.csv": buf.getvalue(),
            "geotech_notes.md": (
                "# Geotechnical basis\n\n"
                "- Terzaghi bearing capacity, general shear, FS = 3.0.\n"
                "- Settlement: one-dimensional consolidation, log base 10.\n"
                "- Acceptance: q_allow >= applied pressure AND settlement "
                "<= 25 mm, else aggregate piers.\n"
                "- Footing is square (B x B); D_f is founding depth.\n"),
        },
        {"pads": out})
    draw_pdf(
        os.path.join(HERE, "foundation-strategy", "files", "drawing.pdf"),
        "FOUNDATION — PAD LAYOUT",
        ["Six pads P1..P6, square footings, founding depths 1.0–1.5 m.",
         "Terzaghi general shear, FS 3.0. Settlement limit 25 mm.",
         "Decide per pad: spread footing or aggregate piers."],
        [["Pad", "Load kN", "B m", "Df m", "c kPa", "phi deg"]] +
        [[str(c) for c in p[:6]] for p in pads])


# ---------------------------------------------------------------- task 8
def task_fire_memo() -> None:
    rng = random.Random(7)
    times = [0, 60, 120, 180, 240, 300, 420, 600, 900, 1200, 1500, 1800]
    test_rows, sim_rows = [], []
    for t in times:
        base = 20 + 580 * (1 - math.exp(-t / 700.0))
        test = [round(base + rng.uniform(-12, 12), 1) for _ in range(4)]
        sim = []
        for j, tv in enumerate(test):
            factor = 1.0 + (0.16 if (j == 2 and t >= 900) else
                            0.05 if j == 1 else -0.04)
            sim.append(round(tv * factor + rng.uniform(-8, 8), 1))
        test_rows.append([t] + test)
        sim_rows.append([t] + sim)
    devs = []
    within = 0
    total = 0
    for tr, sr in zip(test_rows, sim_rows):
        for j in range(4):
            d = abs(sr[j + 1] - tr[j + 1]) / tr[j + 1] * 100
            devs.append(d)
            total += 1
            if d <= 10:
                within += 1
    max_dev = max(devs)
    mean_dev = sum(devs) / len(devs)
    pct_within = within / total * 100
    verdict = ("VALIDATED" if (max_dev <= 15 and pct_within >= 90)
               else "NOT VALIDATED")
    tbuf, sbuf = io.StringIO(), io.StringIO()
    for buf, rows in ((tbuf, test_rows), (sbuf, sim_rows)):
        w = csv.writer(buf)
        w.writerow(["time_s", "TC1_C", "TC2_C", "TC3_C", "TC4_C"])
        w.writerows(rows)
    instruction = """# Task: Validation memo for a fire-resistance simulation against its test

Write the validation memo comparing the fire simulation against the furnace
test, and give a verdict.

## Method
- For every thermocouple (TC1..TC4) at every time step, deviation =
  |sim - test| / test x 100 (%).
- Report: maximum deviation (%), mean absolute deviation (%), and the share
  of points within +/-10% (%).
- Criterion: VALIDATED when max deviation <= 15% AND at least 90% of points
  are within +/-10%. Otherwise NOT VALIDATED.

## Inputs
- test_data.csv — furnace test thermocouple temperatures.
- sim_data.csv — simulation temperatures at the same times and points.
- test_report.md — the test setup and the acceptance criterion.

## Deliverable
Write /app/output/validation_memo.md with exactly these four sections
(level-2 headings, in this order):
## Data & method, ## Results, ## Criterion check, ## Verdict.
State the three numbers (max deviation, mean absolute deviation, share
within +/-10%) in Results, check each leg of the criterion in Criterion
check, and give the verdict as the exact word VALIDATED or NOT VALIDATED
in Verdict.

Do all arithmetic with code and show the calculation in your final message.
"""
    make_task(
        "fire-test-validation-memo", instruction,
        {
            "test_data.csv": tbuf.getvalue(),
            "sim_data.csv": sbuf.getvalue(),
            "test_report.md": (
                "# Furnace test report (excerpt)\n\n"
                "- 4 thermocouples (TC1..TC4) on the exposed face, logged "
                "every 60–300 s to 1800 s.\n"
                "- Acceptance: max deviation <= 15% AND >= 90% of points "
                "within +/-10%.\n"
                "- Simulation: FDS, same geometry and boundary conditions.\n"),
        },
        {"max_dev_pct": round(max_dev, 2),
         "mean_abs_dev_pct": round(mean_dev, 2),
         "pct_within_10": round(pct_within, 1),
         "verdict": verdict})
    draw_pdf(
        os.path.join(HERE, "fire-test-validation-memo", "files", "drawing.pdf"),
        "FIRE TEST — SETUP",
        ["Furnace test, 4 thermocouples, 0–1800 s.",
         "Criterion: max deviation <= 15% AND >= 90% within +/-10%.",
         "Compare sim vs test at every time step and thermocouple."],
        [["Time s", "TC1", "TC2", "TC3", "TC4"]] +
        [[str(c) for c in r] for r in test_rows[:4]])


def main() -> None:
    task_wind()
    task_seismic()
    task_roof_deck()
    task_lv_cable()
    task_lcc()
    task_flush()
    task_foundation()
    task_fire_memo()
    print("generated 8 mock tasks in", HERE)


if __name__ == "__main__":
    main()
