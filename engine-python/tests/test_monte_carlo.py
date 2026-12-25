import numpy as np
import pandas as pd
import pytest

from market_risk_engine.monte_carlo import simulate_changes


@pytest.fixture
def changes():
    rng = np.random.default_rng(4)
    common = rng.normal(0, 0.01, 250)
    return pd.DataFrame(
        {
            "A": common + rng.normal(0, 0.01, 250),
            "B": common + rng.normal(0, 0.005, 250),
            # escala muito menor, como a variacao diaria do juro
            "RATE": rng.normal(0, 0.0005, 250) - 0.02 * common,
        }
    )


def test_simulation_keeps_volatility_correlation_and_zero_mean(changes):
    simulated = simulate_changes(changes + 0.01)
    assert simulated.shape == (50_000, 3)
    np.testing.assert_allclose(simulated.std(), changes.std(), rtol=0.02)
    np.testing.assert_allclose(simulated.corr(), changes.corr(), atol=0.02)
    assert (simulated.mean().abs() < 0.02 * changes.std()).all()


def test_seed_repeats_and_another_seed_changes(changes):
    first = simulate_changes(changes, 1000)
    pd.testing.assert_frame_equal(first, simulate_changes(changes, 1000))
    assert not first.equals(simulate_changes(changes, 1000, seed=1))


def test_identical_still_and_many_factors(changes):
    odd = changes.assign(COPY=changes["A"], STILL=0.0)
    simulated = simulate_changes(odd, 5000)
    np.testing.assert_allclose(simulated["COPY"], simulated["A"], atol=1e-5)
    assert (simulated["STILL"] == 0).all()
    # mais fatores que dias: a matriz de covariancia nao tem posto completo
    wide = pd.DataFrame(np.random.default_rng(0).normal(0, 0.01, (120, 200)))
    assert np.isfinite(simulate_changes(wide, 1000).to_numpy()).all()


def test_missing_data_is_rejected(changes):
    changes.iloc[3, 0] = np.nan
    with pytest.raises(ValueError, match="ausentes"):
        simulate_changes(changes)
