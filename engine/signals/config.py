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
# El modelo propio (Poisson) NO entra en la probabilidad: empeora a Pinnacle. Backtest 29-dic-2026 con 27 mil
# partidos de 6 ligas (2012-2026, walk-forward): con el peso anterior el log-loss sube 0.0008 (± 0.0003) y las
# señales de 3 % o más rinden +0.1 % (± 3.4); sin él y con confirmación, +6.8 % (± 3.3). Tampoco sirve como
# filtro: el CLV es igual coincida o no con Pinnacle. Se sigue calculando solo como referencia en el portal.
W_OWN = _f("W_OWN", 0.0)
W_OWN_OU = _f("W_OWN_OU", 0.0)
W_SHARP = _f("W_SHARP", 0.65)
W_EXTERNAL = _f("W_EXTERNAL", 0.2)

# El mercado debe confirmar: con la probabilidad MÁS BAJA entre Pinnacle y el consenso de casas, la mejor
# cuota todavía debe dejar esta ventaja. En 31,790 partidos (engine/backtest_prices.py, 1X2, cuota <= 3.5) las
# confirmadas le ganan 4.0 % al cierre justo (n=4,966) y las no confirmadas 1.9 % (n=2,214).
MIN_MARKET_EV = _f("MIN_MARKET_EV", 0.01)
# Un «cierre» de Pinnacle capturado antes de esto ya no sirve para medir el precio.
CLOSING_MAX_AGE_HOURS = _f("CLOSING_MAX_AGE_HOURS", 18)

KELLY_FRACTION = _f("KELLY_FRACTION", 0.25)   # 1/4 Kelly
KELLY_CAP = _f("KELLY_CAP", 0.02)             # máx. 2 % del bankroll = 2 unidades
LOOKAHEAD_DAYS = _f("LOOKAHEAD_DAYS", 7)
ODDS_MAX_AGE_HOURS = _f("ODDS_MAX_AGE_HOURS", 24)
HALF_LIFE_DAYS = _f("HALF_LIFE_DAYS", 180)
# Cuota a partir de la cual la sorpresa se paga de menos (sesgo favorito-sorpresa): en el
# histórico, apostar todo lo de cuota >= 6 al cierre de Pinnacle rinde -40 %.
LONGSHOT_ODDS = _f("LONGSHOT_ODDS", 6.0)
MIN_TEAM_MATCHES = _f("MIN_TEAM_MATCHES", 12)   # partidos (ponderados) mínimos por equipo
