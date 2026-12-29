from datetime import datetime, timedelta, timezone
from calculate_signals import build_predictions, fair_clv_updates


def test_build_predictions_flags_value_vs_pinnacle():
    now = datetime(2026, 12, 13, tzinfo=timezone.utc)
    ko = now + timedelta(hours=20)
    base = {"match_id": "m1", "league": "LaLiga", "home_team": "A", "away_team": "B", "commence_time": ko}
    rows = []
    books = {"pinnacle": (2.00, 3.50, 4.00), "bet365": (2.25, 3.30, 3.60),
             "betano": (2.05, 3.40, 3.70), "codere": (2.0, 3.3, 3.8), "matchbook": (2.6, 3.9, 4.5)}
    for b, (h, d, a) in books.items():
        for s, o in (("home", h), ("draw", d), ("away", a)):
            rows.append({**base, "bookmaker": b, "market_type": "1x2", "selection": s, "odds": o,
                         "is_sharp": b == "pinnacle"})
    preds, sharp, _ = build_predictions(rows, [], {}, {}, now)
    home = next(p for p in preds if p["selection"] == "home")
    assert home["best_bookmaker"] == "bet365" and home["best_odds"] == 2.25
    assert home["expected_value"] > 0.05 and home["kelly_stake_pct"] > 0
    assert len(sharp) == 3
    assert all(p["best_bookmaker"] not in ("pinnacle", "matchbook") for p in preds)


NOW = datetime(2026, 12, 13, tzinfo=timezone.utc)


def _rows(books, hours=20, now=NOW, **extra):
    base = {"match_id": "m1", "league": "LaLiga", "home_team": "A", "away_team": "B",
            "commence_time": now + timedelta(hours=hours), **extra}
    return [{**base, "bookmaker": b, "market_type": "1x2", "selection": s, "odds": o, "is_sharp": b == "pinnacle"}
            for b, odds in books.items() for s, o in zip(("home", "draw", "away"), odds)]


def test_edge_seen_only_by_own_model_is_not_recommended(monkeypatch):
    import calculate_signals as cs
    books = {"pinnacle": (2.00, 3.50, 4.00), "a": (2.02, 3.40, 3.70), "b": (2.0, 3.4, 3.7),
             "c": (1.98, 3.4, 3.8), "d": (2.0, 3.3, 3.8)}
    monkeypatch.setattr(cs.poisson, "predict", lambda *a, **k: {
        "1x2": {"home": 0.75, "draw": 0.15, "away": 0.10}, "ou_2_5": {"over": 0.5, "under": 0.5}})
    monkeypatch.setattr(cs.C, "W_OWN", 0.10)
    preds, _, _ = build_predictions(_rows(books), [], {"LaLiga": object()}, {}, NOW)
    home = next(p for p in preds if p["selection"] == "home")
    assert home["expected_value"] > 0.02
    assert home["risk_level"] == "HIGH" and home["kelly_stake_pct"] == 0
    assert any("no confirma" in r for r in home["risk_reasons"])


def test_fair_clv_updates_needs_full_recent_close():
    bet = {"market_type": "ou_2_5", "bet_selection": "over", "odds_taken": 2.10, "clv": 0.10}
    rows = [{**bet, "bet_id": 1, "selection": "over", "odds": 1.90}, {**bet, "bet_id": 1, "selection": "under", "odds": 1.90},
            {**bet, "bet_id": 2, "selection": "over", "odds": 1.90},      # mercado incompleto
            {**bet, "bet_id": 3, "selection": None, "odds": None},        # sin cierre reciente
            {**bet, "bet_id": 4, "clv": None, "selection": None, "odds": None}]
    assert dict((i, v) for v, i in fair_clv_updates(rows)) == {1: 0.05, 2: None, 3: None}


def test_replay_scores_each_pick_once_against_the_close():
    from evaluate import replay, report
    early = {"pinnacle": (2.00, 3.50, 4.00), "a": (2.15, 3.40, 3.70), "b": (2.00, 3.4, 3.8),
             "c": (2.00, 3.4, 3.8), "d": (2.00, 3.4, 3.8)}
    close = {"pinnacle": (1.80, 3.70, 4.60)}
    score = {"home_score": 2, "away_score": 0}
    ko = NOW + timedelta(hours=30)
    rows = []
    for h in (0, 8):
        rows += [{**r, "commence_time": ko, "captured_at": NOW + timedelta(hours=h)} for r in _rows(early, **score)]
    rows += [{**r, "commence_time": ko, "captured_at": NOW + timedelta(hours=27)} for r in _rows(close, **score)]
    picks = [p for p in replay(rows, {}, {}) if p["group"] == "recommended"]
    assert len(picks) == 1 and picks[0]["won"] and picks[0]["clv"] > 0.10
    assert "Muestra chica" in report(picks)


def test_price_backtest_reads_both_markets():
    from backtest_prices import selections
    text = ("FTHG,FTAG,PSH,PSD,PSA,PSCH,PSCD,PSCA,MaxH,MaxD,MaxA,AvgH,AvgD,AvgA,"
            "P>2.5,P<2.5,PC>2.5,PC<2.5,Max>2.5,Max<2.5,Avg>2.5,Avg<2.5\n"
            "2,0,2.0,3.5,4.0,1.8,3.7,4.6,2.2,3.6,4.1,2.0,3.4,3.8,1.9,1.9,1.9,1.9,2.1,1.9,1.9,1.9\n")
    rows = list(selections(text))
    assert len(rows) == 5
    home, over = rows[0], rows[3]
    assert home["pnl"] == 2.2 - 1 and home["ev"] > 0.05 and home["cautious"] < home["ev"] and home["clv"] > home["ev"]
    assert over["pnl"] == -1.0 and abs(over["ev"] - 0.05) < 1e-9


def test_minimum_price_includes_the_consensus():
    books = {"pinnacle": (2.00, 3.50, 4.00), **{b: (2.20, 3.10, 3.30) for b in "abcd"}}
    preds, _, _ = build_predictions(_rows(books), [], {}, {}, NOW)
    home = next(p for p in preds if p["selection"] == "home")
    price = next(float(r.split(": ")[1]) for r in home["risk_reasons"] if r.startswith("cuota mínima según"))
    assert home["risk_level"] == "HIGH" and price > home["best_odds"]
