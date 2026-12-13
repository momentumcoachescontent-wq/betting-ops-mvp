-- 002: soporte para el motor, el modelo propio y la auditoría.
-- Solo agrega (columnas nulas y tablas nuevas); no borra ni cambia datos existentes.

-- Motivos del semáforo y cuántas casas cotizan (los muestra el portal)
ALTER TABLE model_predictions
    ADD COLUMN IF NOT EXISTS risk_reasons TEXT[],
    ADD COLUMN IF NOT EXISTS n_books SMALLINT;

-- CLV de cada apuesta (odds_taken / closing_odds - 1)
ALTER TABLE bets
    ADD COLUMN IF NOT EXISTS clv NUMERIC(6, 4);

CREATE INDEX IF NOT EXISTS idx_bets_status ON bets (status, placed_at DESC);

-- Resultados históricos (football-data.co.uk) para el modelo propio
CREATE TABLE IF NOT EXISTS historical_matches (
    id BIGSERIAL PRIMARY KEY,
    league TEXT NOT NULL,                   -- 'Premier League', 'LaLiga', 'Liga MX'
    season TEXT NOT NULL,                   -- '2526' o '2025/2026'
    match_date DATE NOT NULL,
    home_team TEXT NOT NULL,                -- nombre tal como viene en football-data
    away_team TEXT NOT NULL,
    home_goals SMALLINT NOT NULL,
    away_goals SMALLINT NOT NULL,
    psc_home NUMERIC(6, 3),                 -- cuotas de cierre de Pinnacle (si existen)
    psc_draw NUMERIC(6, 3),
    psc_away NUMERIC(6, 3),
    UNIQUE (league, match_date, home_team, away_team)
);
CREATE INDEX IF NOT EXISTS idx_hist_league_date ON historical_matches (league, match_date DESC);

-- Nombres de equipo: The Odds API ('Manchester United') vs football-data ('Man United')
CREATE TABLE IF NOT EXISTS team_aliases (
    alias TEXT PRIMARY KEY,                 -- nombre en cualquier fuente
    canonical TEXT NOT NULL                 -- nombre único que usa el motor
);
