"""Carga resultados históricos de football-data.co.uk a historical_matches.

Uso:  DATABASE_URL=postgres://... python engine/load_history.py [--seasons 3]
Idempotente: ON CONFLICT DO NOTHING.
"""
from __future__ import annotations

import argparse
import csv
import io
import logging
import os
import sys
import urllib.request
from datetime import date, datetime

import psycopg2
import psycopg2.extras

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from signals.db import database_url, describe  # noqa: E402

log = logging.getLogger("history")
BASE = "https://www.football-data.co.uk"
# liga -> código de archivo "principal" (una temporada por archivo)
MAIN = {"Premier League": "E0", "LaLiga": "SP1"}
# liga -> archivo de "nuevas ligas" (todas las temporadas en uno)
EXTRA = {"Liga MX": "MEX"}


def seasons(n: int, today: date | None = None) -> list[str]:
    """Últimas n temporadas en formato football-data ('2627', '2526', ...)."""
    today = today or date.today()
    start = today.year if today.month >= 7 else today.year - 1
    return [f"{(start - i) % 100:02d}{(start - i + 1) % 100:02d}" for i in range(n)]


def parse_date(s: str) -> date:
    for fmt in ("%d/%m/%Y", "%d/%m/%y"):
        try:
            return datetime.strptime(s.strip(), fmt).date()
        except ValueError:
            pass
    raise ValueError(f"fecha no reconocida: {s}")


def num(v):
    try:
        return float(v) if v not in (None, "") else None
    except ValueError:
        return None


def parse_main(text: str, league: str, season: str):
    for r in csv.DictReader(io.StringIO(text.lstrip("﻿"))):
        if not r.get("HomeTeam") or r.get("FTHG") in (None, ""):
            continue
        yield (league, season, parse_date(r["Date"]), r["HomeTeam"].strip(), r["AwayTeam"].strip(),
               int(float(r["FTHG"])), int(float(r["FTAG"])),
               num(r.get("PSCH") or r.get("PSH")), num(r.get("PSCD") or r.get("PSD")),
               num(r.get("PSCA") or r.get("PSA")))


def parse_extra(text: str, league: str, min_season_year: int):
    for r in csv.DictReader(io.StringIO(text.lstrip("﻿"))):
        if not r.get("Home") or r.get("HG") in (None, ""):
            continue
        season = r.get("Season", "").strip()
        try:
            if int(season.split("/")[0]) < min_season_year:
                continue
        except ValueError:
            continue
        yield (league, season, parse_date(r["Date"]), r["Home"].strip(), r["Away"].strip(),
               int(float(r["HG"])), int(float(r["AG"])),
               num(r.get("PSCH")), num(r.get("PSCD")), num(r.get("PSCA")))


def fetch(url: str) -> str:
    req = urllib.request.Request(url, headers={"User-Agent": "betting-ops-mvp/1.0"})
    with urllib.request.urlopen(req, timeout=60) as resp:
        return resp.read().decode("utf-8", errors="replace")


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--seasons", type=int, default=3)
    args = ap.parse_args()
    url = database_url()
    log.info("DATABASE_URL: %s", describe(url))
    if not url or not url.startswith("postgres"):
        log.error("DATABASE_URL vacía o con formato inválido: debe empezar con postgresql://")
        return 2

    rows = []
    ss = seasons(args.seasons)
    for league, code in MAIN.items():
        for s in ss:
            try:
                rows += list(parse_main(fetch(f"{BASE}/mmz4281/{s}/{code}.csv"), league, s))
            except Exception as e:  # temporada aún sin archivo, etc.
                log.warning("%s %s: %s", league, s, e)
    min_year = 2000 + int(ss[-1][:2])
    for league, code in EXTRA.items():
        try:
            rows += list(parse_extra(fetch(f"{BASE}/new/{code}.csv"), league, min_year))
        except Exception as e:
            log.warning("%s: %s", league, e)

    log.info("filas leídas: %d", len(rows))
    with psycopg2.connect(url) as conn, conn.cursor() as cur:
        inserted = psycopg2.extras.execute_values(cur, """
            INSERT INTO historical_matches (league, season, match_date, home_team, away_team,
                home_goals, away_goals, psc_home, psc_draw, psc_away)
            VALUES %s ON CONFLICT (league, match_date, home_team, away_team) DO NOTHING
            RETURNING 1""", rows, page_size=500, fetch=True)
        log.info("insertadas: %d (las demás ya existían)", len(inserted))
        cur.execute("SELECT league, COUNT(*), MIN(match_date), MAX(match_date) FROM historical_matches GROUP BY 1 ORDER BY 1")
        for league, n, d0, d1 in cur.fetchall():
            log.info("  %s: %d partidos (%s a %s)", league, n, d0, d1)
    return 0


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    sys.exit(main())
