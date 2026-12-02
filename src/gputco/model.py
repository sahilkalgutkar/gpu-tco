"""The cost model: what it costs to own and run one GPU for an hour that someone pays for.

Everything here is a pure function of plain floats, so the same arithmetic can be ported
line for line to the dashboard (dashboard/lib/model.ts) and checked against this file
(see `gputco vectors`). Keep the order of operations in sync when changing either one.

Per system, per year:

    capex        = price * (1 + network_fraction + other_fraction)
    depreciation = capex * (1 - residual) / life                      straight line
    capital      = (capex - capex*residual / (1+r)^life) * CRF(r, life)
    financing    = capital - depreciation                             interest on the balance
    power        = max_kW * load_factor * PUE * 8760 h * $/kWh
    colocation   = max_kW * $/kW/month * 12                           rent on provisioned kW
    support      = capex * support_fraction

`capital` is the level annual payment that repays capex (less the discounted resale value)
at the cost of capital over the useful life: the capital recovery factor
CRF(r, n) = r / (1 - (1+r)^-n). Splitting it into straight-line depreciation and the
remainder labelled "financing" is for display; the two always sum to `capital`.

Dividing by GPUs per system gives the annual cost per GPU, and dividing that by the hours
sold (8760 * utilization) gives the cost per sold GPU-hour: the price below which renting
the GPU out loses money.
"""

from __future__ import annotations

import math
from dataclasses import asdict, dataclass

HOURS_PER_YEAR = 8760.0
MONTHS_PER_YEAR = 12.0
COMPONENTS = ("depreciation", "financing", "power", "colocation", "support")
CAPITAL_COMPONENTS = ("depreciation", "financing")


@dataclass(frozen=True)
class Assumptions:
    electricity_usd_per_kwh: float
    pue: float
    power_load_factor: float
    colo_usd_per_kw_month: float
    cost_of_capital: float
    useful_life_years: float
    residual_value_fraction: float
    network_capex_fraction: float
    other_capex_fraction: float
    annual_support_fraction: float
    utilization: float

    def replace(self, **changes: float) -> Assumptions:
        return Assumptions(**{**asdict(self), **changes})


@dataclass(frozen=True)
class Hardware:
    gpus_per_system: float
    system_price_usd: float
    system_power_kw: float

    def replace(self, **changes: float) -> Hardware:
        return Hardware(**{**asdict(self), **changes})


@dataclass(frozen=True)
class Cost:
    capex_per_gpu: float
    annual_per_gpu: dict[str, float]
    annual_total_per_gpu: float
    opex_annual_per_gpu: float
    sold_hours_per_year: float
    per_gpu_hour: dict[str, float]
    per_gpu_hour_total: float

    def to_json(self) -> dict:
        return asdict(self)


def discount_factor(rate: float, years: float) -> float:
    """(1 + rate)^-years, computed as exp(-years * log1p(rate)) so tiny rates keep their
    precision instead of rounding 1 + rate to exactly 1."""
    return math.exp(-years * math.log1p(rate))


def capital_recovery_factor(rate: float, years: float) -> float:
    """Level annual payment per dollar borrowed at `rate` over `years`:
    r / (1 - (1+r)^-n), with the denominator as -expm1(-n * log1p(r)) for the same reason."""
    if rate == 0:
        return 1.0 / years
    return rate / -math.expm1(-years * math.log1p(rate))


def compute(a: Assumptions, h: Hardware) -> Cost:
    capex = h.system_price_usd * (1.0 + a.network_capex_fraction + a.other_capex_fraction)
    residual = capex * a.residual_value_fraction
    depreciation = (capex - residual) / a.useful_life_years
    if a.cost_of_capital == 0:
        capital = depreciation
    else:
        discounted_residual = residual * discount_factor(a.cost_of_capital, a.useful_life_years)
        capital = (capex - discounted_residual) * capital_recovery_factor(
            a.cost_of_capital, a.useful_life_years
        )
    # Never negative in exact arithmetic; the max only removes rounding noise at rates
    # near zero, where capital and depreciation agree to the last bit or two.
    financing = max(capital - depreciation, 0.0)
    power = (
        h.system_power_kw * a.power_load_factor * a.pue * HOURS_PER_YEAR * a.electricity_usd_per_kwh
    )
    colocation = h.system_power_kw * a.colo_usd_per_kw_month * MONTHS_PER_YEAR
    support = capex * a.annual_support_fraction

    gpus = h.gpus_per_system
    annual_system = {
        "depreciation": depreciation,
        "financing": financing,
        "power": power,
        "colocation": colocation,
        "support": support,
    }
    annual_per_gpu = {k: v / gpus for k, v in annual_system.items()}
    annual_total = sum(annual_system.values()) / gpus
    sold_hours = HOURS_PER_YEAR * a.utilization
    return Cost(
        capex_per_gpu=capex / gpus,
        annual_per_gpu=annual_per_gpu,
        annual_total_per_gpu=annual_total,
        opex_annual_per_gpu=(power + colocation + support) / gpus,
        sold_hours_per_year=sold_hours,
        per_gpu_hour={k: v / sold_hours for k, v in annual_per_gpu.items()},
        per_gpu_hour_total=annual_total / sold_hours,
    )


@dataclass(frozen=True)
class RentalEconomics:
    usd_per_gpu_hour: float
    cost_per_gpu_hour: float
    gross_margin: float
    breakeven_utilization: float
    payback_months: float | None

    def to_json(self) -> dict:
        return asdict(self)


def rental_economics(a: Assumptions, cost: Cost, usd_per_gpu_hour: float) -> RentalEconomics:
    """What renting at `usd_per_gpu_hour` earns against the model's cost.

    gross margin           1 - cost / price, at the model's utilization
    break-even utilization the share of hours that must be sold at this price to cover cost
    payback months         capex / monthly operating profit, undiscounted; None if the price
                           never covers the running costs
    """
    revenue_per_year = usd_per_gpu_hour * HOURS_PER_YEAR * a.utilization
    monthly_operating_profit = (revenue_per_year - cost.opex_annual_per_gpu) / MONTHS_PER_YEAR
    payback = (
        cost.capex_per_gpu / monthly_operating_profit if monthly_operating_profit > 0 else None
    )
    return RentalEconomics(
        usd_per_gpu_hour=usd_per_gpu_hour,
        cost_per_gpu_hour=cost.per_gpu_hour_total,
        gross_margin=1.0 - cost.per_gpu_hour_total / usd_per_gpu_hour,
        breakeven_utilization=cost.annual_total_per_gpu / (HOURS_PER_YEAR * usd_per_gpu_hour),
        payback_months=payback,
    )
