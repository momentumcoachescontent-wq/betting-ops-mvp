-- Extraído de la conversación de Gemini "Arquitectura de Apuestas Cloud" (12-dic-2026).
-- Estado: YA APLICADO en Neon (proyecto raspy-mud-88634936, rama br-muddy-moon-bdkycesy / production, db neondb).

-- 1. Catálogo de partidos
CREATE TABLE matches (
    match_id TEXT PRIMARY KEY,              -- ID de la API (ej. The Odds API)
    sport TEXT NOT NULL DEFAULT 'soccer',
    country TEXT NOT NULL,                  -- 'England', 'Spain', 'Mexico'
    league TEXT NOT NULL,                   -- 'Premier League', 'LaLiga', 'Liga MX'
    home_team TEXT NOT NULL,
    away_team TEXT NOT NULL,
    commence_time TIMESTAMPTZ NOT NULL,
    status TEXT NOT NULL DEFAULT 'scheduled', -- scheduled, finished, postponed
    home_score SMALLINT,
    away_score SMALLINT,
    updated_at TIMESTAMPTZ DEFAULT NOW()
);

-- 2. Histórico de cuotas (snapshots para detectar valor y calcular CLV)
CREATE TABLE odds_snapshots (
    id BIGSERIAL PRIMARY KEY,
    match_id TEXT NOT NULL REFERENCES matches(match_id) ON DELETE CASCADE,
    bookmaker TEXT NOT NULL,                -- ej. 'pinnacle', 'bet365', 'betano'
    market_type TEXT NOT NULL,              -- '1x2' o 'ou_2_5'
    selection TEXT NOT NULL,                -- 'home', 'draw', 'away', 'over', 'under'
    odds_decimal NUMERIC(6, 3) NOT NULL,
    is_sharp BOOLEAN DEFAULT FALSE,         -- TRUE para casas referencia (ej. Pinnacle)
    captured_at TIMESTAMPTZ DEFAULT NOW()
);

-- 3. Señales de sistemas externos o mercado sin vig (normalizadas 0 a 1)
CREATE TABLE external_signals (
    id BIGSERIAL PRIMARY KEY,
    match_id TEXT NOT NULL REFERENCES matches(match_id) ON DELETE CASCADE,
    source_name TEXT NOT NULL,              -- ej. 'pinnacle_no_vig', 'clubelo', 'api_football'
    market_type TEXT NOT NULL,
    selection TEXT NOT NULL,
    implied_prob NUMERIC(5, 4) NOT NULL,    -- ej. 0.5420 (54.20%)
    captured_at TIMESTAMPTZ DEFAULT NOW()
);

-- 4. Predicciones consolidadas y evaluación de riesgo (lo que lee el portal)
CREATE TABLE model_predictions (
    id BIGSERIAL PRIMARY KEY,
    match_id TEXT NOT NULL REFERENCES matches(match_id) ON DELETE CASCADE,
    market_type TEXT NOT NULL,
    selection TEXT NOT NULL,
    prob_historical NUMERIC(5, 4),          -- Tu modelo propio (Fase 4)
    prob_external NUMERIC(5, 4),            -- Consenso externo / sharp sin vig
    prob_final NUMERIC(5, 4) NOT NULL,      -- Probabilidad combinada (ensemble)
    best_bookmaker TEXT,
    best_odds NUMERIC(6, 3),
    expected_value NUMERIC(6, 4),           -- EV = (prob_final * best_odds) - 1
    risk_level TEXT CHECK (risk_level IN ('LOW', 'MEDIUM', 'HIGH')),
    kelly_stake_pct NUMERIC(5, 4),          -- % sugerido del bankroll (ej. 0.0150 = 1.5%)
    calculated_at TIMESTAMPTZ DEFAULT NOW(),
    UNIQUE (match_id, market_type, selection)
);

-- 5. Bitácora operativa (soporta Paper Trading y dinero real)
CREATE TABLE bets (
    bet_id BIGSERIAL PRIMARY KEY,
    match_id TEXT NOT NULL REFERENCES matches(match_id),
    market_type TEXT NOT NULL,
    selection TEXT NOT NULL,
    bookmaker TEXT NOT NULL,
    odds_taken NUMERIC(6, 3) NOT NULL,
    closing_odds NUMERIC(6, 3),             -- Se llena al inicio del partido para medir CLV
    stake_mxn NUMERIC(10, 2) NOT NULL,
    is_simulated BOOLEAN DEFAULT TRUE,      -- TRUE para Paper Trading inicial
    status TEXT DEFAULT 'pending' CHECK (status IN ('pending', 'won', 'lost', 'void')),
    pnl_mxn NUMERIC(10, 2),
    notes TEXT,
    placed_at TIMESTAMPTZ DEFAULT NOW()
);

-- Índices para acelerar los filtros del portal operativo
CREATE INDEX idx_matches_filters ON matches (sport, country, league, commence_time);
CREATE INDEX idx_odds_match_market ON odds_snapshots (match_id, market_type, captured_at DESC);
CREATE INDEX idx_predictions_ev ON model_predictions (expected_value DESC, risk_level);
