"""Parámetros del motor. Todos se pueden cambiar con variables de entorno
(en GitHub: Settings > Secrets and variables > Actions > Variables)."""
import os


def _f(name: str, default: float) -> float:
    return float(os.environ.get(name, default))


def _list(name: str, default: str) -> list[str]:
    return [x.strip() for x in os.environ.get(name, default).split(",") if x.strip()]


SHARP_BOOKS = _list("SHARP_BOOKS", "pinnacle")
# Casas donde Neto puede apostar. Vacío = todas las que no son sharp.
BET_BOOKS = _list("BET_BOOKS", "")
# Exchanges (cobran comisión y no operan en México): nunca cuentan como "mejor cuota".
EXCLUDE_BOOKS = _list("EXCLUDE_BOOKS", "betfair_ex_eu,betfair_ex_uk,betfair_ex_au,matchbook,smarkets")
VIG_METHOD = os.environ.get("VIG_METHOD", "power")

# Pesos del ensemble (se reparten si falta un componente).
# El modelo propio empieza con poco peso: un Poisson simple aún no está calibrado contra
# Pinnacle. Súbelo solo cuando el backtest/CLV demuestre que aporta.
W_OWN = _f("W_OWN", 0.15)
W_SHARP = _f("W_SHARP", 0.65)
W_EXTERNAL = _f("W_EXTERNAL", 0.2)

KELLY_FRACTION = _f("KELLY_FRACTION", 0.25)   # 1/4 Kelly
KELLY_CAP = _f("KELLY_CAP", 0.02)             # máx. 2 % del bankroll = 2 unidades
LOOKAHEAD_DAYS = _f("LOOKAHEAD_DAYS", 7)
ODDS_MAX_AGE_HOURS = _f("ODDS_MAX_AGE_HOURS", 24)
HALF_LIFE_DAYS = _f("HALF_LIFE_DAYS", 180)
MIN_TEAM_MATCHES = _f("MIN_TEAM_MATCHES", 12)   # partidos (ponderados) mínimos por equipo
