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
