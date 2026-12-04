# Copyright 2026 Huiyu Chen
#
# Licensed under the MIT License. See LICENSE in the repository root.

"""Deterministic unit / dimension checker.

Engineering agents fail silently on units: a diaphragm shear in kN/m gets
compared to a wall load in kN, a settlement in mm is written where metres
belong, a cable ampacity in A is checked against a load in kVA. The model
cannot be trusted to catch this by reading, so the harness checks it with
code.

Units are parsed compositionally (prefixes, ``/``, ``^2``/``^3``, products)
into SI dimensions ``{M, L, T, I, K}`` plus a scale factor, so ``kN/m``,
``MPa``, ``kWh`` and ``mm2`` all reduce to comparable dimensions. The
verifier asks the model to list every claimed quantity with its unit; this
module then checks each one against the dimension the plan expects.
"""

from __future__ import annotations

import re

# dimension dicts: M mass, L length, T time, I current, K temperature
DIMENSIONLESS: dict[str, int] = {}
LENGTH = {"L": 1}
AREA = {"L": 2}
VOLUME = {"L": 3}
MASS = {"M": 1}
TIME = {"T": 1}
FORCE = {"M": 1, "L": 1, "T": -2}            # newton
PRESSURE = {"M": 1, "L": -1, "T": -2}        # pascal
ENERGY = {"M": 1, "L": 2, "T": -2}           # joule
POWER = {"M": 1, "L": 2, "T": -3}            # watt
CURRENT = {"I": 1}
VOLTAGE = {"M": 1, "L": 2, "T": -3, "I": -1}
CHARGE = {"T": 1, "I": 1}
FREQUENCY = {"T": -1}
TEMPERATURE = {"K": 1}
VELOCITY = {"L": 1, "T": -1}
FLOW = {"L": 3, "T": -1}

PREFIXES = {"G": 1e9, "M": 1e6, "k": 1e3, "h": 1e2, "da": 1e1,
            "d": 1e-1, "c": 1e-2, "m": 1e-3, "µ": 1e-6, "u": 1e-6, "n": 1e-9}

# unit symbol -> (dimension, scale to SI)
UNITS: dict[str, tuple[dict[str, int], float]] = {
    "m": (LENGTH, 1.0), "km": (LENGTH, 1e3), "cm": (LENGTH, 1e-2),
    "mm": (LENGTH, 1e-3),
    "m2": (AREA, 1.0), "m^2": (AREA, 1.0), "mm2": (AREA, 1e-6),
    "m3": (VOLUME, 1.0), "m^3": (VOLUME, 1.0), "L": (VOLUME, 1e-3),
    "l": (VOLUME, 1e-3),
    "kg": (MASS, 1.0), "g": (MASS, 1e-3), "t": (MASS, 1e3),
    "tonne": (MASS, 1e3), "ton": (MASS, 1e3),
    "s": (TIME, 1.0), "sec": (TIME, 1.0), "min": (TIME, 60.0),
    "h": (TIME, 3600.0), "hr": (TIME, 3600.0), "day": (TIME, 86400.0),
    "yr": (TIME, 365.25 * 86400.0),
    "N": (FORCE, 1.0), "kN": (FORCE, 1e3), "MN": (FORCE, 1e6),
    "Pa": (PRESSURE, 1.0), "kPa": (PRESSURE, 1e3), "MPa": (PRESSURE, 1e6),
    "psi": (PRESSURE, 6894.76),
    "J": (ENERGY, 1.0), "kJ": (ENERGY, 1e3), "MJ": (ENERGY, 1e6),
    "Wh": (ENERGY, 3600.0), "kWh": (ENERGY, 3.6e6), "MWh": (ENERGY, 3.6e9),
    "W": (POWER, 1.0), "kW": (POWER, 1e3), "MW": (POWER, 1e6),
    "VA": (POWER, 1.0), "kVA": (POWER, 1e3), "MVA": (POWER, 1e6),
    "A": (CURRENT, 1.0), "kA": (CURRENT, 1e3),
    "V": (VOLTAGE, 1.0), "kV": (VOLTAGE, 1e3),
    "C": (CHARGE, 1.0), "Ah": (CHARGE, 3600.0), "kAh": (CHARGE, 3.6e6),
    "Hz": (FREQUENCY, 1.0),
    "K": (TEMPERATURE, 1.0), "degC": (TEMPERATURE, 1.0),
    "°C": (TEMPERATURE, 1.0), "C": (TEMPERATURE, 1.0),
    "m/s": (VELOCITY, 1.0), "km/h": (VELOCITY, 1 / 3.6),
    "m3/s": (FLOW, 1.0), "L/s": (FLOW, 1e-3),
    "%": (DIMENSIONLESS, 0.01), "pct": (DIMENSIONLESS, 0.01),
    "rad": (DIMENSIONLESS, 1.0), "deg": (DIMENSIONLESS, 1.0),
}

_DIM_NAMES = {
    frozenset(): "dimensionless",
    frozenset({"L": 1}.items()): "length",
    frozenset({"L": 2}.items()): "area",
    frozenset({"L": 3}.items()): "volume",
    frozenset({"M": 1}.items()): "mass",
    frozenset({"T": 1}.items()): "time",
    frozenset({"M": 1, "L": 1, "T": -2}.items()): "force",
    frozenset({"M": 1, "L": -1, "T": -2}.items()): "pressure",
    frozenset({"M": 1, "L": 2, "T": -2}.items()): "energy",
    frozenset({"M": 1, "L": 2, "T": -3}.items()): "power",
    frozenset({"I": 1}.items()): "current",
    frozenset({"M": 1, "L": 2, "T": -3, "I": -1}.items()): "voltage",
    frozenset({"T": -1}.items()): "frequency",
    frozenset({"K": 1}.items()): "temperature",
    frozenset({"L": 1, "T": -1}.items()): "velocity",
    frozenset({"L": 3, "T": -1}.items()): "flow",
    frozenset({"M": 1, "T": -2}.items()): "line load (force/length)",
    # NB: force/area and pressure share one dimension (M L^-1 T^-2);
    # "pressure" is the name used for both.
}


def dimension_name(dim: dict[str, int]) -> str:
    """Human-readable name for a dimension dict, or its raw form."""
    key = frozenset({k: v for k, v in dim.items() if v}.items())
    if key in _DIM_NAMES:
        return _DIM_NAMES[key]
    parts = []
    for base in ("M", "L", "T", "I", "K"):
        if dim.get(base):
            parts.append(f"{base}^{dim[base]}" if dim[base] != 1 else base)
    return " * ".join(parts) if parts else "dimensionless"


def _split_compound(unit: str) -> tuple[list[str], list[str]]:
    """Split ``kN/m`` into numerator and denominator token lists."""
    unit = unit.replace("·", "*").replace(" ", "")
    if "/" in unit:
        num, _, den = unit.partition("/")
        return [num], [den]
    return [unit], []


def _parse_single(token: str) -> tuple[dict[str, int], float] | None:
    """Parse one unit token such as ``kN``, ``mm2`` or ``m^3``."""
    token = token.strip()
    if token in UNITS:
        return UNITS[token]
    # exponent forms: m2, m^2, mm^2, kN^2 (rare)
    m = re.fullmatch(r"([A-Za-zµ°]+)\^?([23])", token)
    if m:
        base, exp = m.group(1), int(m.group(2))
        if base in UNITS:
            dim, scale = UNITS[base]
            return ({k: v * exp for k, v in dim.items()}, scale ** exp)
    # prefixed base: k + m, M + Pa, c + m ...
    for plen in (2, 1):
        if len(token) > plen:
            prefix, base = token[:plen], token[plen:]
            if prefix in PREFIXES and base in UNITS:
                dim, scale = UNITS[base]
                return dim, PREFIXES[prefix] * scale
    # product of two known units: kNm, kWh handled above; try N*m
    if "*" in token:
        dim: dict[str, int] = {}
        scale = 1.0
        for part in token.split("*"):
            parsed = _parse_single(part)
            if parsed is None:
                return None
            d, s = parsed
            for k, v in d.items():
                dim[k] = dim.get(k, 0) + v
            scale *= s
        return dim, scale
    return None


def parse_unit(unit: str) -> tuple[dict[str, int], float] | None:
    """Parse a unit expression into (dimension dict, SI scale)."""
    if not unit or not isinstance(unit, str):
        return None
    num, den = _split_compound(unit)
    dim: dict[str, int] = {}
    scale = 1.0
    for tok in num:
        parsed = _parse_single(tok)
        if parsed is None:
            return None
        d, s = parsed
        for k, v in d.items():
            dim[k] = dim.get(k, 0) + v
        scale *= s
    for tok in den:
        parsed = _parse_single(tok)
        if parsed is None:
            return None
        d, s = parsed
        for k, v in d.items():
            dim[k] = dim.get(k, 0) - v
        scale /= s
    return {k: v for k, v in dim.items() if v}, scale


def to_si(value: float, unit: str) -> float | None:
    """Convert ``value`` in ``unit`` to SI; ``None`` if the unit is unknown."""
    parsed = parse_unit(unit)
    if parsed is None:
        return None
    return value * parsed[1]


def same_dimension(unit_a: str, unit_b: str) -> bool | None:
    """True if both units share a dimension, False if they differ, None if unknown."""
    pa, pb = parse_unit(unit_a), parse_unit(unit_b)
    if pa is None or pb is None:
        return None
    return pa[0] == pb[0]


def check_quantities(quantities: list[dict[str, Any]],
                     expected: dict[str, str]) -> list[dict[str, Any]]:
    """Check claimed quantities against expected dimensions.

    ``quantities``: ``[{"name", "value", "unit"}]`` (from the verifier's
    JSON). ``expected``: ``{name: unit}`` from the plan's gates. Returns a
    list of findings ``{name, unit, expected, ok, detail}``.
    """
    findings = []
    for q in quantities:
        name = str(q.get("name", "?"))
        unit = str(q.get("unit", ""))
        want = expected.get(name)
        parsed = parse_unit(unit)
        if parsed is None:
            findings.append({"name": name, "unit": unit, "expected": want,
                             "ok": None,
                             "detail": f"unknown unit '{unit}' — could not check"})
            continue
        if want is None:
            findings.append({"name": name, "unit": unit, "expected": None,
                             "ok": True,
                             "detail": f"dimension is {dimension_name(parsed[0])}"})
            continue
        want_parsed = parse_unit(want)
        ok = want_parsed is not None and parsed[0] == want_parsed[0]
        findings.append({
            "name": name, "unit": unit, "expected": want, "ok": ok,
            "detail": (f"dimension is {dimension_name(parsed[0])}, expected "
                       f"{dimension_name(want_parsed[0]) if want_parsed else want!r}")
            if not ok else f"dimension {dimension_name(parsed[0])} as expected",
        })
    return findings


_QTY_RE = re.compile(
    r"(?P<value>-?\d+(?:\.\d+)?(?:[eE][+-]?\d+)?)\s*"
    r"(?P<unit>kN/m|kN|MPa|kPa|mm|cm|km|m2|m3|m/s|kWh|MWh|kW|MW|kVA|MVA"
    r"|kV|V|A|kg|t|m|mm2|m\^2|m\^3|L/s|m3/s|Hz|%|s|min|h|N|Pa|J|kJ|W|Wh)",
)


def extract_quantities(text: str) -> list[dict[str, Any]]:
    """Regex-extract ``value + unit`` pairs from deliverable text."""
    out = []
    for m in _QTY_RE.finditer(text or ""):
        out.append({"value": float(m.group("value")), "unit": m.group("unit"),
                    "span": m.group(0)})
    return out
