# Task: Life-cycle cost of a condenser-water heat rejection replacement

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
