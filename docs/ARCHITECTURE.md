# Arquitectura

```
          ┌───────────────────────────── n8n (Hostinger) ─────────────────────────────┐
The Odds  │ 01_ingest_odds  08:00 y 16:00 CDMX → matches + odds_snapshots             │──► Google Drive
API  ────►│ 02_ingest_scores c/2 días 07:00 → matches.status / home_score / away_score   │    /Betting_Backups/YYYY-MM/
          └──────────────────────────────────┬─────────────────────────────────────────┘
                                             ▼
football-data.co.uk ──► GitHub Actions ──► Neon Postgres (raspy-mud-88634936 / production)
                        load-history.yml    matches · odds_snapshots · external_signals
                        (lunes)             model_predictions · bets · historical_matches · team_aliases
                                             ▲            │
                        run-engine.yml ──────┘            │  @neondatabase/serverless (HTTP)
                        08:15 y 16:15 CDMX                ▼
                        calculate_signals.py     Cloudflare Worker "betting-ops"
                                                 /api/*  +  portal estático (web/)
                                                          ▲
                                                 Cloudflare Access (solo tu correo)
                                                          ▲
                                                        Neto
```

## Responsabilidades

| Pieza | Hace | No hace |
|---|---|---|
| n8n | Trae cuotas (y luego marcadores) de The Odds API, normaliza, escribe en Neon, respalda JSON crudo en Drive | Cálculos |
| `engine/calculate_signals.py` | Pinnacle sin margen (método *power*), consenso de casas, modelo Poisson propio, ensemble, EV, semáforo, Kelly fraccional, cuota de cierre + CLV, liquidación | Llamar APIs externas |
| `engine/load_history.py` | Resultados y cierres de Pinnacle de football-data.co.uk → `historical_matches` | — |
| Worker `api/` | Filtros, oportunidades, detalle de partido, registrar y listar apuestas, estadísticas | Cálculos de modelo |
| Portal `web/` | Filtros país → liga → equipo, tabla con semáforo, "Simular", bitácora, desempeño | Guardar datos (solo bankroll en el navegador) |

## Lógica del motor (por partido y mercado)

1. Última cuota de cada casa (≤ 24 h) para partidos en los próximos 7 días.
2. **P_sharp** = cuotas de Pinnacle sin margen. Se guarda también en `external_signals` (`pinnacle_no_vig`).
3. **Consenso** = promedio sin margen (también con *power*) de las demás casas; |P_sharp − consenso| alimenta el semáforo.
4. **P_propia** = Poisson con fuerzas de ataque/defensa y vida media de 180 días (`historical_matches`).
5. **P_final** = ensemble 10 % propia (solo 1X2; 0 % en goles) · 65 % sharp · 20 % otras fuentes externas; si falta una, su peso se reparte. El modelo propio empieza con poco peso hasta que un backtest demuestre que aporta, y se ignora para equipos con menos de 12 partidos.
6. **EV** = P_final × mejor cuota − 1 (la mejor cuota solo entre casas no-sharp, filtrables con `BET_BOOKS`).
   **Confirmación del mercado**: con la probabilidad más baja entre P_sharp y el consenso, la cuota debe dejar al menos `MIN_MARKET_EV` (1 %). Si no, riesgo ALTO: la ventaja solo la ve el modelo propio.
7. **Stake** = ¼ Kelly sobre esa probabilidad prudente, tope 2 % del bankroll (2 unidades). Con riesgo ALTO el stake sugerido es 0.
8. **Riesgo** por puntos: EV > 15 %, cuota alta, pocas casas, divergencia sharp/consenso, modelo propio vs. Pinnacle (índice de convergencia), > 72 h al inicio, sin modelo propio. Los motivos se guardan en `risk_reasons` y se ven al pasar el cursor.
9. Apuestas cuyo partido ya empezó: cuota de cierre (misma casa, o Pinnacle) y CLV **sin margen**: cuota tomada × probabilidad de Pinnacle al cierre − 1, con cierre de hasta 18 h; si no hay, queda vacío. Partidos `finished`: liquida won/lost y P&L; `postponed`: void.

## Decisiones respecto al plan de Gemini

- **Un solo Worker con assets estáticos** en vez de Worker + Pages: Cloudflare ya recomienda Workers para sitios nuevos, es un solo despliegue y una sola app de Access.
- **Quitar margen con el método power** en vez del multiplicativo: corrige el sesgo favorito/sorpresa.
- **Migración 002** añade `risk_reasons`, `n_books`, `bets.clv`, `historical_matches` y `team_aliases` (todo aditivo).
- **Migración 004** guarda en `bets` el veredicto, puntaje, probabilidad, ventaja y riesgo al momento de simular (aplicada 19-dic-2026; las apuestas anteriores se rellenaron con la predicción más reciente). El portal oculta lo ya simulado y mide efectividad por veredicto, tipo de apuesta, cuota y liga.
- **Backtest (engine/backtest.py, 21-dic-2026)**: walk-forward del Poisson contra el cierre de Pinnacle; corre cada lunes tras cargar históricos. Resultado: W_OWN 1X2 = 10 %, W_OWN_OU = 0 (en goles el Poisson es peor que la tasa base), cuota >= 6 = riesgo ALTO; el portal solo marca «Recomendada» con cuota <= 3.5.
- **Revisión con el historial (29-dic-2026)**: `engine/evaluate.py` repite las reglas actuales sobre las cuotas guardadas y mide CLV justo; corre cada lunes. Cambios: confirmación del mercado, consenso con *power*, «Recomendada» desde 2 % de ventaja (antes 3 %), CLV sin margen (el anterior comparaba contra una cuota con margen y exageraba ~2 puntos) y el simulador usa la mejor cuota real. Probado sin mejora: Shin, *odds ratio*, aditivo, Dixon-Coles, otras vidas medias y Elo.
- **Fondos**: el portal lleva un fondo de práctica y uno real (inicial en el navegador + ganancias resueltas de `/api/stats`). `/api/model-results` alimenta la efectividad del análisis técnico.
- **Variables de Access** (`ACCESS_TEAM_DOMAIN`, `ACCESS_AUD`) viven en el dashboard; `keep_vars: true` evita que el despliegue las pise.

## Limitaciones conocidas

- The Odds API (solo región eu, por créditos) no incluye bet365, Caliente ni Codere MX: para *line shopping* local hay que capturar la cuota real al registrar la apuesta (el portal lo pide).
- Los nombres de equipos difieren entre fuentes; el motor avisa en el log qué equipo no encontró y se corrige con una fila en `team_aliases`.
