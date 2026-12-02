"""Checks that run on every build, before any number reaches the dashboard.

Each check family returns one `pass` finding when everything it looked at is fine, or one
finding per problem. `fail` blocks a build. `warn` blocks a release unless model.yaml
acknowledges it with a reason, and the dashboard shows it either way.
"""

from __future__ import annotations

import math
from collections.abc import Callable, Iterable
from dataclasses import dataclass, replace

from .analysis import assumptions_from, compare_benchmark, hardware_from
from .inputs import GLOBAL_FIELDS, PER_GPU_FIELDS, SYSTEM_FIELDS, Input, ModelInputs, Source
from .model import COMPONENTS, compute

PASS, WARN, FAIL = "pass", "warn", "fail"

RENTAL_SPREAD_LIMIT = 1.5  # max/min price across providers for the same system
RENTAL_PRICE_BOUNDS = (0.10, 50.0)  # USD per GPU-hour
COST_BOUNDS = (0.25, 25.0)  # USD per sold GPU-hour
SUM_TOLERANCE = 1e-9
DERIVATION_TOLERANCE = 1e-6

# Raising each of these must raise (+1) or lower (-1) the cost per GPU-hour.
MONOTONIC_GLOBAL = {
    "electricity_usd_per_kwh": +1,
    "pue": +1,
    "power_load_factor": +1,
    "colo_usd_per_kw_month": +1,
    "cost_of_capital": +1,
    "network_capex_fraction": +1,
    "other_capex_fraction": +1,
    "annual_support_fraction": +1,
    "useful_life_years": -1,
    "residual_value_fraction": -1,
    "utilization": -1,
}
MONOTONIC_SYSTEM = {"system_price_usd": +1, "system_power_kw": +1}


@dataclass(frozen=True)
class Finding:
    id: str
    family: str
    status: str
    message: str
    acknowledged: str | None = None

    def to_json(self) -> dict:
        return {
            "id": self.id,
            "family": self.family,
            "status": self.status,
            "message": self.message,
            "acknowledged": self.acknowledged,
        }


Problem = tuple[str, str, str]  # (item, status, message)


def _family(family: str, checked: int, problems: Iterable[Problem], what: str) -> list[Finding]:
    problems = list(problems)
    if not problems:
        noun = what[:-1] if checked == 1 and what.endswith("s") else what
        return [Finding(family, family, PASS, f"{checked} {noun} checked")]
    return [Finding(f"{family}.{item}", family, status, msg) for item, status, msg in problems]


def _all_inputs(inputs: ModelInputs) -> list[tuple[str, Input]]:
    out = [(f"global.{k}", v) for k, v in inputs.globals.items()]
    for sid, system in inputs.systems.items():
        out += [(f"{sid}.{k}", system.field(k)) for k in SYSTEM_FIELDS]
    return out


def _fmt(x: float) -> str:
    return f"{x:,.6g}"


# --- input checks --------------------------------------------------------------------------


def check_units(inputs: ModelInputs) -> list[Finding]:
    problems = []
    for name, inp in _all_inputs(inputs):
        spec = GLOBAL_FIELDS.get(inp.key) or SYSTEM_FIELDS[inp.key]
        if inp.unit != spec.unit:
            problems.append((name, FAIL, f"unit is '{inp.unit}', the model expects '{spec.unit}'"))
    return _family("input.units", len(_all_inputs(inputs)), problems, "units")


def check_bounds(inputs: ModelInputs) -> list[Finding]:
    problems = []
    checked = 0
    for key, inp in inputs.globals.items():
        spec = GLOBAL_FIELDS[key]
        checked += 1
        if not spec.low <= inp.value <= spec.high:
            problems.append(
                (
                    f"global.{key}",
                    FAIL,
                    f"{_fmt(inp.value)} {spec.unit} is outside the plausible "
                    f"{_fmt(spec.low)}-{_fmt(spec.high)}",
                )
            )
    for sid, system in inputs.systems.items():
        gpus = system.gpus_per_system.value
        checked += 1
        if gpus != int(gpus) or not 1 <= gpus <= SYSTEM_FIELDS["gpus_per_system"].high:
            problems.append(
                (
                    f"{sid}.gpus_per_system",
                    FAIL,
                    f"{_fmt(gpus)} GPUs per system: expected a whole number from 1 to "
                    f"{_fmt(SYSTEM_FIELDS['gpus_per_system'].high)}",
                )
            )
            continue
        for key in PER_GPU_FIELDS:
            spec, value = SYSTEM_FIELDS[key], system.field(key).value
            checked += 1
            per_gpu = value / gpus
            if not spec.low <= per_gpu <= spec.high:
                problems.append(
                    (
                        f"{sid}.{key}",
                        FAIL,
                        f"{_fmt(per_gpu)} {spec.unit} per GPU ({_fmt(value)} / {int(gpus)} GPUs) "
                        f"is outside the plausible {_fmt(spec.low)}-{_fmt(spec.high)} per GPU",
                    )
                )
    return _family("input.bounds", checked, problems, "values")


def check_ranges(inputs: ModelInputs) -> list[Finding]:
    problems, checked = [], 0
    for name, inp in _all_inputs(inputs):
        if inp.range is None:
            continue
        checked += 1
        low, high = inp.range
        if low > high:
            problems.append((name, FAIL, f"range [{_fmt(low)}, {_fmt(high)}] is reversed"))
        elif not low <= inp.value <= high:
            problems.append(
                (
                    name,
                    FAIL,
                    f"value {_fmt(inp.value)} is outside its own range [{_fmt(low)}, {_fmt(high)}]",
                )
            )
    return _family("input.ranges", checked, problems, "ranges")


def check_derivations(inputs: ModelInputs) -> list[Finding]:
    problems, checked = [], 0
    for name, inp in _all_inputs(inputs):
        derived = inp.derived_value()
        if derived is None:
            continue
        checked += 1
        if not math.isclose(inp.value, derived, rel_tol=DERIVATION_TOLERANCE, abs_tol=1e-12):
            problems.append(
                (
                    name,
                    FAIL,
                    f"value {_fmt(inp.value)} does not match the {inp.derive_op} of its "
                    f"observations ({_fmt(derived)}): one was edited without the other",
                )
            )
    return _family("input.derivations", checked, problems, "derived values")


def check_sources(inputs: ModelInputs) -> list[Finding]:
    problems = []
    for name, inp in _all_inputs(inputs):
        if inp.confidence == "assumption":
            if not any(s.note for s in inp.sources):
                problems.append((name, FAIL, "an assumption needs a note saying why"))
        elif not any(s.url and s.accessed for s in inp.sources):
            problems.append(
                (
                    name,
                    FAIL,
                    f"a {inp.confidence} value needs a source with a url and an accessed date",
                )
            )
    for q in inputs.rentals:
        if not (q.source.url and q.source.accessed):
            problems.append(
                (f"rental.{q.provider}.{q.system}", FAIL, "a price needs a url and accessed date")
            )
    for b in inputs.benchmarks:
        if not (b.source.url and b.source.accessed):
            problems.append((f"benchmark.{b.id}", FAIL, "a benchmark needs a url and date"))
    checked = len(_all_inputs(inputs)) + len(inputs.rentals) + len(inputs.benchmarks)
    return _family("input.sources", checked, problems, "inputs")


def _sources(inputs: ModelInputs) -> list[tuple[str, Source]]:
    out = [(name, s) for name, inp in _all_inputs(inputs) for s in inp.sources]
    out += [(f"rental.{q.provider}.{q.system}", q.source) for q in inputs.rentals]
    out += [(f"benchmark.{b.id}", b.source) for b in inputs.benchmarks]
    return out


def check_staleness(inputs: ModelInputs) -> list[Finding]:
    meta = inputs.release
    problems, checked, seen = [], 0, set()
    for name, source in _sources(inputs):
        if source.accessed is None:
            continue
        checked += 1
        age = (meta.as_of - source.accessed).days
        if age < 0 and name not in seen:
            seen.add(name)
            problems.append(
                (
                    name,
                    FAIL,
                    f"source accessed {source.accessed}, after the model's as_of date {meta.as_of}",
                )
            )
        elif age > meta.stale_after_days and name not in seen:
            seen.add(name)
            problems.append(
                (
                    name,
                    WARN,
                    f"source last checked {age} days before as_of "
                    f"(limit {meta.stale_after_days}): re-check '{source.title}'",
                )
            )
    return _family("input.staleness", checked, problems, "source dates")


# --- rental checks -------------------------------------------------------------------------


def check_rentals(inputs: ModelInputs) -> list[Finding]:
    refs, bounds = [], []
    for q in inputs.rentals:
        item = f"{q.provider}.{q.system}"
        if q.system not in inputs.systems:
            refs.append((item, FAIL, f"quote is for unknown system '{q.system}'"))
            continue
        low, high = RENTAL_PRICE_BOUNDS
        if not low <= q.usd_per_gpu_hour <= high:
            bounds.append(
                (
                    item,
                    FAIL,
                    f"${q.usd_per_gpu_hour:.2f}/GPU-hour is outside the plausible "
                    f"${low:.2f}-${high:.2f} (quoted per {q.quoted_per}: check gpus_per_instance)",
                )
            )
    spread = []
    by_system: dict[str, list] = {}
    for q in inputs.rentals:
        by_system.setdefault(q.system, []).append(q)
    for sid, quotes in sorted(by_system.items()):
        if len(quotes) < 2:
            continue
        prices = sorted(quotes, key=lambda q: q.usd_per_gpu_hour)
        ratio = prices[-1].usd_per_gpu_hour / prices[0].usd_per_gpu_hour
        if ratio > RENTAL_SPREAD_LIMIT:
            listing = ", ".join(f"{q.provider} ${q.usd_per_gpu_hour:.2f}" for q in prices)
            spread.append((sid, WARN, f"providers disagree by {ratio:.2f}x ({listing})"))
    n = len(inputs.rentals)
    return (
        _family("rental.references", n, refs, "quotes")
        + _family("rental.bounds", n, bounds, "prices")
        + _family("rental.spread", len(by_system), spread, "systems")
    )


# --- output checks -------------------------------------------------------------------------


def check_outputs(inputs: ModelInputs) -> list[Finding]:
    a = assumptions_from(inputs)
    sums, positive, bounds, monotonic = [], [], [], []
    n = 0
    for sid, system in inputs.systems.items():
        h = hardware_from(system)
        try:
            cost = compute(a, h)
        except (ZeroDivisionError, OverflowError, ValueError) as exc:
            sums.append((sid, FAIL, f"model raised {type(exc).__name__}: {exc}"))
            continue
        n += 1
        total = cost.per_gpu_hour_total
        parts = sum(cost.per_gpu_hour[c] for c in COMPONENTS)
        if not math.isclose(parts, total, rel_tol=SUM_TOLERANCE):
            sums.append((sid, FAIL, f"components sum to {parts!r}, total is {total!r}"))
        negative = [c for c in COMPONENTS if cost.per_gpu_hour[c] < 0]
        if negative or not total > 0:
            positive.append((sid, FAIL, f"negative cost component(s): {', '.join(negative)}"))
        low, high = COST_BOUNDS
        if not low <= total <= high:
            bounds.append(
                (
                    sid,
                    FAIL,
                    f"${total:.2f} per GPU-hour is outside the plausible ${low:.2f}-${high:.2f}",
                )
            )
        monotonic += _monotonic_problems(sid, a, h, total)
    return (
        _family("output.sum", n, sums, "systems")
        + _family("output.positive", n, positive, "systems")
        + _family("output.bounds", n, bounds, "systems")
        + _family(
            "output.monotonic",
            n * (len(MONOTONIC_GLOBAL) + len(MONOTONIC_SYSTEM)),
            monotonic,
            "input directions",
        )
    )


def _bump(value: float) -> float:
    return value * 1.01 if value != 0 else 0.001


def _monotonic_problems(sid, a, h, base: float) -> list[Problem]:
    problems = []
    cases: list[tuple[str, int, Callable[[], float]]] = []
    for key, direction in MONOTONIC_GLOBAL.items():
        bumped = a.replace(**{key: _bump(getattr(a, key))})
        cases.append((key, direction, lambda b=bumped: compute(b, h).per_gpu_hour_total))
    for key, direction in MONOTONIC_SYSTEM.items():
        bumped = h.replace(**{key: _bump(getattr(h, key))})
        cases.append((key, direction, lambda b=bumped: compute(a, b).per_gpu_hour_total))
    for key, direction, run in cases:
        moved = run() - base
        if moved * direction <= 0:
            want = "raise" if direction > 0 else "lower"
            problems.append(
                (
                    f"{sid}.{key}",
                    FAIL,
                    f"raising {key} should {want} the cost; it moved it by {moved:+.3g}",
                )
            )
    return problems


def check_benchmarks(inputs: ModelInputs) -> list[Finding]:
    problems = []
    for b in inputs.benchmarks:
        if b.system not in inputs.systems:
            problems.append((b.id, FAIL, f"benchmark is for unknown system '{b.system}'"))
            continue
        cmp = compare_benchmark(inputs, b)
        if cmp.agrees:
            continue
        band_low, band_high = cmp.band
        u_low, u_high = b.utilization
        msg = (
            f"model ${cmp.model_low:.2f}-${cmp.model_high:.2f} per GPU-hour at "
            f"{u_low:.0%}-{u_high:.0%} utilization vs ${b.low_usd_per_gpu_hour:.2f}-"
            f"${b.high_usd_per_gpu_hour:.2f} published (±{b.tolerance:.0%}: "
            f"${band_low:.2f}-${band_high:.2f}). Without financing the model gives "
            f"${cmp.model_ex_financing_low:.2f}-${cmp.model_ex_financing_high:.2f}"
            + (", inside the band" if cmp.agrees_ex_financing else ", still outside the band")
        )
        problems.append((b.id, WARN, msg))
    return _family("benchmark", len(inputs.benchmarks), problems, "benchmarks")


# --- driver --------------------------------------------------------------------------------


def run_checks(inputs: ModelInputs) -> list[Finding]:
    findings: list[Finding] = []
    for check in (
        check_units,
        check_bounds,
        check_ranges,
        check_derivations,
        check_sources,
        check_staleness,
        check_rentals,
    ):
        findings += check(inputs)
    # Outputs are only meaningful once the inputs are sane.
    if not any(f.status == FAIL for f in findings):
        findings += check_outputs(inputs)
        findings += check_benchmarks(inputs)
    return findings


def apply_acknowledgements(
    inputs: ModelInputs, findings: list[Finding], report_unused: bool = True
) -> list[Finding]:
    """Mark warnings that model.yaml accepts, and flag acknowledgements that match nothing.

    Pass report_unused=False when some checks did not run (the inputs failed), since their
    acknowledgements would look unused."""
    acks = {a.check: a.reason for a in inputs.release.acknowledged}
    out = []
    used = set()
    for f in findings:
        if f.status == WARN and f.id in acks:
            used.add(f.id)
            f = replace(f, acknowledged=acks[f.id])
        out.append(f)
    stale = [a for a in acks if a not in used] if report_unused else []
    for check_id in stale:
        out.append(
            Finding(
                f"release.unused_acknowledgement.{check_id}",
                "release.unused_acknowledgement",
                WARN,
                f"model.yaml acknowledges '{check_id}', which no longer warns: remove it",
            )
        )
    return out


def has_failures(findings: Iterable[Finding]) -> bool:
    return any(f.status == FAIL for f in findings)


def open_warnings(findings: Iterable[Finding]) -> list[Finding]:
    return [f for f in findings if f.status == WARN and not f.acknowledged]
