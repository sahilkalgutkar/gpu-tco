"""Turn loaded inputs into model runs: base case, sensitivity swings and benchmark comparisons."""

from __future__ import annotations

from dataclasses import dataclass

from .inputs import GLOBAL_FIELDS, SYSTEM_FIELDS, Benchmark, FieldSpec, Input, ModelInputs, System
from .model import Assumptions, Cost, Hardware, compute

DEFAULT_SWING = 0.20
SWING_SYSTEM_FIELDS = ("system_price_usd", "system_power_kw")


def assumptions_from(inputs: ModelInputs) -> Assumptions:
    return Assumptions(**{key: inputs.global_value(key) for key in GLOBAL_FIELDS})


def hardware_from(system: System) -> Hardware:
    return Hardware(
        gpus_per_system=system.gpus_per_system.value,
        system_price_usd=system.system_price_usd.value,
        system_power_kw=system.system_power_kw.value,
    )


def base_cost(inputs: ModelInputs, system_id: str) -> Cost:
    return compute(assumptions_from(inputs), hardware_from(inputs.systems[system_id]))


@dataclass(frozen=True)
class Swing:
    key: str
    label: str
    unit: str
    base_value: float
    low_value: float
    high_value: float
    base_cost: float
    cost_at_low: float
    cost_at_high: float
    range_basis: str

    @property
    def spread(self) -> float:
        return abs(self.cost_at_high - self.cost_at_low)

    def to_json(self) -> dict:
        return {
            "key": self.key,
            "label": self.label,
            "unit": self.unit,
            "base_value": self.base_value,
            "low_value": self.low_value,
            "high_value": self.high_value,
            "base_cost": self.base_cost,
            "cost_at_low": self.cost_at_low,
            "cost_at_high": self.cost_at_high,
            "range_basis": self.range_basis,
        }


def swing_range(inp: Input, spec: FieldSpec, per_gpu: float = 1.0) -> tuple[float, float, str]:
    """The values an input is swung across: its sourced range, else ±20% within bounds."""
    if inp.range is not None:
        return inp.range[0], inp.range[1], "range"
    low = max(inp.value * (1 - DEFAULT_SWING), spec.low * per_gpu)
    high = min(inp.value * (1 + DEFAULT_SWING), spec.high * per_gpu)
    return low, high, "±20%"


def sensitivity(inputs: ModelInputs, system_id: str) -> list[Swing]:
    """One-at-a-time swings of every input, largest effect on cost per GPU-hour first."""
    system = inputs.systems[system_id]
    a, h = assumptions_from(inputs), hardware_from(system)
    base = compute(a, h).per_gpu_hour_total
    swings: list[Swing] = []
    for key, spec in GLOBAL_FIELDS.items():
        inp = inputs.globals[key]
        low, high, basis = swing_range(inp, spec)
        swings.append(
            Swing(
                key=key,
                label=spec.label,
                unit=spec.unit,
                base_value=inp.value,
                low_value=low,
                high_value=high,
                base_cost=base,
                cost_at_low=compute(a.replace(**{key: low}), h).per_gpu_hour_total,
                cost_at_high=compute(a.replace(**{key: high}), h).per_gpu_hour_total,
                range_basis=basis,
            )
        )
    for key in SWING_SYSTEM_FIELDS:
        spec, inp = SYSTEM_FIELDS[key], system.field(key)
        low, high, basis = swing_range(inp, spec, per_gpu=h.gpus_per_system)
        swings.append(
            Swing(
                key=key,
                label=spec.label,
                unit=spec.unit,
                base_value=inp.value,
                low_value=low,
                high_value=high,
                base_cost=base,
                cost_at_low=compute(a, h.replace(**{key: low})).per_gpu_hour_total,
                cost_at_high=compute(a, h.replace(**{key: high})).per_gpu_hour_total,
                range_basis=basis,
            )
        )
    swings.sort(key=lambda s: (-s.spread, s.key))
    return swings


@dataclass(frozen=True)
class BenchmarkComparison:
    benchmark: Benchmark
    model_low: float
    model_high: float
    model_ex_financing_low: float
    model_ex_financing_high: float

    @property
    def band(self) -> tuple[float, float]:
        b = self.benchmark
        return (
            b.low_usd_per_gpu_hour * (1 - b.tolerance),
            b.high_usd_per_gpu_hour * (1 + b.tolerance),
        )

    @property
    def agrees(self) -> bool:
        low, high = self.band
        return self.model_low <= high and self.model_high >= low

    @property
    def agrees_ex_financing(self) -> bool:
        low, high = self.band
        return self.model_ex_financing_low <= high and self.model_ex_financing_high >= low

    def to_json(self) -> dict:
        b = self.benchmark
        return {
            "id": b.id,
            "system": b.system,
            "low_usd_per_gpu_hour": b.low_usd_per_gpu_hour,
            "high_usd_per_gpu_hour": b.high_usd_per_gpu_hour,
            "utilization": list(b.utilization),
            "tolerance": b.tolerance,
            "source": b.source.to_json(),
            "model_low": self.model_low,
            "model_high": self.model_high,
            "model_ex_financing_low": self.model_ex_financing_low,
            "model_ex_financing_high": self.model_ex_financing_high,
            "agrees": self.agrees,
            "agrees_ex_financing": self.agrees_ex_financing,
        }


def compare_benchmark(inputs: ModelInputs, benchmark: Benchmark) -> BenchmarkComparison:
    """Run the model at the benchmark's stated utilization band, with and without financing."""
    a = assumptions_from(inputs)
    h = hardware_from(inputs.systems[benchmark.system])
    u_low, u_high = benchmark.utilization

    def at(util: float, rate: float) -> float:
        return compute(a.replace(utilization=util, cost_of_capital=rate), h).per_gpu_hour_total

    rate = a.cost_of_capital
    # Higher utilization spreads the same annual cost over more hours: the low cost.
    return BenchmarkComparison(
        benchmark=benchmark,
        model_low=at(u_high, rate),
        model_high=at(u_low, rate),
        model_ex_financing_low=at(u_high, 0.0),
        model_ex_financing_high=at(u_low, 0.0),
    )
