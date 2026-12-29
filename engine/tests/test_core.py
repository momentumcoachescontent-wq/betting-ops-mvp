import math
from datetime import date, timedelta
import pytest
from signals.core import (RiskInputs, clv, ensemble, expected_value, fair_clv, kelly_fraction, overround,
                          remove_vig, risk_level, selection_won, settle)
from signals import poisson
from load_history import parse_date, seasons


def test_remove_vig_sums_to_one_both_methods():
    odds = {"home": 2.10, "draw": 3.40, "away": 3.60}
    assert overround(odds.values()) > 1
    for m in ("power", "multiplicative"):
        p = remove_vig(odds, m)
        assert math.isclose(sum(p.values()), 1.0, abs_tol=1e-9)
        assert p["home"] > p["draw"] > p["away"]


def test_power_method_shifts_margin_to_longshot():
    odds = {"fav": 1.25, "dog": 4.20}
    mult, power = remove_vig(odds, "multiplicative"), remove_vig(odds, "power")
    assert power["fav"] > mult["fav"]


def test_remove_vig_rejects_bad_odds():
    with pytest.raises(ValueError):
        remove_vig({"a": 1.0, "b": 2.0})


def test_ensemble_renormalizes_missing():
    w = {"own": 0.5, "sharp": 0.3, "external": 0.2}
    assert ensemble({"own": None, "sharp": 0.5, "external": None}, w) == 0.5
    assert math.isclose(ensemble({"own": 0.6, "sharp": 0.5, "external": None}, w), (0.3 + 0.15) / 0.8)


def test_ev_and_kelly():
    assert math.isclose(expected_value(0.5, 2.2), 0.1)
    assert kelly_fraction(0.4, 2.0) == 0.0
    assert math.isclose(kelly_fraction(0.55, 2.0, fraction=0.25, cap=1), 0.025)
    assert kelly_fraction(0.9, 3.0) == 0.02  # tope


def test_risk_levels():
    low, _ = risk_level(RiskInputs(ev=0.03, odds=1.9, n_books=8, divergence=0.01, hours_to_kickoff=10, has_own_model=True))
    high, why = risk_level(RiskInputs(ev=0.25, odds=5.0, n_books=2, divergence=0.1, hours_to_kickoff=100))
    assert low == "LOW" and high == "HIGH" and len(why) >= 4


def test_settlement_and_clv():
    assert selection_won("1x2", "draw", 1, 1)
    assert selection_won("ou_2_5", "over", 2, 1)
    assert selection_won("ou_2_5", "under", 1, 1)
    assert settle("1x2", "home", 2.0, 100, 2, 0) == ("won", 100.0)
    assert settle("1x2", "home", 2.0, 100, 0, 0) == ("lost", -100.0)
    assert math.isclose(clv(2.10, 2.00), 0.05)


def test_poisson_strong_team_favoured():
    d0 = date(2026, 1, 1)
    res = []
    for i in range(30):
        res.append(poisson.Result(d0 + timedelta(days=i), "Fuerte", "Débil", 3, 0))
        res.append(poisson.Result(d0 + timedelta(days=i), "Débil", "Fuerte", 0, 2))
        res.append(poisson.Result(d0 + timedelta(days=i), "Medio", "Débil", 1, 1))
    r = poisson.fit(res, d0 + timedelta(days=40))
    p = poisson.predict(r, "Fuerte", "Débil")
    assert p["1x2"]["home"] > 0.7
    assert math.isclose(sum(p["1x2"].values()), 1.0)
    assert poisson.predict(r, "Fuerte", "Inexistente") is None


def test_history_helpers():
    assert seasons(3, date(2026, 12, 13)) == ["2627", "2526", "2425"]
    assert seasons(1, date(2026, 3, 1)) == ["2526"]
    assert parse_date("09/08/25") == date(2025, 8, 9)


def test_database_url_formats(monkeypatch):
    from signals.db import database_url, describe
    u = "postgresql://u:p@ep-x.neon.tech/neondb?sslmode=require"
    for raw in (u, f"psql '{u}'", f'DATABASE_URL="{u}"', f"  {u}\n"):
        monkeypatch.setenv("DATABASE_URL", raw)
        assert database_url() == u
    assert "p@" not in describe(u) and "ep-x.neon.tech" in describe(u)


def test_own_model_divergence_is_high_risk():
    lvl, why = risk_level(RiskInputs(ev=0.03, odds=1.9, n_books=8, divergence=0.01,
                                     hours_to_kickoff=10, has_own_model=True, own_divergence=0.12))
    assert lvl == "MEDIUM" or lvl == "HIGH"
    assert any("convergen" in w for w in why)


def test_fair_clv_removes_the_margin():
    closing = {"over": 1.90, "under": 1.90}          # justo = 2.00
    assert math.isclose(clv(1.95, 1.90), 0.0263, abs_tol=1e-3)
    assert math.isclose(fair_clv(1.95, closing, "over"), -0.025, abs_tol=1e-9)


def test_market_must_confirm_the_edge():
    base = dict(ev=0.04, odds=1.9, n_books=8, divergence=0.01, hours_to_kickoff=10, has_own_model=True)
    no, why = risk_level(RiskInputs(**base, market_ev=0.004))
    yes, _ = risk_level(RiskInputs(**base, market_ev=0.012))
    assert no == "HIGH" and any("no confirma" in w for w in why)
    assert yes == "LOW"
    # sin ventaja no hay nada que confirmar
    _, why = risk_level(RiskInputs(**{**base, "ev": -0.02}, market_ev=-0.03))
    assert not any("no confirma" in w for w in why)


def test_longshot_is_high_risk():
    lvl, reasons = risk_level(RiskInputs(ev=0.04, odds=7.0, n_books=8, divergence=0.01,
                                         hours_to_kickoff=10, has_own_model=True))
    assert lvl == "HIGH" and any("sorpresa" in r for r in reasons)


def test_own_model_ignored_where_it_does_not_apply():
    base = dict(ev=0.03, odds=1.9, n_books=8, divergence=0.01, hours_to_kickoff=10)
    lvl, reasons = risk_level(RiskInputs(**base, has_own_model=True, own_divergence=0.12, own_applies=False))
    assert lvl == "LOW" and not any("modelo propio" in r for r in reasons)


def test_backtest_walk_forward_and_report():
    import random
    from datetime import date, timedelta
    from backtest import report, walk_forward
    random.seed(1)
    teams = [f"T{i}" for i in range(8)]
    rows, d = [], date(2024, 1, 1)
    for k in range(400):
        h, a = random.sample(teams, 2)
        rows.append(dict(league="L", match_date=d + timedelta(days=k), home_team=h, away_team=a,
                         home_goals=random.randint(0, 3), away_goals=random.randint(0, 2),
                         psc_home=2.2, psc_draw=3.3, psc_away=3.4))
    preds = walk_forward(rows)
    r = report(preds)
    assert r["n"] == r["n_market"] > 100
    assert set(r["1x2"]) >= {0.0, 0.1, 1.0} and r["ou_own"] > 0 and r["ou_base"] > 0
