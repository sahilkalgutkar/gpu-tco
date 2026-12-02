"""The cost model against numbers worked out by hand."""

import math

import pytest

from gputco.model import (
    COMPONENTS,
    HOURS_PER_YEAR,
    Assumptions,
    Hardware,
    capital_recovery_factor,
    compute,
    rental_economics,
)

# Round numbers so every line below can be checked with a calculator.
SIMPLE = Assumptions(
    electricity_usd_per_kwh=0.10,
    pue=1.5,
    power_load_factor=0.8,
    colo_usd_per_kw_month=200.0,
    cost_of_capital=0.0,
    useful_life_years=5.0,
    residual_value_fraction=0.0,
    network_capex_fraction=0.10,
    other_capex_fraction=0.05,
    annual_support_fraction=0.02,
    utilization=0.8,
)
SERVER = Hardware(gpus_per_system=8, system_price_usd=400_000, system_power_kw=10.0)


def test_hand_worked_example_without_financing():
    cost = compute(SIMPLE, SERVER)
    # capex 400,000 * 1.15 = 460,000; depreciation 460,000 / 5 = 92,000 a year
    # power 10 kW * 0.8 * 1.5 * 8760 h * $0.10 = 10,512; colocation 10 * 200 * 12 = 24,000
    # support 460,000 * 2% = 9,200; total 135,712 a year, / 8 GPUs = 16,964
    assert cost.capex_per_gpu == pytest.approx(57_500)
    assert cost.annual_per_gpu["depreciation"] == pytest.approx(11_500)
    assert cost.annual_per_gpu["financing"] == 0
    assert cost.annual_per_gpu["power"] == pytest.approx(1_314)
    assert cost.annual_per_gpu["colocation"] == pytest.approx(3_000)
    assert cost.annual_per_gpu["support"] == pytest.approx(1_150)
    assert cost.annual_total_per_gpu == pytest.approx(16_964)
    assert cost.opex_annual_per_gpu == pytest.approx(1_314 + 3_000 + 1_150)
    # 16,964 / (8760 * 0.8 = 7008 sold hours)
    assert cost.per_gpu_hour_total == pytest.approx(2.4206621, rel=1e-7)


def test_capital_recovery_factor_matches_published_table():
    # Standard capital recovery factor tables: 8% over 5 years = 0.25046,
    # 10% over 10 years = 0.16275.
    assert capital_recovery_factor(0.08, 5) == pytest.approx(0.25046, abs=5e-6)
    assert capital_recovery_factor(0.10, 10) == pytest.approx(0.16275, abs=5e-6)
    assert capital_recovery_factor(0.0, 4) == 0.25


def test_financing_is_the_annuity_minus_straight_line_depreciation():
    cost = compute(SIMPLE.replace(cost_of_capital=0.08), SERVER)
    annual_payment = 460_000 * 0.2504564545
    assert cost.annual_per_gpu["depreciation"] == pytest.approx(92_000 / 8)
    assert cost.annual_per_gpu["financing"] == pytest.approx((annual_payment - 92_000) / 8)


def test_residual_value_is_discounted_back_from_the_end_of_life():
    a = SIMPLE.replace(cost_of_capital=0.08, residual_value_fraction=0.10)
    cost = compute(a, SERVER)
    residual = 46_000
    capital = (460_000 - residual / 1.08**5) * 0.2504564545
    depreciation = (460_000 - residual) / 5
    assert cost.annual_per_gpu["depreciation"] == pytest.approx(depreciation / 8)
    assert cost.annual_per_gpu["financing"] == pytest.approx((capital - depreciation) / 8)


def test_residual_value_without_financing_is_straight_line():
    cost = compute(SIMPLE.replace(residual_value_fraction=0.25), SERVER)
    assert cost.annual_per_gpu["depreciation"] == pytest.approx(460_000 * 0.75 / 5 / 8)
    assert cost.annual_per_gpu["financing"] == 0


def test_components_sum_to_the_total():
    cost = compute(SIMPLE.replace(cost_of_capital=0.09, residual_value_fraction=0.05), SERVER)
    assert math.fsum(cost.per_gpu_hour[c] for c in COMPONENTS) == pytest.approx(
        cost.per_gpu_hour_total, rel=1e-12
    )


def test_rental_economics_by_hand():
    cost = compute(SIMPLE, SERVER)  # $2.4207 per sold GPU-hour
    e = rental_economics(SIMPLE, cost, 4.0)
    assert e.gross_margin == pytest.approx(1 - 2.4206621 / 4.0, rel=1e-6)
    # break-even: 16,964 / (8760 * 4.0)
    assert e.breakeven_utilization == pytest.approx(16_964 / (HOURS_PER_YEAR * 4.0))
    # revenue 4.0 * 7008 = 28,032 a year; opex 5,464; profit 22,568 a year = 1,880.67 a month
    assert e.payback_months == pytest.approx(57_500 / ((28_032 - 5_464) / 12))


def test_rental_below_running_costs_never_pays_back():
    cost = compute(SIMPLE, SERVER)
    e = rental_economics(SIMPLE, cost, 0.5)  # revenue 3,504 < opex 5,464
    assert e.payback_months is None
    assert e.gross_margin < 0
    assert e.breakeven_utilization > 1
