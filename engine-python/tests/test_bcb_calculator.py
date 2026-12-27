import pytest
from bcb_cases import load_cases
from frozen_market import frozen_sources

pytestmark = pytest.mark.usefixtures("no_network")


@pytest.fixture(scope="module")
def indexes(tmp_path_factory):
    return frozen_sources(tmp_path_factory.mktemp("market")).indexes


# o IPCA dos testes e ficticio: os casos dele so rodam em scripts/validate_deposits.py
@pytest.mark.parametrize("case", [c for c in load_cases() if c.index != "IPCA"], ids=str)
def test_deposits_accrue_like_the_central_bank_calculator(indexes, case):
    assert abs(case.difference(indexes)) < case.tolerance
