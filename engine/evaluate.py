"""Autoevaluación: repite las reglas actuales del motor sobre las cuotas que ya guardamos.

Por cada captura de cuotas de partidos ya jugados vuelve a calcular las señales, con el modelo propio
ajustado solo con lo anterior a esa semana, y mide cada selección una vez (la primera vez que aparece):
  - CLV justo: cuota tomada x probabilidad de Pinnacle al cierre (sin margen) - 1. Converge mucho antes
    que las ganancias, por eso es la medida para decidir ajustes.
  - Rendimiento: apostando lo mismo a cada una.

Uso:  DATABASE_URL=postgres://... python engine/evaluate.py [--days 120]
Solo lee la base. Corre cada lunes; el resumen queda en la página de la corrida de GitHub Actions.
"""
from __future__ import annotations

import argparse
import logging
import math
import os
import sys
from collections import defaultdict
from datetime import timedelta
from statistics import mean, stdev

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from calculate_signals import build_predictions, is_sharp  # noqa: E402
from signals import config as C  # noqa: E402
from signals import poisson  # noqa: E402
from signals.core import MARKET_SELECTIONS, fair_clv, selection_won  # noqa: E402

log = logging.getLogger("evaluate")
MIN_EDGE, MAX_ODDS = 0.02, 3.5   # los mismos cortes de «Recomendada» en web/app.js
MIN_MATCHES = 100                # con menos partidos el reporte no sugiere cambiar nada

SQL_SNAPSHOTS = """
SELECT o.match_id, o.bookmaker, o.market_type, o.selection, o.odds_decimal::float AS odds, o.is_sharp,
       o.captured_at, m.league, m.home_team, m.away_team, m.commence_time, m.home_score, m.away_score
FROM odds_snapshots o JOIN matches m USING (match_id)
WHERE m.home_score IS NOT NULL AND m.away_score IS NOT NULL AND o.captured_at <= m.commence_time
  AND m.commence_time > NOW() - make_interval(days => %(days)s)
"""


def closing_markets(rows) -> dict:
    """{(partido, mercado): (hora, {selección: cuota})} con la última captura sharp completa y reciente."""
    by = defaultdict(dict)
    for r in rows:
        if is_sharp(r["bookmaker"], r["is_sharp"]) and \
                r["commence_time"] - r["captured_at"] <= timedelta(hours=C.CLOSING_MAX_AGE_HOURS):
            by[(r["match_id"], r["market_type"], r["captured_at"], r["bookmaker"])][r["selection"]] = r["odds"]
    out = {}
    for (mid, market, t, _), odds in by.items():
        if all(s in odds for s in MARKET_SELECTIONS.get(market, ("?",))):
            if (mid, market) not in out or t > out[(mid, market)][0]:
                out[(mid, market)] = (t, odds)
    return out


def replay(rows, history: dict[str, list], alias: dict[str, str]) -> list[dict]:
    """Primera señal con ventaja de cada selección, según las reglas actuales, con su resultado."""
    closing = closing_markets(rows)
    by_capture = defaultdict(list)
    for r in rows:
        by_capture[r["captured_at"]].append(r)
    info = {r["match_id"]: r for r in rows}
    seen, models, week = {}, {}, None
    for t in sorted(by_capture):
        wk = t.date() - timedelta(days=t.weekday())
        if wk != week:
            models, week = {}, wk
            for league, res in history.items():
                try:
                    models[league] = poisson.fit([x for x in res if (wk - x.match_date).days < 3 * 365],
                                                 wk, C.HALF_LIFE_DAYS)
                except ValueError:
                    pass
        preds, _, _ = build_predictions(by_capture[t], [], models, alias, t)
        for p in preds:
            key = (p["match_id"], p["market_type"], p["selection"])
            close = closing.get(key[:2])
            if p["expected_value"] < MIN_EDGE or p["best_odds"] > MAX_ODDS or not close or t >= close[0]:
                continue
            group = "rejected" if p["risk_level"] == "HIGH" else "recommended"
            if (group, key) in seen:
                continue
            m = info[key[0]]
            won = selection_won(key[1], key[2], m["home_score"], m["away_score"])
            seen[(group, key)] = {
                "group": group, "match_id": key[0], "market": key[1], "odds": p["best_odds"],
                "ev": p["expected_value"], "unconfirmed": any("no confirma" in x for x in p["risk_reasons"]),
                "clv": fair_clv(p["best_odds"], close[1], key[2], C.VIG_METHOD),
                "pnl": p["best_odds"] - 1 if won else -1.0, "won": won}
    return list(seen.values())


def summarize(picks: list[dict]) -> dict:
    """Promedios con margen de 95 %; los picks de un mismo partido cuentan como una observación."""
    if not picks:
        return {"n": 0, "matches": 0}
    by_match = defaultdict(list)
    for p in picks:
        by_match[p["match_id"]].append(p["clv"])
    v = [mean(x) for x in by_match.values()]
    return {"n": len(picks), "matches": len(v), "hit": mean(p["won"] for p in picks),
            "ev": mean(p["ev"] for p in picks), "clv": mean(v),
            "clv_ci": 1.96 * stdev(v) / math.sqrt(len(v)) if len(v) > 1 else None,
            "roi": mean(p["pnl"] for p in picks)}


def report(picks: list[dict]) -> str:
    rec = [p for p in picks if p["group"] == "recommended"]
    rej = [p for p in picks if p["group"] == "rejected"]
    groups = [("Recomendadas", rec),
              ("· cuota menor a 2.20", [p for p in rec if p["odds"] < 2.2]),
              ("· cuota 2.20 a 3.50", [p for p in rec if p["odds"] >= 2.2]),
              ("Descartadas: el mercado no confirma", [p for p in rej if p["unconfirmed"]]),
              ("Descartadas por otro riesgo", [p for p in rej if not p["unconfirmed"]])]
    out = ["## Autoevaluación del motor", "",
           "| Grupo | Selecciones | Partidos | Acierto | Ventaja anunciada | CLV justo (± 95 %) | Rendimiento |",
           "|---|---|---|---|---|---|---|"]
    for name, g in groups:
        s = summarize(g)
        if not s["n"]:
            out.append(f"| {name} | 0 | 0 | — | — | — | — |")
            continue
        ci = f" ± {s['clv_ci']:.1%}" if s["clv_ci"] is not None else ""
        out.append(f"| {name} | {s['n']} | {s['matches']} | {s['hit']:.0%} | {s['ev']:+.1%} | "
                   f"{s['clv']:+.1%}{ci} | {s['roi']:+.1%} |")
    s = summarize(rec)
    if s["matches"] < MIN_MATCHES:
        note = f"Muestra chica ({s['matches']} partidos con recomendación, meta {MIN_MATCHES}): no cambies parámetros todavía."
    elif s["clv"] - s["clv_ci"] > 0:
        note = "Las recomendadas le ganan al cierre con claridad: la ventaja se sostiene."
    elif s["clv"] + s["clv_ci"] < 0:
        note = "Las recomendadas pierden contra el cierre: deja de apostar y revisa los cortes."
    else:
        note = "No se distingue de cero: no subas el tamaño de las apuestas."
    return "\n".join(out + ["", note, ""])


def main() -> int:
    import psycopg2
    import psycopg2.extras
    from signals.db import database_url
    ap = argparse.ArgumentParser()
    ap.add_argument("--days", type=int, default=120)
    args = ap.parse_args()
    with psycopg2.connect(database_url()) as conn, conn.cursor(cursor_factory=psycopg2.extras.RealDictCursor) as cur:
        cur.execute(SQL_SNAPSHOTS, {"days": args.days})
        rows = cur.fetchall()
        cur.execute("SELECT alias, canonical FROM team_aliases")
        alias = {r["alias"]: r["canonical"] for r in cur.fetchall()}
        cur.execute("SELECT league, match_date, home_team, away_team, home_goals, away_goals FROM historical_matches")
        history = defaultdict(list)
        for r in cur.fetchall():
            history[r["league"]].append(poisson.Result(
                r["match_date"], alias.get(r["home_team"], r["home_team"]),
                alias.get(r["away_team"], r["away_team"]), r["home_goals"], r["away_goals"]))
    text = report(replay(rows, history, alias))
    log.info("\n%s", text)
    if os.environ.get("GITHUB_STEP_SUMMARY"):
        with open(os.environ["GITHUB_STEP_SUMMARY"], "a", encoding="utf-8") as f:
            f.write(text + "\n")
    return 0


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    sys.exit(main())
