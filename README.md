# betting-ops-mvp

Portal personal para analizar cuotas y estadísticas de fútbol (Premier League, LaLiga, Liga MX; mercados 1X2 y Over/Under 2.5) y operar en **paper trading** antes de arriesgar dinero.

- `db/` migraciones de Neon Postgres
- `engine/` motor Python: Pinnacle sin margen, modelo Poisson, EV, semáforo de riesgo, Kelly fraccional, CLV, liquidación
- `api/` Cloudflare Worker: API `/api/*` y sirve el portal
- `web/` portal estático (sin dependencias)
- `.github/workflows/` CI, motor 2×día, históricos semanales, despliegue a Cloudflare

Arquitectura: [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) · Puesta en marcha: [docs/SETUP.md](docs/SETUP.md)

> Herramienta de análisis, no de garantías. Apuesta solo lo que puedas perder y respeta la regla de 50–100 apuestas simuladas con CLV positivo antes de usar dinero real.
