import pytest
from treasury_equivalents import compare, load_year

from market_risk_engine.bonds import BondType

pytestmark = pytest.mark.usefixtures("no_network")


@pytest.fixture(scope="module")
def sample():
    """Um dia a cada dez do ultimo ano; scripts/validate_deposits.py compara todos."""
    return list(load_year().items())[::10]


def _differences(sample, on_curve):
    found = {BondType.LTN: [], BondType.NTN_B_PRINCIPAL: []}
    for day, market in sample:
        for bond, (value, price) in compare(day, market, on_curve).items():
            found[bond.kind].append(abs(value / price - 1))
    assert min(map(len, found.values())) > 90
    return found


def test_a_deposit_is_worth_the_bond_that_pays_the_same(sample):
    for differences in _differences(sample, on_curve=True).values():
        assert max(differences) < 3e-5


def test_a_deposit_between_two_bonds_stays_close_to_the_official_price(sample):
    found = _differences(sample, on_curve=False)
    # os titulos do IPCA sao mais longos e mais distantes entre si
    assert max(found[BondType.LTN]) < 0.007
    assert max(found[BondType.NTN_B_PRINCIPAL]) < 0.025
