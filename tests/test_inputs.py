import pytest

from gputco.inputs import GLOBAL_FIELDS, InputError, load
from tests.conftest import INPUTS


def test_committed_inputs_load():
    inputs = load(INPUTS)
    assert set(inputs.globals) == set(GLOBAL_FIELDS)
    assert list(inputs.systems) == ["hgx-h100", "hgx-b200", "gb200-nvl72", "gb300-nvl72"]
    assert inputs.rentals and inputs.benchmarks


def test_derived_inputs_match_their_observations():
    g = load(INPUTS).globals
    # Mean of the 12 EIA months, cents to dollars; SOFR + spread, percent to fraction.
    assert g["electricity_usd_per_kwh"].derived_value() == pytest.approx(0.0894833, rel=1e-6)
    assert g["cost_of_capital"].derived_value() == pytest.approx(0.0853)


def test_rental_quotes_convert_to_per_gpu():
    quotes = {(q.provider, q.system): q for q in load(INPUTS).rentals}
    assert quotes["CoreWeave", "hgx-b200"].usd_per_gpu_hour == pytest.approx(14.38)
    assert quotes["CoreWeave", "gb200-nvl72"].usd_per_gpu_hour == pytest.approx(13.77)
    assert quotes["Lambda", "hgx-h100"].usd_per_gpu_hour == 4.59


def test_misspelt_input_is_rejected(inputs_copy):
    inputs_copy.edit("global.yaml", lambda g: g.update(electricty_usd_per_kwh=g.pop("pue")))
    with pytest.raises(InputError, match="unknown key"):
        load(inputs_copy.root)


def test_missing_input_is_rejected(inputs_copy):
    inputs_copy.edit("global.yaml", lambda g: g.pop("pue"))
    with pytest.raises(InputError, match="missing input"):
        load(inputs_copy.root)


def test_unknown_confidence_is_rejected(inputs_copy):
    inputs_copy.edit("global.yaml", lambda g: g["pue"].update(confidence="vibes"))
    with pytest.raises(InputError, match="confidence"):
        load(inputs_copy.root)


def test_yes_is_not_a_number(inputs_copy):
    inputs_copy.edit("global.yaml", lambda g: g["pue"].update(value=True))
    with pytest.raises(InputError, match="expected a number"):
        load(inputs_copy.root)


def test_bad_date_is_rejected(inputs_copy):
    inputs_copy.edit("global.yaml", lambda g: g["pue"]["sources"][0].update(accessed="last week"))
    with pytest.raises(InputError, match="expected a date"):
        load(inputs_copy.root)


def test_system_id_must_match_file_name(inputs_copy):
    inputs_copy.edit("systems/hgx-b200.yaml", lambda s: s.update(id="b200"))
    with pytest.raises(InputError, match="does not match the file name"):
        load(inputs_copy.root)
