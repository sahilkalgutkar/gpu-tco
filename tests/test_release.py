"""Releases: deterministic builds, and no number moves without a documented reason."""

import json

import pytest

from gputco import model as model_module
from gputco.checks import FAIL, PASS
from gputco.inputs import load
from gputco.release import build, dumps, first_difference, latest_release, replay, system_costs
from tests.conftest import INPUTS, REPO

PUBLISHED = REPO / "releases" / "2026.12.0.json"


def by_id(release):
    return {c["id"]: c for c in release["checks"]}


def next_version(inputs_copy, changes=()):
    def bump(m):
        m["version"] = "2026.12.1"
        m["changes"] = list(changes)

    inputs_copy.edit("model.yaml", bump)


@pytest.fixture
def published():
    return json.loads(PUBLISHED.read_text())


def test_build_is_deterministic():
    assert dumps(build(load(INPUTS))) == dumps(build(load(INPUTS)))


def test_published_release_matches_the_committed_inputs(published):
    # Equal up to last-bit float rounding, which differs between platforms' maths libraries.
    assert first_difference(json.loads(dumps(build(load(INPUTS)))), published) is None


def test_replaying_the_published_release_reproduces_it(published):
    for sid, cost in replay(published).items():
        assert cost == pytest.approx(system_costs(published)[sid], rel=1e-12)


def test_latest_release_ignores_the_current_and_newer_versions(tmp_path, published):
    (tmp_path / "2026.11.0.json").write_text(json.dumps({"model": {"version": "2026.11.0"}}))
    (tmp_path / "2026.12.0.json").write_text(json.dumps(published))
    assert latest_release(tmp_path, "2026.12.0")["model"]["version"] == "2026.11.0"
    assert latest_release(tmp_path, "2026.12.1")["model"]["version"] == "2026.12.0"
    assert latest_release(tmp_path, "2026.10.0") is None


def test_undocumented_input_change_fails(inputs_copy, published):
    next_version(inputs_copy)
    inputs_copy.edit("systems/hgx-b200.yaml", lambda s: s["system_power_kw"].update(value=14.0))
    checks = by_id(build(load(inputs_copy.root), published))
    assert checks["release.undocumented_change.hgx-b200.system_power_kw"]["status"] == FAIL


def test_documented_input_change_passes(inputs_copy, published):
    next_version(inputs_copy, [{"input": "hgx-b200.system_power_kw", "reason": "new datasheet"}])
    inputs_copy.edit("systems/hgx-b200.yaml", lambda s: s["system_power_kw"].update(value=14.0))
    release = build(load(inputs_copy.root), published)
    checks = by_id(release)
    assert checks["release.undocumented_change"]["status"] == PASS
    assert checks["release.replay"]["status"] == PASS
    assert release["previous"]["version"] == "2026.12.0"


def test_documented_change_that_did_not_happen_warns(inputs_copy, published):
    next_version(inputs_copy, [{"input": "global.pue", "reason": "new survey"}])
    checks = by_id(build(load(inputs_copy.root), published))
    assert checks["release.unused_change.global.pue"]["status"] == "warn"


def test_changed_rental_price_must_be_documented(inputs_copy, published):
    next_version(inputs_copy)
    inputs_copy.edit("rentals.yaml", lambda r: r["quotes"][0].update(quoted_usd_per_hour=4.29))
    checks = by_id(build(load(inputs_copy.root), published))
    assert checks["release.undocumented_change.rental.Lambda.hgx-h100"]["status"] == FAIL


def test_version_must_increase(inputs_copy, published):
    checks = by_id(build(load(inputs_copy.root), published))
    assert checks["release.version"]["status"] == FAIL


def test_code_change_that_moves_numbers_needs_a_methodology_bump(
    inputs_copy, published, monkeypatch
):
    next_version(inputs_copy)
    real = model_module.compute

    def drifted(a, h):  # a "harmless refactor" that adds 1% to power
        return real(a.replace(pue=a.pue * 1.01), h)

    monkeypatch.setattr("gputco.release.compute", drifted)
    checks = by_id(build(load(inputs_copy.root), published))
    assert checks["release.replay"]["status"] == FAIL

    inputs_copy.edit("model.yaml", lambda m: m.update(methodology_version=2))
    checks = by_id(build(load(inputs_copy.root), published))
    assert checks["release.replay"]["status"] == PASS
    assert "moves 2026.12.0" in checks["release.replay"]["message"]


def test_outputs_that_move_with_nothing_changed_fail(inputs_copy, published, monkeypatch):
    next_version(inputs_copy)
    real = model_module.compute

    def drifted(a, h):  # counts 10% fewer sold hours: every cost moves about 11%
        return real(a.replace(utilization=a.utilization * 0.9), h)

    monkeypatch.setattr("gputco.release.compute", drifted)
    checks = by_id(build(load(inputs_copy.root), published))
    assert checks["release.unexplained_move"]["status"] == FAIL
    assert "no input or methodology change" in checks["release.unexplained_move"]["message"]

    # A methodology bump is the documented way to move numbers without changing inputs.
    inputs_copy.edit("model.yaml", lambda m: m.update(methodology_version=2))
    assert "release.unexplained_move" not in by_id(build(load(inputs_copy.root), published))


def test_failed_inputs_publish_no_numbers(inputs_copy):
    inputs_copy.edit("global.yaml", lambda g: g["pue"].update(value=15.4))
    release = build(load(inputs_copy.root))
    assert release["results"] is None
    assert any(c["status"] == FAIL for c in release["checks"])
