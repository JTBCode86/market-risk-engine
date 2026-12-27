import copy

import pytest
import reference

pytestmark = pytest.mark.usefixtures("no_network")
UPDATE = "Se a mudanca e esperada, rode `python scripts/update_reference.py` e explique no PR."


@pytest.mark.parametrize("name", reference.PORTFOLIOS)
def test_the_results_are_the_expected_ones(name, tmp_path):
    expected, actual = reference.load(name), reference.calculate(name, tmp_path)
    if reference.compare(expected, actual):
        pytest.fail(f"{reference.describe(name, expected, actual)}\n{UPDATE}", pytrace=False)


def test_the_saved_file_gives_back_the_same_result(tmp_path, monkeypatch):
    expected = reference.load("demo")
    monkeypatch.setattr(reference, "EXPECTED", tmp_path)
    reference.save("demo", expected)
    assert reference.load("demo") == expected


def test_a_changed_number_is_described():
    expected = reference.load("demo")
    actual = copy.deepcopy(expected)
    final = expected["wealth"]["final"]
    actual["wealth"]["final"] = final * (1 + 1e-6)
    (difference,) = reference.compare(expected, actual)
    assert (difference.path, difference.before) == ("wealth.final", final)
    text = reference.describe("demo", expected, actual)
    assert "valores diferentes: 1 (wealth 1)" in text
    assert "Patrimonio final: " in text


def test_a_position_that_left_is_told_apart_from_a_changed_number():
    expected = reference.load("demo")
    actual = copy.deepcopy(expected)
    (gone, *actual["var"]["fixed_income"]) = expected["var"]["fixed_income"]
    text = reference.describe("demo", expected, actual)
    assert f"Destes, 0 entraram no resultado e {len(gone)} sairam." in text
    assert f"var.fixed_income[{gone['ticker']}].dv01: " in text
    assert text.count("-> (nao existe)") == len(gone)


def test_rounding_is_not_a_difference():
    expected = {"var": {"amount": 1000.0, "zero": 0.0}}
    assert not reference.compare(expected, {"var": {"amount": 1000.0 + 1e-6, "zero": 1e-13}})


@pytest.mark.parametrize(
    ("before", "after", "paths"),
    [
        # um dia a menos nao vira diferenca nos seguintes
        (
            [{"day": "a", "pnl": 1.0}, {"day": "b", "pnl": 2.0}],
            [{"day": "b", "pnl": 2.0}],
            ["daily[a].day", "daily[a].pnl"],
        ),
        ([{"day": "a"}, {"day": "b"}], [{"day": "b"}, {"day": "a"}], ["ordem das listas"]),
        ([], [1.0], ["daily", "daily[0]"]),
        ([None], [0.0], ["daily[0]"]),
        ([1], [True], ["daily[0]"]),
    ],
)
def test_structure_changes_are_differences(before, after, paths):
    differences = reference.compare({"daily": before}, {"daily": after})
    assert [item.path for item in differences] == paths


def test_every_main_number_exists():
    for name in reference.PORTFOLIOS:
        assert set(reference._MAIN.values()) <= reference.flatten(reference.load(name)).keys()
