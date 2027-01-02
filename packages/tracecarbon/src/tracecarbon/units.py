"""Dimensional unit handling.

Every quantity that enters TraceCarbon is normalised to one base unit per dimension:

* energy -> joule (J)
* power -> watt (W)
* carbon mass -> gram CO2-equivalent (gCO2e)
* carbon intensity -> gCO2e per kWh

Conversions never cross dimensions. If a caller asks for an incompatible or unknown
conversion we raise :class:`UnitError` instead of guessing.
"""

from __future__ import annotations

from dataclasses import dataclass

__all__ = [
    "UnitError",
    "UNIT_DIMENSIONS",
    "convert",
    "to_base",
    "from_base",
    "joules_to_kwh",
    "kwh_to_joules",
    "carbon_to_grams",
    "intensity_to_g_per_kwh",
]


class UnitError(ValueError):
    """Raised when a unit is unknown or a conversion crosses dimensions."""


@dataclass(frozen=True)
class _Unit:
    dimension: str
    factor: float  # multiply value in this unit by factor to reach the dimension's base unit
    base: str


_UNITS: dict[str, _Unit] = {
    # energy -> J
    "uJ": _Unit("energy", 1e-6, "J"),
    "J": _Unit("energy", 1.0, "J"),
    "kJ": _Unit("energy", 1e3, "J"),
    "MJ": _Unit("energy", 1e6, "J"),
    "Wh": _Unit("energy", 3600.0, "J"),
    "kWh": _Unit("energy", 3.6e6, "J"),
    "MWh": _Unit("energy", 3.6e9, "J"),
    # power -> W
    "mW": _Unit("power", 1e-3, "W"),
    "W": _Unit("power", 1.0, "W"),
    "kW": _Unit("power", 1e3, "W"),
    "MW": _Unit("power", 1e6, "W"),
    # carbon mass -> gCO2e
    "mgCO2e": _Unit("carbon", 1e-3, "gCO2e"),
    "gCO2e": _Unit("carbon", 1.0, "gCO2e"),
    "kgCO2e": _Unit("carbon", 1e3, "gCO2e"),
    "tCO2e": _Unit("carbon", 1e6, "gCO2e"),
    # carbon intensity -> gCO2e/kWh
    "mgCO2e/kWh": _Unit("carbon_intensity", 1e-3, "gCO2e/kWh"),
    "gCO2e/kWh": _Unit("carbon_intensity", 1.0, "gCO2e/kWh"),
    "kgCO2e/kWh": _Unit("carbon_intensity", 1e3, "gCO2e/kWh"),
    "gCO2e/Wh": _Unit("carbon_intensity", 1e3, "gCO2e/kWh"),
    "kgCO2e/MWh": _Unit("carbon_intensity", 1.0, "gCO2e/kWh"),
}

UNIT_DIMENSIONS: dict[str, tuple[str, str]] = {u: (v.dimension, v.base) for u, v in _UNITS.items()}


def _unit(unit: str) -> _Unit:
    try:
        return _UNITS[unit]
    except KeyError as exc:  # pragma: no cover - message formatting only
        known = ", ".join(sorted(_UNITS))
        raise UnitError(f"Unknown unit {unit!r}. Known units: {known}") from exc


def to_base(value: float, unit: str) -> tuple[float, str]:
    """Return ``(value_in_base_unit, base_unit)`` for a dimension."""
    u = _unit(unit)
    return float(value) * u.factor, u.base


def from_base(value: float, base_unit: str, to_unit: str) -> float:
    """Convert a base-unit value into ``to_unit`` (same dimension only)."""
    target = _unit(to_unit)
    source = _unit(base_unit)
    if source.factor != 1.0 or source.dimension != target.dimension:
        raise UnitError(f"{base_unit!r} is not a base unit of the {target.dimension} dimension")
    return float(value) / target.factor


def convert(value: float, from_unit: str, to_unit: str) -> float:
    """Convert ``value`` between two units of the same dimension."""
    src = _unit(from_unit)
    dst = _unit(to_unit)
    if src.dimension != dst.dimension:
        raise UnitError(f"Cannot convert {from_unit!r} ({src.dimension}) to {to_unit!r} ({dst.dimension})")
    return float(value) * src.factor / dst.factor


def joules_to_kwh(joules: float) -> float:
    return convert(joules, "J", "kWh")


def kwh_to_joules(kwh: float) -> float:
    return convert(kwh, "kWh", "J")


def carbon_to_grams(value: float, unit: str) -> float:
    converted, base = to_base(value, unit)
    if base != "gCO2e":
        raise UnitError(f"Expected a carbon mass unit, got {unit!r}")
    return converted


def intensity_to_g_per_kwh(value: float, unit: str) -> float:
    converted, base = to_base(value, unit)
    if base != "gCO2e/kWh":
        raise UnitError(f"Expected a carbon intensity unit, got {unit!r}")
    return converted
