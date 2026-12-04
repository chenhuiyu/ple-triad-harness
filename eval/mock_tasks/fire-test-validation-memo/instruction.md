# Task: Validation memo for a fire-resistance simulation against its test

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
