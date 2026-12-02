import json
import shutil

from gputco.cli import main
from tests.conftest import INPUTS, REPO

RELEASES = REPO / "releases"


def run(*args):
    return main(["--no-color", "--inputs", str(INPUTS), "--releases", str(RELEASES), *args])


def test_show_and_check(capsys):
    assert run("show") == 0
    out = capsys.readouterr().out
    assert "HGX B200 8-GPU server" in out and "Lambda hgx-b200" in out
    assert run("check", "--strict") == 0


def test_sensitivity(capsys):
    assert run("sensitivity", "gb300-nvl72") == 0
    out = capsys.readouterr().out
    # Values print in the units people use, not as raw floats.
    assert "4 yr → 6 yr" in out
    assert "8.29¢/kWh → 9.77¢/kWh" in out
    assert "$5.00M → $6.50M" in out
    assert run("sensitivity", "nope") == 2


def test_vectors_are_deterministic_and_cover_every_system(tmp_path, capsys):
    out = tmp_path / "vectors.json"
    assert run("vectors", "--out", str(out)) == 0
    first = out.read_text()
    assert run("vectors", "--out", str(out), "--check") == 0
    doc = json.loads(first)
    assert doc["count"] == len(doc["cases"]) == 300 + 4
    # The release's own systems come first, at the published assumptions.
    assert [c["hardware"]["gpus_per_system"] for c in doc["cases"][:4]] == [8, 8, 72, 72]
    assert any(c["assumptions"]["cost_of_capital"] == 0 for c in doc["cases"])

    assert run("vectors", "--out", str(out)) == 0
    assert out.read_text() == first

    out.write_text(first.replace('"seed":2026', '"seed":1'))
    assert run("vectors", "--out", str(out), "--check") == 1
    assert "out of date" in capsys.readouterr().out


def test_up_to_date_checks_allow_last_bit_rounding_only(tmp_path, capsys):
    # Linux and macOS round exp/log1p/expm1 differently in the last bit, so a file made on
    # one must check clean on the other. A difference anyone could act on must still fail.
    out = tmp_path / "vectors.json"
    assert run("vectors", "--out", str(out)) == 0
    doc = json.loads(out.read_text())

    def check_with(factor):
        changed = json.loads(json.dumps(doc))
        changed["cases"][6]["cost"]["per_gpu_hour_total"] *= factor
        out.write_text(json.dumps(changed))
        return run("vectors", "--out", str(out), "--check")

    assert check_with(1 + 2e-14) == 0  # the largest platform difference seen
    assert check_with(1 + 1e-9) == 1
    assert "$.cases[6].cost.per_gpu_hour_total" in capsys.readouterr().out


def test_committed_vectors_match_the_inputs(capsys):
    committed = REPO / "dashboard" / "data" / "parity-vectors.json"
    assert run("vectors", "--out", str(committed), "--check") == 0


def test_sources_lists_urls(capsys):
    assert run("sources") == 0
    assert "https://www.eia.gov/" in capsys.readouterr().out


def test_build_writes_and_checks(tmp_path, capsys):
    out = tmp_path / "release.json"
    assert run("build", "--out", str(out)) == 0
    assert json.loads(out.read_text())["model"]["version"] == "2026.12.0"
    assert run("build", "--out", str(out), "--check") == 0
    out.write_text("{}")
    assert run("build", "--out", str(out), "--check") == 1


def test_build_refuses_to_write_when_checks_fail(inputs_copy, tmp_path, capsys):
    inputs_copy.edit("global.yaml", lambda g: g["pue"].update(value=15.4))
    out = tmp_path / "release.json"
    code = main(["--no-color", "--inputs", str(inputs_copy.root), "build", "--out", str(out)])
    assert code == 1 and not out.exists()
    assert "input.bounds.global.pue" in capsys.readouterr().out


def test_release_is_idempotent_and_refuses_to_overwrite(inputs_copy, tmp_path, capsys):
    releases = tmp_path / "releases"
    shutil.copytree(RELEASES, releases)
    argv = ["--no-color", "--inputs", str(inputs_copy.root), "--releases", str(releases)]
    assert main([*argv, "release"]) == 0  # same inputs, same bytes: nothing to do

    inputs_copy.edit("global.yaml", lambda g: g["utilization"].update(value=0.8))
    inputs_copy.edit(
        "model.yaml",
        lambda m: m.update(changes=[{"input": "global.utilization", "reason": "test"}]),
    )
    assert main([*argv, "release"]) == 1
    assert "bump the version" in capsys.readouterr().out


def test_unloadable_inputs_report_instead_of_crashing(inputs_copy, capsys):
    inputs_copy.edit("global.yaml", lambda g: g.pop("pue"))
    assert main(["--no-color", "--inputs", str(inputs_copy.root), "check"]) == 1
    assert "missing input" in capsys.readouterr().out
