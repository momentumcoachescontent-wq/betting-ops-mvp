import { test } from "node:test";
import assert from "node:assert/strict";
import { HttpError, opportunitiesQuery, validateBet } from "../src/queries.ts";

test("filtros se vuelven parámetros, nunca texto", () => {
  const q = opportunitiesQuery(new URLSearchParams("league=LaLiga&team=Real Madrid&min_ev=0.03&max_risk=MEDIUM&window=today"));
  assert.deepEqual(q.params, ["LaLiga", "Real Madrid", 0.03, 2]);
  assert.match(q.text, /m.league = \$1/);
  assert.match(q.text, /m.home_team = \$2 OR m.away_team = \$2/);
  assert.match(q.text, /America\/Mexico_City/);
  assert.ok(!q.text.includes("Real Madrid"));
});

test("valores inválidos dan 400", () => {
  assert.throws(() => opportunitiesQuery(new URLSearchParams("market=btts")), HttpError);
  assert.throws(() => opportunitiesQuery(new URLSearchParams("max_risk=X")), HttpError);
  assert.throws(() => opportunitiesQuery(new URLSearchParams("window=year")), HttpError);
  assert.throws(() => opportunitiesQuery(new URLSearchParams("min_ev=abc")), HttpError);
});

test("validateBet", () => {
  const ok = validateBet({ match_id: "m", market_type: "1x2", selection: "home", bookmaker: "bet365", odds_taken: "2.1", stake_mxn: 50.555 });
  assert.equal(ok.is_simulated, true);
  assert.equal(ok.stake_mxn, 50.56);
  assert.throws(() => validateBet({ ...ok, odds_taken: 1 }), HttpError);
  assert.throws(() => validateBet({ ...ok, selection: "x" }), HttpError);
});

test("validateBet guarda el veredicto del portal y descarta valores raros", () => {
  const base = { match_id: "m", market_type: "1x2", selection: "home", bookmaker: "Simulador", odds_taken: 2, stake_mxn: 10 };
  const ok = validateBet({ ...base, verdict: "yes", score: 71.4, prob_at_bet: 0.52011, ev_at_bet: 0.04, risk_at_bet: "LOW" });
  assert.equal(ok.verdict, "yes");
  assert.equal(ok.score, 71);
  assert.equal(ok.prob_at_bet, 0.5201);
  assert.equal(ok.risk_at_bet, "LOW");
  const raro = validateBet({ ...base, verdict: "quizá", score: 500, prob_at_bet: 2, risk_at_bet: "X" });
  assert.deepEqual([raro.verdict, raro.score, raro.prob_at_bet, raro.risk_at_bet], [null, null, null, null]);
});

test("oportunidades marcan si ya se simuló", () => {
  assert.match(opportunitiesQuery(new URLSearchParams()).text, /AS has_bet/);
});
