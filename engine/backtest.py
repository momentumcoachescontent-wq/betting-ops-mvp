"""Backtest del modelo propio con los partidos históricos (walk-forward, sin ver el futuro).

Para cada partido ajusta el Poisson solo con lo jugado antes de esa semana y compara con
la cuota de cierre de Pinnacle (sin margen). Responde: ¿cuánto peso merece el modelo propio
en 1X2 y en goles? Corre cada lunes después de cargar los históricos.

Uso:  DATABASE_URL=postgres://... python engine/backtest.py
"""
from __future__ import annotations

import logging
import math
import os
import sys
from collections import defaultdict
from datetime import date, timedelta

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from signals import config as C  # noqa: E402
from signals import poisson  # noqa: E402
from signals.core import remove_vig  # noqa: E402

log = logging.getLogger("backtest")
WEIGHTS = (0.0, 0.05, 0.10, 0.15, 0.20, 0.30)


def _outcome(hg: int, ag: int) -> str:
    return "home" if hg > ag else "away" if ag > hg else "draw"


def walk_forward(rows: list[dict], half_life: float = 180.0, warmup_days: int = 150) -> list[dict]:
    """rows: league, match_date, home_team, away_team, home_goals, away_goals, psc_home/draw/away."""
    by_league: dict[str, list[dict]] = defaultdict(list)
    for r in rows:
        by_league[r["league"]].append(r)
    out = []
    for rs in by_league.values():
        rs.sort(key=lambda r: r["match_date"])
        start = rs[0]["match_date"] + timedelta(days=warmup_days)
        model, week = None, None
        for r in rs:
            if r["match_date"] < start:
                continue
            wk = r["match_date"] - timedelta(days=r["match_date"].weekday())
            if wk != week:
                past = [poisson.Result(x["match_date"], x["home_team"], x["away_team"], x["home_goals"], x["away_goals"])
                        for x in rs if x["match_date"] < wk and (wk - x["match_date"]).days < 3 * 365]
                model, week = poisson.fit(past, wk, half_life), wk
            p = poisson.predict(model, r["home_team"], r["away_team"], min_matches=C.MIN_TEAM_MATCHES)
            if not p:
                continue
            o = {"own": p["1x2"], "own_over": p["ou_2_5"]["over"], "result": _outcome(r["home_goals"], r["away_goals"]),
                 "over": r["home_goals"] + r["away_goals"] > 2.5}
            if r.get("psc_home") and r.get("psc_draw") and r.get("psc_away"):
                o["market"] = remove_vig({"home": float(r["psc_home"]), "draw": float(r["psc_draw"]),
                                          "away": float(r["psc_away"])}, "power")
            out.append(o)
    return out


def _logloss(probs: list[float]) -> float:
    return -sum(math.log(max(p, 1e-9)) for p in probs) / len(probs)


def report(preds: list[dict]) -> dict:
    """Log-loss (menor = mejor) del mercado, del modelo propio y de cada mezcla."""
    with_mkt = [o for o in preds if "market" in o]
    res = {"n": len(preds), "n_market": len(with_mkt)}
    if with_mkt:
        res["1x2"] = {w: _logloss([(1 - w) * o["market"][o["result"]] + w * o["own"][o["result"]] for o in with_mkt])
                      for w in WEIGHTS + (1.0,)}
    base = sum(o["over"] for o in preds) / len(preds)
    res["ou_own"] = _logloss([o["own_over"] if o["over"] else 1 - o["own_over"] for o in preds])
    res["ou_base"] = _logloss([base if o["over"] else 1 - base for o in preds])
    return res


def main() -> int:
    import psycopg2
    import psycopg2.extras
    from signals.db import database_url
    with psycopg2.connect(database_url()) as conn, conn.cursor(cursor_factory=psycopg2.extras.RealDictCursor) as cur:
        cur.execute("""SELECT league, match_date, home_team, away_team, home_goals, away_goals,
                              psc_home::float, psc_draw::float, psc_away::float FROM historical_matches""")
        rows = cur.fetchall()
    r = report(walk_forward(rows))
    log.info("partidos evaluados: %d (con cierre de Pinnacle: %d)", r["n"], r["n_market"])
    if "1x2" in r:
        best = min(r["1x2"], key=r["1x2"].get)
        for w, ll in r["1x2"].items():
            log.info("  1X2 peso propio %3.0f %%: log-loss %.4f%s", w * 100, ll, "  <- mejor" if w == best else "")
        log.info("  W_OWN actual: %.0f %%", C.W_OWN * 100)
    log.info("  Goles: propio %.4f vs tasa base %.4f (%s)", r["ou_own"], r["ou_base"],
             "el modelo aporta" if r["ou_own"] < r["ou_base"] else "el modelo NO aporta: W_OWN_OU debe ser 0")
    return 0


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    sys.exit(main())
