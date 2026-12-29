"""Backtest de rentabilidad con cuotas de varias casas (football-data.co.uk). No usa la base de datos.

Repite la regla del motor con la cuota previa al partido: probabilidad de Pinnacle sin margen contra la
mejor cuota del mercado, con y sin confirmación del consenso. Mide CLV justo (cierre de Pinnacle) y
rendimiento apostando lo mismo a cada selección. Es manual: córrelo antes de cambiar un corte.

Uso:  python engine/backtest_prices.py [--first 12 --last 25] [--leagues E0,SP1,I1,D1,F1,E1]
Ojo: supone tomar siempre la MEJOR cuota entre decenas de casas; con una sola casa casi nunca hay ventaja.
"""
from __future__ import annotations

import argparse
import csv
import io
import math
import os
import sys
from concurrent.futures import ThreadPoolExecutor
from statistics import mean, pstdev

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from load_history import BASE, fetch, num  # noqa: E402
from signals import config as C  # noqa: E402
from signals.core import MARKET_SELECTIONS, remove_vig, selection_won  # noqa: E402

# mercado -> sufijos y columnas (previa de Pinnacle, cierre de Pinnacle, máxima, promedio)
MARKETS = {
    "1x2": (("H", "D", "A"), (("PS",), ("PSC",), ("Max", "BbMx"), ("Avg", "BbAv"))),
    "ou_2_5": ((">2.5", "<2.5"), (("P",), ("PC",), ("Max",), ("Avg",))),
}
MAX_ODDS = 3.5


def _odds(row: dict, prefixes, suffixes) -> list[float] | None:
    for pre in prefixes:
        v = [num(row.get(pre + s)) for s in suffixes]
        if all(x and x > 1 for x in v):
            return v
    return None


def selections(text: str):
    """Una fila por selección: mercado, EV con Pinnacle, EV prudente, cuota, CLV justo y ganancia."""
    for r in csv.DictReader(io.StringIO(text.lstrip("\ufeff"))):
        hg, ag = num(r.get("FTHG")), num(r.get("FTAG"))
        if hg is None or ag is None:
            continue
        for market, (suffixes, cols) in MARKETS.items():
            quotes = [_odds(r, pre, suffixes) for pre in cols]
            if not all(quotes):
                continue
            sels = MARKET_SELECTIONS[market]
            pre, close, best, avg = (dict(zip(sels, q)) for q in quotes)
            p, pc, pa = (remove_vig(q, C.VIG_METHOD) for q in (pre, close, avg))
            for s in sels:
                o = best[s]
                yield {"market": market, "odds": o, "ev": p[s] * o - 1, "cautious": min(p[s], pa[s]) * o - 1,
                       "clv": pc[s] * o - 1, "pnl": o - 1 if selection_won(market, s, int(hg), int(ag)) else -1.0}


def line(name: str, rows: list[dict]) -> str:
    if len(rows) < 2:
        return f"  {name:38} n={len(rows)}"
    ci = lambda k: 1.96 * pstdev(r[k] for r in rows) / math.sqrt(len(rows))  # noqa: E731
    return (f"  {name:38} n={len(rows):6}  CLV {mean(r['clv'] for r in rows):+.2%} ± {ci('clv'):.2%}"
            f"  rendimiento {mean(r['pnl'] for r in rows):+.2%} ± {ci('pnl'):.2%}")


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--first", type=int, default=12, help="primera temporada (12 = 2012/13)")
    ap.add_argument("--last", type=int, default=25)
    ap.add_argument("--leagues", default="E0,SP1,I1,D1,F1,E1")
    a = ap.parse_args()
    urls = [f"{BASE}/mmz4281/{y:02d}{y + 1:02d}/{lg}.csv" for lg in a.leagues.split(",") for y in range(a.first, a.last + 1)]
    with ThreadPoolExecutor(5) as ex:
        rows = [s for text in ex.map(fetch, urls) for s in selections(text)]
    for market in MARKETS:
        m = [r for r in rows if r["market"] == market]
        ok = [r for r in m if r["odds"] <= MAX_ODDS]
        print(f"{market}: {len(m) // len(MARKET_SELECTIONS[market])} partidos")
        print(line("todas las selecciones", m))
        print(line("Pinnacle >= 3 %", [r for r in ok if r["ev"] >= 0.03]))
        print(line("Pinnacle >= 2 % y consenso confirma", [r for r in ok if r["ev"] >= 0.02 and r["cautious"] >= C.MIN_MARKET_EV]))
        print(line("Pinnacle >= 2 %, no confirma", [r for r in ok if r["ev"] >= 0.02 and r["cautious"] < C.MIN_MARKET_EV]))
    return 0


if __name__ == "__main__":
    sys.exit(main())
