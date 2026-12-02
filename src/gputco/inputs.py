"""Load the model's inputs from YAML into typed, sourced values.

The loader is strict about shape (unknown keys, missing fields, wrong types raise
InputError naming the file and key) and lenient about values: a number that is out of
bounds, in the wrong unit or badly sourced still loads, so `gputco check` can report every
problem at once instead of stopping at the first.
"""

from __future__ import annotations

import datetime as dt
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import yaml

CONFIDENCE_LEVELS = ("quoted", "estimate", "assumption")
DERIVE_OPS = ("mean", "sum")


class InputError(ValueError):
    """The inputs could not be loaded: the message names the file and key."""


@dataclass(frozen=True)
class FieldSpec:
    unit: str
    low: float
    high: float
    label: str


# What each global input must be measured in, and the bounds outside which a value is
# certainly a mistake (a unit slip, a typo) rather than an unusual market.
GLOBAL_FIELDS: dict[str, FieldSpec] = {
    "electricity_usd_per_kwh": FieldSpec("USD/kWh", 0.02, 0.50, "Electricity price"),
    "pue": FieldSpec("ratio", 1.0, 2.5, "PUE"),
    "power_load_factor": FieldSpec("fraction", 0.2, 1.0, "Average power draw / max"),
    "colo_usd_per_kw_month": FieldSpec("USD/kW/month", 30.0, 600.0, "Colocation rent"),
    "cost_of_capital": FieldSpec("fraction/year", 0.0, 0.30, "Cost of capital"),
    "useful_life_years": FieldSpec("years", 2.0, 10.0, "Useful life"),
    "residual_value_fraction": FieldSpec("fraction", 0.0, 0.8, "Residual value"),
    "network_capex_fraction": FieldSpec("fraction", 0.0, 0.5, "Network capex / server price"),
    "other_capex_fraction": FieldSpec("fraction", 0.0, 0.3, "Other capex / server price"),
    "annual_support_fraction": FieldSpec("fraction/year", 0.0, 0.2, "Support & ops / capex"),
    "utilization": FieldSpec("fraction", 0.1, 1.0, "Utilization (hours sold)"),
}

# System inputs are bounded per GPU, so a GPU count typo shows up as an implausible
# price or power per GPU.
SYSTEM_FIELDS: dict[str, FieldSpec] = {
    "gpus_per_system": FieldSpec("count", 1, 576, "GPUs per system"),
    "system_price_usd": FieldSpec("USD", 10_000, 150_000, "System price"),
    "system_power_kw": FieldSpec("kW", 0.3, 3.0, "System power (max)"),
}
PER_GPU_FIELDS = ("system_price_usd", "system_power_kw")


@dataclass(frozen=True)
class Source:
    title: str
    url: str | None = None
    accessed: dt.date | None = None
    note: str | None = None

    def to_json(self) -> dict[str, Any]:
        out: dict[str, Any] = {"title": self.title}
        if self.url:
            out["url"] = self.url
        if self.accessed:
            out["accessed"] = self.accessed.isoformat()
        if self.note:
            out["note"] = self.note
        return out


@dataclass(frozen=True)
class Observation:
    label: str
    value: float


@dataclass(frozen=True)
class Input:
    key: str
    value: float
    unit: str
    confidence: str
    sources: tuple[Source, ...]
    range: tuple[float, float] | None = None
    observations: tuple[Observation, ...] = ()
    derive_op: str | None = None
    derive_scale: float = 1.0

    def derived_value(self) -> float | None:
        """The value implied by the observations, or None if the input is not derived."""
        if self.derive_op is None:
            return None
        values = [o.value for o in self.observations]
        total = sum(values)
        if self.derive_op == "mean":
            total /= len(values)
        return total * self.derive_scale

    def to_json(self) -> dict[str, Any]:
        out: dict[str, Any] = {
            "value": self.value,
            "unit": self.unit,
            "confidence": self.confidence,
            "range": list(self.range) if self.range else None,
            "sources": [s.to_json() for s in self.sources],
        }
        if self.observations:
            out["observations"] = [{"label": o.label, "value": o.value} for o in self.observations]
            out["derive"] = {"op": self.derive_op, "scale": self.derive_scale}
        return out


@dataclass(frozen=True)
class System:
    id: str
    name: str
    gpu: str
    vendor: str
    order: int
    gpus_per_system: Input
    system_price_usd: Input
    system_power_kw: Input

    def field(self, key: str) -> Input:
        return getattr(self, key)


@dataclass(frozen=True)
class RentalQuote:
    provider: str
    system: str
    term: str
    quoted_usd_per_hour: float
    quoted_per: str
    gpus_per_instance: int
    source: Source

    @property
    def usd_per_gpu_hour(self) -> float:
        if self.quoted_per == "gpu":
            return self.quoted_usd_per_hour
        return self.quoted_usd_per_hour / self.gpus_per_instance


@dataclass(frozen=True)
class Benchmark:
    id: str
    system: str
    low_usd_per_gpu_hour: float
    high_usd_per_gpu_hour: float
    utilization: tuple[float, float]
    tolerance: float
    source: Source


@dataclass(frozen=True)
class Acknowledgement:
    check: str
    reason: str


@dataclass(frozen=True)
class Change:
    input: str
    reason: str


@dataclass(frozen=True)
class ReleaseMeta:
    version: str
    as_of: dt.date
    methodology_version: int
    stale_after_days: int
    max_unexplained_move: float
    changes: tuple[Change, ...] = ()
    acknowledged: tuple[Acknowledgement, ...] = ()


@dataclass(frozen=True)
class ModelInputs:
    root: Path
    release: ReleaseMeta
    globals: dict[str, Input]
    systems: dict[str, System]
    rentals: tuple[RentalQuote, ...] = ()
    benchmarks: tuple[Benchmark, ...] = field(default_factory=tuple)

    def global_value(self, key: str) -> float:
        return self.globals[key].value


# --- parsing helpers -----------------------------------------------------------------------


def _require(mapping: Any, key: str, where: str) -> Any:
    if not isinstance(mapping, dict):
        raise InputError(f"{where}: expected a mapping, got {type(mapping).__name__}")
    if key not in mapping:
        raise InputError(f"{where}: missing '{key}'")
    return mapping[key]


def _number(value: Any, where: str) -> float:
    # bool is an int subclass; `value: yes` is a YAML slip, not a number.
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise InputError(f"{where}: expected a number, got {value!r}")
    return float(value)


def _date(value: Any, where: str) -> dt.date:
    if isinstance(value, dt.datetime):
        return value.date()
    if isinstance(value, dt.date):
        return value
    if isinstance(value, str):
        try:
            return dt.date.fromisoformat(value)
        except ValueError:
            pass
    raise InputError(f"{where}: expected a date (YYYY-MM-DD), got {value!r}")


def _no_unknown_keys(mapping: dict, allowed: set[str], where: str) -> None:
    unknown = set(mapping) - allowed
    if unknown:
        raise InputError(f"{where}: unknown key(s) {sorted(unknown)}")


def _source(raw: Any, where: str) -> Source:
    if not isinstance(raw, dict):
        raise InputError(f"{where}: a source must be a mapping")
    _no_unknown_keys(raw, {"title", "url", "accessed", "note"}, where)
    accessed = raw.get("accessed")
    return Source(
        title=str(_require(raw, "title", where)),
        url=raw.get("url"),
        accessed=_date(accessed, f"{where}.accessed") if accessed is not None else None,
        note=raw.get("note"),
    )


_INPUT_KEYS = {"value", "unit", "confidence", "sources", "range", "observations", "derive"}


def _input(key: str, raw: Any, where: str) -> Input:
    if not isinstance(raw, dict):
        raise InputError(f"{where}: expected a mapping with value, unit, confidence, sources")
    _no_unknown_keys(raw, _INPUT_KEYS, where)
    confidence = _require(raw, "confidence", where)
    if confidence not in CONFIDENCE_LEVELS:
        raise InputError(f"{where}.confidence: must be one of {CONFIDENCE_LEVELS}")
    raw_sources = _require(raw, "sources", where)
    if not isinstance(raw_sources, list) or not raw_sources:
        raise InputError(f"{where}.sources: expected a non-empty list")
    sources = tuple(_source(s, f"{where}.sources[{i}]") for i, s in enumerate(raw_sources))

    rng = raw.get("range")
    parsed_range = None
    if rng is not None:
        if not isinstance(rng, list) or len(rng) != 2:
            raise InputError(f"{where}.range: expected [low, high]")
        parsed_range = (_number(rng[0], f"{where}.range[0]"), _number(rng[1], f"{where}.range[1]"))

    observations: tuple[Observation, ...] = ()
    derive_op, derive_scale = None, 1.0
    if "derive" in raw or "observations" in raw:
        derive = _require(raw, "derive", where)
        raw_obs = _require(raw, "observations", where)
        derive_op = _require(derive, "op", f"{where}.derive")
        if derive_op not in DERIVE_OPS:
            raise InputError(f"{where}.derive.op: must be one of {DERIVE_OPS}")
        derive_scale = _number(derive.get("scale", 1.0), f"{where}.derive.scale")
        if not isinstance(raw_obs, list) or not raw_obs:
            raise InputError(f"{where}.observations: expected a non-empty list")
        observations = tuple(
            Observation(
                label=str(_require(o, "label", f"{where}.observations[{i}]")),
                value=_number(o.get("value"), f"{where}.observations[{i}].value"),
            )
            for i, o in enumerate(raw_obs)
        )

    return Input(
        key=key,
        value=_number(_require(raw, "value", where), f"{where}.value"),
        unit=str(_require(raw, "unit", where)),
        confidence=confidence,
        sources=sources,
        range=parsed_range,
        observations=observations,
        derive_op=derive_op,
        derive_scale=derive_scale,
    )


def _load_yaml(path: Path) -> Any:
    if not path.exists():
        raise InputError(f"{path}: file not found")
    try:
        return yaml.safe_load(path.read_text())
    except yaml.YAMLError as exc:
        raise InputError(f"{path}: invalid YAML: {exc}") from exc


def _load_globals(path: Path) -> dict[str, Input]:
    raw = _load_yaml(path)
    if not isinstance(raw, dict):
        raise InputError(f"{path}: expected a mapping of inputs")
    _no_unknown_keys(raw, set(GLOBAL_FIELDS), path.name)
    missing = set(GLOBAL_FIELDS) - set(raw)
    if missing:
        raise InputError(f"{path.name}: missing input(s) {sorted(missing)}")
    return {key: _input(key, raw[key], f"{path.name}:{key}") for key in GLOBAL_FIELDS}


def _load_system(path: Path) -> System:
    raw = _load_yaml(path)
    where = path.name
    _no_unknown_keys(raw, {"id", "name", "gpu", "vendor", "order", *SYSTEM_FIELDS}, where)
    system_id = str(_require(raw, "id", where))
    if system_id != path.stem:
        raise InputError(f"{where}: id '{system_id}' does not match the file name")
    fields = {k: _input(k, _require(raw, k, where), f"{where}:{k}") for k in SYSTEM_FIELDS}
    return System(
        id=system_id,
        name=str(_require(raw, "name", where)),
        gpu=str(_require(raw, "gpu", where)),
        vendor=str(_require(raw, "vendor", where)),
        order=int(raw.get("order", 0)),
        **fields,
    )


def _load_rentals(path: Path) -> tuple[RentalQuote, ...]:
    if not path.exists():
        return ()
    raw = _load_yaml(path) or {}
    quotes = []
    for i, q in enumerate(raw.get("quotes", [])):
        where = f"{path.name}:quotes[{i}]"
        _no_unknown_keys(
            q,
            {
                "provider",
                "system",
                "term",
                "quoted_usd_per_hour",
                "quoted_per",
                "gpus_per_instance",
                "source",
            },
            where,
        )
        quoted_per = _require(q, "quoted_per", where)
        if quoted_per not in ("gpu", "instance"):
            raise InputError(f"{where}.quoted_per: must be 'gpu' or 'instance'")
        gpus = _require(q, "gpus_per_instance", where)
        if isinstance(gpus, bool) or not isinstance(gpus, int) or gpus < 1:
            raise InputError(f"{where}.gpus_per_instance: expected a positive integer")
        quotes.append(
            RentalQuote(
                provider=str(_require(q, "provider", where)),
                system=str(_require(q, "system", where)),
                term=str(_require(q, "term", where)),
                quoted_usd_per_hour=_number(
                    _require(q, "quoted_usd_per_hour", where), f"{where}.quoted_usd_per_hour"
                ),
                quoted_per=quoted_per,
                gpus_per_instance=gpus,
                source=_source(_require(q, "source", where), f"{where}.source"),
            )
        )
    return tuple(quotes)


def _load_benchmarks(path: Path) -> tuple[Benchmark, ...]:
    if not path.exists():
        return ()
    raw = _load_yaml(path) or {}
    out = []
    for i, b in enumerate(raw.get("benchmarks", [])):
        where = f"{path.name}:benchmarks[{i}]"
        util = _require(b, "utilization", where)
        if not isinstance(util, list) or len(util) != 2:
            raise InputError(f"{where}.utilization: expected [low, high]")
        out.append(
            Benchmark(
                id=str(_require(b, "id", where)),
                system=str(_require(b, "system", where)),
                low_usd_per_gpu_hour=_number(_require(b, "low_usd_per_gpu_hour", where), where),
                high_usd_per_gpu_hour=_number(_require(b, "high_usd_per_gpu_hour", where), where),
                utilization=(_number(util[0], where), _number(util[1], where)),
                tolerance=_number(_require(b, "tolerance", where), f"{where}.tolerance"),
                source=_source(_require(b, "source", where), f"{where}.source"),
            )
        )
    return tuple(out)


def _load_release(path: Path) -> ReleaseMeta:
    raw = _load_yaml(path)
    where = path.name
    changes = tuple(
        Change(
            input=str(_require(c, "input", f"{where}:changes[{i}]")),
            reason=str(_require(c, "reason", f"{where}:changes[{i}]")),
        )
        for i, c in enumerate(raw.get("changes") or [])
    )
    acks = tuple(
        Acknowledgement(
            check=str(_require(a, "check", f"{where}:acknowledged[{i}]")),
            reason=str(_require(a, "reason", f"{where}:acknowledged[{i}]")),
        )
        for i, a in enumerate(raw.get("acknowledged") or [])
    )
    return ReleaseMeta(
        version=str(_require(raw, "version", where)),
        as_of=_date(_require(raw, "as_of", where), f"{where}:as_of"),
        methodology_version=int(_require(raw, "methodology_version", where)),
        stale_after_days=int(_require(raw, "stale_after_days", where)),
        max_unexplained_move=_number(
            _require(raw, "max_unexplained_move", where), f"{where}:max_unexplained_move"
        ),
        changes=changes,
        acknowledged=acks,
    )


def load(root: str | Path) -> ModelInputs:
    """Load every input under `root` (the repo's `inputs/` directory, or a copy of it)."""
    root = Path(root)
    system_files = sorted((root / "systems").glob("*.yaml"))
    if not system_files:
        raise InputError(f"{root / 'systems'}: no system files")
    # Listed in `order` (oldest generation first), then by id.
    systems = sorted((_load_system(p) for p in system_files), key=lambda s: (s.order, s.id))
    return ModelInputs(
        root=root,
        release=_load_release(root / "model.yaml"),
        globals=_load_globals(root / "global.yaml"),
        systems={s.id: s for s in systems},
        rentals=_load_rentals(root / "rentals.yaml"),
        benchmarks=_load_benchmarks(root / "benchmarks.yaml"),
    )
