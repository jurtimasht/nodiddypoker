// NoDiddyPoker — Diddy Rush (NDP Originals): Дидди перебегает дорогу, множитель растёт, забрать можно в любой момент.
// Вся игра — на сервере (rush.py, /api/rush): браузер показывает состояние и шлёт «ставка», «прыжок», «забрать».
// Решения Саши 2026-12-02: RTP 98% (написан на странице), четыре режима, ставка от 100 без потолка (своё число,
// кнопки ½ и 2×), незаконченный раунд ждёт игрока (открыл страницу снова — Дидди на той же полосе).
"use strict";
const KEY_PROFILE = "poker-profile";
const KEY_BET = "poker-rush-bet", KEY_MODE = "poker-rush-mode";
const load = (k) => { try { return localStorage.getItem(k) || ""; } catch (e) { return ""; } };
const save = (k, v) => { try { localStorage.setItem(k, v); } catch (e) { /* приватное окно */ } };
const $ = (id) => document.getElementById(id);
const el = (tag, cls, text) => { const n = document.createElement(tag); if (cls) n.className = cls; if (text !== undefined) n.textContent = text; return n; };
const D = (n, opt) => Dw.dAmt(n, opt || {});
const X = (x100) => `${(x100 / 100).toFixed(2)}×`;               // 231 → «2.31×»
const MODE_NAMES = { easy: "Easy", medium: "Medium", hard: "Hard", diddy: "Diddy" };
const BASE = location.pathname.replace(/\/rush$/, "");
const REDUCED = matchMedia("(prefers-reduced-motion: reduce)").matches;

let S = null;                 // ответ GET /api/rush: режимы, lock, мой раунд, баланс, история
let round = null;             // мой раунд (open — идёт; won / lost — только что закончился)
let mode = MODE_NAMES[load(KEY_MODE)] ? load(KEY_MODE) : "medium";
let busy = false;             // запрос в пути: кнопки не нажимаются второй раз
let pause = false;            // забег только что кончился: «Go» не превращается сразу в «Bet» (иначе частые нажатия ставят снова)
const PAUSE_MS = 1200;        // сколько после конца забега кнопка не нажимается
let impact = null;            // машина ещё едет к Дидди: тут прошлый (открытый) раунд. Красная полоса и «Hit!» — в момент удара
const IMPACT_MS = 300;        // = длительность .car.crash в rush.css
const KEY_SEEDS = "poker-rush-seeds";   // {ref: [lock, мой секрет]} — что браузер видел и отправил при ставке (для проверки)
let clientSeed = newSeed();

function newSeed() {
  const b = new Uint8Array(32);
  crypto.getRandomValues(b);
  return [...b].map((x) => x.toString(16).padStart(2, "0")).join("");
}

// ---------- связь ----------
async function api(path, body) {
  const opt = { headers: { "X-Profile": load(KEY_PROFILE) } };
  if (body) Object.assign(opt, { method: "POST", body: JSON.stringify(body), headers: { ...opt.headers, "Content-Type": "application/json" } });
  const r = await fetch(`${BASE}/api/rush${path}`, opt);
  if (r.status === 401) { location.href = `${BASE}/`; throw new Error("login"); }
  if (r.status === 404) throw new Error("Diddy Rush is closed.");
  if (r.status === 429) throw new Error("Slow down a little.");
  const data = await r.json().catch(() => ({}));
  if (!r.ok && !data.error) throw new Error("Something went wrong. Try again.");
  return data;
}

let toastT;
function toast(text) {
  const t = $("toast");
  t.textContent = text;
  t.hidden = false;
  clearTimeout(toastT);
  toastT = setTimeout(() => { t.hidden = true; }, 2600);
}

// ---------- дорога ----------
// Ширина полосы и тротуаров — из CSS (--lane, --curb); всё остальное считаем от них.
const px = (name) => parseFloat(getComputedStyle($("stage")).getPropertyValue(name)) || 0;
let built = null;             // для какого режима построена дорога
let carTimer = null;

function laneCount() { return S.modes[mode].lanes; }
function laneX(i) {           // центр полосы i (0 — стартовый тротуар, lanes + 1 — финиш)
  const curb = px("--curb"), lane = px("--lane");
  if (i <= 0) return curb / 2;
  if (i > laneCount()) return curb + laneCount() * lane + curb / 2;
  return curb + (i - 0.5) * lane;
}

function buildRoad() {
  const track = $("track");
  const n = laneCount(), table = S.modes[mode].table;
  track.replaceChildren();
  const start = el("div", "curb start");
  start.append(el("span", "sign", "START"));
  track.append(start);
  for (let i = 1; i <= n; i++) {
    const lane = el("div", "lane");
    lane.dataset.i = i;
    const plate = el("div", "plate", X(table[i - 1]));
    plate.dataset.notr = "";
    lane.append(el("div", "barrier"), plate);
    track.append(lane);
  }
  const fin = el("div", "curb finish");
  fin.append(el("span", "sign gold", "MAX"), el("span", "maxx", X(table[n - 1])));
  track.append(fin);
  const who = el("div", "diddy");
  who.id = "diddy";
  who.innerHTML = `<svg viewBox="-70 -70 124 128" aria-hidden="true">${ndpoDiddy(0, 0, 1)}</svg>`;
  who.append(el("span", "stars", "✦ ✦ ✦"));
  track.append(who);
  built = mode;
  startCars();
}

// где стоит Дидди и что уже перебежал: шлагбаумы и монеты на пройденных полосах
function placeDiddy(step, jump) {
  const who = $("diddy");
  if (!who) return;
  who.style.left = `${laneX(step)}px`;
  if (jump && !REDUCED) { who.classList.remove("hop"); void who.offsetWidth; who.classList.add("hop"); }
  document.querySelectorAll("#track .lane").forEach((l) => {
    const i = +l.dataset.i;
    l.classList.toggle("done", i < step || (i === step && round && round.status !== "lost" && !impact));
    l.classList.toggle("here", i === step);
    l.classList.toggle("next", round && round.status === "open" && i === step + 1);
    l.classList.toggle("hit", round && round.status === "lost" && !impact && i === step);
  });
  for (const c of document.querySelectorAll(`#track .lane[data-i="${step}"] .car:not(.crash)`)) c.remove();   // не задавить на безопасной полосе
  follow(step);
}

// камера: Дидди примерно на трети ширины, дорога не уезжает дальше краёв
function follow(step) {
  const stage = $("stage").clientWidth;
  const full = px("--curb") * 2 + laneCount() * px("--lane");
  const want = laneX(step) - stage * 0.32;
  const x = Math.max(0, Math.min(want, full - stage));
  $("track").style.transform = `translateX(${-Math.max(0, x)}px)`;
}

// машины для красоты: едут только по полосам впереди Дидди
function startCars() {
  clearInterval(carTimer);
  if (REDUCED) return;
  carTimer = setInterval(() => {
    if (document.hidden) return;
    const step = round && round.status === "open" ? round.step : round ? round.step : 0;
    const from = step + 1, n = laneCount();
    if (from > n) return;
    const i = from + Math.floor(Math.random() * Math.min(6, n - from + 1));
    const lane = document.querySelector(`#track .lane[data-i="${i}"]`);
    if (!lane || lane.querySelector(".car") || ["done", "here", "hit"].some((c) => lane.classList.contains(c))) return;
    const car = carEl();
    car.style.animationDuration = `${1.1 + Math.random() * 1.3}s`;
    car.addEventListener("animationend", () => car.remove());
    lane.append(car);
  }, 520);
}
function carEl(cls) {
  const c = el("div", "car" + (cls ? " " + cls : ""));
  const tint = ["#ffc94a", "#4cc9ff", "#ff6a3d", "#3ee08a", "#ff5a9e"][Math.floor(Math.random() * 5)];
  c.innerHTML = `<svg viewBox="-26 -40 52 80" aria-hidden="true">${ndpoCar(0, 0).replace(/#ffc94a/g, tint)}</svg>`;
  return c;
}

// машина сбивает Дидди на его полосе и останавливается у него. Полоса краснеет и «Hit!» — только когда доехала
function crash(step, prev) {
  const lane = document.querySelector(`#track .lane[data-i="${step}"]`);
  if (lane) {
    lane.querySelectorAll(".car").forEach((c) => c.remove());
    lane.append(carEl("crash"));
  }
  impact = REDUCED ? null : prev;
  const hit = () => {
    impact = null;
    if ($("diddy")) $("diddy").classList.add("flat");
    placeDiddy(step);
    render();
  };
  if (impact) setTimeout(hit, IMPACT_MS); else hit();
}

// ---------- панель ----------
function betValue() { return parseInt(String($("bet").value).replace(/[^\d]/g, ""), 10) || 0; }
function setBet(n) {
  const v = Math.max(S ? S.min : 100, Math.floor(n) || 0);
  $("bet").value = Dw.fmt(v);
  save(KEY_BET, String(v));
}
function balance() { return S && S.wallet ? S.wallet.balance : 0; }

function renderModes() {
  const box = $("modes");
  const v = impact || round;
  const locked = v && v.status === "open";
  box.replaceChildren(...Object.keys(S.modes).map((m) => {
    const b = el("button", "mode m-" + m + (m === mode ? " on" : ""));
    b.type = "button";
    b.setAttribute("role", "radio");
    b.setAttribute("aria-checked", m === mode ? "true" : "false");
    b.disabled = locked || busy;
    b.append(el("b", "", MODE_NAMES[m]), el("span", "", `${S.modes[m].chance}% · ${S.modes[m].lanes} lanes`));
    b.onclick = () => { if (mode !== m) { mode = m; save(KEY_MODE, m); round = null; buildRoad(); render(); } };
    return b;
  }));
  const t = S.modes[mode].table;
  $("modeinfo").textContent = `up to ${X(t[t.length - 1])}`;
}

function render() {
  if (!S) return;
  const view = impact || round;                        // пока машина едет — показываем прошлый (открытый) раунд
  const open = view && view.status === "open";
  $("bal").replaceChildren(Dw.coinEl(20), D(balance(), { auto: true }));
  $("betdm").replaceChildren(Dw.dmEl());
  $("betmin").textContent = `min ${Dw.fmt(S.min)}`;
  renderModes();
  for (const id of ["bet", "half", "dbl"]) $(id).disabled = open || busy;
  if (open) $("bet").value = Dw.fmt(view.bet);         // идёт раунд — в поле его ставка (её уже не поменять)
  const play = $("play"), cash = $("cash");
  if (open) {
    const t = S.modes[view.mode].table;
    const next = t[view.step];                         // множитель следующей полосы
    play.className = "play go";
    play.replaceChildren(el("b", "", "Go"), el("span", "", next ? `next ${X(next)}` : ""));
    cash.hidden = false;
    cash.disabled = busy || !!impact || view.step < 1;
    cash.replaceChildren(el("b", "", "Cash out"), view.step ? D(view.cashout) : el("span", "", "hop first"));
  } else {
    play.className = "play";
    play.replaceChildren(el("b", "", "Bet"));
    cash.hidden = true;
  }
  play.disabled = busy || pause;
  renderHud();
  renderMine();
}

function renderHud() {
  const hud = $("hud");
  if (!round) { hud.replaceChildren(el("span", "hl", `${MODE_NAMES[mode]} · ${laneCount()} lanes`), el("span", "hx", "Place a bet to start")); return; }
  const t = S.modes[round.mode].table;
  const lost = round.status === "lost" && !impact;
  const at = impact ? impact.step : round.step;          // машина ещё едет — множитель прошлой полосы
  const now = at ? t[Math.min(at, t.length) - 1] : 100;
  const lane = el("span", "hl", `Lane ${Math.min(round.step, t.length)} / ${t.length}`);
  const mult = el("span", "hx" + (lost ? " lost" : ""), lost ? "Hit!" : X(now));
  if (!lost) mult.dataset.notr = "";
  hud.replaceChildren(lane, mult);
}

function renderMine() {
  const m = S.mine;
  const box = $("mine");
  if (!m || !m.rounds) { box.replaceChildren(); return; }
  const net = el("span", m.net >= 0 ? "up" : "down");
  net.append(m.net >= 0 ? "+" : "−", D(Math.abs(m.net)));
  box.replaceChildren(el("span", "", m.rounds === 1 ? "1 run" : `${m.rounds} runs`), el("span", "", "· net "), net, el("span", "", " · best "), D(m.best));
}

function banner(r) {
  const b = $("banner");
  b.className = "banner " + r.status;
  if (r.status === "won") {
    const t = S.modes[r.mode].table;
    b.replaceChildren(el("b", "bx", X(t[r.step - 1])), D(r.payout, { plus: true }));
  } else {
    const lost = el("span", "neg");
    lost.append("−", D(r.bet));
    b.replaceChildren(el("b", "bx", "Hit!"), el("span", "", `Lane ${r.step}`), el("span", "", "·"), lost);
  }
  b.hidden = false;
}

// ---------- история и проверка ----------
function renderHistory() {
  const box = $("hlist");
  const items = (S.history || []);
  if (!items.length) { box.replaceChildren(el("p", "muted", "No runs yet.")); return; }
  box.replaceChildren(...items.map((p) => {
    const row = el("div", "hrow " + p.status);
    const t = S.modes[p.mode] ? S.modes[p.mode].table : [];
    row.append(el("span", "hm m-" + p.mode, MODE_NAMES[p.mode] || p.mode),
      el("span", "hl", p.status === "won" ? `${p.step} ${p.step === 1 ? "lane" : "lanes"} · ${X(t[p.step - 1] || 0)}` : `hit on lane ${p.step}`));
    const res = el("span", "hr");
    if (p.status === "won") res.append(D(p.payout - p.bet, { plus: true })); else res.append("−", D(p.bet));
    const v = el("button", "vf", "Verify");
    v.type = "button";
    v.onclick = () => verifyInto(p, v);
    row.append(res, v);
    return row;
  }));
}

const be32 = (n) => Uint8Array.of(n >>> 24, n >>> 16, n >>> 8, n);
// полоса машины из двух секретов — как rush.crash_lane на сервере (и verify_hand.py)
async function crashLane(p) {
  const k = S.modes[p.mode].chance / 4, n = S.modes[p.mode].lanes;
  const combined = await Fair.H("ndp/rush", Fair.unhex(p.server_seed), Fair.unhex(p.client_seed), p.ref, p.mode);
  let buf = [], ctr = 0;
  const below = async (m) => {
    const limit = 2 ** 32 - (2 ** 32 % m);
    for (;;) {
      if (!buf.length) {
        const v = new DataView((await Fair.H("ndp/stream", combined, be32(ctr++))).buffer);
        buf = [0, 4, 8, 12, 16, 20, 24, 28].map((i) => v.getUint32(i));
      }
      const x = buf.shift();
      if (x < limit) return x % m;
    }
  };
  for (let lane = 1; lane <= n; lane++) if ((await below(25)) < k) return lane;
  return n + 1;
}
function seedsLoad() { try { return JSON.parse(load(KEY_SEEDS) || "{}") || {}; } catch (e) { return {}; } }
function seedsKeep(ref, lock, seed) {
  const all = seedsLoad();
  all[ref] = [lock, seed];
  const refs = Object.keys(all);
  for (const r of refs.slice(0, Math.max(0, refs.length - 100))) delete all[r];     // хватит последних 100
  save(KEY_SEEDS, JSON.stringify(all));
}
async function verify(p) {
  if (!Fair.ok()) return { ok: false, text: "Open the site over https to verify here." };
  const mine = seedsLoad()[p.ref];                 // этот браузер ставил: сверяем с тем, что видел до ставки и отправил
  if (mine && mine[0] !== p.lock) return { ok: false, text: "✗ The fingerprint differs from the one shown before your bet." };
  if (mine && mine[1] !== p.client_seed) return { ok: false, text: "✗ Your seed is not the one your browser sent." };
  const lock = Fair.hex(await Fair.H("ndp/rush-lock", Fair.unhex(p.server_seed)));
  if (lock !== p.lock) return { ok: false, text: "✗ The server seed does not match the fingerprint shown before the bet." };
  const lane = await crashLane(p);
  if (lane !== p.crash) return { ok: false, text: `✗ The seeds give a car on lane ${lane}, the server said ${p.crash}.` };
  const n = S.modes[p.mode].lanes;
  const where = lane > n ? "no car on any lane" : `car on lane ${lane}`;
  if (p.status === "lost" && p.step !== lane) return { ok: false, text: "✗ You were hit on a different lane than the seeds say." };
  if (p.status === "won") {
    const want = Math.floor(p.bet * S.modes[p.mode].table[p.step - 1] / 100);
    if (p.step >= lane || p.payout > want) return { ok: false, text: "✗ The payout does not match the table." };
  }
  return { ok: true, text: `✓ Fair: ${where}.` };
}
async function verifyInto(p, btn) {
  btn.disabled = true;
  const r = await verify(p).catch(() => ({ ok: false, text: "Could not check this run." }));
  btn.replaceWith(Object.assign(el("span", "vres " + (r.ok ? "ok" : "bad"), r.text), { title: r.text }));
}

function renderFair() {
  $("fairlock").textContent = S.lock;
  $("fairseed").textContent = clientSeed;
  const last = S.history && S.history[0];
  const box = $("fairlast");
  if (!last) { box.replaceChildren(el("span", "muted", "No runs yet.")); return; }
  const code = (label, v) => { const k = el("div", "kv2"); const c = el("code", "", v); c.dataset.notr = ""; k.append(el("span", "", label), c); return k; };
  const v = el("button", "sm", "Verify this run");
  v.type = "button";
  v.onclick = () => verifyInto(last, v);
  box.replaceChildren(code("Server seed", last.server_seed), code("Fingerprint", last.lock), code("Your seed", last.client_seed),
    code("Run", `${last.ref} · ${last.mode}`), v);
}

// ---------- ходы ----------
async function act(path, body) {
  if (busy) return null;
  busy = true;
  render();
  try {
    const r = await api(path, body);
    if (r.wallet !== undefined) S.wallet = r.wallet;
    if (r.lock) S.lock = r.lock;
    if (r.mine) S.mine = r.mine;
    if (r.error) {
      toast(r.error);
      if (r.modes) { S = r; round = r.round; if (round) mode = round.mode; buildRoad(); placeDiddy(round ? round.step : 0); }
      return null;
    }
    return r;
  } catch (e) {
    if (e.message !== "login") toast(e.message);
    return null;
  } finally {
    busy = false;
    render();
  }
}

async function bet() {
  if (pause || busy) return;
  const amount = betValue();
  if (amount < S.min) { toast(`The smallest bet is ${Dw.fmt(S.min)}.`); setBet(S.min); return; }
  if (amount > balance()) { toast("Not enough chips on your balance."); return; }
  setBet(amount);
  $("banner").hidden = true;
  const sent = { lock: S.lock, seed: clientSeed };
  const r = await act("/start", { mode, bet: amount, client_seed: clientSeed, lock: S.lock });
  if (!r) return;
  if (r.round && r.round.ref) seedsKeep(r.round.ref, sent.lock, sent.seed);
  clientSeed = newSeed();                         // следующий раунд — новый секрет браузера
  round = r.round;
  buildRoad();
  placeDiddy(0);
  render();
}

async function go() {
  const prev = round;
  const r = await act("/step", {});
  if (!r) return;
  round = r.round;
  if (round.status === "lost") impact = prev;     // до удара полоса не красная (placeDiddy смотрит impact)
  placeDiddy(round.step, true);
  if (round.status === "lost") {
    pause = true;                                 // пока машина едет и после — новая ставка не делается
    render();
    crash(round.step, prev);
    setTimeout(() => finish(round), REDUCED ? 0 : 650);
  }
  else if (round.status === "won") finish(round);                  // последняя полоса — выигрыш забран сам
  else render();
}

async function cashout() {
  const r = await act("/cashout", {});
  if (!r) return;
  round = r.round;
  finish(round);
}

function finish(r) {
  pause = true;
  setTimeout(() => { pause = false; render(); }, PAUSE_MS);
  banner(r);
  placeDiddy(r.step);
  if (r.proof) S.history = [r.proof, ...(S.history || []).filter((p) => p.ref !== r.ref)].slice(0, 20);
  renderHistory();
  renderFair();
  render();
}

// ---------- запуск ----------
async function start() {
  $("logo").innerHTML = `<svg viewBox="-70 -70 124 128" width="30" height="30">${ndpoDiddy(0, 0, 1)}</svg>`;
  try {
    S = await api("");
  } catch (e) {
    if (e.message !== "login") { $("stage").replaceChildren(el("p", "closed", e.message)); }
    return;
  }
  round = S.round;
  if (round) mode = round.mode;                   // незаконченный раунд: Дидди ждёт на своей полосе
  setBet(+load(KEY_BET) || S.min);
  buildRoad();
  placeDiddy(round ? round.step : 0);
  render();
  renderHistory();
  renderFair();
  if (round && round.step) toast(`Welcome back — you're on lane ${round.step}.`);
}

$("half").onclick = () => setBet(betValue() / 2);
$("dbl").onclick = () => setBet(Math.min(betValue() * 2, Math.max(balance(), S ? S.min : 100)));
$("bet").addEventListener("change", () => setBet(betValue()));
$("bet").addEventListener("keydown", (e) => { if (e.key === "Enter") { e.preventDefault(); setBet(betValue()); bet(); } });
$("play").onclick = () => (round && round.status === "open" ? go() : bet());
$("cash").onclick = cashout;
document.addEventListener("keydown", (e) => {
  if (e.target.closest("input, textarea") || !$("fair").hidden || e.repeat) return;
  if (e.key === " ") { e.preventDefault(); $("play").click(); }
  if (e.key === "Enter" && round && round.status === "open") { e.preventDefault(); cashout(); }
});
const openFair = () => { renderFair(); $("fair").hidden = false; $("fairx").focus(); };
$("fairbtn").onclick = openFair;
$("pfbtn").onclick = openFair;
$("fairx").onclick = () => { $("fair").hidden = true; };
$("fair").addEventListener("click", (e) => { if (e.target === $("fair")) $("fair").hidden = true; });
document.addEventListener("keydown", (e) => { if (e.key === "Escape") $("fair").hidden = true; });
$("fairnew").onclick = () => { clientSeed = newSeed(); renderFair(); };
addEventListener("resize", () => { if (S) placeDiddy(round ? round.step : 0); });
start();
