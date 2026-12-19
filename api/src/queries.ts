// Construcción de consultas a partir de los filtros del portal (puro: sin red, se prueba aparte).

export const TZ = "America/Mexico_City";
const RISK_RANK: Record<string, number> = { LOW: 1, MEDIUM: 2, HIGH: 3 };
const MARKETS = new Set(["1x2", "ou_2_5"]);
const SELECTIONS = new Set(["home", "draw", "away", "over", "under"]);

export type Query = { text: string; params: unknown[] };

function num(v: string | null, def: number | null, min: number, max: number): number | null {
  if (v === null || v === "") return def;
  const n = Number(v);
  if (!Number.isFinite(n)) throw new HttpError(400, `número inválido: ${v}`);
  return Math.min(Math.max(n, min), max);
}

export class HttpError extends Error {
  status: number;
  constructor(status: number, message: string) {
    super(message);
    this.status = status;
  }
}

/** Fin de la ventana de tiempo, calculado en SQL con la hora de CDMX. */
function windowEnd(w: string | null): string {
  switch (w ?? "7d") {
    case "2h":
      return "NOW() + interval '2 hours'";
    case "today":
      return `(date_trunc('day', NOW() AT TIME ZONE '${TZ}') + interval '1 day') AT TIME ZONE '${TZ}'`;
    case "weekend":
      // hasta el lunes 00:00 de CDMX
      return `(date_trunc('week', NOW() AT TIME ZONE '${TZ}') + interval '7 days') AT TIME ZONE '${TZ}'`;
    case "7d":
      return "NOW() + interval '7 days'";
    default:
      throw new HttpError(400, "window debe ser 2h, today, weekend o 7d");
  }
}

export function opportunitiesQuery(q: URLSearchParams): Query {
  const params: unknown[] = [];
  const where: string[] = ["m.commence_time > NOW()", `m.commence_time <= ${windowEnd(q.get("window"))}`];
  const add = (sql: string, v: unknown) => {
    params.push(v);
    where.push(sql.replace("?", `$${params.length}`));
  };

  for (const f of ["country", "league"] as const) {
    const v = q.get(f);
    if (v) add(`m.${f} = ?`, v);
  }
  const team = q.get("team");
  if (team) {
    params.push(team);
    where.push(`(m.home_team = $${params.length} OR m.away_team = $${params.length})`);
  }
  const market = q.get("market");
  if (market) {
    if (!MARKETS.has(market)) throw new HttpError(400, "market debe ser 1x2 u ou_2_5");
    add("p.market_type = ?", market);
  }
  const book = q.get("book");
  if (book) add("p.best_bookmaker = ?", book);

  const minEv = num(q.get("min_ev"), null, -1, 10); // sin min_ev = todas, incluso EV negativo
  if (minEv !== null) add("p.expected_value >= ?", minEv);
  const minProb = num(q.get("min_prob"), null, 0, 1);
  if (minProb !== null) add("p.prob_final >= ?", minProb);
  const maxRisk = q.get("max_risk");
  if (maxRisk) {
    const r = RISK_RANK[maxRisk];
    if (!r) throw new HttpError(400, "max_risk debe ser LOW, MEDIUM o HIGH");
    add("(CASE p.risk_level WHEN 'LOW' THEN 1 WHEN 'MEDIUM' THEN 2 ELSE 3 END) <= ?", r);
  }
  if (q.get("own_model") === "1") where.push("p.prob_historical IS NOT NULL");

  const limit = num(q.get("limit"), 200, 1, 500);
  return {
    text: `SELECT p.match_id, m.country, m.league, m.home_team, m.away_team, m.commence_time,
       p.market_type, p.selection, p.prob_historical::float AS prob_historical,
       p.prob_external::float AS prob_external, p.prob_final::float AS prob_final,
       p.best_bookmaker, p.best_odds::float AS best_odds, p.expected_value::float AS expected_value,
       p.risk_level, p.risk_reasons, p.n_books, p.kelly_stake_pct::float AS kelly_stake_pct, p.calculated_at,
       EXISTS (SELECT 1 FROM bets b WHERE b.match_id = p.match_id AND b.market_type = p.market_type
               AND b.selection = p.selection) AS has_bet
FROM model_predictions p JOIN matches m USING (match_id)
WHERE ${where.join("\n  AND ")}
ORDER BY p.expected_value DESC
LIMIT ${limit}`,
    params,
  };
}

export type BetInput = {
  match_id: string;
  market_type: string;
  selection: string;
  bookmaker: string;
  odds_taken: number;
  stake_mxn: number;
  is_simulated?: boolean;
  notes?: string;
  verdict: string | null;
  score: number | null;
  prob_at_bet: number | null;
  ev_at_bet: number | null;
  risk_at_bet: string | null;
};

const VERDICTS = new Set(["yes", "maybe", "no"]);
const RISKS = new Set(["LOW", "MEDIUM", "HIGH"]);

/** Número opcional dentro de un rango; si no viene o no cuadra, null (no bloquea guardar la apuesta). */
function optNum(v: unknown, min: number, max: number, digits: number): number | null {
  if (v === null || v === undefined || v === "") return null;
  const n = Number(v);
  if (!Number.isFinite(n) || n < min || n > max) return null;
  const f = 10 ** digits;
  return Math.round(n * f) / f;
}

export function validateBet(b: unknown): BetInput {
  if (!b || typeof b !== "object") throw new HttpError(400, "cuerpo JSON inválido");
  const x = b as Record<string, unknown>;
  const str = (k: string, max = 100) => {
    const v = x[k];
    if (typeof v !== "string" || !v.trim() || v.length > max) throw new HttpError(400, `${k} es obligatorio`);
    return v.trim();
  };
  const market_type = str("market_type");
  const selection = str("selection");
  if (!MARKETS.has(market_type)) throw new HttpError(400, "market_type inválido");
  if (!SELECTIONS.has(selection)) throw new HttpError(400, "selection inválida");
  const odds = Number(x.odds_taken);
  const stake = Number(x.stake_mxn);
  if (!(odds > 1 && odds < 1000)) throw new HttpError(400, "odds_taken debe ser > 1");
  if (!(stake > 0 && stake < 1_000_000)) throw new HttpError(400, "stake_mxn debe ser > 0");
  return {
    match_id: str("match_id", 200),
    market_type,
    selection,
    bookmaker: str("bookmaker"),
    odds_taken: odds,
    stake_mxn: Math.round(stake * 100) / 100,
    is_simulated: x.is_simulated !== false,
    notes: typeof x.notes === "string" ? x.notes.slice(0, 1000) : undefined,
    verdict: typeof x.verdict === "string" && VERDICTS.has(x.verdict) ? x.verdict : null,
    score: optNum(x.score, 0, 100, 0),
    prob_at_bet: optNum(x.prob_at_bet, 0, 1, 4),
    ev_at_bet: optNum(x.ev_at_bet, -1, 99, 4),
    risk_at_bet: typeof x.risk_at_bet === "string" && RISKS.has(x.risk_at_bet) ? x.risk_at_bet : null,
  };
}
