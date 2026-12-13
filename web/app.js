// Portal: sin dependencias. Habla con /api/* del mismo Worker (protegido por Cloudflare Access).
const $ = (s, el = document) => el.querySelector(s);
const SEL = { home: "Local", draw: "Empate", away: "Visita", over: "Más de 2.5", under: "Menos de 2.5" };
const MKT = { "1x2": "1X2", ou_2_5: "O/U 2.5" };
const RISK = { LOW: "Bajo", MEDIUM: "Medio", HIGH: "Alto" };
const fmtDate = new Intl.DateTimeFormat("es-MX", { timeZone: "America/Mexico_City", weekday: "short", day: "2-digit", month: "short", hour: "2-digit", minute: "2-digit" });
const mxn = new Intl.NumberFormat("es-MX", { style: "currency", currency: "MXN", maximumFractionDigits: 0 });
const pct = (v, d = 1) => (v === null || v === undefined ? "—" : `${(v * 100).toFixed(d)}%`);
const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[c]);

async function api(path, opts) {
  const r = await fetch(`/api${path}`, { headers: { "content-type": "application/json" }, ...opts });
  const body = await r.json().catch(() => ({}));
  if (!r.ok) throw new Error(body.error || `HTTP ${r.status}`);
  return body;
}

// --- Bankroll (solo en este navegador) ---
const bankrollInput = $("#bankroll");
bankrollInput.value = localStorage.getItem("bankroll") || "10000";
bankrollInput.addEventListener("change", () => { localStorage.setItem("bankroll", bankrollInput.value); loadOpps(); });
const bankroll = () => Number(bankrollInput.value) || 0;

// --- Pestañas ---
document.querySelectorAll("nav button").forEach((b) => b.addEventListener("click", () => {
  document.querySelectorAll("nav button, .tab").forEach((x) => x.classList.remove("active"));
  b.classList.add("active");
  $(`#${b.dataset.tab}`).classList.add("active");
  ({ opps: loadOpps, bets: loadBets, stats: loadStats })[b.dataset.tab]();
}));

// --- Filtros ---
let filterData = { leagues: [], teams: [], bookmakers: [] };
const form = $("#filters");
function fillSelect(sel, values, keep) {
  const first = sel.options[0].outerHTML;
  sel.innerHTML = first + values.map((v) => `<option${v === keep ? " selected" : ""}>${esc(v)}</option>`).join("");
}
function refreshCascades() {
  const country = form.country.value, league = form.league.value;
  fillSelect(form.league, filterData.leagues.filter((l) => !country || l.country === country).map((l) => l.league), league);
  fillSelect(form.team, filterData.teams.filter((t) => !form.league.value || t.league === form.league.value)
    .filter((t) => !country || filterData.leagues.some((l) => l.league === t.league && l.country === country))
    .map((t) => t.team), form.team.value);
}
async function loadFilters() {
  try {
    filterData = await api("/filters");
    fillSelect(form.country, [...new Set(filterData.leagues.map((l) => l.country))]);
    fillSelect(form.book, filterData.bookmakers);
    refreshCascades();
  } catch (e) { $("#opps-msg").textContent = `No se pudieron cargar los filtros: ${e.message}`; }
}
form.country.addEventListener("change", refreshCascades);
form.league.addEventListener("change", refreshCascades);
form.addEventListener("submit", (e) => { e.preventDefault(); loadOpps(); });
$("#show-all").addEventListener("click", () => {
  for (const n of ["country", "league", "team", "market", "book", "max_risk"]) form[n].value = "";
  form.window.value = "7d";
  form.min_ev.value = "";
  form.min_prob.value = "";
  form.own_model.checked = false;
  refreshCascades();
  loadOpps();
});

// Cuota mínima que debe pagar cualquier casa (p. ej. Caliente, Codere MX) para tener el EV mínimo del filtro
const minEvPct = () => Math.max(0, Number(form.min_ev.value) || 0) / 100;
const minOdds = (p) => (1 + minEvPct()) / p;

// --- Oportunidades ---
let opps = [];
async function loadOpps() {
  const fd = new FormData(form), q = new URLSearchParams();
  for (const [k, v] of fd) {
    if (v === "") continue;
    if (k === "min_ev" || k === "min_prob") q.set(k, String(Number(v) / 100));
    else q.set(k, v);
  }
  $("#opps-msg").textContent = "Cargando…";
  try {
    opps = await api(`/opportunities?${q}`);
  } catch (e) { $("#opps-msg").textContent = `Error: ${e.message}`; return; }
  $("#opps-msg").textContent = opps.length
    ? `${opps.length} oportunidades. Calculado: ${fmtDate.format(new Date(opps[0].calculated_at))}.`
    : "Sin oportunidades con estos filtros. Presiona «Ver todo» para quitar los filtros. Si aun así no hay nada, el motor todavía no ha corrido (08:15 y 16:15 CDMX).";
  $("#opps-table tbody").innerHTML = opps.map((o, i) => `<tr>
    <td>${fmtDate.format(new Date(o.commence_time))}</td>
    <td>${esc(o.home_team)} vs ${esc(o.away_team)}</td>
    <td>${esc(o.league)}</td>
    <td>${MKT[o.market_type]}: ${SEL[o.selection]}</td>
    <td class="num">${pct(o.prob_historical)}</td>
    <td class="num">${pct(o.prob_external)}</td>
    <td class="num"><b>${pct(o.prob_final)}</b></td>
    <td class="num"><b>${minOdds(o.prob_final).toFixed(2)}</b></td>
    <td class="num">${o.best_odds.toFixed(2)}</td>
    <td>${esc(o.best_bookmaker)}</td>
    <td class="num ${o.expected_value > 0 ? "pos" : "neg"}">${pct(o.expected_value)}</td>
    <td><span class="risk ${o.risk_level}" title="${esc((o.risk_reasons || []).join("\n"))}">${RISK[o.risk_level]}</span></td>
    <td class="num" title="${pct(o.kelly_stake_pct, 2)} del bankroll">${o.kelly_stake_pct > 0 ? mxn.format(o.kelly_stake_pct * bankroll()) : "—"}</td>
    <td><button data-i="${i}">Simular</button></td></tr>`).join("");
}
$("#opps-table").addEventListener("click", (e) => {
  const i = e.target.dataset?.i;
  if (i !== undefined) openBet(opps[Number(i)]);
});

// --- Registrar apuesta ---
const dlg = $("#bet-dialog"), bf = $("#bet-form");
let current = null;
function openBet(o) {
  current = o;
  $("#bet-desc").textContent = `${o.home_team} vs ${o.away_team} · ${MKT[o.market_type]}: ${SEL[o.selection]}`;
  bf.bookmaker.value = o.best_bookmaker;
  bf.odds_taken.value = o.best_odds;
  bf.stake_mxn.value = Math.max(1, Math.round(o.kelly_stake_pct * bankroll()));
  bf.is_simulated.checked = true;
  bf.notes.value = "";
  updateBetEv();
  $("#bet-hint").textContent = `Kelly sugiere ${pct(o.kelly_stake_pct, 2)} del bankroll (1 unidad = ${mxn.format(bankroll() / 100)}). Anota la cuota REAL que tomaste.`;
  dlg.showModal();
}
function updateBetEv() {
  if (!current) return;
  const odds = Number(bf.odds_taken.value);
  const ev = current.prob_final * odds - 1;
  $("#bet-ev").innerHTML = odds > 1
    ? `Con cuota ${odds.toFixed(2)} el EV es <b class="${ev > 0 ? "pos" : "neg"}">${pct(ev)}</b> (cuota justa ${(1 / current.prob_final).toFixed(2)}).`
    : "";
}
bf.odds_taken.addEventListener("input", updateBetEv);
dlg.addEventListener("close", async () => {
  if (dlg.returnValue !== "ok" || !current) return;
  try {
    await api("/bets", { method: "POST", body: JSON.stringify({
      match_id: current.match_id, market_type: current.market_type, selection: current.selection,
      bookmaker: bf.bookmaker.value, odds_taken: Number(bf.odds_taken.value), stake_mxn: Number(bf.stake_mxn.value),
      is_simulated: bf.is_simulated.checked, notes: bf.notes.value || undefined }) });
    $("#opps-msg").textContent = "Apuesta registrada en la bitácora.";
  } catch (e) { $("#opps-msg").textContent = `No se guardó: ${e.message}`; }
});

// --- Bitácora ---
$("#bet-status").addEventListener("change", loadBets);
async function loadBets() {
  const s = $("#bet-status").value;
  const rows = await api(`/bets${s ? `?status=${s}` : ""}`).catch((e) => { alertRow(e); return []; });
  $("#bets-table tbody").innerHTML = rows.map((b) => `<tr>
    <td>${fmtDate.format(new Date(b.placed_at))}</td>
    <td>${esc(b.home_team)} vs ${esc(b.away_team)}${b.home_score !== null ? ` (${b.home_score}-${b.away_score})` : ""}</td>
    <td>${MKT[b.market_type]}: ${SEL[b.selection]}</td><td>${esc(b.bookmaker)}</td>
    <td class="num">${b.odds_taken.toFixed(2)}</td>
    <td class="num">${b.closing_odds ? b.closing_odds.toFixed(2) : "—"}</td>
    <td class="num ${b.clv > 0 ? "pos" : b.clv < 0 ? "neg" : ""}">${pct(b.clv)}</td>
    <td class="num">${mxn.format(b.stake_mxn)}</td><td>${esc(b.status)}</td>
    <td class="num ${b.pnl_mxn > 0 ? "pos" : b.pnl_mxn < 0 ? "neg" : ""}">${b.pnl_mxn === null ? "—" : mxn.format(b.pnl_mxn)}</td>
    <td>${b.is_simulated ? "Simulada" : "Real"}</td></tr>`).join("");
}
function alertRow(e) { $("#bets-table tbody").innerHTML = `<tr><td colspan="11">Error: ${esc(e.message)}</td></tr>`; }

// --- Desempeño ---
async function loadStats() {
  const rows = await api("/stats").catch(() => []);
  if (!rows.length) { $("#stats-cards").innerHTML = `<p class="muted">Aún no hay apuestas registradas.</p>`; return; }
  $("#stats-cards").innerHTML = rows.map((r) => {
    const tipo = r.is_simulated ? "Simuladas" : "Reales";
    return `
    <div class="card"><h3>${tipo}: apuestas</h3><div class="v">${r.bets}</div><div class="sub">${r.won} ganadas · ${r.lost} perdidas · ${r.pending} pendientes</div></div>
    <div class="card"><h3>${tipo}: P&amp;L</h3><div class="v ${r.pnl >= 0 ? "pos" : "neg"}">${mxn.format(r.pnl)}</div><div class="sub">de ${mxn.format(r.staked)} apostados</div></div>
    <div class="card"><h3>${tipo}: yield</h3><div class="v">${pct(r.yield)}</div><div class="sub">P&amp;L / monto liquidado</div></div>
    <div class="card"><h3>${tipo}: CLV promedio</h3><div class="v ${r.avg_clv > 0 ? "pos" : "neg"}">${pct(r.avg_clv, 2)}</div><div class="sub">${pct(r.pct_clv_positive, 0)} con CLV positivo</div></div>`;
  }).join("");
}

loadFilters().then(loadOpps);
