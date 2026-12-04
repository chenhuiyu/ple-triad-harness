# Task: Roof deck design for gravity and lateral loads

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
