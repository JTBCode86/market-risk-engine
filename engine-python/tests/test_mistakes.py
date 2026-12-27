from pathlib import Path

import pytest
from mistakes import MISTAKES

import market_risk_engine

PACKAGE = Path(market_risk_engine.__file__).parent


@pytest.mark.parametrize("mistake", MISTAKES, ids=lambda m: m.name)
def test_the_mistake_still_applies_to_the_code(mistake):
    # se o trecho mudou, atualize tests/mistakes.py e rode scripts/prove_reference.py
    text = (PACKAGE / mistake.file).read_text(encoding="utf-8")
    assert text.count(mistake.right) == 1
    compile(text.replace(mistake.right, mistake.wrong), mistake.file, "exec")
