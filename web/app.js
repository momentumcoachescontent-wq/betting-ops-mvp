// Portal sin dependencias. Habla con /api/* del mismo Worker (protegido por Cloudflare Access).
const $ = (s, el = document) => el.querySelector(s);
const fmtDate = new Intl.DateTimeFormat("es-MX", { timeZone: "America/Mexico_City", weekday: "short", day: "2-digit", month: "short", hour: "2-digit", minute: "2-digit" });
const mxn = new Intl.NumberFormat("es-MX", { style: "currency", currency: "MXN", maximumFractionDigits: 0 });
const pct = (v, d = 0) => (v === null || v === undefined ? "—" : `${(v * 100).toFixed(d)} %`);
const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[c]);
const MIN_EDGE = 0.03; // ventaja mínima para "Recomendada"

async function api(path, opts) {
  const r = await fetch(`/api${path}`, { headers: { "content-type": "application/json" }, ...opts });
  const body = await r.json().catch(() => ({}));
  if (!r.ok) throw new Error(body.error || `HTTP ${r.status}`);
  return body;
}

// ---------------------------------------------------------------------------
// Lenguaje simple
// ---------------------------------------------------------------------------
function pickText(o) {
  switch (o.selection) {
    case "home": return `Gana ${o.home_team}`;
    case "away": return `Gana ${o.away_team}`;
    case "draw": return "Empate";
    case "over": return "3 goles o más (más de 2.5)";
    case "under": return "2 goles o menos (menos de 2.5)";
  }
  return o.selection;
}
function chance(p) {
  if (p == null) return "—";
  if (p >= 0.095) return `${Math.round(p * 10)} de 10`;
  return `1 de ${Math.round(1 / p)}`;
}
const RISK = { LOW: "Bajo", MEDIUM: "Medio", HIGH: "Alto" };
const RISK_RANK = { LOW: 1, MEDIUM: 2, HIGH: 3 };

// Traduce los motivos técnicos del motor, del más grave al menos grave.
const REASONS = [
  [/sospechosamente/, "La ventaja es demasiado alta: suele ser un error de la casa o una noticia (lesión, alineación)."],
  [/no convergen/, "Nuestro modelo y el mercado no coinciden: revisa noticias antes."],
  [/sin cuota sharp/, "No hay precio de referencia confiable para comparar."],
  [/pocas casas|liquidez/, "Pocas casas la ofrecen: el precio es poco confiable."],
  [/divergen/, "Las casas no se ponen de acuerdo en el precio."],
  [/cuota alta/, "Es una sorpresa: paga mucho pero casi nunca pasa."],
  [/difiere/, "Nuestro modelo opina un poco distinto que el mercado."],
  [/72 h/, "Falta mucho para el partido: el precio aún puede cambiar."],
  [/media-alta/, "Paga bien, pero falla más veces de las que acierta."],
];
function mainReason(o) {
  const rs = o.risk_reasons || [];
  for (const [re, txt] of REASONS) if (rs.some((r) => re.test(r))) return txt;
  return null;
}

/** Criterio único: Recomendada / Con cautela / No apostar, con puntaje 0-100 y una frase. */
function assess(o) {
  const ev = o.expected_value, odds = o.best_odds, p = o.prob_final;
  const per100 = Math.round(ev * 100);
  const fair = 1 / p;
  let verdict, why;
  if (o.risk_level === "HIGH") {
    verdict = "no";
    why = mainReason(o) || "Hay demasiada incertidumbre en este partido.";
  } else if (ev >= MIN_EDGE && odds <= 5) {
    verdict = "yes";
    why = `Paga ${odds.toFixed(2)} cuando debería pagar ${fair.toFixed(2)}: a la larga ganas $${per100} por cada $100.`;
  } else if (ev >= MIN_EDGE) {
    verdict = "maybe";
    why = `Tiene ventaja, pero solo pasa ${chance(p)} veces: habrá muchas rachas perdedoras.`;
  } else if (ev >= 0.01) {
    verdict = "maybe";
    why = `Ventaja pequeña ($${per100} por cada $100). Mejor si tu casa paga ${((1 + MIN_EDGE) / p).toFixed(2)} o más.`;
  } else {
    verdict = "no";
    why = ev < 0
      ? `La casa paga menos de lo que vale: a la larga pierdes $${Math.abs(per100)} por cada $100.`
      : "No hay ventaja: es como lanzar una moneda pagando comisión.";
  }
  const penalty = { LOW: 0, MEDIUM: 10, HIGH: 40 }[o.risk_level] + (odds > 5 ? 15 : 0);
  const score = Math.max(0, Math.min(100, Math.round(50 + ev * 600 - penalty)));
  return { verdict, why, score };
}
const VERDICT = { yes: "Recomendada", maybe: "Con cautela", no: "No apostar" };

// ---------------------------------------------------------------------------
// Tablas ordenables
// ---------------------------------------------------------------------------
function makeSortable(table, getRows, render) {
  let key = null, dir = 1;
  table.querySelectorAll("th[data-sort]").forEach((th) => th.addEventListener("click", () => {
    const k = th.dataset.sort;
    dir = key === k ? -dir : (["expected_value", "score", "prob_final", "stake", "pnl_mxn", "clv"].includes(k) ? -1 : 1);
    key = k;
    table.querySelectorAll("th").forEach((x) => x.classList.remove("asc", "desc"));
    th.classList.add(dir === 1 ? "asc" : "desc");
    const rows = getRows();
    rows.sort((a, b) => {
      const x = a[k], y = b[k];
      if (x == null && y == null) return 0;
      if (x == null) return 1;
      if (y == null) return -1;
      return (typeof x === "number" ? x - y : String(x).localeCompare(String(y), "es")) * dir;
    });
    render(rows);
  }));
}

// ---------------------------------------------------------------------------
// Fondo (solo en este navegador)
// ---------------------------------------------------------------------------
const bankrollInput = $("#bankroll");
bankrollInput.value = localStorage.getItem("bankroll") || "10000";
bankrollInput.addEventListener("change", () => { localStorage.setItem("bankroll", bankrollInput.value); loadOpps(); });
const bankroll = () => Number(bankrollInput.value) || 0;

// Pestañas
document.querySelectorAll("nav button").forEach((b) => b.addEventListener("click", () => {
  document.querySelectorAll("nav button, .tab").forEach((x) => x.classList.remove("active"));
  b.classList.add("active");
  $(`#${b.dataset.tab}`).classList.add("active");
  ({ opps: loadOpps, bets: loadBets, stats: loadStats })[b.dataset.tab]();
}));

// ---------------------------------------------------------------------------
// Filtros
// ---------------------------------------------------------------------------
let filterData = { leagues: [], teams: [] };
const form = $("#filters");
function fillSelect(sel, values, keep) {
  const first = sel.options[0].outerHTML;
  sel.innerHTML = first + values.map((v) => `<option${v === keep ? " selected" : ""}>${esc(v)}</option>`).join("");
}
function refreshTeams() {
  fillSelect(form.team, filterData.teams.filter((t) => !form.league.value || t.league === form.league.value).map((t) => t.team), form.team.value);
}
async function loadFilters() {
  try {
    filterData = await api("/filters");
    fillSelect(form.league, filterData.leagues.map((l) => l.league));
    refreshTeams();
  } catch (e) { $("#opps-msg").textContent = `No se pudieron cargar los filtros: ${e.message}`; }
}
form.league.addEventListener("change", refreshTeams);
form.addEventListener("submit", (e) => { e.preventDefault(); loadOpps(); });
form.verdict.addEventListener("change", () => renderOpps(filtered()));
$("#show-all").addEventListener("click", () => {
  form.verdict.value = "all"; form.league.value = ""; form.team.value = ""; form.market.value = ""; form.window.value = "7d";
  refreshTeams();
  loadOpps();
});
$("#tech").addEventListener("change", (e) => $("#opps-table").classList.toggle("show-tech", e.target.checked));

// ---------------------------------------------------------------------------
// Oportunidades
// ---------------------------------------------------------------------------
let opps = [];
const showDone = $("#show-done");
showDone.addEventListener("change", () => renderOpps(filtered()));
const filtered = () => {
  const v = form.verdict.value;
  return opps.filter((o) => (showDone.checked || !o.has_bet)
    && (v === "all" || o.verdict === "yes" || (v === "maybe" && o.verdict === "maybe")));
};

async function loadOpps() {
  const q = new URLSearchParams({ window: form.window.value });
  for (const k of ["league", "team", "market"]) if (form[k].value) q.set(k, form[k].value);
  $("#opps-msg").textContent = "Cargando…";
  let rows;
  try { rows = await api(`/opportunities?${q}&limit=500`); }
  catch (e) { $("#opps-msg").textContent = `Error: ${e.message}`; return; }
  opps = rows.map((o) => {
    const a = assess(o);
    return {
      ...o, ...a,
      match: `${o.home_team} vs ${o.away_team}`,
      pick: pickText(o),
      risk_rank: RISK_RANK[o.risk_level],
      stake: a.verdict === "yes" ? Math.round(o.kelly_stake_pct * bankroll()) : null,
      min_odds: (1 + MIN_EDGE) / o.prob_final,
    };
  }).sort((a, b) => b.score - a.score);
  renderOpps(filtered());
}

function renderOpps(rows) {
  const counts = { yes: 0, maybe: 0, no: 0 };
  const pending = opps.filter((o) => !o.has_bet);
  pending.forEach((o) => counts[o.verdict]++);
  const done = opps.length - pending.length;
  $("#opps-msg").innerHTML = opps.length
    ? `<b class="v-yes">${counts.yes} recomendadas</b> · <b class="v-maybe">${counts.maybe} con cautela</b> · <b class="v-no">${counts.no} no apostar</b>. Actualizado: ${fmtDate.format(new Date(opps[0].calculated_at))}.`
      + (done ? ` ${done} ya simulada${done === 1 ? "" : "s"} ${showDone.checked ? "(en gris)" : "oculta" + (done === 1 ? "" : "s")}.` : "")
      + (rows.length ? "" : " Elige «Mostrar: Todo» para ver las demás.")
    : "Sin partidos con estos filtros. Presiona «Ver todo». Si sigue vacío, el motor aún no ha corrido (08:15 y 16:15).";
  $("#opps-table tbody").innerHTML = rows.map((o, i) => `<tr class="r-${o.verdict}${o.has_bet ? " done" : ""}">
    <td>${fmtDate.format(new Date(o.commence_time))}</td>
    <td>${esc(o.match)}<div class="sub">${esc(o.league)}</div></td>
    <td><b>${esc(o.pick)}</b></td>
    <td><span class="verdict ${o.verdict}" title="Puntaje ${o.score}/100">${VERDICT[o.verdict]}</span><div class="sub">${o.score}/100</div></td>
    <td class="why">${esc(o.why)}</td>
    <td class="num">${chance(o.prob_final)}<div class="sub">${pct(o.prob_final)}</div></td>
    <td class="num">${mxn.format(o.best_odds * 100)}<div class="sub">por cada $100</div></td>
    <td class="num ${o.expected_value > 0 ? "pos" : "neg"}">${o.expected_value >= 0 ? "+" : "−"}$${Math.abs(Math.round(o.expected_value * 100))}<div class="sub">por cada $100</div></td>
    <td><span class="risk ${o.risk_level}" title="${esc((o.risk_reasons || []).join("\n"))}">${RISK[o.risk_level]}</span></td>
    <td class="num">${o.stake ? mxn.format(o.stake) : "—"}</td>
    <td class="num tech">${pct(o.prob_historical, 1)}</td>
    <td class="num tech">${pct(o.prob_external, 1)}</td>
    <td class="num tech">${o.min_odds.toFixed(2)}</td>
    <td class="tech">${esc(o.best_bookmaker)} @ ${o.best_odds.toFixed(2)}</td>
    <td>${o.has_bet ? `<span class="sub">Ya simulada</span>` : `<button data-i="${i}">Simular</button>`}</td></tr>`).join("");
  currentRows = rows;
}
let currentRows = [];
makeSortable($("#opps-table"), () => [...currentRows], renderOpps);
$("#opps-table").addEventListener("click", (e) => {
  const i = e.target.dataset?.i;
  if (i !== undefined) openBet(currentRows[Number(i)]);
});

// ---------------------------------------------------------------------------
// Simulador
// ---------------------------------------------------------------------------
const dlg = $("#bet-dialog"), bf = $("#bet-form");
let current = null;
function openBet(o) {
  current = o;
  $("#bet-desc").innerHTML = `Apuestas a: <b>${esc(o.pick)}</b><br><span class="muted">${esc(o.match)} · ${fmtDate.format(new Date(o.commence_time))}</span>`;
  bf.bookmaker.value = "";
  bf.odds_taken.value = "";
  bf.stake_mxn.value = o.stake || Math.max(1, Math.round(bankroll() / 100));
  bf.is_simulated.checked = true;
  updateSummary();
  dlg.showModal();
}
function updateSummary() {
  if (!current) return;
  const p = current.prob_final, need = (1 + MIN_EDGE) / p, fair = 1 / p;
  const odds = Number(bf.odds_taken.value), stake = Number(bf.stake_mxn.value) || 0;
  let html = `<p>Estimamos que pasa <b>${chance(p)}</b> veces (${pct(p)}). Para que convenga, tu casa debe pagar <b>${need.toFixed(2)} o más</b>.</p>`;
  if (odds > 1) {
    const ev = p * odds - 1;
    const per100 = Math.abs(Math.round(ev * 100));
    html += `<p>Si aciertas recibes <b>${mxn.format(stake * odds)}</b> (ganas ${mxn.format(stake * (odds - 1))}). Si fallas pierdes ${mxn.format(stake)}.</p>`;
    html += odds >= need
      ? `<p class="ok">✓ Con ${odds.toFixed(2)} conviene: a la larga ganas $${per100} por cada $100.</p>`
      : odds >= fair
        ? `<p class="meh">≈ Con ${odds.toFixed(2)} apenas conviene: la ventaja es casi nula.</p>`
        : `<p class="bad">✗ Con ${odds.toFixed(2)} no conviene: a la larga pierdes $${per100} por cada $100.</p>`;
  } else {
    html += `<p class="muted">Escribe la cuota de tu casa para ver si conviene.</p>`;
  }
  if (bankroll() && stake > bankroll() * 0.02) html += `<p class="meh">Ojo: es más del 2 % de tu fondo (${mxn.format(bankroll() * 0.02)}).</p>`;
  $("#bet-summary").innerHTML = html;
}
// "Simulador": práctica pura; usa la cuota mínima que conviene (ventaja de 3 %).
function applySimulator() {
  if (current && bf.bookmaker.value.trim().toLowerCase() === "simulador") {
    bf.odds_taken.value = ((1 + MIN_EDGE) / current.prob_final).toFixed(2);
  }
}
bf.bookmaker.addEventListener("input", applySimulator);
bf.bookmaker.addEventListener("change", applySimulator);
bf.addEventListener("input", updateSummary);
bf.addEventListener("change", updateSummary);
dlg.addEventListener("close", async () => {
  if (dlg.returnValue !== "ok" || !current) return;
  const saved = current; // «current» puede cambiar si se abre otra mientras se guarda
  try {
    await api("/bets", { method: "POST", body: JSON.stringify({
      match_id: saved.match_id, market_type: saved.market_type, selection: saved.selection,
      bookmaker: bf.bookmaker.value, odds_taken: Number(bf.odds_taken.value), stake_mxn: Number(bf.stake_mxn.value),
      is_simulated: bf.is_simulated.checked,
      verdict: saved.verdict, score: saved.score, prob_at_bet: saved.prob_final,
      ev_at_bet: saved.prob_final * Number(bf.odds_taken.value) - 1, risk_at_bet: saved.risk_level }) });
    saved.has_bet = true;
    renderOpps(filtered());
    $("#opps-msg").textContent = "Listo: quedó guardada en «Mis apuestas» y se ocultó de esta lista.";
  } catch (e) { $("#opps-msg").textContent = `No se guardó: ${e.message}`; }
});

// ---------------------------------------------------------------------------
// Mis apuestas
// ---------------------------------------------------------------------------
const STATUS = { pending: "Pendiente", won: "Ganada", lost: "Perdida", void: "Anulada" };
let betRows = [];
$("#bet-status").addEventListener("change", loadBets);
async function loadBets() {
  const s = $("#bet-status").value;
  let rows;
  try { rows = await api(`/bets${s ? `?status=${s}` : ""}`); }
  catch (e) { $("#bets-table tbody").innerHTML = `<tr><td colspan="10">Error: ${esc(e.message)}</td></tr>`; return; }
  betRows = rows.map((b) => ({ ...b, match: `${b.home_team} vs ${b.away_team}`, pick: pickText(b) }));
  renderBets(betRows);
}
function renderBets(rows) {
  $("#bets-table tbody").innerHTML = rows.length ? rows.map((b) => `<tr>
    <td>${fmtDate.format(new Date(b.placed_at))}</td>
    <td>${esc(b.match)}${b.home_score !== null ? ` <span class="sub">(${b.home_score}-${b.away_score})</span>` : ""}</td>
    <td>${esc(b.pick)}</td><td>${esc(b.bookmaker)}</td>
    <td class="num">${b.odds_taken.toFixed(2)}</td>
    <td class="num ${b.clv > 0 ? "pos" : b.clv < 0 ? "neg" : ""}">${b.clv == null ? "<span class='sub'>al iniciar el partido</span>" : `${b.clv > 0 ? "Sí" : "No"} (${b.clv > 0 ? "+" : ""}${pct(b.clv, 1)})`}</td>
    <td class="num">${mxn.format(b.stake_mxn)}</td><td>${STATUS[b.status] ?? esc(b.status)}</td>
    <td class="num ${b.pnl_mxn > 0 ? "pos" : b.pnl_mxn < 0 ? "neg" : ""}">${b.pnl_mxn == null ? "—" : mxn.format(b.pnl_mxn)}</td>
    <td>${b.is_simulated ? "Práctica" : "Real"}</td></tr>`).join("")
    : `<tr><td colspan="10" class="muted">Aún no has guardado apuestas.</td></tr>`;
}
makeSortable($("#bets-table"), () => [...betRows], renderBets);

// ---------------------------------------------------------------------------
// ¿Cómo voy?
// ---------------------------------------------------------------------------
async function loadStats() {
  const [rows, bets] = await Promise.all([api("/stats").catch(() => []), api("/bets?all=1").catch(() => [])]);
  allBets = bets;
  if (!rows.length) { $("#stats-cards").innerHTML = `<p class="muted">Aún no hay apuestas guardadas.</p>`; renderEffectiveness(); return; }
  $("#stats-cards").innerHTML = rows.map((r) => {
    const tipo = r.is_simulated ? "Práctica" : "Dinero real";
    const settled = r.won + r.lost;
    const goal = r.is_simulated ? `<div class="sub">${Math.max(0, 50 - settled)} más para la meta de 50</div>` : "";
    return `
    <div class="card"><h3>${tipo}: apuestas</h3><div class="v">${r.bets}</div><div class="sub">${r.won} ganadas · ${r.lost} perdidas · ${r.pending} pendientes</div>${goal}</div>
    <div class="card"><h3>${tipo}: ganancia</h3><div class="v ${r.pnl >= 0 ? "pos" : "neg"}">${mxn.format(r.pnl)}</div><div class="sub">de ${mxn.format(r.staked)} apostados (${pct(r.yield, 1)})</div></div>
    <div class="card"><h3>${tipo}: ¿buen precio?</h3><div class="v ${r.avg_clv > 0 ? "pos" : r.avg_clv < 0 ? "neg" : ""}">${r.avg_clv == null ? "—" : `${r.avg_clv > 0 ? "+" : ""}${pct(r.avg_clv, 1)}`}</div><div class="sub">${r.pct_clv_positive == null ? "se mide al iniciar cada partido" : `${pct(r.pct_clv_positive)} de tus apuestas con mejor precio que el cierre`}</div></div>`;
  }).join("");
  renderEffectiveness();
}

// ---------------------------------------------------------------------------
// Efectividad (se calcula aquí con las apuestas de «Mis apuestas»)
// ---------------------------------------------------------------------------
let allBets = [];
$("#stats-type").addEventListener("change", renderEffectiveness);

const PICK_GROUP = { home: "Gana local", draw: "Empate", away: "Gana visitante", over: "Más de 2.5 goles", under: "Menos de 2.5 goles" };
function oddsBand(o) {
  if (o < 1.6) return "Favorito claro (menos de 1.60)";
  if (o < 2.2) return "Favorito (1.60 a 2.19)";
  if (o < 3.5) return "Parejo (2.20 a 3.49)";
  return "Sorpresa (3.50 o más)";
}
const signed = (v, d = 1) => (v == null ? "—" : `${v > 0 ? "+" : ""}${pct(v, d)}`);
const cls = (v) => (v > 0 ? "pos" : v < 0 ? "neg" : "");

/** Resumen de un grupo de apuestas. Solo cuentan ganadas y perdidas (las anuladas no). */
function summarize(list) {
  const settled = list.filter((b) => b.status === "won" || b.status === "lost");
  const won = settled.filter((b) => b.status === "won").length;
  const n = settled.length;
  const staked = settled.reduce((a, b) => a + b.stake_mxn, 0);
  const pnl = settled.reduce((a, b) => a + (b.pnl_mxn ?? 0), 0);
  const probs = settled.filter((b) => b.prob_at_bet != null);
  const probHit = probs.length ? probs.filter((b) => b.status === "won").length / probs.length : null;
  const withEv = settled.filter((b) => b.ev_at_bet != null);
  const clvs = settled.filter((b) => b.clv != null);
  const hit = n ? won / n : null;
  return {
    total: list.length, pending: list.filter((b) => b.status === "pending").length, n, won, hit,
    margin: n ? 1.96 * Math.sqrt(Math.max(hit * (1 - hit), 0.05) / n) : null,
    expected: probs.length ? probs.reduce((a, b) => a + b.prob_at_bet, 0) / probs.length : null,
    // acierto y margen de las MISMAS apuestas que tienen probabilidad, para comparar parejo
    probHit, probMargin: probs.length ? 1.96 * Math.sqrt(Math.max(probHit * (1 - probHit), 0.05) / probs.length) : null,
    staked, pnl, yield: staked ? pnl / staked : null,
    expPnl: withEv.length ? withEv.reduce((a, b) => a + b.stake_mxn * b.ev_at_bet, 0) : null,
    evPnl: withEv.reduce((a, b) => a + (b.pnl_mxn ?? 0), 0), // ganancia real de esas mismas apuestas
    avgOdds: n ? settled.reduce((a, b) => a + b.odds_taken, 0) / n : null,
    clv: clvs.length ? clvs.reduce((a, b) => a + b.clv, 0) / clvs.length : null,
  };
}

function breakdown(table, bets, keyFn, order) {
  const groups = new Map();
  for (const b of bets) {
    const k = keyFn(b);
    if (!groups.has(k)) groups.set(k, []);
    groups.get(k).push(b);
  }
  const keys = [...groups.keys()].sort((a, b) => (order ? order.indexOf(a) - order.indexOf(b) : String(a).localeCompare(String(b), "es")));
  const row = (label, s, extra = "") => `<tr${extra}>
    <td>${label}</td>
    <td class="num">${s.total}<div class="sub">${s.pending} pendiente${s.pending === 1 ? "" : "s"}</div></td>
    <td class="num">${s.won} de ${s.n}</td>
    <td class="num"><b>${s.hit == null ? "—" : pct(s.hit)}</b>${s.margin == null ? "" : `<div class="sub">± ${Math.round(s.margin * 100)} pts</div>`}</td>
    <td class="num">${pct(s.expected)}</td>
    <td class="num">${s.avgOdds == null ? "—" : s.avgOdds.toFixed(2)}</td>
    <td class="num ${cls(s.pnl)}">${s.n ? mxn.format(s.pnl) : "—"}</td>
    <td class="num ${cls(s.yield)}">${signed(s.yield)}</td>
    <td class="num ${cls(s.clv)}">${signed(s.clv)}</td></tr>`;
  table.innerHTML = `<thead><tr><th></th><th>Apuestas</th><th>Ganadas</th><th title="Ganadas ÷ resueltas, con su margen por suerte">% acierto</th>
    <th title="Probabilidad promedio que daba el motor">% esperado</th><th>Cuota prom.</th><th>Ganancia</th>
    <th title="Ganancia ÷ dinero apostado">Rendimiento</th><th title="Tu cuota contra la del cierre (CLV)">Buen precio</th></tr></thead><tbody>`
    + (keys.length ? keys.map((k) => row(k, summarize(groups.get(k)))).join("") + (keys.length > 1 ? row("Total", summarize(bets), ' class="total"') : "")
      : `<tr><td colspan="9" class="muted">Sin apuestas.</td></tr>`)
    + "</tbody>";
}

function renderEffectiveness() {
  const t = $("#stats-type").value;
  const bets = allBets.filter((b) => !t || (t === "sim") === b.is_simulated);
  const s = summarize(bets);

  // Rachas y caída máxima, en el orden en que se jugaron los partidos
  const settled = bets.filter((b) => b.status === "won" || b.status === "lost")
    .sort((a, b) => new Date(a.commence_time) - new Date(b.commence_time));
  let worst = 0, run = 0, cur = 0, curType = null, peak = 0, acc = 0, dd = 0;
  for (const b of settled) {
    run = b.status === "lost" ? run + 1 : 0;
    worst = Math.max(worst, run);
    cur = b.status === curType ? cur + 1 : 1;
    curType = b.status;
    acc += b.pnl_mxn ?? 0;
    peak = Math.max(peak, acc);
    dd = Math.max(dd, peak - acc);
  }
  const small = s.n < 30 ? `<div class="sub">Solo ${s.n} resueltas: con menos de 30 casi todo es suerte.</div>` : "";
  const luck = s.expPnl == null ? null : s.evPnl - s.expPnl;
  $("#stats-summary").innerHTML = `
    <div class="card"><h3>% de acierto</h3><div class="v">${s.hit == null ? "—" : pct(s.hit)}</div>
      <div class="sub">${s.won} de ${s.n} resueltas${s.margin == null ? "" : ` · margen ± ${Math.round(s.margin * 100)} pts`}</div>${small}</div>
    <div class="card"><h3>% esperado por el motor</h3><div class="v">${pct(s.expected)}</div>
      <div class="sub">${s.probHit == null || s.expected == null ? "se compara al resolverse"
        : Math.abs(s.probHit - s.expected) <= s.probMargin ? "tu acierto está dentro de lo esperado" : s.probHit > s.expected ? "aciertas más de lo esperado" : "aciertas menos de lo esperado"}</div></div>
    <div class="card"><h3>Rendimiento</h3><div class="v ${cls(s.yield)}">${signed(s.yield)}</div>
      <div class="sub">${mxn.format(s.pnl)} de ${mxn.format(s.staked)} apostados</div></div>
    <div class="card"><h3>Ganancia esperada vs real</h3><div class="v">${s.expPnl == null ? "—" : mxn.format(s.expPnl)}</div>
      <div class="sub">${luck == null ? "" : `real ${mxn.format(s.evPnl)} · ${luck >= 0 ? "buena" : "mala"} suerte de ${mxn.format(Math.abs(luck))}`}</div></div>
    <div class="card"><h3>Cuota promedio</h3><div class="v">${s.avgOdds == null ? "—" : s.avgOdds.toFixed(2)}</div>
      <div class="sub">para no perder debes acertar ${s.avgOdds ? pct(1 / s.avgOdds) : "—"}</div></div>
    <div class="card"><h3>Racha actual</h3><div class="v ${curType === "won" ? "pos" : curType === "lost" ? "neg" : ""}">${curType ? `${cur} ${curType === "won" ? "ganada" : "perdida"}${cur === 1 ? "" : "s"}` : "—"}</div>
      <div class="sub">peor racha: ${worst} perdida${worst === 1 ? "" : "s"} seguidas</div></div>
    <div class="card"><h3>Caída máxima</h3><div class="v ${dd ? "neg" : ""}">${mxn.format(-dd)}</div>
      <div class="sub">${bankroll() ? `${pct(dd / bankroll(), 1)} de tu fondo` : "desde tu mejor momento"}</div></div>`;

  const V = { yes: "Recomendada", maybe: "Con cautela", no: "No apostar" };
  breakdown($("#by-verdict"), bets, (b) => V[b.verdict] ?? "Sin dato", ["Recomendada", "Con cautela", "No apostar", "Sin dato"]);
  breakdown($("#by-pick"), bets, (b) => PICK_GROUP[b.selection] ?? b.selection, Object.values(PICK_GROUP));
  breakdown($("#by-odds"), bets, (b) => oddsBand(b.odds_taken), ["Favorito claro (menos de 1.60)", "Favorito (1.60 a 2.19)", "Parejo (2.20 a 3.49)", "Sorpresa (3.50 o más)"]);
  breakdown($("#by-league"), bets, (b) => b.league ?? "—");
}

loadFilters().then(loadOpps);
