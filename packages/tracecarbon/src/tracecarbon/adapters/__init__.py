"""Measurement source adapters.

Adapters are pure functions: ``text -> list[MeasurementObservation]``. They never touch
the network or the database, which keeps parsing deterministic and easy to test.
"""

from __future__ import annotations

# Importing the modules registers the available adapters in ADAPTER_REGISTRY.
from . import codecarbon as _codecarbon  # noqa: E402,F401
from . import gmt as _gmt  # noqa: E402,F401
from . import kepler as _kepler  # noqa: E402,F401
from . import planned as _planned  # noqa: E402,F401
from . import powerjoular as _powerjoular  # noqa: E402,F401
from . import scaphandre as _scaphandre  # noqa: E402,F401
from . import synthetic as _synthetic  # noqa: E402,F401
from .base import ADAPTER_REGISTRY, AdapterError, AdapterInfo, ImportOptions, adapter_info, register
from .generic_json import parse_generic_json  # noqa: E402

# adapter id -> pure parser function used by the CLI and API import endpoints
PARSERS = {
    "codecarbon-csv": _codecarbon.parse_codecarbon,
    _gmt.ADAPTER_ID: _gmt.parse,
    "kepler-prometheus": _kepler.parse_kepler,
    "powerjoular-csv": _powerjoular.parse_powerjoular,
    "scaphandre-prometheus": _scaphandre.parse_scaphandre,
    "scaphandre-json": _scaphandre.parse_scaphandre_json,
    "generic-json": parse_generic_json,
}

__all__ = [
    "ADAPTER_REGISTRY",
    "AdapterError",
    "AdapterInfo",
    "ImportOptions",
    "PARSERS",
    "adapter_info",
    "parse_generic_json",
    "register",
]
