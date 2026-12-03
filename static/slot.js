// NoDiddyPoker — Le Diddy (NDP Originals): слот 6×5. Вся игра — на сервере (slot.py, /api/slot): за один запрос
// сервер списывает ставку, разыгрывает спин целиком (с бонусом) и платит. Браузер только показывает розыгрыш по шагам:
// падение символов, выигрыши, золотые клетки, прожектор, фишки / шампанское / сейф, бесплатные спины.
// Решения Саши 2026-12-02: символы, RTP 98%, меню покупки как у Le Bandit, потолок 10 000 ставок.
"use strict";
const KEY_PROFILE = "poker-profile";
const KEY_BET = "poker-slot-bet", KEY_TURBO = "poker-slot-turbo";
const KEY_SEEDS = "poker-slot-seeds";   // {ref: [lock, мой секрет]} — что браузер видел и отправил при спине (для проверки)
const load = (k) => { try { return localStorage.getItem(k) || ""; } catch (e) { return ""; } };
const save = (k, v) => { try { localStorage.setItem(k, v); } catch (e) { /* приватное окно */ } };
const $ = (id) => document.getElementById(id);
const el = (tag, cls, text) => { const n = document.createElement(tag); if (cls) n.className = cls; if (text !== undefined) n.textContent = text; return n; };
const D = (n, opt) => Dw.dAmt(n, { auto: true, ...(opt || {}) });
const BASE = location.pathname.replace(/\/slot$/, "");
const REDUCED = matchMedia("(prefers-reduced-motion: reduce)").matches;
const COLS = 6, ROWS = 5, CELLS = 30;
const NAMES = { t: "10", j: "J", q: "Q", k: "K", a: "A", chain: "Gold chain", mic: "Microphone", oil: "Baby oil",
  cash: "Money stack", shades: "Sunglasses", wild: "Wild", bag: "Scatter", spot: "Spotlight" };
const BONUS_NAMES = { after: "After Party", white: "White Party", main: "Main Stage" };
const PAYERS = ["shades", "cash", "oil", "mic", "chain", "a", "k", "q", "j", "t"];        // таблица: дорогие сверху
const SIZES = ["5", "6", "7", "8", "9–10", "11–12", "13+"];

let S = null;                 // GET /api/slot
let mode = "spin";            // spin / hunt / spot — включённый режим спинов (hunt и spot — из меню покупки)
let playing = false, skip = false, turbo = load(KEY_TURBO) === "1";
let clientSeed = newSeed();
let shownBalance = null;      // баланс на экране во время показа (до выплаты)

function newSeed() {
  const b = new Uint8Array(32);
  crypto.getRandomValues(b);
  return [...b].map((x) => x.toString(16).padStart(2, "0")).join("");
}

// ---------- связь ----------
async function api(path, body) {
  const opt = { headers: { "X-Profile": load(KEY_PROFILE) } };
  if (body) Object.assign(opt, { method: "POST", body: JSON.stringify(body), headers: { ...opt.headers, "Content-Type": "application/json" } });
  const r = await fetch(`${BASE}/api/slot${path}`, opt);
  if (r.status === 401) { location.href = `${BASE}/`; throw new Error("login"); }
  if (r.status === 404) throw new Error("Le Diddy is closed.");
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

// ---------- время: Turbo — вдвое быстрее, клик во время показа — сразу к итогу ----------
function wait(ms) {
  if (skip || REDUCED) return Promise.resolve();
  return new Promise((ok) => setTimeout(ok, turbo ? ms / 2.2 : ms));
}

// ---------- поле ----------
const board = () => $("board");
function buildBoard() {
  const b = board();
  b.replaceChildren();
  for (let i = 0; i < CELLS; i++) {
    const c = el("div", "cell");
    c.dataset.i = i;
    c.append(el("div", "sym"), el("div", "rev"));
    b.append(c);
  }
}
const cell = (i) => board().children[i];
function setSym(i, sym, drop, delay) {
  const c = cell(i), s = c.querySelector(".sym");
  s.innerHTML = ldSymbol(sym);
  s.dataset.sym = sym;
  c.title = NAMES[sym];
  c.classList.remove("win", "gone");
  s.classList.remove("drop");
  if (drop && !skip && !REDUCED) {
    void s.offsetWidth;
    s.style.animationDelay = `${delay || 0}ms`;
    s.classList.add("drop");
  }
}
function showGrid(grid, dropCells) {
  grid.forEach((sym, i) => {
    const r = i % ROWS, c = Math.floor(i / ROWS);
    const drop = !dropCells || dropCells.has(i);
    setSym(i, sym, drop, (turbo ? 15 : 35) * c + (turbo ? 10 : 25) * (ROWS - r));
  });
}
function setGold(gold) {
  for (let i = 0; i < CELLS; i++) cell(i).classList.toggle("gold", gold.has(i));
}
function clearReveal() {
  for (let i = 0; i < CELLS; i++) { const r = cell(i).querySelector(".rev"); r.replaceChildren(); r.className = "rev"; }
  board().classList.remove("lit");
  document.querySelectorAll(".cell.spot").forEach((c) => c.classList.remove("spot"));
}

// ---------- выигрыш на экране ----------
let winX100 = 0, winBet = 0;
const MAX_X100 = 1_000_000;
const chipsFor = (bet, x100) => Math.floor(bet * Math.min(x100, MAX_X100) / 100);
function addWin(x100) {
  winX100 = Math.min(MAX_X100, winX100 + x100);
  renderWin(true);
}
function renderWin(bump) {
  const v = $("win");
  v.replaceChildren(winX100 ? D(chipsFor(winBet, winX100)) : "—");
  if (bump && !skip) { v.classList.remove("bump"); void v.offsetWidth; v.classList.add("bump"); }
}
// Выигрыш группы — сумма в Đ над группой (не на символах): по центру группы, над её верхней клеткой.
function floatWin(cells, x100, big) {
  if (skip || REDUCED) return;
  const b = board(), box = b.getBoundingClientRect();
  let l = Infinity, r = -Infinity, t = Infinity, bt = -Infinity;
  for (const i of cells) {
    const c = cell(i).getBoundingClientRect();
    l = Math.min(l, c.left); r = Math.max(r, c.right); t = Math.min(t, c.top); bt = Math.max(bt, c.bottom);
  }
  const f = el("div", "float" + (big ? " big" : ""));
  f.dataset.notr = "";
  f.append("+", D(chipsFor(winBet, x100)));
  const x = ((l + r) / 2 - box.left) / box.width * 100;
  f.style.left = `${Math.min(84, Math.max(16, x))}%`;
  let top = Math.max(0, t - box.top) / box.height * 100;
  if (top < 14) {                                       // над группой места нет: под ней (если она не во всю высоту)
    const bot = (bt - box.top) / box.height * 100;
    if (bot < 84) top = bot;
    f.classList.add("low");
  }
  f.style.top = `${top}%`;
  b.append(f);
  setTimeout(() => f.remove(), 1300);
}
function message(html, ms) {
  const m = $("msg");
  m.replaceChildren(...html);
  m.hidden = false;
  return wait(ms).then(() => { m.hidden = true; });
}

// ---------- показ розыгрыша ----------
async function playSpin(rec, carried) {
  clearReveal();
  const gold = new Set(carried);
  setGold(gold);
  showGrid(rec.grid);
  await wait(520);
  let grid = rec.grid;
  for (const t of rec.tumbles) {
    const cells = new Set();
    for (const [sym, cs, x] of t.wins) {
      cs.forEach((i) => { cells.add(i); cell(i).classList.add("win"); });
      floatWin(cs, x);
      addWin(x);
    }
    await wait(620);
    cells.forEach((i) => { gold.add(i); cell(i).classList.add("gone"); });
    setGold(gold);
    await wait(240);
    // новые сверху: в каждом столбце столько, сколько исчезло; остальные сдвигаются вниз
    const drops = new Set();
    for (let c = 0; c < COLS; c++) {
      const k = [...cells].filter((i) => Math.floor(i / ROWS) === c).length;
      for (let r = 0; r < ROWS; r++) if (r < k || t.grid[c * ROWS + r] !== grid[c * ROWS + r]) drops.add(c * ROWS + r);
    }
    showGrid(t.grid, drops);
    grid = t.grid;
    await wait(420);
  }
  if (rec.forced !== undefined) { setSym(rec.forced, "spot", true, 0); await wait(300); }
  if (rec.reveal.length) {
    const spot = rec.final.indexOf("spot");
    if (spot >= 0) cell(spot).classList.add("spot");
    board().classList.add("lit");
    await wait(700);
    const g = [...gold].sort((a, b) => a - b);
    for (let k = 0; k < rec.reveal.length; k++) {
      const round = rec.reveal[k];
      for (const i of g) {
        const item = round.items[i];
        if (!item) continue;
        const r = cell(i).querySelector(".rev");
        r.className = "rev on " + item[0];
        r.innerHTML = ldReveal(item);
        await wait(70);
      }
      await wait(450);
      if (round.mult > 1) { message([el("b", "", `×${round.mult}`), el("span", "", "Champagne pop!")], 700); await wait(700); }
      if (round.x100) { floatWin(g, round.x100, true); addWin(round.x100); }
      await wait(650);
      if (k + 1 < rec.reveal.length) {
        await message([el("b", "", "Safe!"), el("span", "", "The squares open again")], 750);
        for (const i of g) {                                // сейфы остаются, остальные клетки открываются заново
          const r = cell(i).querySelector(".rev");
          if (!r.classList.contains("safe")) { r.replaceChildren(); r.className = "rev"; }
        }
      }
    }
    await wait(500);
  }
}

async function playBonus(bonus) {
  const n = bonus.spins.length, total = S.bonuses[bonus.kind];
  $("stage").classList.add("free", "k-" + bonus.kind);
  await message([el("b", "", BONUS_NAMES[bonus.kind]), el("span", "", `${total} free spins`)], 1600);
  let carried = [];
  for (let s = 0; s < n; s++) {
    $("fs").hidden = false;
    $("fs").textContent = `Free spin ${s + 1} / ${total}`;
    const rec = bonus.spins[s];
    await playSpin(rec, carried);
    carried = bonus.kind === "after" && rec.reveal.length ? [] : rec.gold;
    await wait(300);
  }
  $("fs").hidden = true;
  $("stage").classList.remove("free", "k-after", "k-white", "k-main");
}

async function playResult(res, bet) {
  winX100 = 0;
  winBet = bet;
  renderWin(false);
  if (res.base) await playSpin(res.base, []);
  if (res.bonus) {
    if (res.base) await message([el("b", "", "Free spins!"), el("span", "", `${res.base.bags} scatters`)], 1300);
    await playBonus(res.bonus);
  }
  winX100 = Math.min(res.x100, MAX_X100);
  renderWin(false);
  const x = res.x100 / 100;
  if (res.capped) await message([el("b", "", "MAX WIN"), D(chipsFor(bet, res.x100))], 2200);
  else if (x >= 10 * (S.modes[res.mode] || 1)) {
    const word = x >= 200 ? "DIDDY WIN" : x >= 50 ? "MEGA WIN" : "BIG WIN";
    skip = false;                                      // большой выигрыш показываем всегда
    await message([el("b", "", word), D(chipsFor(bet, res.x100))], 1800);
  }
}

// ---------- панель ----------
function betValue() { return parseInt(String($("bet").value).replace(/[^\d]/g, ""), 10) || 0; }
function setBet(n) {
  const v = Math.max(S ? S.min : 100, Math.floor(n) || 0);
  $("bet").value = Dw.fmt(v);
  save(KEY_BET, String(v));
  render();
}
const balance = () => (S && S.wallet ? S.wallet.balance : 0);

function render() {
  if (!S) return;
  $("bal").replaceChildren(Dw.coinEl(20), D(shownBalance ?? balance()));
  $("betdm").replaceChildren(Dw.dmEl());
  $("betmin").textContent = `min ${Dw.fmt(S.min)}`;
  $("maxw").textContent = `Max win ${Dw.fmt(S.max_x)}×`;
  for (const id of ["bet", "half", "dbl", "buybtn"]) $(id).disabled = playing;
  const cost = betValue() * (S.modes[mode] || 1);
  const sp = $("spin");
  sp.className = "spin" + (playing ? " skip" : "") + (mode !== "spin" ? " m-" + mode : "");
  sp.replaceChildren(el("b", "", playing ? "Skip" : "Spin"), playing ? "" : D(cost));
  const chip = $("modechip");
  chip.hidden = mode === "spin";
  if (mode !== "spin") {
    const off = el("button", "off", "✕");
    off.type = "button";
    off.title = "Back to normal spins";
    off.onclick = () => { mode = "spin"; render(); };
    off.disabled = playing;
    chip.replaceChildren(el("span", "", mode === "hunt" ? "Hunt spins · 3× bet" : "Spotlight spins · 50× bet"), off);
  }
  $("turbo").checked = turbo;
  renderMine();
}
function renderMine() {
  const m = S.mine, box = $("mine");
  if (!m || !m.rounds) { box.replaceChildren(); return; }
  const net = el("span", m.net >= 0 ? "up" : "down");
  net.append(m.net >= 0 ? "+" : "−", D(Math.abs(m.net)));
  box.replaceChildren(el("span", "", m.rounds === 1 ? "1 spin" : `${m.rounds} spins`), el("span", "", "· net"), net,
    el("span", "", "· best"), D(m.best));
}

// ---------- меню покупки ----------
// «Купить» (100× и 250× ставки) не списывает сразу: на карточке появляется «Купить за Đ…?» — «Купить» / «Отмена».
let buyAsk = null;
function renderBuy() {
  const bet = betValue();
  const cards = [
    ["hunt", "Hunt spins", "Each spin costs 3× and finds free spins much more often.", "Activate"],
    ["spot", "Spotlight spins", "Each spin costs 50× and a spotlight lands every time.", "Activate"],
    ["after", "After Party", "8 free spins. Gold squares stay until a spotlight uses them.", "Buy"],
    ["white", "White Party", "12 free spins. Gold squares stay even after a spotlight.", "Buy"],
  ];
  $("buycards").replaceChildren(...cards.map(([m, name, text, btn]) => {
    const c = el("div", "card c-" + m);
    const art = el("div", "cart");
    art.innerHTML = m === "hunt" ? ldSymbol("bag") : m === "spot" ? ldSymbol("spot") : ldSymbol("wild");
    const price = el("div", "price");
    price.append(D(bet * S.modes[m]), el("span", "pm", `${S.modes[m]}× bet`));
    c.append(el("h3", "", name), art, el("p", "", text), price);
    if (buyAsk === m) {
      const ask = el("p", "ask");
      ask.append("Buy for ", D(bet * S.modes[m]), "?");
      const yes = el("button", "go buyit", "Buy"), no = el("button", "go no", "Cancel");
      yes.type = no.type = "button";
      yes.onclick = () => { buyAsk = null; $("buy").hidden = true; spin(m, bet); };
      no.onclick = () => { buyAsk = null; renderBuy(); };
      const row = el("div", "confirm");
      row.append(no, yes);
      setTimeout(() => row.scrollIntoView({ block: "nearest" }), 0);    // низкий экран: окно прокручивается к «Купить»
      c.classList.add("asking");
      c.append(ask, row);
      return c;
    }
    const b = el("button", "go " + (btn === "Buy" ? "buyit" : "act"), mode === m ? "Active" : btn);
    b.type = "button";
    b.onclick = () => {
      if (btn === "Buy") { buyAsk = m; renderBuy(); return; }
      $("buy").hidden = true;
      mode = mode === m ? "spin" : m; render();
    };
    c.append(b);
    return c;
  }));
}

// ---------- таблица выплат ----------
function renderPay() {
  const box = $("paybody");
  const t = el("table", "ptab");
  const head = el("tr");
  head.append(el("th", "", ""), ...SIZES.map((s) => el("th", "", s)));
  t.append(head);
  for (const s of PAYERS) {
    const tr = el("tr");
    const sym = el("td", "psym");
    sym.innerHTML = ldSymbol(s);
    sym.title = NAMES[s];
    tr.append(sym, ...S.pay[s].map((x) => el("td", "", ldX(x))));
    t.append(tr);
  }
  const rule = (sym, text) => {
    const r = el("div", "prule");
    const i = el("span", "pic");
    i.innerHTML = sym.startsWith("<") ? sym : ldSymbol(sym);
    r.append(i, el("p", "", text));
    return r;
  };
  box.replaceChildren(
    el("p", "muted", "Pays for groups of 5 or more of the same symbol touching up, down, left or right, in times your bet. Winning symbols vanish and new ones fall in."),
    t,
    rule("wild", "Wild joins any group."),
    rule(ldReveal(["gold", 2500]), "Every winning square turns gold."),
    rule("spot", "Spotlight: every gold square opens a Đ chip (bronze, silver or gold), a champagne pop or a safe."),
    rule(ldReveal(["pop", 5]), "Champagne pop multiplies all chips on the board."),
    rule(ldReveal(["safe", 0]), "Safe banks the chips and the squares open again."),
    rule("bag", "3 scatters: After Party, 8 free spins, gold stays until a spotlight uses it. 4: White Party, 12 free spins, gold stays for good. 5: Main Stage, 12 free spins with a spotlight every spin."),
    el("p", "muted", `98% return to player for every way to play. Max win ${Dw.fmt(S.max_x)}× the bet.`),
  );
}

// ---------- история и честность ----------
function renderHistory() {
  const box = $("hlist"), items = S.history || [];
  if (!items.length) { box.replaceChildren(el("p", "muted", "No spins yet.")); return; }
  box.replaceChildren(...items.map((p) => {
    const row = el("div", "hrow" + (p.payout > p.cost ? " up" : p.payout ? " some" : ""));
    const what = p.mode === "after" || p.mode === "white" ? BONUS_NAMES[p.mode] : p.mode === "hunt" ? "Hunt spin" : p.mode === "spot" ? "Spotlight spin" : "Spin";
    const name = el("span", "hm", what);
    if (p.bonus && p.mode !== p.bonus) name.append(el("i", "hb", BONUS_NAMES[p.bonus]));
    const res = el("span", "hr");
    res.append(D(p.payout), el("span", "hx", ` · ${ldX(p.x100)}`));
    const cost = el("span", "hc");
    cost.append("−", D(p.cost));
    const rp = el("button", "vf", "Replay");
    rp.type = "button";
    rp.onclick = () => replay(p);
    row.append(name, cost, res, rp);
    return row;
  }));
}
async function replay(p) {
  if (playing) return;
  let r;
  try { r = await api(`/replay/${p.ref.split(":")[1]}`); } catch (e) { toast(e.message); return; }
  if (r.error) { toast(r.error); return; }
  playing = true; skip = false; render();
  const st = $("stage").getBoundingClientRect();
  if (st.top < 0 || st.bottom > innerHeight) {          // поле за краем экрана: сначала к нему, потом повтор
    $("stage").scrollIntoView({ behavior: REDUCED ? "auto" : "smooth", block: "start" });
    await new Promise((ok) => setTimeout(ok, REDUCED ? 0 : 450));
  }
  await playResult(r.spin, p.bet);
  playing = false; render();
}
function seedsLoad() { try { return JSON.parse(load(KEY_SEEDS) || "{}") || {}; } catch (e) { return {}; } }
function seedsKeep(ref, lock, seed) {
  const all = seedsLoad();
  all[ref] = [lock, seed];
  const refs = Object.keys(all);
  for (const r of refs.slice(0, Math.max(0, refs.length - 100))) delete all[r];     // хватит последних 100
  save(KEY_SEEDS, JSON.stringify(all));
}
async function verifyLock(p) {
  if (!Fair.ok()) return "Open the site over https to verify here.";
  const mine = seedsLoad()[p.ref];                   // этот браузер крутил: сверяем с тем, что видел до спина и отправил
  if (mine && mine[0] !== p.lock) return "✗ The fingerprint differs from the one shown before your spin.";
  if (mine && mine[1] !== p.client_seed) return "✗ Your seed is not the one your browser sent.";
  const lock = Fair.hex(await Fair.H("ndp/slot-lock", Fair.unhex(p.server_seed)));
  return lock === p.lock ? "✓ The server seed matches the fingerprint shown before the spin." : "✗ The server seed does not match the fingerprint.";
}
function renderFair() {
  $("fairlock").textContent = S.lock;
  $("fairseed").textContent = clientSeed;
  const last = S.history && S.history[0], box = $("fairlast");
  if (!last) { box.replaceChildren(el("span", "muted", "No spins yet.")); return; }
  const code = (label, v) => { const k = el("div", "kv2"); const c = el("code", "", v); c.dataset.notr = ""; k.append(el("span", "", label), c); return k; };
  const v = el("button", "sm", "Check the fingerprint");
  v.type = "button";
  v.onclick = async () => { v.replaceWith(el("span", "vres", await verifyLock(last))); };
  const dl = el("a", "sm", "Download proof");
  dl.href = URL.createObjectURL(new Blob([JSON.stringify(last, null, 2)], { type: "application/json" }));
  dl.download = `le-diddy-${last.ref.replace(":", "-")}.json`;
  box.replaceChildren(code("Server seed", last.server_seed), code("Fingerprint", last.lock), code("Your seed", last.client_seed),
    code("Spin", `${last.ref} · ${last.mode}`), v, dl);
}

// ---------- спин ----------
async function spin(buyMode, buyBet) {
  if (playing) { skip = true; return; }
  const m = buyMode || mode, bet = buyBet || betValue();
  if (bet < S.min) { toast(`The smallest bet is ${Dw.fmt(S.min)}.`); setBet(S.min); return; }
  const cost = bet * S.modes[m];
  if (cost > balance()) { toast("Not enough chips on your balance."); return; }
  playing = true;
  skip = false;
  shownBalance = balance() - cost;
  render();
  let r;
  const sent = { lock: S.lock, seed: clientSeed };
  try {
    r = await api("/spin", { mode: m, bet, client_seed: sent.seed, lock: sent.lock });
  } catch (e) {
    if (e.message !== "login") toast(e.message);
    playing = false; shownBalance = null; render();
    return;
  }
  if (r.error) {
    toast(r.error);
    if (r.modes) S = r;
    playing = false; shownBalance = null; render();
    return;
  }
  if (r.proof && r.proof.ref) seedsKeep(r.proof.ref, sent.lock, sent.seed);
  clientSeed = newSeed();
  S.lock = r.lock;
  await playResult(r.spin, bet);
  S.wallet = r.wallet;
  S.mine = r.mine;
  S.history = [r.proof, ...(S.history || [])].slice(0, 20);
  shownBalance = null;
  playing = false;
  skip = false;
  render();
  renderHistory();
  renderFair();
}

// ---------- запуск ----------
async function start() {
  $("logo").innerHTML = ldSymbol("wild");
  $("mascot").innerHTML = `<svg viewBox="-70 -70 124 128">${ndpoDiddy(0, 0, 1)}</svg>`;
  buildBoard();
  try {
    S = await api("");
  } catch (e) {
    if (e.message !== "login") $("stage").replaceChildren(el("p", "closed", e.message));
    return;
  }
  const keep = +load(KEY_BET);
  $("bet").value = Dw.fmt(Math.max(S.min, keep || S.min));
  const demo = ["shades", "cash", "oil", "mic", "chain", "a", "k", "q", "j", "t", "wild", "bag", "spot"];
  showGrid(Array.from({ length: CELLS }, (_, i) => demo[(i * 7 + Math.floor(i / 5) * 3) % demo.length]));
  render();
  renderHistory();
  renderFair();
  renderWin(false);
}

$("half").onclick = () => setBet(betValue() / 2);
$("dbl").onclick = () => setBet(Math.min(betValue() * 2, Math.max(balance(), S ? S.min : 100)));
$("bet").addEventListener("change", () => setBet(betValue()));
$("bet").addEventListener("input", () => render());
$("bet").addEventListener("keydown", (e) => { if (e.key === "Enter") { e.preventDefault(); setBet(betValue()); spin(); } });
$("spin").onclick = () => spin();
$("stage").addEventListener("click", () => { if (playing) skip = true; });
$("turbo").onchange = () => { turbo = $("turbo").checked; save(KEY_TURBO, turbo ? "1" : ""); };
const open = (id, fill) => { fill(); $(id).hidden = false; $(id).querySelector("[data-close]").focus(); };
$("buybtn").onclick = () => { buyAsk = null; open("buy", renderBuy); };
$("paybtn").onclick = () => open("pay", renderPay);
$("fairbtn").onclick = () => open("fair", renderFair);
$("pfbtn").onclick = () => open("fair", renderFair);
$("fairnew").onclick = () => { clientSeed = newSeed(); renderFair(); };
document.querySelectorAll(".ov").forEach((o) => {
  o.addEventListener("click", (e) => { if (e.target === o || e.target.closest("[data-close]")) o.hidden = true; });
});
document.addEventListener("keydown", (e) => {
  if (e.key === "Escape") document.querySelectorAll(".ov").forEach((o) => { o.hidden = true; });
  if (e.target.closest("input, textarea") || [...document.querySelectorAll(".ov")].some((o) => !o.hidden) || e.repeat) return;
  if (e.key === " ") { e.preventDefault(); spin(); }
});
start();
