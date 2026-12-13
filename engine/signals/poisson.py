"""Modelo propio (fase 4): Poisson con fuerzas de ataque/defensa y decaimiento temporal.

No usa la base de datos: recibe una lista de partidos ya jugados y devuelve
probabilidades para 1X2 y Over/Under 2.5.
"""
from __future__ import annotations

import math
from dataclasses import dataclass
from datetime import date
from typing import Iterable, Optional


@dataclass(frozen=True)
class Result:
    match_date: date
    home: str
    away: str
    home_goals: int
    away_goals: int


@dataclass
class TeamRatings:
    attack: dict[str, float]
    defense: dict[str, float]
    home_avg: float              # goles promedio del local en la liga
    away_avg: float              # goles promedio del visitante
    n_matches: dict[str, float]  # peso efectivo de partidos por equipo


def fit(results: Iterable[Result], as_of: date, half_life_days: float = 180.0, iterations: int = 30) -> TeamRatings:
    """Ajuste iterativo (tipo Maher) ponderando más los partidos recientes."""
    rows = [r for r in results if r.match_date < as_of]
    if len(rows) < 20:
        raise ValueError("se necesitan al menos 20 partidos para ajustar el modelo")

    lam = math.log(2) / half_life_days
    w = [math.exp(-lam * (as_of - r.match_date).days) for r in rows]
    tw = sum(w)
    home_avg = sum(wi * r.home_goals for wi, r in zip(w, rows)) / tw
    away_avg = sum(wi * r.away_goals for wi, r in zip(w, rows)) / tw

    teams = {r.home for r in rows} | {r.away for r in rows}
    att = {t: 1.0 for t in teams}
    dfn = {t: 1.0 for t in teams}
    n = {t: 0.0 for t in teams}
    for wi, r in zip(w, rows):
        n[r.home] += wi
        n[r.away] += wi

    for _ in range(iterations):
        scored = {t: 0.0 for t in teams}
        exp_scored = {t: 0.0 for t in teams}
        conceded = {t: 0.0 for t in teams}
        exp_conceded = {t: 0.0 for t in teams}
        for wi, r in zip(w, rows):
            scored[r.home] += wi * r.home_goals
            exp_scored[r.home] += wi * home_avg * dfn[r.away]
            scored[r.away] += wi * r.away_goals
            exp_scored[r.away] += wi * away_avg * dfn[r.home]
            conceded[r.home] += wi * r.away_goals
            exp_conceded[r.home] += wi * away_avg * att[r.away]
            conceded[r.away] += wi * r.home_goals
            exp_conceded[r.away] += wi * home_avg * att[r.home]
        att = {t: (scored[t] + 1.0) / (exp_scored[t] + 1.0) for t in teams}   # +1: suavizado hacia 1
        dfn = {t: (conceded[t] + 1.0) / (exp_conceded[t] + 1.0) for t in teams}
        ma = sum(att.values()) / len(att)
        md = sum(dfn.values()) / len(dfn)
        att = {t: v / ma for t, v in att.items()}
        dfn = {t: v / md for t, v in dfn.items()}

    return TeamRatings(att, dfn, home_avg, away_avg, n)


def _pmf(k: int, mu: float) -> float:
    return math.exp(-mu) * mu ** k / math.factorial(k)


def predict(r: TeamRatings, home: str, away: str, max_goals: int = 10, min_matches: float = 0.0) -> Optional[dict[str, dict[str, float]]]:
    """Probabilidades {'1x2': {...}, 'ou_2_5': {...}} o None si falta algún equipo."""
    if home not in r.attack or away not in r.attack:
        return None
    if r.n_matches[home] < min_matches or r.n_matches[away] < min_matches:
        return None  # muy pocos partidos (p. ej. equipo recién ascendido): no confiable
    mu_h = r.home_avg * r.attack[home] * r.defense[away]
    mu_a = r.away_avg * r.attack[away] * r.defense[home]
    ph = [_pmf(k, mu_h) for k in range(max_goals + 1)]
    pa = [_pmf(k, mu_a) for k in range(max_goals + 1)]

    p_home = p_draw = p_away = p_under = 0.0
    for i, a in enumerate(ph):
        for j, b in enumerate(pa):
            p = a * b
            if i > j:
                p_home += p
            elif i == j:
                p_draw += p
            else:
                p_away += p
            if i + j <= 2:
                p_under += p
    total = p_home + p_draw + p_away
    return {
        "1x2": {"home": p_home / total, "draw": p_draw / total, "away": p_away / total},
        "ou_2_5": {"under": p_under / total, "over": 1.0 - p_under / total},
        "_lambda": {"home": mu_h, "away": mu_a},
    }
