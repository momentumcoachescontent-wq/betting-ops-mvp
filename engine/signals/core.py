"""Cálculos puros del motor: sin base de datos ni red, para poder probarlos.

Convenciones
- Las cuotas son decimales (europeas): 2.10 paga 1.10 de ganancia por unidad.
- Las probabilidades van de 0 a 1.
- Mercados: '1x2' (home/draw/away) y 'ou_2_5' (over/under).
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Iterable, Mapping, Optional

MARKET_SELECTIONS: dict[str, tuple[str, ...]] = {
    "1x2": ("home", "draw", "away"),
    "ou_2_5": ("over", "under"),
}


# ---------------------------------------------------------------------------
# Margen (vig) y probabilidades justas
# ---------------------------------------------------------------------------
def overround(odds: Iterable[float]) -> float:
    """Suma de probabilidades implícitas. 1.05 = 5 % de margen."""
    return sum(1.0 / o for o in odds)


def remove_vig(odds_by_selection: Mapping[str, float], method: str = "power") -> dict[str, float]:
    """Quita el margen de un mercado completo y devuelve probabilidades que suman 1.

    method="multiplicative": divide cada prob. implícita entre el overround.
    method="power" (por defecto): busca k tal que sum((1/o)^k) = 1. Corrige mejor el
    sesgo favorito-sorpresa (las casas cargan más margen a los no favoritos).
    """
    if not odds_by_selection:
        raise ValueError("mercado vacío")
    if any(o is None or o <= 1.0 for o in odds_by_selection.values()):
        raise ValueError("cuotas inválidas (deben ser > 1.0)")

    implied = {s: 1.0 / o for s, o in odds_by_selection.items()}
    total = sum(implied.values())

    if method == "multiplicative" or total <= 1.0:
        return {s: p / total for s, p in implied.items()}
    if method != "power":
        raise ValueError(f"método desconocido: {method}")

    lo, hi = 1.0, 10.0
    for _ in range(100):
        k = (lo + hi) / 2
        if sum(p ** k for p in implied.values()) > 1.0:
            lo = k
        else:
            hi = k
    k = (lo + hi) / 2
    probs = {s: p ** k for s, p in implied.items()}
    norm = sum(probs.values())
    return {s: p / norm for s, p in probs.items()}


# ---------------------------------------------------------------------------
# Ensemble, EV y stake
# ---------------------------------------------------------------------------
def ensemble(components: Mapping[str, Optional[float]], weights: Mapping[str, float]) -> float:
    """Promedio ponderado de los componentes disponibles; reparte el peso de los que faltan."""
    used = {k: v for k, v in components.items() if v is not None and weights.get(k, 0) > 0}
    if not used:
        raise ValueError("no hay componentes con peso")
    total_w = sum(weights[k] for k in used)
    return sum(v * weights[k] for k, v in used.items()) / total_w


def expected_value(prob: float, odds: float) -> float:
    """EV por unidad apostada: 0.05 = +5 %."""
    return prob * odds - 1.0


def kelly_fraction(prob: float, odds: float, fraction: float = 0.25, cap: float = 0.02) -> float:
    """Kelly fraccional como % del bankroll, con tope (por defecto 2 % = 2 unidades de 100)."""
    b = odds - 1.0
    if b <= 0:
        return 0.0
    full = (prob * odds - 1.0) / b
    if full <= 0:
        return 0.0
    return min(full * fraction, cap)


# ---------------------------------------------------------------------------
# Semáforo de riesgo
# ---------------------------------------------------------------------------
@dataclass(frozen=True)
class RiskInputs:
    ev: float
    odds: float
    n_books: int                    # casas que cotizan el mercado
    divergence: float               # |prob. sharp - prob. consenso de casas| (0..1)
    hours_to_kickoff: float
    has_own_model: bool = False     # fase 4: modelo propio disponible
    own_divergence: float = 0.0     # |prob. propia - prob. sharp|: índice de convergencia
    own_applies: bool = True        # False en mercados donde el modelo propio no aporta (goles)
    longshot_odds: float = 6.0      # desde esta cuota el riesgo es ALTO
    market_ev: Optional[float] = None   # EV con la prob. más baja entre Pinnacle y el consenso
    min_market_ev: float = 0.01


def risk_level(r: RiskInputs) -> tuple[str, list[str]]:
    """Devuelve ('LOW'|'MEDIUM'|'HIGH', motivos). Cada motivo suma puntos."""
    points = 0
    reasons: list[str] = []

    if r.ev > 0 and r.market_ev is not None and r.market_ev < r.min_market_ev:
        points += 4
        reasons.append("el mercado no confirma la ventaja: Pinnacle o el consenso de casas no la ven completa")
    if r.ev > 0.15:
        points += 2
        reasons.append("EV sospechosamente alto (>15 %): posible error de cuota o noticia")
    if r.odds >= r.longshot_odds:
        points += 4
        reasons.append(f"sorpresa (cuota >={r.longshot_odds:g}): históricamente el mercado las paga de menos")
    elif r.odds >= 4.0:
        points += 2
        reasons.append("cuota alta (>=4.0): mucha varianza")
    elif r.odds >= 2.8:
        points += 1
        reasons.append("cuota media-alta (>=2.8)")
    if r.n_books < 3:
        points += 2
        reasons.append("pocas casas cotizan (<3)")
    elif r.n_books < 5:
        points += 1
        reasons.append("liquidez de mercado limitada (<5 casas)")
    if r.divergence > 0.06:
        points += 2
        reasons.append("el sharp y el consenso divergen >6 pts")
    elif r.divergence > 0.03:
        points += 1
        reasons.append("el sharp y el consenso divergen >3 pts")
    if r.hours_to_kickoff > 72:
        points += 1
        reasons.append("faltan más de 72 h: la línea aún se mueve")
    if not r.own_applies:
        pass
    elif r.own_divergence > 0.08:
        points += 2
        reasons.append("el modelo propio y Pinnacle no convergen (>8 pts): revisa noticias")
    elif r.own_divergence > 0.04:
        points += 1
        reasons.append("el modelo propio difiere de Pinnacle (>4 pts)")
    if r.own_applies and not r.has_own_model:
        points += 1
        reasons.append("sin modelo propio que confirme (fase 4)")

    if points >= 4:
        return "HIGH", reasons
    if points >= 2:
        return "MEDIUM", reasons
    return "LOW", reasons


# ---------------------------------------------------------------------------
# Bitácora: liquidación y CLV
# ---------------------------------------------------------------------------
def selection_won(market_type: str, selection: str, home: int, away: int) -> bool:
    if market_type == "1x2":
        outcome = "home" if home > away else "away" if away > home else "draw"
        return selection == outcome
    if market_type == "ou_2_5":
        total = home + away
        return (selection == "over" and total > 2.5) or (selection == "under" and total < 2.5)
    raise ValueError(f"mercado desconocido: {market_type}")


def settle(market_type: str, selection: str, odds: float, stake: float, home: int, away: int) -> tuple[str, float]:
    """Devuelve (status, pnl) de una apuesta ya jugada."""
    if selection_won(market_type, selection, home, away):
        return "won", round(stake * (odds - 1.0), 2)
    return "lost", round(-stake, 2)


def clv(odds_taken: float, closing_odds: float) -> float:
    """CLV simple contra una cuota que aún trae margen: exagera el resultado (solo de referencia)."""
    return odds_taken / closing_odds - 1.0


def fair_clv(odds_taken: float, closing_market: Mapping[str, float], selection: str, method: str = "power") -> float:
    """CLV contra el cierre SIN margen: +0.03 = la cuota tomada valía 3 % más que el precio justo final."""
    return odds_taken * remove_vig(closing_market, method)[selection] - 1.0
