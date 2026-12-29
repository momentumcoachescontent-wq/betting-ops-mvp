"""Motor de señales: lee cuotas de Neon, calcula probabilidades, EV, riesgo y stake,
y escribe model_predictions. También llena cuotas de cierre/CLV y liquida apuestas.

Uso:  DATABASE_URL=postgres://... python engine/calculate_signals.py [--dry-run]
"""
from __future__ import annotations

import argparse
import logging
import os
import sys
from collections import defaultdict
from datetime import datetime, timezone
from statistics import mean

import psycopg2
import psycopg2.extras

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from signals import config as C  # noqa: E402
from signals.core import (  # noqa: E402
    MARKET_SELECTIONS, RiskInputs, ensemble, expected_value, fair_clv, kelly_fraction,
    remove_vig, risk_level, settle,
)
from signals import poisson  # noqa: E402
from signals.db import database_url, describe  # noqa: E402

log = logging.getLogger("engine")

SQL_LATEST_ODDS = """
SELECT DISTINCT ON (o.match_id, o.bookmaker, o.market_type, o.selection)
       o.match_id, o.bookmaker, o.market_type, o.selection, o.odds_decimal::float AS odds,
       o.is_sharp, m.league, m.home_team, m.away_team, m.commence_time
FROM odds_snapshots o
JOIN matches m USING (match_id)
WHERE m.commence_time > NOW()
  AND m.commence_time < NOW() + make_interval(days => %(days)s)
  AND o.captured_at > NOW() - make_interval(hours => %(hours)s)
ORDER BY o.match_id, o.bookmaker, o.market_type, o.selection, o.captured_at DESC
"""

SQL_EXTERNAL = """
SELECT DISTINCT ON (match_id, source_name, market_type, selection)
       match_id, source_name, market_type, selection, implied_prob::float AS p
FROM external_signals
WHERE match_id = ANY(%(ids)s) AND source_name NOT IN ('pinnacle_no_vig', 'own_model')
ORDER BY match_id, source_name, market_type, selection, captured_at DESC
"""

SQL_UPSERT = """
INSERT INTO model_predictions (match_id, market_type, selection, prob_historical, prob_external,
    prob_final, best_bookmaker, best_odds, expected_value, risk_level, kelly_stake_pct,
    risk_reasons, n_books, calculated_at)
VALUES (%(match_id)s, %(market_type)s, %(selection)s, %(prob_historical)s, %(prob_external)s,
    %(prob_final)s, %(best_bookmaker)s, %(best_odds)s, %(expected_value)s, %(risk_level)s,
    %(kelly_stake_pct)s, %(risk_reasons)s, %(n_books)s, NOW())
ON CONFLICT (match_id, market_type, selection) DO UPDATE SET
    prob_historical = EXCLUDED.prob_historical, prob_external = EXCLUDED.prob_external,
    prob_final = EXCLUDED.prob_final, best_bookmaker = EXCLUDED.best_bookmaker,
    best_odds = EXCLUDED.best_odds, expected_value = EXCLUDED.expected_value,
    risk_level = EXCLUDED.risk_level, kelly_stake_pct = EXCLUDED.kelly_stake_pct,
    risk_reasons = EXCLUDED.risk_reasons, n_books = EXCLUDED.n_books, calculated_at = NOW()
"""

# Cuota de cierre: última cuota de la misma casa antes del inicio; si no hay, la del sharp.
SQL_FILL_CLOSING = """
WITH pending AS (
    SELECT b.bet_id, b.match_id, b.market_type, b.selection, b.bookmaker, b.odds_taken, m.commence_time
    FROM bets b JOIN matches m USING (match_id)
    WHERE b.closing_odds IS NULL AND m.commence_time <= NOW()
), closing AS (
    SELECT p.bet_id, p.odds_taken,
        COALESCE(
          (SELECT o.odds_decimal FROM odds_snapshots o
            WHERE o.match_id = p.match_id AND o.market_type = p.market_type
              AND o.selection = p.selection AND o.bookmaker = p.bookmaker
              AND o.captured_at <= p.commence_time
            ORDER BY o.captured_at DESC LIMIT 1),
          (SELECT o.odds_decimal FROM odds_snapshots o
            WHERE o.match_id = p.match_id AND o.market_type = p.market_type
              AND o.selection = p.selection AND o.is_sharp
              AND o.captured_at <= p.commence_time
            ORDER BY o.captured_at DESC LIMIT 1)) AS close_odds
    FROM pending p
)
UPDATE bets b SET closing_odds = c.close_odds
FROM closing c WHERE b.bet_id = c.bet_id AND c.close_odds IS NOT NULL
RETURNING b.bet_id
"""

# Mercado completo de la casa sharp en su última captura antes del inicio, para el CLV sin margen.
SQL_CLOSING_MARKET = """
SELECT b.bet_id, b.market_type, b.selection AS bet_selection, b.odds_taken::float AS odds_taken,
       b.clv::float AS clv, o.selection, o.odds_decimal::float AS odds
FROM bets b JOIN matches m USING (match_id)
LEFT JOIN LATERAL (
    SELECT s.bookmaker, s.captured_at FROM odds_snapshots s
    WHERE s.match_id = b.match_id AND s.market_type = b.market_type
      AND (s.is_sharp OR s.bookmaker = ANY(%(sharp)s))
      AND s.captured_at <= m.commence_time
      AND s.captured_at > m.commence_time - make_interval(hours => %(hours)s)
    ORDER BY s.captured_at DESC LIMIT 1) t ON TRUE
LEFT JOIN odds_snapshots o ON o.match_id = b.match_id AND o.market_type = b.market_type
     AND o.bookmaker = t.bookmaker AND o.captured_at = t.captured_at
WHERE m.commence_time <= NOW()
"""

SQL_TO_SETTLE = """
SELECT b.bet_id, b.market_type, b.selection, b.odds_taken::float AS odds, b.stake_mxn::float AS stake,
       m.home_score, m.away_score, m.status
FROM bets b JOIN matches m USING (match_id)
WHERE b.status = 'pending' AND m.status IN ('finished', 'postponed')
"""


def load_own_model(cur, leagues: set[str]):
    """Ajusta un Poisson por liga con historical_matches. Devuelve {league: (ratings, alias)}."""
    cur.execute("SELECT alias, canonical FROM team_aliases")
    alias = {a: c for a, c in cur.fetchall()}
    models = {}
    today = datetime.now(timezone.utc).date()
    for league in leagues:
        cur.execute(
            """SELECT match_date, home_team, away_team, home_goals, away_goals FROM historical_matches
               WHERE league = %s AND match_date > CURRENT_DATE - INTERVAL '3 years'""", (league,))
        rows = [poisson.Result(d, alias.get(h, h), alias.get(a, a), hg, ag) for d, h, a, hg, ag in cur.fetchall()]
        try:
            models[league] = poisson.fit(rows, today, C.HALF_LIFE_DAYS)
            log.info("modelo propio %s: %d partidos, %d equipos", league, len(rows), len(models[league].attack))
        except ValueError as e:
            log.warning("sin modelo propio para %s: %s", league, e)
    return models, alias


def fair_clv_updates(rows) -> list[tuple]:
    """[(clv, bet_id)] de las apuestas cuyo CLV guardado no coincide con el CLV sin margen.

    Sin un cierre sharp completo y reciente el CLV queda vacío: mejor sin dato que con uno engañoso.
    """
    bets, markets = {}, defaultdict(dict)
    for r in rows:
        bets[r["bet_id"]] = r
        if r["selection"]:
            markets[r["bet_id"]][r["selection"]] = r["odds"]
    out = []
    for bet_id, b in bets.items():
        mk = markets[bet_id]
        complete = all(s in mk for s in MARKET_SELECTIONS[b["market_type"]])
        new = round(fair_clv(b["odds_taken"], mk, b["bet_selection"], C.VIG_METHOD), 4) if complete else None
        if new != b["clv"]:
            out.append((new, bet_id))
    return out


def is_sharp(book: str, flag: bool) -> bool:
    return flag or book in C.SHARP_BOOKS


def build_predictions(odds_rows, external_rows, models, alias, now):
    by_mm = defaultdict(lambda: defaultdict(dict))   # (match, market) -> book -> sel -> odds
    meta, sharp_books = {}, set()
    for r in odds_rows:
        by_mm[(r["match_id"], r["market_type"])][r["bookmaker"]][r["selection"]] = r["odds"]
        meta[r["match_id"]] = r
        if is_sharp(r["bookmaker"], r["is_sharp"]):
            sharp_books.add(r["bookmaker"])

    ext = defaultdict(list)                           # (match, market, sel) -> [p]
    for r in external_rows:
        ext[(r["match_id"], r["market_type"], r["selection"])].append(r["p"])

    predictions, sharp_signals, unmatched = [], [], set()
    for (match_id, market), books in by_mm.items():
        sels = MARKET_SELECTIONS.get(market)
        if not sels:
            continue
        complete = {b: o for b, o in books.items() if all(s in o for s in sels)}
        sharp = next((b for b in complete if b in sharp_books), None)
        p_sharp = remove_vig({s: complete[sharp][s] for s in sels}, C.VIG_METHOD) if sharp else None
        if p_sharp:
            sharp_signals += [(match_id, "pinnacle_no_vig", market, s, round(p_sharp[s], 4)) for s in sels]

        soft = {b: o for b, o in complete.items() if b not in sharp_books
                and b not in C.EXCLUDE_BOOKS and (not C.BET_BOOKS or b in C.BET_BOOKS)}
        consensus = None
        if soft:
            nv = [remove_vig({s: o[s] for s in sels}, C.VIG_METHOD) for o in soft.values()]
            consensus = {s: mean(x[s] for x in nv) for s in sels}

        m = meta[match_id]
        own = None
        if m["league"] in models:
            own = poisson.predict(models[m["league"]], alias.get(m["home_team"], m["home_team"]),
                                  alias.get(m["away_team"], m["away_team"]), min_matches=C.MIN_TEAM_MATCHES)
            if own is None:
                unmatched.add(f'{m["league"]}: {m["home_team"]} / {m["away_team"]}')
        hours = (m["commence_time"] - now).total_seconds() / 3600

        for s in sels:
            cand = [(o[s], b) for b, o in soft.items()]
            if not cand:
                continue
            best_odds, best_book = max(cand)
            ext_p = mean(ext[(match_id, market, s)]) if ext[(match_id, market, s)] else None
            # Sin Pinnacle, el consenso sin margen de las demás casas ocupa el lugar del mercado:
            # nunca dejamos que el modelo propio decida solo.
            market_p = p_sharp[s] if p_sharp else (consensus[s] if consensus else None)
            comps = {"own": own[market][s] if own else None, "sharp": market_p, "external": ext_p}
            w_own = C.W_OWN if market == "1x2" else C.W_OWN_OU
            p_final = ensemble(comps, {"own": w_own, "sharp": C.W_SHARP, "external": C.W_EXTERNAL})
            ev = expected_value(p_final, best_odds)
            ref = p_sharp[s] if p_sharp else p_final
            # Lectura prudente: la menor entre Pinnacle y el consenso. Decide si el mercado confirma
            # la ventaja y cuánto apostar; prob_final sigue siendo la mejor estimación.
            cautious = min(market_p, consensus[s])
            level, reasons = risk_level(RiskInputs(
                ev=ev, odds=best_odds, n_books=len(complete),
                divergence=abs(ref - consensus[s]) if consensus else 0.0,
                hours_to_kickoff=hours, has_own_model=own is not None,
                own_divergence=abs(own[market][s] - market_p) if own and market_p else 0.0,
                own_applies=w_own > 0, longshot_odds=C.LONGSHOT_ODDS,
                market_ev=expected_value(cautious, best_odds), min_market_ev=C.MIN_MARKET_EV))
            # El portal lee esta cuota para la «cuota mínima» de casas que no están en la API.
            reasons.append(f"cuota mínima según el mercado: {(1 + C.MIN_MARKET_EV) / cautious:.3f}")
            if p_sharp is None:
                reasons.append("sin cuota sharp (Pinnacle): se usa el consenso de casas")
                level = "HIGH"
            predictions.append({
                "match_id": match_id, "market_type": market, "selection": s,
                "prob_historical": round(own[market][s], 4) if own else None,
                "prob_external": round(p_sharp[s], 4) if p_sharp else (round(ext_p, 4) if ext_p else None),
                "prob_final": round(p_final, 4), "best_bookmaker": best_book, "best_odds": best_odds,
                "expected_value": round(ev, 4), "risk_level": level,
                # Riesgo alto: no se sugiere stake (se puede simular, pero el motor no lo recomienda)
                "kelly_stake_pct": 0.0 if level == "HIGH" else
                    round(kelly_fraction(min(p_final, cautious), best_odds, C.KELLY_FRACTION, C.KELLY_CAP), 4),
                "risk_reasons": reasons, "n_books": len(complete),
            })
    return predictions, sharp_signals, unmatched


def run(dry_run: bool = False) -> int:
    url = database_url()
    log.info("DATABASE_URL: %s", describe(url))
    if not url or not url.startswith("postgres"):
        log.error("DATABASE_URL vacía o con formato inválido: debe empezar con postgresql://")
        return 2
    now = datetime.now(timezone.utc)
    with psycopg2.connect(url) as conn, conn.cursor(cursor_factory=psycopg2.extras.RealDictCursor) as cur:
        cur.execute(SQL_LATEST_ODDS, {"days": int(C.LOOKAHEAD_DAYS), "hours": int(C.ODDS_MAX_AGE_HOURS)})
        odds_rows = cur.fetchall()
        ids = list({r["match_id"] for r in odds_rows})
        log.info("cuotas vigentes: %d filas, %d partidos", len(odds_rows), len(ids))
        cur.execute(SQL_EXTERNAL, {"ids": ids})
        external_rows = cur.fetchall()

        with conn.cursor() as plain:
            models, alias = load_own_model(plain, {r["league"] for r in odds_rows})

        preds, sharp_signals, unmatched = build_predictions(odds_rows, external_rows, models, alias, now)
        for u in sorted(unmatched):
            log.warning("equipo sin histórico (agrega un alias en team_aliases): %s", u)
        plus_ev = [p for p in preds if p["expected_value"] > 0]
        log.info("predicciones: %d, con EV>0: %d", len(preds), len(plus_ev))
        for p in sorted(plus_ev, key=lambda x: -x["expected_value"])[:10]:
            log.info("  %s %s/%s @%.2f (%s) EV %+.1f%% %s stake %.2f%%", p["match_id"], p["market_type"],
                     p["selection"], p["best_odds"], p["best_bookmaker"], p["expected_value"] * 100,
                     p["risk_level"], p["kelly_stake_pct"] * 100)

        if dry_run:
            conn.rollback()
            log.info("dry-run: no se escribió nada")
            return 0

        psycopg2.extras.execute_batch(cur, SQL_UPSERT, preds)
        psycopg2.extras.execute_batch(cur,
            "INSERT INTO external_signals (match_id, source_name, market_type, selection, implied_prob) "
            "VALUES (%s, %s, %s, %s, %s)", sharp_signals)

        cur.execute(SQL_FILL_CLOSING)
        log.info("cuotas de cierre llenadas: %d", len(cur.fetchall()))
        cur.execute(SQL_CLOSING_MARKET, {"sharp": C.SHARP_BOOKS, "hours": int(C.CLOSING_MAX_AGE_HOURS)})
        updates = fair_clv_updates(cur.fetchall())
        psycopg2.extras.execute_batch(cur, "UPDATE bets SET clv = %s WHERE bet_id = %s", updates)
        log.info("CLV sin margen actualizados: %d", len(updates))

        cur.execute(SQL_TO_SETTLE)
        settled = 0
        for b in cur.fetchall():
            if b["status"] == "postponed":
                status, pnl = "void", 0.0
            elif b["home_score"] is None or b["away_score"] is None:
                continue
            else:
                status, pnl = settle(b["market_type"], b["selection"], b["odds"], b["stake"],
                                     b["home_score"], b["away_score"])
            cur.execute("UPDATE bets SET status = %s, pnl_mxn = %s WHERE bet_id = %s", (status, pnl, b["bet_id"]))
            settled += 1
        log.info("apuestas liquidadas: %d", settled)
    return 0


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    ap = argparse.ArgumentParser()
    ap.add_argument("--dry-run", action="store_true", help="calcula pero no escribe")
    sys.exit(run(ap.parse_args().dry_run))
