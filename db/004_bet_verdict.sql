-- 004: guardar con cada apuesta lo que el portal opinaba al simularla, para medir
-- la efectividad de cada veredicto («Recomendada», «Con cautela», «No apostar»).
-- Solo agrega columnas nuevas y las rellena; no toca las columnas que ya existían.

ALTER TABLE bets
    ADD COLUMN IF NOT EXISTS verdict TEXT CHECK (verdict IN ('yes', 'maybe', 'no')),
    ADD COLUMN IF NOT EXISTS score SMALLINT,                 -- puntaje 0-100 del portal
    ADD COLUMN IF NOT EXISTS prob_at_bet NUMERIC(5, 4),      -- prob_final del motor al simular
    ADD COLUMN IF NOT EXISTS ev_at_bet NUMERIC(6, 4),        -- ventaja con la cuota tomada
    ADD COLUMN IF NOT EXISTS risk_at_bet TEXT;

-- Para ocultar en «Oportunidades» lo que ya se simuló
CREATE INDEX IF NOT EXISTS idx_bets_pick ON bets (match_id, market_type, selection);

-- Apuestas anteriores: aproximación con la predicción más reciente del motor
-- (misma regla que assess() en web/app.js; MIN_EDGE = 3 %).
UPDATE bets b SET
    prob_at_bet = p.prob_final,
    ev_at_bet   = ROUND(p.prob_final * b.odds_taken - 1, 4),
    risk_at_bet = p.risk_level,
    verdict = CASE
        WHEN p.risk_level = 'HIGH' THEN 'no'
        WHEN p.expected_value >= 0.03 AND p.best_odds <= 5 THEN 'yes'
        WHEN p.expected_value >= 0.01 THEN 'maybe'
        ELSE 'no' END,
    score = GREATEST(0, LEAST(100, ROUND(50 + p.expected_value * 600
        - CASE p.risk_level WHEN 'MEDIUM' THEN 10 WHEN 'HIGH' THEN 40 ELSE 0 END
        - CASE WHEN p.best_odds > 5 THEN 15 ELSE 0 END)))
FROM model_predictions p
WHERE p.match_id = b.match_id AND p.market_type = b.market_type AND p.selection = b.selection
  AND b.verdict IS NULL;
