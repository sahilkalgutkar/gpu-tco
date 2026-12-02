"""Properties that must hold for any inputs within the plausible bounds, not just ours."""

import math

from hypothesis import given, settings
from hypothesis import strategies as st

from gputco.inputs import GLOBAL_FIELDS, SYSTEM_FIELDS
from gputco.model import COMPONENTS, Assumptions, Hardware, compute


def _bounded(key: str):
    spec = GLOBAL_FIELDS[key]
    return st.floats(spec.low, spec.high, allow_nan=False, allow_infinity=False)


assumptions = st.builds(Assumptions, **{k: _bounded(k) for k in GLOBAL_FIELDS})


@st.composite
def hardware(draw):
    gpus = draw(st.sampled_from([1, 4, 8, 72]))
    price = SYSTEM_FIELDS["system_price_usd"]
    power = SYSTEM_FIELDS["system_power_kw"]
    return Hardware(
        gpus_per_system=gpus,
        system_price_usd=gpus * draw(st.floats(price.low, price.high)),
        system_power_kw=gpus * draw(st.floats(power.low, power.high)),
    )


@settings(max_examples=300)
@given(assumptions, hardware())
def test_components_are_non_negative_and_sum_to_total(a, h):
    cost = compute(a, h)
    assert all(cost.per_gpu_hour[c] >= 0 for c in COMPONENTS)
    assert math.isclose(
        math.fsum(cost.per_gpu_hour.values()), cost.per_gpu_hour_total, rel_tol=1e-9
    )


@settings(max_examples=200)
@given(assumptions, hardware(), st.floats(1.1, 3.0))
def test_cost_per_gpu_does_not_depend_on_how_gpus_are_packaged(a, h, k):
    # k times the GPUs at k times the price and power is the same per-GPU cost.
    scaled = Hardware(h.gpus_per_system * k, h.system_price_usd * k, h.system_power_kw * k)
    assert math.isclose(
        compute(a, h).per_gpu_hour_total, compute(a, scaled).per_gpu_hour_total, rel_tol=1e-9
    )


@settings(max_examples=200)
@given(assumptions, hardware(), st.floats(0.1, 1.0))
def test_cost_per_sold_hour_is_inversely_proportional_to_utilization(a, h, util):
    one = compute(a.replace(utilization=1.0), h).per_gpu_hour_total
    assert math.isclose(
        compute(a.replace(utilization=util), h).per_gpu_hour_total * util, one, rel_tol=1e-9
    )


@settings(max_examples=200)
@given(assumptions, hardware())
def test_financing_never_makes_capital_cheaper(a, h):
    # A positive cost of capital can only add to the cost of holding the hardware.
    with_rate = compute(a, h)
    without = compute(a.replace(cost_of_capital=0.0), h)
    assert with_rate.annual_per_gpu["financing"] >= 0
    assert without.annual_per_gpu["financing"] == 0
    assert with_rate.annual_total_per_gpu >= without.annual_total_per_gpu * (1 - 1e-12)
