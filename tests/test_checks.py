"""Each check catches the mistake it exists for, seeded into a copy of the real inputs."""

import datetime as dt

from gputco.checks import FAIL, PASS, WARN, apply_acknowledgements, run_checks
from gputco.inputs import load
from tests.conftest import INPUTS


def statuses(root) -> dict[str, str]:
    inputs = load(root)
    return {f.id: f.status for f in apply_acknowledgements(inputs, run_checks(inputs))}


def test_the_committed_inputs_pass():
    findings = apply_acknowledgements(load(INPUTS), run_checks(load(INPUTS)))
    assert not [f for f in findings if f.status == FAIL]
    assert not [f for f in findings if f.status == WARN and not f.acknowledged]


def test_electricity_entered_in_cents_fails_bounds(inputs_copy):
    def cents(g):
        g["electricity_usd_per_kwh"].update(value=8.948333, derive={"op": "mean", "scale": 1})
        g["electricity_usd_per_kwh"]["range"] = [8.29, 9.77]

    inputs_copy.edit("global.yaml", cents)
    assert statuses(inputs_copy.root)["input.bounds.global.electricity_usd_per_kwh"] == FAIL


def test_wrong_unit_fails(inputs_copy):
    inputs_copy.edit("global.yaml", lambda g: g["electricity_usd_per_kwh"].update(unit="USD/MWh"))
    assert statuses(inputs_copy.root)["input.units.global.electricity_usd_per_kwh"] == FAIL


def test_gpu_count_typo_shows_up_as_implausible_price_per_gpu(inputs_copy):
    inputs_copy.edit("systems/hgx-b200.yaml", lambda s: s["gpus_per_system"].update(value=80))
    found = statuses(inputs_copy.root)
    assert found["input.bounds.hgx-b200.system_price_usd"] == FAIL
    assert found["input.bounds.hgx-b200.system_power_kw"] == FAIL


def test_impossible_gpu_counts_fail(inputs_copy):
    for bad in (720, 7.5, 0):
        inputs_copy.edit(
            "systems/gb200-nvl72.yaml", lambda s, b=bad: s["gpus_per_system"].update(value=b)
        )
        inputs = load(inputs_copy.root)
        found = {f.id: f for f in run_checks(inputs)}
        finding = found["input.bounds.gb200-nvl72.gpus_per_system"]
        assert finding.status == FAIL, bad
        assert "expected a whole number from 1 to 576" in finding.message


def test_editing_observations_without_the_value_fails(inputs_copy):
    def new_month(g):
        g["electricity_usd_per_kwh"]["observations"][-1]["value"] = 12.0

    inputs_copy.edit("global.yaml", new_month)
    assert statuses(inputs_copy.root)["input.derivations.global.electricity_usd_per_kwh"] == FAIL


def test_value_outside_its_own_range_fails(inputs_copy):
    inputs_copy.edit("systems/hgx-b200.yaml", lambda s: s["system_price_usd"].update(value=500000))
    assert statuses(inputs_copy.root)["input.ranges.hgx-b200.system_price_usd"] == FAIL


def test_quoted_value_without_a_url_fails(inputs_copy):
    inputs_copy.edit("global.yaml", lambda g: g["pue"]["sources"][0].pop("url"))
    assert statuses(inputs_copy.root)["input.sources.global.pue"] == FAIL


def test_assumption_without_a_reason_fails(inputs_copy):
    inputs_copy.edit("global.yaml", lambda g: g["utilization"]["sources"][0].pop("note"))
    assert statuses(inputs_copy.root)["input.sources.global.utilization"] == FAIL


def test_old_source_warns_and_future_source_fails(inputs_copy):
    def dates(g):
        g["pue"]["sources"][0]["accessed"] = dt.date(2026, 1, 5)
        g["colo_usd_per_kw_month"]["sources"][0]["accessed"] = dt.date(2027, 1, 1)

    inputs_copy.edit("global.yaml", dates)
    found = statuses(inputs_copy.root)
    assert found["input.staleness.global.pue"] == WARN
    assert found["input.staleness.global.colo_usd_per_kw_month"] == FAIL


def test_instance_price_read_as_per_gpu_fails_bounds(inputs_copy):
    def per_gpu(r):
        r["quotes"][3]["quoted_per"] = "gpu"  # CoreWeave B200: $115.04 is per 8-GPU instance

    inputs_copy.edit("rentals.yaml", per_gpu)
    assert statuses(inputs_copy.root)["rental.bounds.CoreWeave.hgx-b200"] == FAIL


def test_quote_for_an_unknown_system_fails(inputs_copy):
    inputs_copy.edit("rentals.yaml", lambda r: r["quotes"][0].update(system="hgx-h1000"))
    assert statuses(inputs_copy.root)["rental.references.Lambda.hgx-h1000"] == FAIL


def test_provider_spread_warns_and_acknowledgement_is_recorded(inputs_copy):
    inputs = load(INPUTS)
    findings = {f.id: f for f in apply_acknowledgements(inputs, run_checks(inputs))}
    spread = findings["rental.spread.hgx-h100"]
    assert spread.status == WARN
    assert "CoreWeave" in spread.acknowledged


def test_acknowledgement_that_matches_nothing_warns(inputs_copy):
    def extra(m):
        m["acknowledged"].append({"check": "rental.spread.gb300-nvl72", "reason": "old"})

    inputs_copy.edit("model.yaml", extra)
    found = statuses(inputs_copy.root)
    assert found["release.unused_acknowledgement.rental.spread.gb300-nvl72"] == WARN


def test_benchmark_disagreement_warns_and_says_how_much_financing_explains(inputs_copy):
    inputs_copy.edit("benchmarks.yaml", lambda b: b["benchmarks"][0].update(tolerance=0.05))
    inputs = load(inputs_copy.root)
    finding = {f.id: f for f in run_checks(inputs)}["benchmark.datagravity-gb300"]
    assert finding.status == WARN
    assert "Without financing" in finding.message


def test_output_checks_pass_on_the_committed_inputs():
    found = statuses(INPUTS)
    for family in ("output.sum", "output.positive", "output.bounds", "output.monotonic"):
        assert found[family] == PASS


def test_failed_inputs_skip_output_checks(inputs_copy):
    inputs_copy.edit("global.yaml", lambda g: g["pue"].update(value=15.4))
    found = statuses(inputs_copy.root)
    assert found["input.bounds.global.pue"] == FAIL
    assert not any(k.startswith("output.") for k in found)
