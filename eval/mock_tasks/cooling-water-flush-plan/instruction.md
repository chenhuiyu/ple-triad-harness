# Task: Flushing and passivation of a data hall's process cooling water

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
