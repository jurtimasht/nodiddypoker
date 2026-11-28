// NoDiddyPoker — лобби: вход / регистрация, ник, фото профиля, столы, таблица лидеров, инструменты хозяина.
// После входа сервер даёт ключ входа: он хранится в этом браузере (localStorage) и отправляется в заголовке X-Profile.

const $ = (id) => document.getElementById(id);
const KEY_PROFILE = "poker-profile";
function load(key) { try { return localStorage.getItem(key) || ""; } catch (e) { return ""; } }
function save(key, value) { try { value ? localStorage.setItem(key, value) : localStorage.removeItem(key); } catch (e) {} }

let data = null;
const fmt = (n) => Number(n).toLocaleString("en-US");

function el(tag, className, text) {
  const node = document.createElement(tag);
  if (className) node.className = className;
  if (text !== undefined) node.textContent = text;
  return node;
}

let toastTimer;
function toast(text) {
  const t = $("toast");
  t.textContent = text;
  t.classList.add("show");
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => t.classList.remove("show"), 3000);
}

function hue(name) {
  let h = 0;
  for (const ch of name) h = (h * 31 + ch.codePointAt(0)) % 360;
  return h;
}

// Кружок с фото (или первой буквой ника)
function avatar(name, url, size) {
  const a = el("span", "ava");
  a.style.width = a.style.height = size + "px";
  if (url) a.style.backgroundImage = `url("${url}")`;
  else {
    a.textContent = [...name][0].toUpperCase();
    a.style.background = `hsl(${hue(name)} 45% 38%)`;
    a.style.fontSize = Math.round(size * 0.42) + "px";
  }
  return a;
}

async function api(method, url, body, type) {
  const headers = { "X-Profile": load(KEY_PROFILE) };
  if (body !== undefined) headers["Content-Type"] = type || "application/json";
  const res = await fetch(url, { method, headers, body: type ? body : body === undefined ? undefined : JSON.stringify(body) });
  const json = await res.json().catch(() => ({}));
  if (!res.ok) throw new Error(json.error || "Error " + res.status);
  return json;
}

// Сообщение об ошибке профиля: в окне профиля, а если оно закрыто — всплывающей строкой
function message(text) {
  $("msg").textContent = text || "";
  if (text && $("profiledlg").hidden) toast(text);
}

async function refresh() {
  try {
    data = await api("GET", "api/lobby");
    render();
  } catch (e) { message(e.message); }
}

// ---------- что за стол ----------
// Вид игры: hold'em / omaha / bomb pot (кнопки на вкладке Cash game)
const KINDS = [
  { id: "holdem", title: "Hold'em", desc: "No-limit, 2 cards. The classic." },
  { id: "omaha", title: "Omaha", desc: "Pot-limit, 4 cards, use exactly 2." },
  { id: "bomb", title: "Bomb Pot", desc: "Everyone puts 5 BB, straight to the flop, two boards." },
];
function kindOf(t) { return t.bomb ? "bomb" : (t.game === "plo4" || t.game === "plo5") ? "omaha" : "holdem"; }
const isHU = (t) => t.seats === 2;
// All-in or Fold — своя страница (#aof); в Cash его нет. VIP — крупные ставки, своя группа в Cash
const cashTables = () => data.tables.filter((t) => !t.aof);
const aofTables = () => data.tables.filter((t) => t.aof)
  .sort((a, b) => (b.seated.length > 0) - (a.seated.length > 0) || b.seated.length - a.seated.length);
// Ставки в Cash: «All stakes», каждая ставка обычных столов (50/100, 100/200, …) и «👑 VIP»
function stakeList() {
  const sbs = [...new Set(cashTables().filter((t) => !t.vip).map((t) => t.sb))].sort((a, b) => a - b);
  return [["all", "All stakes"], ...sbs.map((sb) => [String(sb), `${fmt(sb)}/${fmt(sb * 2)}`]),
          ...(cashTables().some((t) => t.vip) ? [["vip", "VIP"]] : [])];
}
const stakePass = (t, st) => st === "all" || (st === "vip" ? Boolean(t.vip) : !t.vip && String(t.sb) === st);
function selectedStake() {
  const st = load("poker-stake") || "all";
  return stakeList().some(([id]) => id === st) ? st : "all";
}
// кнопки ставок (компьютер — в таблице Cash, телефон — над списком столов)
function stakeChips(onPick) {
  const st = selectedStake();
  const box = el("div", "rd-filter stakes");
  box.setAttribute("role", "tablist");
  for (const [id, title] of stakeList()) {
    const n = cashTables().filter((t) => stakePass(t, id)).reduce((s, t) => s + t.seated.length, 0);
    const b = el("button", "rd-f" + (id === st ? " on" : "") + (id === "vip" ? " vipf" : ""));
    b.type = "button";
    b.setAttribute("role", "tab");
    b.setAttribute("aria-selected", id === st ? "true" : "false");
    if (id === "vip") b.append(el("span", "crown", "👑"), " ");
    b.append(title);
    if (n) b.append(el("span", "n", String(n)));
    b.onclick = () => { save("poker-stake", id); onPick(); };
    box.append(b);
  }
  return box;
}
// бай-ин в BB: «100–200 BB»
const buyBB = (t) => t.buyins ? `${t.buyins[0] / t.bb}–${t.buyins[t.buyins.length - 1] / t.bb} BB` : `from ${t.min_buyin / t.bb} BB`;
const freeSeats = (t) => t.seats - t.seated.length;

// Название стола: «Hold'em #1» → «Hold'em» + серое «#1»; heads-up → красная метка
function tableName(t) {
  const box = el("div", "tname");
  let name = t.name, num = "";
  const m = /^(.*?)\s*(#\d+)$/.exec(name);
  if (m) { name = m[1]; num = m[2]; }
  if (isHU(t)) name = name.replace(/\s*heads[- ]?up\s*/i, " ").trim();
  box.append(name);
  if (num) box.append(el("span", "num", num));
  if (isHU(t)) box.append(el("span", "hu", "Heads-up"));
  if (t.vip) box.append(el("span", "vipb", "👑 VIP"));
  if (t.aof) box.append(el("span", "aofb", "AoF"));
  return box;
}

// Что происходит за столом, словами
function tableState(t) {
  const n = t.seated.length;
  if (n === 0) return el("span", "state empty", isHU(t) ? "Empty — 1 vs 1" : "Empty — needs 2 players to start");
  if (n === 1) return el("span", "state wait", isHU(t) ? `${t.seated[0].name} is waiting for an opponent` : `${t.seated[0].name} is waiting — needs 1 more`);
  if (n >= t.seats) return el("span", "state live-hand", "Full · playing");
  return el("span", "state live-hand", "Playing now");
}

// Самый людный обычный стол со свободным местом (не heads-up): сначала выбранной игры, иначе любой
function quickTable(kind, aof = false, stake = "all") {
  const pick = (list) => list.filter((t) => !isHU(t) && freeSeats(t) > 0 && !seatedAt(t.id))
    .sort((a, b) => b.seated.length - a.seated.length)[0];
  if (aof) return pick(aofTables());
  const pool = cashTables().filter((t) => stakePass(t, stake));
  return (kind && pick(pool.filter((t) => kindOf(t) === kind))) || pick(pool) || pick(cashTables());
}

const tableLink = (t) => `table?t=${encodeURIComponent(t.id)}`;

// Строка стола: название, правила, кто сидит, Join / Back
function tableRow(t, opts = {}) {
  const here = seatedAt(t.id);
  const row = el("div", "trow" + (here ? " mine" : "") + (isHU(t) ? " hu-row" : "") + (t.seated.length ? "" : " is-empty")
    + (t.vip ? " vip" : "") + (t.aof ? " aof" : ""));
  const info = el("div", "tinfo");
  const names = t.seated.map((p) => p.name).join(", ");
  const meta = el("div", "tmeta");
  meta.append(tableState(t), el("span", "mcount", `${t.seated.length}/${t.seats}` + (names ? ` · ${names}` : "")));
  if (opts.buy) meta.append(el("span", "buy", "· " + (t.aof ? `stack ${fmt(t.min_buyin)} (${t.min_buyin / t.bb} BB) · auto rebuy`
    : t.buyins ? `buy-in ${t.buyins.map(short).join(" / ")}` : `buy-in from ${short(t.min_buyin)}`)));
  info.append(tableName(t), el("div", "tstakes", gameText(t, opts.short)), meta);
  const who = el("div", "twho");
  const faces = el("div", "faces");
  t.seated.slice(0, 7).forEach((p) => { const a = avatar(p.name, p.avatar, 28); a.title = p.name; faces.append(a); });
  who.append(faces, el("div", "tcount", (names ? names + " · " : "") + `${t.seated.length}/${t.seats}`));
  const full = freeSeats(t) <= 0;
  const go = el("a", "go", here ? "Open" : full ? "Full" : t.seated.length ? "Join" : "Sit first");
  go.href = tableLink(t);
  const blocked = !here && (full || tablesFull());
  go.classList.toggle("off", Boolean(blocked));
  if (blocked) go.setAttribute("aria-disabled", "true");
  go.onclick = (event) => {
    if (here) return;
    if (full) { event.preventDefault(); toast("This table is full."); }
    else if (tablesFull()) { event.preventDefault(); toast(TOO_MANY); }
  };
  row.append(info, who, go);
  return row;
}
const short = (n) => n >= 1000 && n % 1000 === 0 ? `${n / 1000}k` : fmt(n);

// ---------- вкладки: Home / Cash game / MTT (адрес #home / #cash / #mtt, работает кнопка «назад») ----------
const VIEWS = ["home", "cash", "mtt", "aof"];
function currentView() {
  const v = location.hash.replace("#", "").split("/")[0];        // #mtt/12 — карточка турнира на вкладке MTT
  return VIEWS.includes(v) ? v : "home";
}
let lastView = null;
window.addEventListener("hashchange", () => {
  closeMenu();
  if (data && data.me) render();
  if (currentView() !== lastView) window.scrollTo(0, 0);         // открыть/закрыть карточку — без прыжка наверх
  lastView = currentView();
});

function render() {
  const me = data.me;

  // Не вошёл — только вход / регистрация
  $("auth").hidden = Boolean(me);
  $("hero").hidden = Boolean(me);
  $("nav").hidden = $("memenu").hidden = !me;
  $("where").hidden = true;                                // слово «Lobby» в шапке до входа только путало
  if (!me) {
    if (load(KEY_PROFILE)) save(KEY_PROFILE, "");         // ключ входа устарел или аккаунт удалён
    for (const v of VIEWS) $("view-" + v).hidden = true;
    $("updatebar").hidden = $("seatbar").hidden = true;
    if (window.syncMttCard) syncMttCard();
    renderAuth();
    return;
  }
  startPresence();

  const view = currentView();
  for (const v of VIEWS) $("view-" + v).hidden = v !== view;
  document.querySelectorAll("#nav a").forEach((a) => {
    const on = a.dataset.view === view;
    a.classList.toggle("on", on);
    if (on) a.setAttribute("aria-current", "page"); else a.removeAttribute("aria-current");
  });
  const atTables = cashTables().reduce((s, t) => s + t.seated.length, 0);   // у Cash — без AoF
  $("navcount").hidden = !atTables;
  $("navcount").textContent = atTables;
  const atAof = aofTables().reduce((s, t) => s + t.seated.length, 0);
  $("aofcount").hidden = !atAof;
  $("aofcount").textContent = atAof;

  renderMe(me);
  renderSeatbar();
  placeSeatbar(view);
  renderUpdate();
  renderQuick();
  renderOnline(me);
  if (view === "home") { renderLeaders(me); renderNews(); renderHome(); loadMtt(); }
  if (view === "mtt") { placeMttCard(); if (mtt) renderMtt(); loadMtt(); }
  if (view === "cash") { renderCash(); if (Date.now() - mttAt > 30000) loadMtt(); }
  if (view === "aof") { renderAof(); if (Date.now() - mttAt > 30000) loadMtt(); }   // и метка LIVE у MTT в меню
  if (window.syncMttCard) syncMttCard();
}

// Мой кружок в шапке, окно профиля и карточка «You»
function renderMe(me) {
  $("mechipava").replaceChildren(avatar(me.name, me.avatar, 30));
  $("mechipname").textContent = me.name;
  $("mechip").setAttribute("aria-label", `${me.name} — profile menu`);
  $("menudelphoto").hidden = !me.avatar;
  $("menuowner").hidden = !data.owner;

  const photo = $("photo");
  photo.style.backgroundColor = `hsl(${hue(me.name)} 45% 38%)`;
  photo.style.backgroundImage = me.avatar ? `url("${me.avatar}")` : "none";
  photo.style.backgroundSize = "cover";
  photo.style.backgroundPosition = "center";
  $("letter").textContent = me.avatar ? "" : [...me.name][0].toUpperCase();
  $("myname").textContent = me.name;
  $("delphoto").hidden = !me.avatar;
  // Home, строка-приветствие: «Good evening, Sanya» · N online · место в рейтинге Diddy, Diddy points, раздачи
  const h = new Date().getHours();
  $("greetword").textContent = h < 5 ? "Good night" : h < 12 ? "Good morning" : h < 18 ? "Good afternoon" : "Good evening";
  $("greetname").textContent = me.name;
  $("greetonline").textContent = `${Math.max(1, (data.online || []).length)} online`;
  const i = data.leaders.findIndex((r) => r.id === me.id);
  const r = data.leaders[i];
  $("statrank").textContent = r && r.diddy > 0 ? `#${i + 1}` : "—";      // ещё никого не переехал — места нет
  $("statdiddy").textContent = factor(r ? r.diddy : 0);
  $("stathands").textContent = r ? fmt(r.hands) : "0";
}
const factor = (v) => v.toFixed(1);                // Diddy points (бывший Diddy factor): всегда один знак после точки

// Полоса «Вы сидите за столом» — на всех вкладках
// ---------- My tables: все мои места (до 4, кэш + турнир) ----------
// Сводку присылает сервер по сокету лобби (my_tables) — свежая, с «твой ход» и секундами; до неё — из api/lobby.
let myLive = null, myLiveAt = 0;
const myList = () => myLive || (data && data.my) || [];
const maxTables = () => (data && data.max_tables) || 4;
const seatedAt = (code) => myList().some((x) => x.code === code);
const tablesFull = () => myList().length >= maxTables();
const TOO_MANY = "You can play at most 4 tables at once. Leave one first.";
// ---------- столы в своих окнах ----------
// На компьютере стол сразу открывается окном 960×720 (имя ndp-<код>, у турнира ndp-mtt), лобби остаётся лобби.
// Окна — единственный режим (настройки больше нет). Браузер не дал открыть окно без нажатия — плашка «стол готов — Open».
// Телефон и старая программа (0.1, окон не умеет) — всегда в этой вкладке.
const phoneView = () => matchMedia("(max-width: 600px), (max-height: 500px) and (pointer: coarse)").matches;   // телефон и боком тоже
// Версия программы для компьютера: новые версии пишут её в window.__ndpDesktopVersion, 0.2.x — только __ndpDesktop = 2,
// 0.1 — __ndpDesktop = true. В браузере — null. Сервер её запоминает (в списке «онлайн» её видят все — это только
// «играет в программе x.y»), а старой программе — плашка.
function appVersion() {
  const d = window.__ndpDesktop;
  if (!d) return null;
  if (typeof window.__ndpDesktopVersion === "string") return window.__ndpDesktopVersion.slice(0, 12);
  return d === true ? "0.1" : "0.2";
}
function renderAppBar() {
  let hidden = false;
  try { hidden = localStorage.getItem("poker-appbar") === "hidden"; } catch (e) { /* без хранилища — покажем */ }
  $("appbar").hidden = hidden || appVersion() !== "0.1";
}
$("appbarclose").onclick = () => { try { localStorage.setItem("poker-appbar", "hidden"); } catch (e) { /* ничего */ } $("appbar").hidden = true; };
renderAppBar();
const useWindows = () => !phoneView() && window.__ndpDesktop !== true;   // окна столов всегда (кроме телефона и программы 0.1)
const isMttCode = (code) => /^m\d+-\d+$/.test(code);
// Открыть стол. byClick — после нажатия игрока (браузер разрешает окно). Без нажатия окно может быть заблокировано —
// тогда возвращаем false и ничего не трогаем (лобби покажет плашку «стол готов — Open»).
function openTable(code, mtt, byClick = true) {
  const url = new URL(`table?t=${encodeURIComponent(code)}`, location.href).href;
  const name = mtt ? "ndp-mtt" : "ndp-" + code;
  if (!useWindows()) {
    if (byClick) location.href = url;
    return byClick;
  }
  if (window.__ndpDesktop) { window.open(url, name); return true; }   // программа 0.2+: окно создаёт сама
  const w = window.open("", name, "popup,width=960,height=720");
  if (!w) {
    if (byClick) location.href = url;                                // окна заблокированы совсем — открыть во вкладке
    return byClick;
  }
  let blank = true;
  try { blank = w.location.href === "about:blank"; } catch (e) { blank = true; }   // адрес не прочитать (чужой сайт) — всё равно открыть наш стол
  if (blank) w.location.href = url;
  w.focus();
  return true;
}
// Любая ссылка на стол в лобби (Join, Open, Quick seat, My tables, «Back to my table», Watch) — окном, прямо в клике
document.addEventListener("click", (event) => {
  if (event.defaultPrevented || event.button !== 0 || event.ctrlKey || event.metaKey || event.shiftKey || !useWindows()) return;
  const a = event.target.closest && event.target.closest('a[href^="table?t="]');
  if (!a) return;
  const code = new URL(a.href).searchParams.get("t");
  if (!code) return;
  event.preventDefault();
  openTable(code, isMttCode(code), true);
});
// Без нажатия (старт турнира, пересадка, поздняя запись, ребай): пробуем открыть окно сами. Браузер может не дать —
// тогда плашка «Your tournament table is ready — Open». Плашка гаснет, когда окно этого стола подключилось к серверу.
let readyTable = null;
function tableReady(code) {
  if (!code) return;
  if (!useWindows()) {
    // Телефон (и старая программа): окон нет, сами уйти со страницы не можем — та же плашка «стол готов — Open»
    // (по нажатию стол открывается в этой вкладке) и короткая вибрация, если телефон умеет
    readyTable = code;
    renderReady();
    try { if (navigator.vibrate) navigator.vibrate([120, 80, 120]); } catch (e) { /* не умеет — ничего */ }
    return;
  }
  const inWindow = myList().some((x) => x.code === code && x.window);
  if (inWindow) return;                                              // окно турнира уже открыто и само перейдёт
  openTable(code, isMttCode(code), false);
  readyTable = code;                                                 // погаснет, как только окно подключится
  renderReady();
}
function renderReady() {
  const bar = $("readybar");
  const x = readyTable && myList().find((t) => t.code === readyTable);
  if (x && x.window) readyTable = null;
  bar.hidden = !readyTable;
  if (!readyTable) return;
  const code = readyTable;
  $("readyopen").onclick = () => { openTable(code, isMttCode(code), true); };
  $("readyclose").onclick = () => { readyTable = null; renderReady(); };
}
function renderSeatbar() {
  const list = [...myList()].sort((a, b) => (b.my_turn - a.my_turn) || ((a.left || 99) - (b.left || 99)));
  const box = $("seatbar");
  box.hidden = !list.length;
  document.body.classList.toggle("is-seated", tablesFull());          // 4 из 4 — Quick seat прячется
  if (!list.length) return;
  $("mtcount").textContent = `${list.length}/${maxTables()}`;
  $("mtnote").textContent = tablesFull() ? "Table limit reached — leave one to join another" : "";
  const seated = list.filter((x) => x.code);
  const allAway = seated.length && seated.every((x) => x.away);
  $("sitoutall").hidden = !seated.length;
  $("sitoutall").textContent = allAway ? "I'm back on all" : "Sit out all";
  $("sitoutall").onclick = () => sendLobby({ type: "away_all", value: !allAway });
  const passed = (performance.now() - myLiveAt) / 1000;
  $("mtlist").replaceChildren(...list.map((x) => {
    const row = el("div", "mtrow" + (x.my_turn ? " turn" : "") + (x.away ? " away" : ""));
    const st = el("span", "mt-st");
    if (x.registered) st.textContent = "Signed up";
    else if (x.my_turn) {
      const chip = el("span", "mt-turn");
      chip.append(el("span", "", "Your turn"), " ", el("b", "mt-left", `${Math.max(0, Math.ceil((x.left || 0) - passed))}s`));
      chip.dataset.left = x.left || 0;
      st.append(chip);
    } else st.textContent = x.away ? "Sitting out" : "Waiting";
    const name = el("span", "mt-name");
    if (x.mtt) name.append(el("span", "mt-mtt", "MTT"));
    if (x.aof) name.append(el("span", "mt-mtt aofb", "AoF"));
    // «$25 NLH #1 · table 1»: название турнира пишет человек (не переводим), «· table 1» — переводим («· стол 1»)
    const tm = /^(.*) (· table \d+)$/.exec(x.name);
    const nm = el("b", "", tm ? tm[1] : x.name);
    nm.dataset.notr = "";
    if (tm) name.append(nm, el("b", "", tm[2])); else name.append(nm);
    name.append(el("span", "mt-meta", x.registered ? "starts soon" : `${x.game === "nlhe" ? "NLH" : x.game.toUpperCase()} · ${fmt(x.sb)}/${fmt(x.bb)}`));
    const stack = el("span", "mt-stack", x.registered ? "" : fmt(x.stack));
    const acts = el("span", "mt-acts");
    if (x.code) {
      const open = el("a", "go mt-open", "Open");
      open.href = `table?t=${encodeURIComponent(x.code)}`;
      acts.append(open);                                 // Open сам открывает стол окном (кнопку Pop out убрали — Саша, 2026-11-28)
    } else {
      const more = el("a", "mt-pop", "Details");
      more.href = "#mtt";
      acts.append(more);
    }
    row.append(st, name, stack, acts);
    return row;
  }));
}
setInterval(() => {                                      // секунды «Your turn» в My tables
  const passed = (performance.now() - myLiveAt) / 1000;
  document.querySelectorAll("#mtlist .mt-turn").forEach((c) => {
    c.querySelector(".mt-left").textContent = `${Math.max(0, Math.ceil(Number(c.dataset.left) - passed))}s`;
  });
}, 1000);

// Quick seat: куда посадит
function renderQuick() {
  const view = currentView();
  const kind = view === "cash" ? selectedKind() : null;
  const t = quickTable(kind, false, view === "cash" ? selectedStake() : "all");
  const ta = quickTable(null, true);
  document.querySelectorAll(".aofquick").forEach((a) => {        // страница AoF — только за стол AoF
    a.hidden = tablesFull() || !ta;
    if (ta) a.href = tableLink(ta);
  });
  document.querySelectorAll(".quickseat:not(.aofquick)").forEach((a) => {
    a.hidden = tablesFull() || !t;
    if (t) a.href = tableLink(t);
  });
  document.querySelectorAll(".quicktext").forEach((p) => {
    p.replaceChildren();
    if (!t) { p.textContent = "All tables are full."; return; }
    const n = t.seated.length;
    if (n) p.append("Seats you at the busiest table with a free seat — now ", el("b", "", t.name), ` (${n} playing, ${freeSeats(t)} free).`);
    else p.append("Nobody is playing yet — start a game at ", el("b", "", t.name), ".");
  });
}

// ---------- Cash game ----------
function selectedKind() {
  const saved = load("poker-kind");
  if (KINDS.some((k) => k.id === saved) && cashTables().some((t) => kindOf(t) === saved)) return saved;
  // по умолчанию — где больше всего игроков
  let best = KINDS[0].id, most = -1;
  for (const k of KINDS) {
    const n = cashTables().filter((t) => kindOf(t) === k.id).reduce((s, t) => s + t.seated.length, 0);
    if (n > most && cashTables().some((t) => kindOf(t) === k.id)) { best = k.id; most = n; }
  }
  return best;
}
const shownEmpty = new Set();            // какие свёрнутые пустые столы человек раскрыл («Show»)

// ---------- Кэш на компьютере: одна таблица всех столов с фильтрами (макет дизайнера 2026-11-28) ----------
// Телефон по-прежнему видит карточки «вид игры → столы» (CSS прячет одно или другое). Кнопки строк — те же .go
// из tableRow (Join / Open / Full / Sit first), поэтому окна столов, лимит 4 стола и Quick seat работают как раньше.
const CASH_FILTERS = [["all", "All tables"], ["holdem", "Hold'em"], ["omaha", "Omaha"], ["bomb", "Bomb Pot"], ["hu", "Heads-up"]];
const cashPass = (t, f) => f === "all" || (f === "hu" ? isHU(t) : kindOf(t) === f && !isHU(t));
// строка таблицы стола (компьютер): название, кто сидит, блайнды, бай-ин (или стек у AoF), места, Join
function cashRow(t) {
  const go = tableRow(t, { buy: true }).querySelector(".go");
  const tr = el("tr", (t.vip ? "vip " : "") + (t.aof ? "aof " : "") + (seatedAt(t.id) ? "mine " : "") + (t.seated.length ? "busy" : "empty"));
  const c1 = el("td");
  const c1i = el("div", "tcell");
  const sub = el("span", "muted small", t.aof ? "NL Hold'em · 5 max · 10 s per move"
    : gameText(t, true).split(" · ")[0] + (t.double_board ? " · 2 boards" : ""));
  if (t.vip) sub.prepend(el("span", "vipb", "👑 VIP"));       // в таблице метка — во второй строке, чтобы не расширять столбец
  if (t.aof) sub.prepend(el("span", "aofb", "AoF"));
  c1i.append(tableName(t), sub);
  c1.append(c1i);
  const c2 = el("td", "who");
  if (t.seated.length) {
    const f = el("span", "faces");
    t.seated.slice(0, 5).forEach((p) => f.append(avatar(p.name, p.avatar, 24)));
    const names = el("span", "names", t.seated.map((p) => p.name).join(", "));
    names.dataset.notr = "";
    c2.append(f, names);
    c2.title = t.seated.map((p) => p.name).join(", ");          // узко — только кружки, ники в подсказке
    c2.dataset.notr = "";
  } else c2.append(el("span", "muted", "—"));
  const c3 = el("td");
  const c3i = el("div", "tcell");                       // бомб — второй строкой, чтобы таблица не вылезала из карточки
  c3i.append(el("span", "", `${fmt(t.sb)}/${fmt(t.bb)}`));
  if (t.bomb) c3i.append(el("span", "muted small", `bomb ${t.bomb / t.bb} BB`));
  c3.append(c3i);
  const c4 = el("td");
  const c4i = el("div", "tcell");
  if (t.aof) c4i.append(el("span", "", `${fmt(t.min_buyin)} · ${t.min_buyin / t.bb} BB`), el("span", "muted small", "auto rebuy"));
  else c4i.append(el("span", "", t.buyins ? t.buyins.map(short).join(" / ") : `from ${short(t.min_buyin)}`), el("span", "muted small", buyBB(t)));
  c4.append(c4i);
  const c5 = el("td", "fill");
  const bar = el("span", "rd-bar");
  const fill = el("i");
  fill.style.width = `${Math.round((t.seated.length / t.seats) * 100)}%`;
  bar.append(fill);
  c5.append(bar, `${t.seated.length}/${t.seats}`);
  const c6 = el("td", "act");
  if (go) c6.append(go);
  tr.title = t.aof ? `stack ${fmt(t.min_buyin)} · auto rebuy` : `buy-in ${c4i.firstChild.textContent}`;   // 1024: столбца бай-ина нет
  tr.append(c1, c2, c3, c4, c5, c6);
  return tr;
}
function tableHead(cols) {
  const tb = el("table", "rd-tt");
  const hr = el("tr");
  for (const h of cols) hr.append(el("th", "", h));
  tb.append(hr);
  return tb;
}
const busyFirst = (x, y) => (y.seated.length > 0) - (x.seated.length > 0) || x.bb - y.bb || y.seated.length - x.seated.length;

function renderCashTable() {
  const box = $("rd-cash");
  let filt = load("poker-cashf") || "all";
  if (!CASH_FILTERS.some(([id]) => id === filt)) filt = "all";
  const stake = selectedStake();
  const cash = cashTables();
  const players = cash.reduce((n, t) => n + t.seated.length, 0);
  const head = el("div", "rd-chead");
  head.append(el("h2", "", "Cash tables"), el("span", "muted small", `${cash.length} tables · ${players} playing · you pick the buy-in when you sit`));
  const quick = el("a", "go quickseat", "Quick seat");
  quick.href = "#";
  head.append(quick);                                   // обработчик — общий для всех .quickseat (document click)
  const chips = el("div", "rd-filter");
  chips.setAttribute("role", "tablist");
  for (const [id, title] of CASH_FILTERS) {
    const n = cash.filter((t) => cashPass(t, id)).reduce((s, t) => s + t.seated.length, 0);
    const b = el("button", "rd-f" + (id === filt ? " on" : ""));
    b.type = "button";
    b.setAttribute("role", "tab");
    b.setAttribute("aria-selected", id === filt ? "true" : "false");
    b.append(title);
    if (n) b.append(el("span", "n", String(n)));
    b.onclick = () => { save("poker-cashf", id); renderCashTable(); };
    chips.append(b);
  }
  const tb = tableHead(["Table", "Who sits", "Blinds", "Buy-in", "Seats", ""]);
  const list = cash.filter((t) => cashPass(t, filt) && stakePass(t, stake));
  // «All stakes»: две группы — обычные и VIP (крупные блайнды и бай-ины); выбранная ставка — без заголовков
  const groups = stake === "all" && list.some((t) => t.vip) ? [["reg", "Regular", (t) => !t.vip], ["vip", "VIP", (t) => t.vip]] : [["", "", () => true]];
  for (const [gid, gname, test] of groups) {
    const rows = list.filter(test).sort(busyFirst);
    if (!rows.length) continue;
    if (gname) {
      const tr = el("tr", "grp grp-" + gid);
      const td = el("td");
      td.colSpan = 6;
      if (gid === "vip") td.append(el("span", "crown", "👑"), " ");
      td.append(el("b", "", gname), el("span", "muted small", " · " + [...new Set(rows.map((t) => `${fmt(t.sb)}/${fmt(t.bb)}`))].join(" · ")));
      tr.append(td);
      tb.append(tr);
    }
    rows.forEach((t) => tb.append(cashRow(t)));
  }
  if (!list.length) {
    const tr = el("tr", "grp");
    const td = el("td", "muted", "No tables here — pick another game or stake.");
    td.colSpan = 6;
    tr.append(td);
    tb.append(tr);
  }
  box.replaceChildren(head, chips, stakeChips(renderCashTable), tb, el("p", "rules", "Up to 4 tables at once (cash, AoF and tournament together)."));
  renderQuick();                                        // новая кнопка Quick seat — с адресом стола
}

// ---------- All-in or Fold: своя страница ----------
const AOF_RULES = [
  (t) => `Everyone sits with ${fmt(t.min_buyin)} (${t.min_buyin / t.bb} BB).`,
  () => "Only two moves: All-in or Fold. 10 seconds each.",
  (t) => `Below ${fmt(t.min_buyin)} before a hand — topped back up. Win more — you keep it.`,
  () => "Diddy points count here too.",
];
function renderAof() {
  const list = aofTables();
  const t0 = list[0];
  const players = list.reduce((n, t) => n + t.seated.length, 0);
  const box = $("rd-aof");
  const head = el("div", "rd-chead");
  const h = el("h2", "aof-h");
  h.append(el("span", "aofb big", "AoF"), " All-in or Fold");
  const quick = el("a", "go quickseat aofquick", "Quick seat");
  quick.href = "#";
  head.append(h, el("span", "muted small", `${list.length} tables · ${players} playing · 5 max · everyone ${t0 ? t0.min_buyin / t0.bb : 10} BB`), quick);
  const tb = tableHead(["Table", "Who sits", "Blinds", "Stack", "Seats", ""]);
  list.forEach((t) => tb.append(cashRow(t)));
  if (!list.length) {
    const tr = el("tr", "grp");
    const td = el("td", "muted", "No All-in or Fold tables yet.");
    td.colSpan = 6;
    tr.append(td);
    tb.append(tr);
  }
  box.replaceChildren(head, tb, el("p", "rules", "Up to 4 tables at once (cash, AoF and tournament together)."));
  // телефон: карточки столов
  $("aofsubp").textContent = t0 ? `5 max · ${fmt(t0.sb)}/${fmt(t0.bb)} · everyone ${t0.min_buyin / t0.bb} BB · All-in or Fold only · auto rebuy` : "";
  $("aoftables").replaceChildren(...list.map((t) => tableRow(t, { buy: true })));
  // справа: как играть
  $("aofrules").replaceChildren(...(t0 ? AOF_RULES.map((f) => el("li", "", f(t0))) : []));
  renderQuick();
}

function renderCash() {
  renderCashTable();
  const kind = selectedKind();
  $("kinds").replaceChildren(...KINDS.filter((k) => cashTables().some((t) => kindOf(t) === k.id)).map((k) => {
    const tables = cashTables().filter((t) => kindOf(t) === k.id);
    const people = tables.flatMap((t) => t.seated);
    const b = el("button", "kind" + (k.id === kind ? " on" : ""));
    b.type = "button";
    b.setAttribute("role", "tab");
    b.setAttribute("aria-selected", k.id === kind ? "true" : "false");
    const count = el("span", "kcount");
    count.append(el("span", "state " + (people.length ? "live-hand" : "empty"), people.length ? `${people.length} playing` : "nobody yet"));
    if (people.length) {
      const faces = el("span", "faces");
      people.slice(0, 5).forEach((p) => faces.append(avatar(p.name, p.avatar, 24)));
      count.append(faces);
    }
    b.append(el("span", "kname", k.title), el("span", "kdesc", k.desc), count);
    b.onclick = () => { save("poker-kind", k.id); render(); };
    return b;
  }));
  const info = KINDS.find((k) => k.id === kind);
  const stake = selectedStake();
  const tables = cashTables().filter((t) => kindOf(t) === kind && stakePass(t, stake));
  const old = $("pstakes");                             // телефон: ставки над списком столов
  if (old) old.remove();
  const pst = stakeChips(render);
  pst.id = "pstakes";
  $("tables").before(pst);
  $("listtitle").textContent = `${info.title} tables`;
  const first = tables[0];
  $("kindsub").textContent = first ? `${info.desc} · blinds ${fmt(first.sb)}/${fmt(first.bb)}` : info.desc;

  // Порядок: столы с людьми (больше людей — выше), heads-up всегда виден,
  // из пустых обычных — один на виду, остальные свёрнуты, пока занятые не заполнились
  const regular = tables.filter((t) => !isHU(t));
  const busy = regular.filter((t) => t.seated.length).sort((a, b) => b.seated.length - a.seated.length);
  const empty = regular.filter((t) => !t.seated.length);
  const needEmpty = !busy.length || busy.every((t) => freeSeats(t) <= 0);
  const visible = [...busy];
  const folded = [];
  empty.forEach((t, i) => (needEmpty && i === 0) || shownEmpty.has(t.id) ? visible.push(t) : folded.push(t));
  const hu = tables.filter(isHU).sort((a, b) => b.seated.length - a.seated.length);
  const rows = [...visible.filter((t) => t.seated.length), ...hu.filter((t) => t.seated.length),
                ...visible.filter((t) => !t.seated.length), ...hu.filter((t) => !t.seated.length)];
  const out = rows.map((t) => tableRow(t, { buy: true }));
  for (const t of folded) {
    const note = el("div", "emptynote");
    const busyNames = busy.map((x) => x.name).join(", ");
    note.append(`${t.name} (${t.seats} seats) is empty` + (busyNames ? ` — for when ${busyNames} fills up. ` : ". "));
    const show = el("button", "linkbtn", "Show");
    show.type = "button";
    show.onclick = () => { shownEmpty.add(t.id); render(); };
    note.append(show);
    out.push(note);
  }
  if (!out.length) out.push(el("p", "muted small emptynote", "No tables here at this stake — pick another."));
  $("tables").replaceChildren(...out);
}

// Кто онлайн: за столами (с Join — сесть к нему) / в лобби
function renderOnline(me) {
  const online = [...(data.online || [])];
  // себя считаем всегда: список с сервера мог прийти раньше, чем отметилось лобби (было «0 · just you»)
  if (!online.some((p) => p.id === me.id)) {
    const seated = myList().filter((x) => x.code);
    const state = !seated.length ? "lobby" : seated.every((x) => x.away) ? "away" : "playing";
    const where = seated.length === 1 ? seated[0].name : seated.length ? `${seated.length} tables` : "";
    online.unshift({ id: me.id, name: me.name, avatar: me.avatar, state, where });
  }
  const label = { playing: (w) => `playing · ${w}`, away: (w) => `sitting out · ${w}`, watching: (w) => `watching · ${w}`, lobby: () => "in the lobby" };
  const byName = Object.fromEntries(data.tables.map((t) => [t.name, t]));
  const person = (p) => {
    const isMe = p.id === me.id;
    const li = el("li", "person st-" + p.state + (isMe ? " me" : ""));   // st-… — чтобы не совпасть с другими стилями
    const info = el("div", "pinfo");
    info.append(el("div", "pname", p.name + (isMe ? " (you)" : "")), el("div", "pwhere", label[p.state](p.where)));
    if (p.app) { const a = el("span", "papp", `🖥 app ${p.app}`); a.title = "Plays in the desktop app"; info.lastChild.append(" · ", a); }
    li.append(avatar(p.name, p.avatar, 28), info);
    const t = byName[p.where];
    if (t && !isMe && p.state !== "lobby") {
      const here = seatedAt(t.id);
      const full = freeSeats(t) <= 0 && !here;
      const join = el("a", "sitwith", here ? "Open" : full ? "Full" : "Join");
      join.href = tableLink(t);
      const blocked = !here && (full || tablesFull());
      join.classList.toggle("off", Boolean(blocked));
      join.onclick = (event) => {
        if (here) return;
        if (full) { event.preventDefault(); toast("This table is full."); }
        else if (tablesFull()) { event.preventDefault(); toast(TOO_MANY); }
      };
      join.title = `Go to ${t.name}`;
      li.append(join);
    } else li.append(el("span", "pdot"));
    return li;
  };
  const fill = (box, sections) => {
    if (!online.length) { box.replaceChildren(el("p", "muted small", "Nobody is online right now.")); return; }
    const parts = [];
    for (const [title, list] of sections) {
      if (!list.length) continue;
      if (title) parts.push(el("div", "sub", title));
      const ul = el("ul", "people");
      ul.append(...list.map(person));
      parts.push(ul);
    }
    box.replaceChildren(...parts);
  };
  const atTables = online.filter((p) => p.state !== "lobby");
  const inLobby = online.filter((p) => p.state === "lobby");
  fill($("people"), [["At tables", atTables], ["In the lobby", inLobby]]);
  fill($("wherelist"), [["", online]]);
  const others = online.filter((p) => p.id !== me.id).map((p) => p.name);
  for (const [count, peek] of [["onlinecount", "onlinepeek"], ["wherecount", "wherepeek"]]) {
    $(count).textContent = online.length;
    $(peek).replaceChildren(el("b", "", String(online.length)), others.length ? ` · ${others.join(", ")}` : " · just you");
  }
}

// Diddy leaderboard (кто сколько фаворитов переехал): на Home первые 5, «Full table» — все
let leadersAll = false;
// Рейтинг Diddy (кто переезжает фаворитов): на Home первые 5, «Full table» — все
function renderLeaders(me) {
  $("since").textContent = "since " + new Date(data.since * 1000).toLocaleDateString("en-GB", { day: "numeric", month: "long", year: "numeric" });
  const head = el("tr");
  for (const h of ["#", "Player", "Points", "Bad beats", "Hands", "Sickest"]) head.append(el("th", "", h));
  $("lbhead").replaceChildren(head);
  const rows = data.leaders;
  const body = $("leaders");
  const peek = $("leaderspeek");
  const myRank = rows.findIndex((r) => r.id === me.id);
  if (!rows.length) {
    const tr = el("tr");
    const td = el("td", "muted", "No hands played yet.");
    td.colSpan = 6;
    tr.append(td);
    body.replaceChildren(tr);
    peek.textContent = "No hands played yet";
    $("fulltable").hidden = true;
    return;
  }
  const top = rows[0];
  if (top.diddy > 0) {
    peek.replaceChildren("🥇 ", el("b", "", top.name), ` ${factor(top.diddy)} `,
                         ...(myRank > 0 && rows[myRank].diddy > 0 ? [`· you are #${myRank + 1}`] : []));
  } else peek.textContent = "No bad beats yet";
  const limit = leadersAll ? rows.length : 5;
  body.replaceChildren(...rows.slice(0, limit).map((r, i) => {
    const tr = el("tr");
    if (r.id === me.id) tr.className = "me";
    // ячейка — обычная ячейка таблицы, а фото и ник — во вложенном блоке (display: flex у самой <td> рвал строку на две)
    const who = el("td", "player");
    const pw = el("div", "pwho");
    const nm = el("span", "", r.name);
    nm.title = r.name;                                   // длинный ник обрезается «…», полный — в подсказке
    pw.append(avatar(r.name, r.avatar, 30), nm);
    who.append(pw);
    const f = el("td", "diddy" + (r.diddy > 0 ? "" : " zero"));
    f.append(el("b", "", factor(r.diddy)));
    tr.append(el("td", "rank", r.diddy > 0 ? ["🥇", "🥈", "🥉"][i] || String(i + 1) : "—"), who,       // медали — только с очками
              f, el("td", "", fmt(r.badbeats)), el("td", "", fmt(r.hands)), el("td", "", r.sickest ? `${r.sickest}%` : "—"));
    return tr;
  }));
  $("fulltable").hidden = false;
  $("fulltable").textContent = leadersAll ? "Show less" : `Full table${rows.length > 5 ? ` (${rows.length})` : ""} →`;
  const card = document.querySelector(".a-leaders");
  card.classList.toggle("all", leadersAll);     // «Full table» — все строки и все столбцы
  card.classList.add("lb-diddy");
}
$("fulltable").onclick = () => { leadersAll = !leadersAll; render(); };

// Телефон: блоки-«гармошки» свёрнуты (в строке — главное). Компьютер: всегда открыты.
const phone = matchMedia("(max-width: 820px)");
function setupFolds() {
  document.querySelectorAll("details.fold").forEach((d) => { d.open = !phone.matches; });
}
document.querySelectorAll("details.fold > summary").forEach((s) => {
  s.addEventListener("click", (event) => { if (!phone.matches) event.preventDefault(); });
});
phone.addEventListener("change", setupFolds);
setupFolds();

// ---------- новости ----------
const NEWS_ICON = { owner: "📣", leader: "👑", player: "👋", tournament: "🏆" };
const NEWS_TAG = { owner: "From the owner", leader: "Leaderboard", player: "Players", tournament: "Tournaments" };
function newsWhen(t) {
  const d = new Date(t * 1000);
  const day = dayName(d);
  return (day === "Today" || day === "Yesterday" ? day + ", " : day + ", ") + d.toLocaleTimeString("en-GB", { hour: "2-digit", minute: "2-digit" });
}
function newsItem(n) {
  const li = el("li", "n-item" + (n.pinned ? " pin" : ""));
  const body = el("div", "nbody");
  const t = el("div", "t");
  const said = el("span", "", n.text);
  if (n.kind === "owner") said.dataset.notr = "";          // новости владельца — как написаны; автоновости переводим
  t.append(el("span", "tag", NEWS_TAG[n.kind] || "News"), said);        // 📌 уже слева, в теге не повторяем
  body.append(t, el("div", "d", newsWhen(n.t)));
  li.append(el("span", "ic", n.pinned ? "📌" : NEWS_ICON[n.kind] || "✨"), body);
  return li;
}
function renderNews() {
  const news = data.news || [];
  $("news").replaceChildren(...(news.length ? news.slice(0, 4).map(newsItem) : [el("li", "muted small", "No news yet.")]));
  const top = news[0];
  $("newspeek").replaceChildren();
  if (top) {
    const said = el("span", "", (top.pinned ? "📌 " : "") + top.text);
    if (top.kind === "owner") said.dataset.notr = "";
    $("newspeek").append(said);
  } else $("newspeek").textContent = "No news yet";
}
// ---------- общий чат лобби ----------
const chat = { items: [], owner: false };
const dayName = (d) => {
  const today = new Date(); today.setHours(0, 0, 0, 0);
  const day = new Date(d); day.setHours(0, 0, 0, 0);
  const diff = Math.round((today - day) / 86400000);
  return diff === 0 ? "Today" : diff === 1 ? "Yesterday" : day.toLocaleDateString("en-GB", { day: "numeric", month: "long" });
};
function renderChat(scroll) {
  const list = $("msgs");
  const nearBottom = list.scrollHeight - list.scrollTop - list.clientHeight < 60;
  const parts = [];
  let lastDay = "";
  for (const m of chat.items) {
    const when = new Date(m.t * 1000);
    const day = dayName(when);
    if (day !== lastDay) { parts.push(el("li", "day", day)); lastDay = day; }
    const li = el("li", "m" + (data && data.me && m.pid === data.me.id ? " mine" : ""));
    const body = el("div", "body");
    const who = el("div", "who");
    who.append(el("span", "", m.name));
    who.firstChild.dataset.notr = "";
    who.append(el("time", "", when.toLocaleTimeString("en-GB", { hour: "2-digit", minute: "2-digit" })));
    const said = el("div", "txt", m.text);                // только textContent — никакого HTML от людей
    said.dataset.notr = "";                               // сообщения людей не переводим
    body.append(who, said);
    li.append(avatar(m.name, m.avatar, 30), body);
    if (chat.owner) {
      const del = el("button", "mdel", "×");
      del.type = "button";
      del.title = "Delete this message";
      del.setAttribute("aria-label", `Delete message from ${m.name}`);
      del.onclick = async () => {
        if (await Dialog.ask({ text: "Delete this message for everyone?", ok: "Delete", danger: true })) sendLobby({ type: "lobby_chat_delete", id: m.id });
      };
      li.append(del);
    }
    parts.push(li);
  }
  if (!chat.items.length) parts.push(el("li", "empty muted small", "No messages yet. Say hi — everyone in the lobby sees it."));
  list.replaceChildren(...parts);
  if (scroll || nearBottom) list.scrollTop = list.scrollHeight;
  const last = chat.items[chat.items.length - 1];
  const peek = $("chatpeek");
  peek.replaceChildren();
  if (last) {
    const said = el("span", "", "");
    said.dataset.notr = "";
    said.append(el("b", "", last.name + ": "), last.text);
    peek.append(said);
  }
  else peek.textContent = "Say hi to everyone";
}
function sendLobby(msg) {
  if (lobbyWs && lobbyWs.readyState === WebSocket.OPEN) { lobbyWs.send(JSON.stringify(msg)); return true; }
  toast("No connection — trying again…");
  return false;
}
$("compose").onsubmit = (event) => {
  event.preventDefault();
  const text = $("say").value.trim();
  if (!text) return;
  if (sendLobby({ type: "lobby_chat", text })) $("say").value = "";
};
$("lchat").addEventListener("toggle", () => { if ($("lchat").open) $("msgs").scrollTop = $("msgs").scrollHeight; });
renderChat(true);

// ---------- меню под ником ----------
function closeMenu() { $("menu").hidden = true; $("mechip").setAttribute("aria-expanded", "false"); }
$("mechip").onclick = (event) => {
  event.stopPropagation();
  const open = $("menu").hidden;
  $("menu").hidden = !open;
  $("mechip").setAttribute("aria-expanded", open ? "true" : "false");
  if (open) $("menu").querySelector("button, a").focus();
};
document.addEventListener("click", (event) => { if (!event.target.closest("#memenu")) closeMenu(); });
document.addEventListener("keydown", (event) => {
  if (event.key !== "Escape") return;
  if (!$("menu").hidden) { closeMenu(); $("mechip").focus(); }
  else if (!$("profiledlg").hidden) closeProfile();
});
$("menu").addEventListener("click", (event) => {
  const b = event.target.closest("[data-act]");
  if (!b) { closeMenu(); return; }
  closeMenu();
  const act = b.dataset.act;
  if (act === "photo") $("file").click();
  else if (act === "delphoto") $("delphoto").click();
  else if (act === "rename") { openProfile(); $("rename").click(); }
  else if (act === "password") { openProfile(); $("chpass").click(); }
  else if (act === "logout") logout();
});

// Окно «Your profile»
function openProfile() { $("profiledlg").hidden = false; message(""); }
function closeProfile() {
  $("profiledlg").hidden = true;
  $("renameform").hidden = $("pwform").hidden = true;
  $("pwold").value = $("pwnew").value = "";
}
$("editprofile").onclick = openProfile;
$("profileclose").onclick = closeProfile;
$("profiledlg").onclick = (event) => { if (event.target === $("profiledlg")) closeProfile(); };

// ---------- вход и регистрация ----------
let authMode = "login";
function renderAuth() {
  document.querySelectorAll(".authtabs .tab").forEach((b) => b.classList.toggle("on", b.dataset.auth === authMode));
  const reg = authMode === "register";
  $("invitefield").hidden = !reg || !data.need_invite;
  $("authinvite").required = reg && data.need_invite;
  $("authpass").autocomplete = reg ? "new-password" : "current-password";
  $("authgo").textContent = reg ? "Create account" : "Log in";
  $("authhint").textContent = reg
    ? "Pick a nickname (others see it at the table) and a password (6+ characters). Then you can log in from any device."
    : "Log in with your nickname and password — from any device.";
}
document.querySelectorAll(".authtabs .tab").forEach((b) => {
  b.onclick = () => { authMode = b.dataset.auth; $("authmsg").textContent = ""; renderAuth(); };
});
$("authform").onsubmit = async (event) => {
  event.preventDefault();
  const reg = authMode === "register";
  const body = { name: $("authname").value, password: $("authpass").value };
  if (reg) body.invite = $("authinvite").value;
  $("authgo").disabled = true;
  try {
    const res = await api("POST", reg ? "api/register" : "api/login", body);
    save(KEY_PROFILE, res.token);
    save("poker-token", "");                   // место за столом — от прошлого входа, не нужно
    $("authpass").value = $("authinvite").value = "";
    $("authmsg").textContent = "";
    toast(reg ? "Account created! Add a photo in the menu under your name." : `Welcome back, ${res.me.name}!`);
    await refresh();
  } catch (e) { $("authmsg").textContent = e.message; }
  finally { $("authgo").disabled = false; }
};
async function logout() {
  if (!await Dialog.ask({ text: "Log out on this device?", ok: "Log out" })) return;
  try { await api("POST", "api/logout", {}); } catch (e) {}
  save(KEY_PROFILE, "");
  save("poker-token", "");
  location.hash = "";
  location.reload();
}

// ---------- смена пароля ----------
$("chpass").onclick = () => {
  $("pwuser").value = data.me.name;
  $("pwform").hidden = false;
  $("pwold").focus();
};
$("pwcancel").onclick = () => { $("pwform").hidden = true; $("pwold").value = $("pwnew").value = ""; };
$("pwform").onsubmit = async (event) => {
  event.preventDefault();
  try {
    await api("POST", "api/password", { old: $("pwold").value, new: $("pwnew").value });
    $("pwform").hidden = true;
    $("pwold").value = $("pwnew").value = "";
    message("");
    toast("Password changed. Other devices need to log in again.");
  } catch (e) { message(e.message); }
};

// Что за игра за столом: «NL Hold'em · 50/100», «PLO4 · Pot limit · 50/100», «PLO5 · Bomb pot 5 BB»
function gameText(t, brief) {
  const name = t.game === "plo4" ? (brief ? "PLO4" : "PLO4 · pot limit") : t.game === "plo5" ? (brief ? "PLO5" : "PLO5 · pot limit") : (brief ? "NL" : "NL Hold'em");
  let text = `${name} · ${fmt(t.sb)}/${fmt(t.bb)}`;
  if (t.bomb) text += ` · bomb pot ${t.bomb / t.bb} BB`;
  if (t.double_board) text += " · double board";
  if (!brief) text += ` · ${isHU(t) ? "1 vs 1" : t.seats + " seats"}`;
  return text;
}

// Хозяину — короткая подсказка в лобби; сама кнопка Update site теперь в Admin
function renderUpdate() {
  const box = $("updatebar");
  const u = data.update;
  const a = u && u.available, ap = u && u.applying;
  let text = "", cls = "new";
  if (u && (u.dirty || u.diverged)) { text = "⚠ Updates are paused — see Admin › Site"; cls = "bad"; }
  else if (ap) { text = ap.state === "waiting" ? "⏳ The site will update when the tables are empty" : "⚙ Installing the new version…"; cls = "busy"; }
  else if (a && a.tests === "passed") text = "⬆ A new version is ready — open Admin › Site to install it";
  box.hidden = !text;
  if (!text) return;
  const link = el("a", "", text);
  link.href = "admin#site";
  box.className = "updatebar compact " + cls;
  box.replaceChildren(link);
}

// ---------- профиль ----------
$("rename").onclick = () => {
  $("renameinput").value = data.me.name;
  $("renameform").hidden = false;
  $("renameinput").focus();
};
$("renamecancel").onclick = () => { $("renameform").hidden = true; };
$("renameform").onsubmit = async (event) => {
  event.preventDefault();
  try {
    await api("POST", "api/profile", { name: $("renameinput").value });
    $("renameform").hidden = true;
    message("");
    refresh();
  } catch (e) { message(e.message); }
};

// ---------- фото ----------
$("photo").onclick = () => $("file").click();
$("file").onchange = async () => {
  const file = $("file").files[0];
  $("file").value = "";
  if (!file) return;
  if (file.size > 4 * 1024 * 1024) { message("The photo must be under 4 MB."); return; }
  message("Uploading photo…");
  try {
    await api("POST", "api/avatar", file, file.type || "application/octet-stream");
    message("");
    toast("Photo updated — it shows at the table and on the leaderboard.");
    refresh();
  } catch (e) { message(e.message); }
};
$("delphoto").onclick = async () => {
  if (!await Dialog.ask({ text: "Remove your profile photo?", ok: "Remove", danger: true })) return;
  try { await api("DELETE", "api/avatar"); refresh(); } catch (e) { message(e.message); }
};

// ---------- «я ещё на сайте» ----------
// Пока лобби открыто, сервер знает, что ты не закрыл сайт, и держит твоё место за столом.
// Закроешь сайт совсем (ни стола, ни лобби) — через 15 секунд встанешь из-за стола.
let seated = false;
let presenceOn = false;
let lobbyWs = null;
// Лобби закрывают (или обновляют) — сказать серверу «ухожу»: иначе он примет это за обрыв связи и будет ждать дольше
window.addEventListener("pagehide", () => { if (lobbyWs && lobbyWs.readyState === WebSocket.OPEN) lobbyWs.send(JSON.stringify({ type: "bye" })); });
function startPresence() { if (!presenceOn) { presenceOn = true; presence(); } }   // только после входа
function presence() {
  const proto = location.protocol === "https:" ? "wss:" : "ws:";
  const ws = new WebSocket(`${proto}//${location.host}${location.pathname.replace(/\/+$/, "")}/ws`);
  lobbyWs = ws;
  ws.onopen = () => {
    ws.send(JSON.stringify({ type: "hello", lobby: true, token: load("poker-token"), profile: load(KEY_PROFILE), app: appVersion() }));
    ws.send(JSON.stringify({ type: "lobby_chat_history" }));
  };
  ws.onmessage = (event) => {
    const msg = JSON.parse(event.data);
    if (msg.type === "auth") { ws.onclose = null; presenceOn = false; refresh(); return; }   // вход устарел
    if (msg.type === "lobby_chat_history") { chat.items = msg.items; chat.owner = msg.owner; renderChat(true); return; }
    if (msg.type === "lobby_chat") { chat.items.push(msg.msg); chat.items = chat.items.slice(-200); renderChat(true); return; }
    if (msg.type === "lobby_chat_deleted") { chat.items = chat.items.filter((m) => m.id !== msg.id); renderChat(false); return; }
    if (msg.type === "error") { toast(msg.text); return; }
    if (msg.type === "mtt_seat") { tableReady(msg.table); return; }      // рассадка / пересадка / ребай в турнире
    if (msg.type === "my_tables") {
      const codes = (l) => l.map((x) => x.code || "reg").sort().join();
      const changed = !data || codes(msg.tables) !== codes(myList());
      myLive = msg.tables;
      myLiveAt = performance.now();
      if (readyTable) renderReady();
      if (data && data.me) renderSeatbar();
      if (changed) refresh();                            // сел или встал — обновить кнопки Join
      return;
    }
    if (msg.type === "presence") {
      seated = msg.seated;
      if (data && (data.mine || null) !== (msg.table || null)) refresh();   // сел или встал — обновить кнопки столов
    }
  };
  ws.onclose = () => { if (lobbyWs === ws) lobbyWs = null; setTimeout(presence, 3000); };
}

refresh();
setInterval(refresh, 5000);          // лидеры и стол обновляются сами

// ---------- вкладка MTT: турниры ----------
let mtt = null;
let mttLoading = false;
let mttAt = 0;                 // когда пришёл api/mtt (на вкладке Cash — для значка LIVE хватит раза в 30 с)
// Значок LIVE у MTT в меню, пока турнир идёт или на паузе
function navLive() {
  const a = document.querySelector('#nav a[data-view="mtt"]');
  const on = Boolean(mtt && mtt.active && ["running", "paused"].includes(mtt.active.status));
  let b = a.querySelector(".navlive");
  if (on && !b) a.append(el("span", "navlive", "LIVE"));
  if (!on && b) b.remove();
}
async function loadMtt() {
  if (mttLoading) return;
  mttLoading = true;
  try { mtt = await api("GET", "api/mtt"); mttAt = Date.now(); renderMtt(); navLive(); if (currentView() === "home") renderHome(); }
  catch (e) { /* лобби обновится через 5 секунд */ }
  finally { mttLoading = false; }
}
const nfmt = (n) => Number(n).toLocaleString("en-US");
const usd = (cents) => (cents < 0 ? "−" : "") + "$" + (Math.abs(cents) % 100 ? (Math.abs(cents) / 100).toFixed(2) : String(Math.abs(cents) / 100)).replace(/\B(?=(\d{3})+(?!\d))/g, ",");
function inDays(ts) {
  const d = Math.round((new Date(ts * 1000).setHours(0, 0, 0, 0) - new Date().setHours(0, 0, 0, 0)) / 86400000);
  return d <= 0 ? "today" : d === 1 ? "tomorrow" : `in ${d} days`;
}
async function mttAct(action) {
  try { await api("POST", `api/mtt/${mtt.active.id}/${action}`, {}); await loadMtt(); refresh(); }
  catch (e) { toast(e.message); }
}
function ordinalEn(n) {
  if (!n) return "?";
  return n + (n % 100 >= 11 && n % 100 <= 13 ? "th" : { 1: "st", 2: "nd", 3: "rd" }[n % 10] || "th");
}
// Ссылка на карточку турнира (#mtt/<номер>): название турнира
function cardLink(id, text) {
  const a = el("a", "", text);
  a.href = `#mtt/${id}`;
  return a;
}
// ---------- Home: карточка «Сейчас» (турнир + мои столы) и «Tournaments» ----------
const seatSpot = document.createComment("место полосы My tables на вкладках Cash / MTT");
$("seatbar").before(seatSpot);
function placeSeatbar(view) {
  const bar = $("seatbar");
  if (view === "home") { if (bar.parentElement.id !== "rd-mytables") $("rd-mytables").prepend(bar); }
  else if (bar.previousSibling !== seatSpot) seatSpot.after(bar);
}
// Законченные турниры для списков: прошлые + только что закончившийся (он ещё «активный»)
function mttResults() {
  const a = mtt && mtt.active, res = mtt ? [...mtt.past] : [];
  if (a && a.status === "finished" && a.results) {
    const mine = a.results.find((r) => data.me && r.pid === data.me.id);
    res.unshift({ id: a.id, name: a.name, players: a.results.length, winner: (a.results.find((r) => r.place === 1) || {}).name,
                  me: mine ? { place: mine.place } : null });
  }
  return res;
}
const startsText = (a) => (a.starts_at ? `${inDays(a.starts_at)} ${new Date(a.starts_at * 1000).toLocaleTimeString("en-GB", { hour: "2-digit", minute: "2-digit" })}` : "start by the owner");
function renderHome() {
  // 1. «Сейчас»: идущий турнир / ближайший с кнопкой
  const a = mtt && mtt.active, me = a && a.me, top = $("rd-nowtop");
  const nameLine = (cls) => { const n = el("div", cls); n.append(cardLink(a.id, a.name)); n.dataset.notr = ""; return n; };
  if (a && ["running", "paused"].includes(a.status)) {
    const left = el("div");
    const rank = a.players.filter((p) => p.status === "playing").findIndex((p) => p.me) + 1;
    left.append(el("span", "st st-" + a.status, a.status === "paused" ? "Paused" : `Running · level ${a.level}`), nameLine("rd-big"),
                el("span", "muted small", `${nfmt(a.sb)}/${nfmt(a.bb)} · ${a.left} of ${a.entrants} left` + (rank && me && me.status === "playing" ? ` · you are ${ordinalEn(rank)}` : "")));
    let b;
    if (me && me.status === "playing" && me.table) { b = el("a", "go", "Back to table"); b.href = `table?t=${encodeURIComponent(me.table)}`; }
    else { b = el("a", "go ghost", "Watch"); b.href = `#mtt/${a.id}`; }
    top.replaceChildren(left, b);
  } else if (a && a.status === "registration") {
    const left = el("div");
    left.append(el("span", "st st-coming", "Coming up"), nameLine("rd-big"), el("span", "muted small", `${startsText(a)} · ${a.entrants} registered`));
    let b = null;
    if (me) b = el("span", "youin", "✓ You're in");
    else if (a.can_register) { b = el("button", "go", "Register"); b.type = "button"; b.onclick = () => mttAct("register"); }
    top.replaceChildren(left, ...(b ? [b] : []));
  } else top.replaceChildren(el("p", "muted rd-nonow", mtt ? "No tournament right now." : ""));
  // мои столы: полоса My tables (её двигает placeSeatbar) или подсказка с Quick seat
  const box = $("rd-mytables");
  let hint = box.querySelector(".rd-notable");
  if (!hint) {
    hint = el("p", "muted small rd-notable", "You are not at a table. ");
    const q = el("a", "linkbtn quickseat", "Quick seat →");
    hint.append(q);
    box.append(hint);
    renderQuick();                                     // адрес стола для новой ссылки Quick seat
  }
  hint.hidden = !$("seatbar").hidden;
  // 2. «Tournaments»: идущий / ближайший + 3 последних итога
  const rows = [];
  const row = (st, stTxt, id, name, right) => {
    const r = el("div", "rd-trow");
    const n = el("b");
    n.append(cardLink(id, name));
    n.dataset.notr = "";
    r.append(el("span", "st st-" + st, stTxt), n, el("span", "muted small", right));
    return r;
  };
  if (a && a.status !== "finished") {
    const reg = a.status === "registration";
    rows.push(row(reg ? "coming" : a.status, reg ? "Soon" : a.status === "paused" ? "Paused" : "Live", a.id, a.name,
                  reg ? `${a.entrants} registered` : `lvl ${a.level} · ${a.left} left`));
  }
  for (const r of mttResults().slice(0, 3)) rows.push(row("finished", "Ended", r.id, r.name, `🏆 ${r.winner || "—"}`));
  if (!rows.length) rows.push(el("p", "muted small", mtt ? "No tournaments planned. Ask Sanya to set one up!" : "Loading…"));
  $("rd-tours").replaceChildren(...rows);
}

// Телефон — как в mttinfo.css: узкий экран или телефон боком
const PHONE_Q = "(max-width: 820px), (max-height: 500px) and (pointer: coarse)";
// Компьютер: карточка турнира встроена справа от списка; телефон — окно на весь экран (как раньше)
function placeMttCard() {
  const ov = $("mttinfo"), slot = $("rd-mslot"), dlg = ov.querySelector(".ticard");
  const inSlot = !matchMedia(PHONE_Q).matches;
  if (inSlot && ov.parentElement !== slot) slot.append(ov);
  if (!inSlot && ov.parentElement === slot) $("toast").before(ov);
  if (inSlot) {
    dlg.removeAttribute("role");
    dlg.removeAttribute("aria-modal");
    document.body.classList.remove("sheet-open");
  } else {
    dlg.setAttribute("role", "dialog");
    dlg.setAttribute("aria-modal", "true");
    if (!ov.hidden) document.body.classList.add("sheet-open");
  }
}
matchMedia(PHONE_Q).addEventListener("change", () => { if (data && data.me && currentView() === "mtt") { placeMttCard(); renderMtt(); } });

// Список турниров: «Сейчас» (идущий / ближайший) и «Итоги» (до 6 прошлых); выбранный подсвечен
function renderMtt() {
  if (!mtt) return;
  const a = mtt.active;
  const sel = (/^#mtt\/(\d+)$/.exec(location.hash) || [])[1];
  const item = (id, st, stTxt, name, sub, right) => {
    const x = el("a", "rd-mit" + (String(id) === sel ? " on" : ""));
    x.href = `#mtt/${id}`;
    const top = el("div", "rd-mtop");
    top.append(el("span", "st st-" + st, stTxt));
    if (right) top.append(el("span", "muted small", right));
    const n = el("b", "", name);
    n.dataset.notr = "";
    x.append(top, n, el("span", "muted small", sub));
    return x;
  };
  const head = el("div", "head");
  head.append(el("h2", "", "Tournaments"));
  const items = [];
  if (a && a.status !== "finished") {
    const live = a.status !== "registration";
    items.push(el("div", "rd-msec", live ? "Now" : "Coming up"),
               item(a.id, live ? a.status : "coming", live ? (a.status === "paused" ? "Paused" : "Live") : "Soon", a.name,
                    live ? `level ${a.level} · ${nfmt(a.sb)}/${nfmt(a.bb)} · ${a.left} of ${a.entrants} left` : `${startsText(a)} · ${a.entrants} registered`,
                    a.buy_in ? usd(a.prize_pool) : "Free"));
  } else items.push(el("p", "muted small rd-mnone", "No tournaments planned. Ask Sanya to set one up!"));
  const res = mttResults();
  if (res.length) {
    items.push(el("div", "rd-msec", "Results"),
               ...res.slice(0, 6).map((r) => item(r.id, "finished", "Ended", r.name, `🏆 ${r.winner || "—"} · ${r.players} players`, r.me ? ordinalEn(r.me.place) : "")));
  }
  $("rd-mlist").replaceChildren(head, ...items);
  // компьютер: без номера в адресе открываем идущий / ближайший (или последний закончившийся)
  placeMttCard();
  const first = a ? a.id : res[0] && res[0].id;
  if (!sel && first && !matchMedia(PHONE_Q).matches && currentView() === "mtt") {
    history.replaceState(null, "", `#mtt/${first}`);
    if (window.syncMttCard) syncMttCard();
    $("rd-mlist").querySelectorAll(".rd-mit").forEach((x) => x.classList.toggle("on", x.getAttribute("href") === `#mtt/${first}`));
  }
}
