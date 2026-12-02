"""Test vectors for the dashboard's TypeScript port of the model.

The dashboard recomputes costs in the browser when someone moves a slider, so the same
arithmetic exists twice. These vectors are random scenarios run through the Python model;
dashboard/lib/model.test.ts runs them through the TypeScript one and requires agreement to
1e-9 relative. The release's own base cases are included, so the numbers a client sees on
first load are covered too.
"""

from __future__ import annotations

import random
from dataclasses import asdict
from typing import Any

from .analysis import assumptions_from, hardware_from
from .inputs import GLOBAL_FIELDS, SYSTEM_FIELDS, ModelInputs
from .model import Assumptions, Hardware, compute, rental_economics

SEED = 2026
COUNT = 300


def _case(a: Assumptions, h: Hardware, price: float) -> dict[str, Any]:
    cost = compute(a, h)
    return {
        "assumptions": asdict(a),
        "hardware": asdict(h),
        "rental_usd_per_gpu_hour": price,
        "cost": cost.to_json(),
        "rental": rental_economics(a, cost, price).to_json(),
    }


def generate(inputs: ModelInputs, count: int = COUNT, seed: int = SEED) -> dict[str, Any]:
    rng = random.Random(seed)
    cases = []
    base = assumptions_from(inputs)
    for system in inputs.systems.values():
        cases.append(_case(base, hardware_from(system), 5.0))
    for i in range(count):
        values = {k: rng.uniform(spec.low, spec.high) for k, spec in GLOBAL_FIELDS.items()}
        # Edge cases the formulas branch on.
        if i % 10 == 0:
            values["cost_of_capital"] = 0.0
        if i % 7 == 0:
            values["residual_value_fraction"] = 0.0
        if i % 13 == 0:
            values["useful_life_years"] = float(rng.randint(3, 7))
        gpus = float(rng.choice([1, 4, 8, 16, 72]))
        hardware = Hardware(
            gpus_per_system=gpus,
            system_price_usd=gpus
            * rng.uniform(
                SYSTEM_FIELDS["system_price_usd"].low, SYSTEM_FIELDS["system_price_usd"].high
            ),
            system_power_kw=gpus
            * rng.uniform(
                SYSTEM_FIELDS["system_power_kw"].low, SYSTEM_FIELDS["system_power_kw"].high
            ),
        )
        price = rng.uniform(0.5, 20.0)
        cases.append(_case(Assumptions(**values), hardware, price))
    return {"seed": seed, "count": len(cases), "cases": cases}
