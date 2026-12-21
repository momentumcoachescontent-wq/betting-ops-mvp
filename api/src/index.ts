import { neon, type NeonQueryFunction } from "@neondatabase/serverless";
import { verifyAccess } from "./auth.ts";
import { HttpError, opportunitiesQuery, validateBet } from "./queries.ts";

export interface Env {
  DATABASE_URL: string;
  ACCESS_TEAM_DOMAIN?: string;
  ACCESS_AUD?: string;
  ALLOW_LOCAL?: string; // "1" solo en `wrangler dev`
  ASSETS: Fetcher;
}

const json = (data: unknown, status = 200, cache = "no-store") =>
  new Response(JSON.stringify(data), {
    status,
    headers: { "content-type": "application/json; charset=utf-8", "cache-control": cache },
  });

export default {
  async fetch(req: Request, env: Env): Promise<Response> {
    const url = new URL(req.url);
    if (!url.pathname.startsWith("/api/")) return env.ASSETS.fetch(req);

    if (url.pathname === "/api/health") return json({ ok: true });

    const auth = await verifyAccess(req, env);
    const user = auth.user ?? (env.ALLOW_LOCAL === "1" ? "local" : null);
    if (!user) return json({ error: `no autorizado (Cloudflare Access): ${auth.reason}` }, 401);
    if (!env.DATABASE_URL) return json({ error: "falta el secreto DATABASE_URL" }, 500);

    // Tolera formatos copiados de Neon como: psql 'postgresql://...'
    const dsn = env.DATABASE_URL.match(/postgres(?:ql)?:\/\/[^\s'"]+/)?.[0] ?? env.DATABASE_URL.trim();
    const sql = neon(dsn);
    try {
      return await route(req, url, sql);
    } catch (e) {
      if (e instanceof HttpError) return json({ error: e.message }, e.status);
      console.error(e);
      return json({ error: "error interno" }, 500);
    }
  },
} satisfies ExportedHandler<Env>;

type Sql = NeonQueryFunction<false, false>;

async function route(req: Request, url: URL, sql: Sql): Promise<Response> {
  const p = url.pathname;
  const m = req.method;

  if (m === "GET" && p === "/api/filters") {
    const [leagues, teams, books] = await Promise.all([
      sql`SELECT DISTINCT sport, country, league FROM matches ORDER BY country, league`,
      sql`SELECT DISTINCT league, t AS team FROM matches, LATERAL (VALUES (home_team), (away_team)) v(t)
          WHERE commence_time > NOW() - interval '30 days' ORDER BY league, team`,
      sql`SELECT DISTINCT bookmaker FROM odds_snapshots WHERE captured_at > NOW() - interval '7 days' ORDER BY 1`,
    ]);
    return json({ leagues, teams, bookmakers: books.map((b) => b.bookmaker) }, 200, "max-age=300");
  }

  if (m === "GET" && p === "/api/opportunities") {
    const q = opportunitiesQuery(url.searchParams);
    return json(await sql.query(q.text, q.params)); // sin caché: «ya simulada» cambia al guardar
  }

  const matchOdds = p.match(/^\/api\/matches\/([^/]+)$/);
  if (m === "GET" && matchOdds) {
    const id = decodeURIComponent(matchOdds[1]);
    const [match, odds, preds] = await Promise.all([
      sql`SELECT * FROM matches WHERE match_id = ${id}`,
      sql`SELECT DISTINCT ON (bookmaker, market_type, selection) bookmaker, market_type, selection,
                 odds_decimal::float AS odds, is_sharp, captured_at
          FROM odds_snapshots WHERE match_id = ${id}
          ORDER BY bookmaker, market_type, selection, captured_at DESC`,
      sql`SELECT * FROM model_predictions WHERE match_id = ${id} ORDER BY market_type, selection`,
    ]);
    if (!match.length) throw new HttpError(404, "partido no encontrado");
    return json({ match: match[0], odds, predictions: preds });
  }

  if (m === "POST" && p === "/api/bets") {
    const b = validateBet(await req.json().catch(() => null));
    const exists = await sql`SELECT 1 FROM matches WHERE match_id = ${b.match_id}`;
    if (!exists.length) throw new HttpError(400, "match_id no existe");
    const rows = await sql`
      INSERT INTO bets (match_id, market_type, selection, bookmaker, odds_taken, stake_mxn, is_simulated, notes,
                        verdict, score, prob_at_bet, ev_at_bet, risk_at_bet)
      VALUES (${b.match_id}, ${b.market_type}, ${b.selection}, ${b.bookmaker}, ${b.odds_taken},
              ${b.stake_mxn}, ${b.is_simulated}, ${b.notes ?? null},
              ${b.verdict}, ${b.score}, ${b.prob_at_bet}, ${b.ev_at_bet}, ${b.risk_at_bet})
      RETURNING bet_id, placed_at`;
    return json(rows[0], 201);
  }

  if (m === "GET" && p === "/api/bets") {
    const status = url.searchParams.get("status");
    // «Mis apuestas» muestra las últimas 500; «¿Cómo voy?» pide all=1 para medir todo el historial
    const limit = url.searchParams.get("all") === "1" ? 100000 : 500;
    const rows = await sql`
      SELECT b.*, b.odds_taken::float AS odds_taken, b.closing_odds::float AS closing_odds,
             b.stake_mxn::float AS stake_mxn, b.pnl_mxn::float AS pnl_mxn, b.clv::float AS clv,
             b.prob_at_bet::float AS prob_at_bet, b.ev_at_bet::float AS ev_at_bet,
             m.league, m.home_team, m.away_team, m.commence_time, m.home_score, m.away_score
      FROM bets b JOIN matches m USING (match_id)
      WHERE (${status}::text IS NULL OR b.status = ${status})
      ORDER BY b.placed_at DESC LIMIT ${limit}`;
    return json(rows);
  }

  if (m === "GET" && p === "/api/stats") {
    const rows = await sql`
      SELECT is_simulated,
             COUNT(*)::int AS bets,
             COUNT(*) FILTER (WHERE status = 'pending')::int AS pending,
             COUNT(*) FILTER (WHERE status = 'won')::int AS won,
             COUNT(*) FILTER (WHERE status = 'lost')::int AS lost,
             COALESCE(SUM(stake_mxn) FILTER (WHERE status IN ('won','lost')), 0)::float AS staked,
             COALESCE(SUM(stake_mxn) FILTER (WHERE status = 'pending'), 0)::float AS pending_stake,
             COALESCE(SUM(pnl_mxn), 0)::float AS pnl,
             AVG(clv)::float AS avg_clv,
             (COUNT(*) FILTER (WHERE clv > 0))::float / NULLIF(COUNT(clv), 0) AS pct_clv_positive
      FROM bets GROUP BY is_simulated ORDER BY is_simulated DESC`;
    return json(rows.map((r) => ({ ...r, yield: r.staked ? r.pnl / r.staked : null })));
  }

  // Efectividad del análisis técnico: última predicción del motor antes de cada partido ya jugado
  if (m === "GET" && p === "/api/model-results") {
    const rows = await sql`
      SELECT p.match_id, p.market_type, p.selection, p.prob_final::float AS prob_final,
             p.prob_external::float AS prob_external, p.prob_historical::float AS prob_historical,
             p.best_odds::float AS best_odds, p.expected_value::float AS expected_value,
             p.risk_level, p.risk_reasons, m.league, m.commence_time,
             CASE p.market_type
               WHEN '1x2' THEN p.selection = CASE WHEN m.home_score > m.away_score THEN 'home'
                                                  WHEN m.home_score < m.away_score THEN 'away' ELSE 'draw' END
               ELSE (p.selection = 'over') = (m.home_score + m.away_score > 2.5)
             END AS won
      FROM model_predictions p JOIN matches m USING (match_id)
      WHERE m.home_score IS NOT NULL AND m.away_score IS NOT NULL AND p.best_odds IS NOT NULL
      ORDER BY m.commence_time DESC LIMIT 5000`;
    return json(rows, 200, "max-age=300");
  }

  throw new HttpError(404, "ruta no encontrada");
}
