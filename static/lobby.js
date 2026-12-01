// NoDiddyPoker — лобби: вход / регистрация, ник, фото профиля, столы, таблица лидеров, инструменты хозяина.
// После входа сервер даёт ключ входа: он хранится в этом браузере (localStorage) и отправляется в заголовке X-Profile.

const $ = (id) => document.getElementById(id);
const KEY_PROFILE = "poker-profile";
function load(key) { try { return localStorage.getItem(key) || ""; } catch (e) { return ""; } }
function save(key, value) { try { value ? localStorage.setItem(key, value) : localStorage.removeItem(key); } catch (e) {} }

let data = null;
let wal = null, walAt = 0, walScene = "", walGlow = 0;   // баланс Đ (см. «баланс Đ» внизу)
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
    if (!walScene) { wal = data.wallet || null; walAt = performance.now(); }   // баланс Đ (null — выключен)
    render();
  } catch (e) { message(e.message); }
}

// ---------- что за стол ----------
// Вид игры: hold'em / omaha / bomb pot (кнопки на вкладке Cash game)
const KINDS = [
  { id: "holdem", title: "Hold'em" },
  { id: "omaha", title: "Omaha" },
  { id: "bomb", title: "Bomb Pot" },
];
function kindOf(t) { return t.bomb ? "bomb" : (t.game === "plo4" || t.game === "plo5") ? "omaha" : "holdem"; }
const isHU = (t) => t.seats === 2;
// All-in or Fold — своя страница (#aof); в Cash его нет. VIP — крупные ставки, своя группа в Cash
const cashTables = () => data.tables.filter((t) => !t.aof);
const aofTables = () => data.tables.filter((t) => t.aof)
  .sort((a, b) => (b.seated.length > 0) - (a.seated.length > 0) || b.seated.length - a.seated.length);
// Cash — 4 страницы (решение Саши 2026-11-29): Hold'em, Omaha, Bomb Pot (heads-up — на странице своей игры) и VIP
// (VIP Hold'em и Omaha — только там). Адрес #cash/<id>; пункт Cash ведёт на последнюю открытую страницу.
const CPAGES = [
  { id: "holdem", icon: "nlh", title: "Hold'em" },
  { id: "omaha", icon: "omaha", title: "Omaha" },
  { id: "bomb", icon: "bomb", title: "Bomb Pot" },
  { id: "vip", icon: "vip", title: "VIP" },
];
const freeSeats = (t) => t.seats - t.seated.length;
const pageOf = (t) => (t.vip ? "vip" : kindOf(t));
const pageTables = (id) => cashTables().filter((t) => pageOf(t) === id);
const pagePlayers = (id) => pageTables(id).reduce((n, t) => n + t.seated.length, 0);
function currentCashPage() {
  const sub = location.hash.replace("#", "").split("/")[1];
  if (CPAGES.some((p) => p.id === sub)) { if (load("poker-cashpage") !== sub) save("poker-cashpage", sub); return sub; }
  const saved = load("poker-cashpage");
  return CPAGES.some((p) => p.id === saved) ? saved : "holdem";
}

// Quick seat: самый людный стол со свободным местом из списка (не heads-up, я там не сижу, бай-ин по карману)
const buyinOf = (t) => (t.aof ? t.min_buyin : t.buyins ? t.buyins[0] : t.min_buyin);
function quickTable(pool) {
  const afford = (t) => !wal || wal.balance >= buyinOf(t);
  return pool.filter((t) => !isHU(t) && freeSeats(t) > 0 && !seatedAt(t.id) && afford(t))
    .sort((a, b) => b.seated.length - a.seated.length)[0];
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
  if (opts.buy) {
    const buy = el("span", "buy", "· " + (t.aof ? `stack ${fmt(t.min_buyin)} (${t.min_buyin / t.bb} BB) · auto rebuy`
      : t.buyins ? `buy-in ${t.buyins.map(short).join(" / ")}` : `buy-in from ${short(t.min_buyin)}`));
    if (wal && !t.aof) buy.replaceChildren("· buy-in ", Dw.dmEl(), t.buyins ? t.buyins.map(short).join(" / ") : `from ${short(t.min_buyin)}`);
    meta.append(buy);
  }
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
    else if (tablesFull()) { event.preventDefault(); toast(tooMany()); }
  };
  row.append(info, who, go);
  return row;
}
const short = (n) => n >= 1000 && n % 1000 === 0 ? `${n / 1000}k` : fmt(n);

// ---------- вкладки: Home / Cash game / MTT (адрес #home / #cash / #mtt, работает кнопка «назад») ----------
const VIEWS = ["home", "cash", "mtt", "aof", "casino"];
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
  // подпункты Cash в меню: число игроков на каждой странице; «Cash» ведёт на последнюю открытую страницу
  const page = view === "cash" ? currentCashPage() : null;
  document.querySelectorAll("#navsub a").forEach((a) => {
    const id = a.dataset.sub, n = pagePlayers(id);
    a.classList.toggle("on", id === page);
    if (id === page) a.setAttribute("aria-current", "page"); else a.removeAttribute("aria-current");
    a.querySelector(".sn").textContent = n || "";
    a.querySelector(".sn").hidden = !n;
    a.hidden = !pageTables(id).length;
  });
  $("navsub").classList.toggle("open", view === "cash");
  document.querySelector('#nav a[data-view="cash"]').href = "#cash/" + currentCashPage();
  const atAof = aofTables().reduce((s, t) => s + t.seated.length, 0);
  $("aofcount").hidden = !atAof;
  $("aofcount").textContent = atAof;
  // казино: пункт меню — только когда оно включено; число — сколько людей за столами блэкджека
  const casino = data.casino || null;
  $("navcasino").hidden = !casino;
  // людей, а не мест: у одного человека за столом блэкджека может быть до 3 мест
  const atCasino = casino ? new Set(casino.flatMap((t) => t.seated.map((p) => p.name))).size : 0;
  $("casinocount").hidden = !atCasino;
  $("casinocount").textContent = atCasino;

  renderMe(me);
  renderBalance();
  renderSeatbar();
  placeSeatbar(view);
  renderUpdate();
  renderQuick();
  renderOnline(me);
  if (view === "home") { renderLeaders(me); renderRichTabs(me); renderNews(); renderHome(); loadMtt(); }
  if (view === "mtt") { placeMttCard(); if (mtt) renderMtt(); loadMtt(); }
  if (view === "cash") { renderCash(); if (Date.now() - mttAt > 30000) loadMtt(); }
  if (view === "aof") { renderAof(); if (Date.now() - mttAt > 30000) loadMtt(); }   // и метка LIVE у MTT в меню
  if (view === "casino") renderCasino();
  if (window.syncMttCard) syncMttCard();
}

// Мой кружок в шапке, окно профиля и карточка «You»
function renderMe(me) {
  $("mechipava").replaceChildren(avatar(me.name, me.avatar, 30));
  $("mechipname").textContent = me.name;
  $("mechip").setAttribute("aria-label", `${me.name} — profile menu`);
  $("menudelphoto").hidden = !me.avatar;
  $("menuowner").hidden = !data.owner;
  $("menumttadmin").hidden = !(data.mtt_admin && !data.owner);   // админу турниров — только пульт турниров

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
  // меню профиля: сверху карточка «я» — место в рейтинге, Diddy points, раздачи и «Edit profile →» (Саша 2026-11-29)
  const i = data.leaders.findIndex((r) => r.id === me.id);
  const r = data.leaders[i];
  const nm = el("b", "", me.name);
  nm.dataset.notr = "";
  const stats = el("span", "mm-stats");
  stats.append(el("span", "", `${r && r.diddy > 0 ? `#${i + 1}` : "—"} leaderboard`), el("span", "dd", `${factor(r ? r.diddy : 0)} Diddy`),
               el("span", "", `${r ? fmt(r.hands) : "0"} hands`));
  const txt = el("span", "mm-txt");
  txt.append(nm, stats);
  $("mmhead").replaceChildren(avatar(me.name, me.avatar, 40), txt, el("span", "mm-edit", "Edit profile →"));
}
const factor = (v) => v.toFixed(1);                // Diddy points (бывший Diddy factor): всегда один знак после точки

// Полоса «Вы сидите за столом» — на всех вкладках
// ---------- My tables: все мои места (до 8, кэш + турнир) ----------
// Сводку присылает сервер по сокету лобби (my_tables) — свежая, с «твой ход» и секундами; до неё — из api/lobby.
let myLive = null, myLiveAt = 0;
const myList = () => myLive || (data && data.my) || [];
const maxTables = () => (data && data.max_tables) || 8;
const seatedAt = (code) => myList().some((x) => x.code === code);
const tablesFull = () => myList().length >= maxTables();
// текст с числом из сервера (MAX_TABLES), перевод — шаблон в i18n.js
const tooMany = () => `You can play at most ${maxTables()} tables at once. Leave one first.`;
// ---------- столы в своих окнах ----------
// На компьютере стол сразу открывается окном 960×720 (имя ndp-<код>, у турнира ndp-mtt-<номер турнира>), лобби остаётся лобби.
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
// окно турнира: одно на турнир (ndp-mtt-<номер>), при пересадке окно меняет адрес само; турниров может быть несколько
const mttWindow = (code) => { const m = /^m(\d+)-/.exec(code || ""); return m ? "ndp-mtt-" + m[1] : "ndp-mtt"; };
// Открыть стол. byClick — после нажатия игрока (браузер разрешает окно). Без нажатия окно может быть заблокировано —
// тогда возвращаем false и ничего не трогаем (лобби покажет плашку «стол готов — Open»).
function openTable(code, mtt, byClick = true) {
  const url = new URL(`table?t=${encodeURIComponent(code)}`, location.href).href;
  const name = mtt ? mttWindow(code) : "ndp-" + code;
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
  document.body.classList.toggle("is-seated", tablesFull());          // все слоты заняты — Quick seat прячется
  if (!list.length) return;
  $("mtcount").textContent = `${list.length}/${maxTables()}`;
  $("mtnote").textContent = tablesFull() ? "Table limit reached — leave one to join another" : "";
  const seated = list.filter((x) => x.code && !x.casino);           // «Sit out all» — только покер (в казино нет sit out)
  const allAway = seated.length && seated.every((x) => x.away);
  $("sitoutall").hidden = !seated.length;
  $("sitoutall").textContent = allAway ? "I'm back on all" : "Sit out all";
  $("sitoutall").onclick = () => sendLobby({ type: "away_all", value: !allAway });
  const passed = (performance.now() - myLiveAt) / 1000;
  $("mtlist").replaceChildren(...list.map((x) => {
    const row = el("div", "mtrow" + (x.my_turn ? " turn" : "") + (x.away ? " away" : "") + (x.mtt ? " mtt-t" : ""));
    const st = el("span", "mt-st");
    if (x.registered) st.textContent = "Signed up";
    else if (x.my_turn) {
      const chip = el("span", "mt-turn");
      chip.append(el("span", "", "Your turn"), " ", el("b", "mt-left", `${Math.max(0, Math.ceil((x.left || 0) - passed))}s`));
      chip.dataset.left = x.left || 0;
      st.append(chip);
    } else st.textContent = x.paused ? "Paused" : x.away ? "Sitting out" : "Waiting";
    const name = el("span", "mt-name");
    if (x.mtt) name.append(el("span", "mt-mtt", "MTT"));
    if (x.aof) name.append(el("span", "mt-mtt aofb", "AoF"));
    if (x.casino) name.append(el("span", "mt-mtt csnb", "BJ"));
    // «$25 NLH #1 · table 1»: название турнира пишет человек (не переводим), «· table 1» — переводим («· стол 1»)
    const tm = /^(.*) (· table \d+)$/.exec(x.name);
    const nm = el("b", "", tm ? tm[1] : x.name);
    nm.dataset.notr = "";
    if (tm) name.append(nm, el("b", "mt-tn", tm[2])); else name.append(nm);
    // турнир: игра · уровень · блайнды · моё место (название турнира целиком, мета — второй строкой)
    const g = x.game === "nlhe" ? "NLH" : String(x.game || "").toUpperCase();   // у записи в турнир игры нет
    if (x.casino) name.append(el("span", "mt-meta", `${x.seats > 1 ? `${x.seats} seats · ` : ""}${betRange(x)}`));
    else name.append(el("span", "mt-meta", x.registered ? (x.starts_at ? `starts ${startsText(x)}` : "starts soon")
      : x.mtt && x.level ? `${g} · level ${x.level} · ${fmt(x.sb)}/${fmt(x.bb)}` + (x.rank ? ` · ${ordinalEn(x.rank)} of ${x.of}` : "")
      : `${g} · ${fmt(x.sb)}/${fmt(x.bb)}`));
    const stack = el("span", "mt-stack", x.registered || x.stack == null ? "" : fmt(x.stack));
    const acts = el("span", "mt-acts");
    if (x.casino) {                                       // стол блэкджека — своя страница
      const open = el("a", "go mt-open", "Open");
      open.href = `casino?c=${encodeURIComponent(x.code)}`;
      acts.append(open);
    } else if (x.code) {
      const open = el("a", "go mt-open", "Open");
      open.href = `table?t=${encodeURIComponent(x.code)}`;
      acts.append(open);                                 // Open сам открывает стол окном (кнопку Pop out убрали — Саша, 2026-11-28)
    } else {
      const more = el("a", "mt-pop", "Details");
      more.href = x.tid ? `#mtt/${x.tid}` : "#mtt";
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
  const t = quickTable(view === "cash" ? pageTables(currentCashPage()) : cashTables());
  const ta = quickTable(aofTables());
  for (const [sel, q] of [[".aofquick", ta], [".quickseat:not(.aofquick)", t]]) {
    document.querySelectorAll(sel).forEach((a) => {
      a.hidden = tablesFull() || !q;
      if (q) a.href = tableLink(q);
      a.dataset.sit = q ? q.id : "";                   // клик — окно «Take a seat» в лобби (см. обработчик ниже)
    });
  }
}

// ---------- значки игр (макет дизайнера 2026-11-29, выбор Саши): Hold'em — две карты, Omaha — веер,
// Bomb Pot — взрыв из-под карт, AoF — карта с молнией. SVG 32×32 без шрифтов; цвет — у каждой игры свой.
const GCOL = { nlh: "#b48cff", omaha: "#4cc9ff", bomb: "#ff6a3d", aof: "#ffc94a", vip: "#ff8a3d" };
const CARD_BG = "#241938", INK = "#160f26", SPARK = "#ffd27a";
const SPADE = "M0 -5.2C-2.6 -2.6-5 -0.8-5 1.8C-5 3.9-3.1 5-1.2 3.7L-2 6.2H2L1.2 3.7C3.1 5 5 3.9 5 1.8C5 -0.8 2.6 -2.6 0 -5.2Z";
const DIAM = "M0 -5.5L4.4 0L0 5.5L-4.4 0Z";
const BOLT = "M1.3 -6.6L-3.6 0.9H-0.3L-1.5 6.6L3.7 -0.9H0.4Z";
function burst(cx, cy, r1, r2, n, rot = 0) {             // звезда-вспышка: n лучей
  const pts = [];
  for (let i = 0; i < n * 2; i++) {
    const r = i % 2 ? r1 : r2, a = rot + (Math.PI * i) / n - Math.PI / 2;
    pts.push(`${(cx + r * Math.cos(a)).toFixed(2)} ${(cy + r * Math.sin(a)).toFixed(2)}`);
  }
  return "M" + pts.join("L") + "Z";
}
const twoCards = (c, pip) => `<rect x="4.5" y="7" width="13" height="19" rx="2.6" transform="rotate(-13 11 16.5)" fill="${CARD_BG}" stroke="${c}" stroke-width="1.6"/>`
  + `<rect x="14" y="5" width="13" height="19" rx="2.6" transform="rotate(10 20.5 14.5)" fill="${c}"/>`
  + `<path d="${pip}" transform="translate(20.6 14.3) rotate(10) scale(1.05)" fill="${INK}"/>`;
const GICONS = {
  nlh: (c) => twoCards(c, SPADE),
  omaha: (c) => [-30, -10, 10, 30].map((r, i) => `<rect x="11" y="5" width="10" height="15" rx="2" transform="rotate(${r} 16 27)" fill="${i === 3 ? c : CARD_BG}" stroke="${c}" stroke-width="1.5"/>`).join("")
    + `<path d="${DIAM}" transform="rotate(30 16 27) translate(16 12.4) scale(.7)" fill="${INK}"/>`,
  bomb: (c) => `<path d="${burst(16, 17, 7.5, 15, 10, 0.15)}" fill="${c}" opacity=".95"/>`
    + `<path d="${burst(16, 17, 4.5, 9.5, 10, 0.45)}" fill="${SPARK}"/>`
    + `<rect x="7" y="9" width="11.5" height="16.5" rx="2.3" transform="rotate(-11 12.75 17.25)" fill="${CARD_BG}" stroke="${c}" stroke-width="1.6"/>`
    + `<rect x="13.5" y="7.5" width="11.5" height="16.5" rx="2.3" transform="rotate(9 19.25 15.75)" fill="${CARD_BG}" stroke="${c}" stroke-width="1.8"/>`
    + `<circle cx="19.2" cy="16.6" r="3.4" fill="${c}"/><path d="M21.4 13.8L23 12.2" stroke="${c}" stroke-width="1.6" stroke-linecap="round"/>`,
  aof: (c) => twoCards(c, BOLT),
  // VIP (вариант 2, выбор Саши): корона над фишкой Ember с золотым пунктиром
  vip: () => `<circle cx="16" cy="20.5" r="9.6" fill="#e8402a" stroke="#ff8a3d" stroke-width="1.8"/>`
    + `<circle cx="16" cy="20.5" r="7.2" fill="none" stroke="#ffd27a" stroke-width="2.2" stroke-dasharray="2.6 2.9" opacity=".9"/>`
    + `<circle cx="16" cy="20.5" r="3.4" fill="${INK}" opacity=".55"/>`
    + `<g transform="translate(16 8.6) scale(0.95)"><path d="M-6.4 3.6L-7 -4.2L-3.3 -0.9L0 -6L3.3 -0.9L7 -4.2L6.4 3.6Z" fill="#ffd27a" stroke="${INK}" stroke-width="1.3" stroke-linejoin="round"/>`
    + `<rect x="-6.6" y="4.4" width="13.2" height="2.6" rx="1" fill="#ffd27a" stroke="${INK}" stroke-width="1.1"/><circle cx="0" cy="-6" r="1.2" fill="#ffd27a" stroke="${INK}" stroke-width=".9"/></g>`,
};
function gameIcon(game, size = 32) {
  const span = el("span", "gicon-w");
  span.innerHTML = `<svg class="gicon gi-${game}" viewBox="0 0 32 32" width="${size}" height="${size}" aria-hidden="true">${GICONS[game](GCOL[game])}</svg>`;
  return span;
}
const gameKey = (t) => (t.aof ? "aof" : t.bomb ? "bomb" : kindOf(t) === "omaha" ? "omaha" : "nlh");
const GNAME = { nlh: "NL Hold'em", omaha: "Omaha", bomb: "Bomb Pot", aof: "All-in or Fold" };
const tableNum = (t) => { const m = /#(\d+)\s*$/.exec(t.name); return m ? m[1] : ""; };

// ---------- строка стола (Саша 2026-11-29): значок игры · блайнды · места кружками · Sit ----------
// Названия и бай-ина в строке нет: столы с одинаковыми блайндами различает «#1 / #2» под значком, heads-up — метка HU,
// полное название — в подсказке. Бай-ин выбирается в окне «Take a seat» (по Sit).
function seatDots(t, size) {
  const box = el("span", "sdots");
  for (let i = 0; i < t.seats; i++) {
    const p = t.seated[i];
    if (p) { const a = avatar(p.name, p.avatar, size); a.title = p.name; box.append(a); }
    else box.append(el("span", "sfree"));
  }
  box.dataset.notr = "";
  return box;
}
function gtRow(t) {
  const here = seatedAt(t.id), full = freeSeats(t) <= 0;
  // VIP-AoF — в золотом виде, как любой AoF: VIP там только группа и корона (Саша 2026-11-29)
  const row = el("div", "gt-row" + (here ? " mine" : "") + (t.seated.length ? " busy" : " empty") + (t.vip && !t.aof ? " vip" : "") + (t.aof ? " aof" : "") + (t.aof && t.vip ? " vipaof" : ""));
  row.title = t.name;
  const ic = el("span", "gt-ic");
  ic.append(gameIcon(gameKey(t), 34));
  const tag = isHU(t) ? el("span", "gt-hu", "HU") : tableNum(t) ? el("span", "gt-n", "#" + tableNum(t)) : null;
  if (tag) ic.append(tag);
  const bl = el("span", "gt-bl");
  if (t.vip) bl.append(el("span", "gt-crown", "👑"));
  bl.append(`${fmt(t.sb)}/${fmt(t.bb)}`);
  const seats = el("span", "gt-seats");
  seats.append(seatDots(t, 24), el("span", "gt-cnt", `${t.seated.length}/${t.seats}`));
  const go = el("a", "go gt-go" + (full && !here ? " off" : ""), here ? "Open" : full ? "Full" : "Sit");
  go.href = tableLink(t);
  go.onclick = (event) => {
    if (here) return;                                  // Open — окно стола (общий обработчик ссылок на стол)
    event.preventDefault();
    if (full) toast("This table is full.");
    else sitClick(t);
  };
  row.append(ic, bl, seats, go);
  return row;
}
// по блайндам; внутри — сначала столы с людьми, heads-up последним; между ставками — пунктир
function gtList(list) {
  const box = el("div", "gt-list");
  // по блайндам; в одной ставке — Hold'em раньше Omaha (страница VIP), потом столы с людьми; heads-up — отдельной
  // группой в самом конце (Саша 2026-11-29)
  // страница VIP Cash: сначала по игре (Hold'em, потом Omaha в самом конце), внутри игры — по ставкам
  const byGame = list.length > 0 && list.every((t) => t.vip && !t.aof);
  const omaha = (t) => (kindOf(t) === "omaha" ? 1 : 0);
  const order = (a, b) => (byGame ? omaha(a) - omaha(b) : 0) || a.sb - b.sb || omaha(a) - omaha(b) || b.seated.length - a.seated.length
    || Number(tableNum(a)) - Number(tableNum(b));
  // AoF: VIP-ставки (5000/10000 и выше) — своей группой «VIP» в самом конце (Саша 2026-11-29)
  const vipEnd = (t) => t.aof && t.vip;
  const rows = list.filter((t) => !isHU(t) && !vipEnd(t)).sort(order), hu = list.filter(isHU).sort(order), vips = list.filter(vipEnd).sort(order);
  let last = null;
  for (const t of rows) {
    const key = byGame ? `${omaha(t)}:${t.sb}` : t.sb;
    if (last !== null && key !== last) box.append(el("div", "gt-gap"));
    last = key;
    box.append(gtRow(t));
  }
  if (hu.length) {
    box.append(el("div", "gt-grp", "Heads-up"));
    hu.forEach((t) => box.append(gtRow(t)));
  }
  if (vips.length) {
    const g = el("div", "gt-grp gt-grp-vip");
    g.append(gameIcon("vip", 20), "VIP");
    box.append(g);
    vips.forEach((t) => box.append(gtRow(t)));
  }
  if (!list.length) box.append(el("p", "muted small", "No tables here yet."));
  return box;
}
function gtHead() {
  const cols = el("div", "gt-head");
  cols.append(el("span", "", "Game"), el("span", "", "Blinds"), el("span", "", "Seats"), el("span", ""));
  return cols;
}
const pageIcon = (info, size) => (info.icon ? gameIcon(info.icon, size) : el("span", "cp-hemo", "👑"));

// Левое меню (макет дизайнера 2026-11-30, вариант A): свои значки разделов вместо эмодзи.
// Подпункты Cash — без значков, только текст и число (решение Саши); значок игры — в заголовке открытой страницы.
const NCOL = { home: "#b48cff", mtt: "#ff6b81", cash: "#3ee08a", aof: "#ffc94a", casino: "#4ee0c2" };
const NICONS = {
  // Home: домик, на двери — пика
  home: (c) => `<path d="M7 14.5V25.5A2 2 0 0 0 9 27.5H23A2 2 0 0 0 25 25.5V14.5" fill="${CARD_BG}" stroke="${c}" stroke-width="1.7"/>`
    + `<path d="M3.8 15.6L16 5.2L28.2 15.6" fill="none" stroke="${c}" stroke-width="2.6" stroke-linecap="round" stroke-linejoin="round"/>`
    + `<path d="${SPADE}" transform="translate(16 19.6) scale(1.05)" fill="${c}"/>`,
  // MTT: кубок со звездой
  mtt: (c) => `<path d="M9.5 7.5H6.2C5 7.5 4.6 13.6 10 14.6M22.5 7.5H25.8C27 7.5 27.4 13.6 22 14.6" fill="none" stroke="${c}" stroke-width="1.8" stroke-linecap="round"/>`
    + `<path d="M9 5H23V11.5C23 16.4 20 19.6 16 19.6S9 16.4 9 11.5Z" fill="${c}"/>`
    + `<path d="${burst(16, 11.4, 1.7, 4.2, 5)}" fill="${INK}"/>`
    + `<rect x="14.4" y="19" width="3.2" height="4" fill="${c}"/>`
    + `<rect x="9.5" y="22.6" width="13" height="4.6" rx="1.4" fill="${CARD_BG}" stroke="${c}" stroke-width="1.6"/>`,
  // Cash: две фишки (пунктир по краю, как у VIP)
  cash: (c) => `<circle cx="11.5" cy="12" r="7.8" fill="${CARD_BG}" stroke="${c}" stroke-width="1.7"/>`
    + `<circle cx="11.5" cy="12" r="5.4" fill="none" stroke="${c}" stroke-width="1.8" stroke-dasharray="2.4 2.6" opacity=".8"/>`
    + `<circle cx="19.5" cy="19.5" r="9" fill="${c}"/>`
    + `<circle cx="19.5" cy="19.5" r="6.6" fill="none" stroke="${INK}" stroke-width="2.1" stroke-dasharray="2.6 2.9"/>`
    + `<circle cx="19.5" cy="19.5" r="3.1" fill="${INK}" opacity=".6"/>`,
  aof: (c) => GICONS.aof(c),
  // Casino: карта «21» и фишка (бирюзовый — свой цвет, макет дизайнера 2026-12-01)
  casino: (c) => `<rect x="4" y="4.5" width="15" height="21" rx="2.8" transform="rotate(-10 11.5 15)" fill="${CARD_BG}" stroke="${c}" stroke-width="1.7"/>`
    + `<text x="11.3" y="18.6" text-anchor="middle" transform="rotate(-10 11.5 15)" font-family="Inter Tight, Inter, sans-serif" font-weight="900" font-size="9.5" fill="${c}">21</text>`
    + `<circle cx="22" cy="21.5" r="8.2" fill="${c}"/>`
    + `<circle cx="22" cy="21.5" r="5.9" fill="none" stroke="${INK}" stroke-width="2" stroke-dasharray="2.4 2.7"/>`
    + `<circle cx="22" cy="21.5" r="2.7" fill="${INK}" opacity=".6"/>`,
};
document.querySelectorAll("#nav .nic[data-ic]").forEach((e) => {
  const k = e.dataset.ic;
  e.innerHTML = `<svg class="nicon ni-${k}" viewBox="0 0 32 32" width="22" height="22" aria-hidden="true">${NICONS[k](NCOL[k])}</svg>`;
});

// ---------- Cash: компьютер — страница одной игры ----------
function renderCashTable() {
  const page = currentCashPage();
  const info = CPAGES.find((p) => p.id === page);
  const list = pageTables(page);
  const box = $("rd-cash");
  box.classList.toggle("is-vip", page === "vip");
  const head = el("div", "rd-chead");
  const h = el("h2", "cp-h");
  h.append(pageIcon(info, 30), info.title);
  const quick = el("a", "go quickseat", "Quick seat");
  quick.href = "#";
  head.append(h, quick);                     // без описания игры и счётчиков (решение Саши 2026-11-30)
  box.replaceChildren(head, gtHead(), gtList(list));
}

// ---------- All-in or Fold: своя страница ----------
// AoF — те же ставки, что в кэше; у всех столов стек 10 BB (на 50/100 это 1,000, на 1,000/2,000 — 20,000)
function renderAof() {
  const list = aofTables();
  const box = $("rd-aof");
  const head = el("div", "rd-chead");
  const h = el("h2", "aof-h cp-h");
  h.append(gameIcon("aof", 30), "All-in or Fold");
  const quick = el("a", "go quickseat aofquick", "Quick seat");
  quick.href = "#";
  head.append(h, quick);                     // без пояснений и счётчиков, как в Cash (решение Саши 2026-11-30)
  box.replaceChildren(head, gtHead(), gtList(list));
  $("aoftables").replaceChildren(gtList(list));
  $("aofphead").replaceChildren(gameIcon("aof", 26), "All-in or Fold");
  renderQuick();
}

// ---------- Казино: столы блэкджека (макет дизайнера 2026-12-01) ----------
const casinoIcon = (size) => {
  const w = el("span", "gicon-w");
  w.innerHTML = `<svg class="gicon gi-casino" viewBox="0 0 32 32" width="${size}" height="${size}" aria-hidden="true">${NICONS.casino(NCOL.casino)}</svg>`;
  return w;
};
// ставки стола казино: без верхнего предела (max нет) — «от 100» (решение Саши: «dont limit the bets»)
const betRange = (t) => (t.max ? `bets ${short(t.min)} – ${short(t.max)}` : `bets from ${short(t.min)}`);
const CASINO_RULES = "6 decks · Blackjack pays 3:2 · Dealer stands on soft 17 · Insurance pays 2:1";
function casinoRow(t) {
  const n = t.seated.length;
  const row = el("div", "gt-row csn" + (t.here ? " mine" : "") + (n ? " busy" : " empty"));
  row.title = `${t.name} · ${betRange(t)}`;
  const ic = el("span", "gt-ic");
  ic.append(casinoIcon(34));
  const bl = el("span", "gt-bl csn-bl");
  const nm = el("b", "csn-nm", t.name);
  nm.dataset.notr = "";
  bl.append(nm, el("span", "csn-bets", t.max ? `${short(t.min)} – ${short(t.max)}` : `from ${short(t.min)}`));
  const seats = el("span", "gt-seats");
  seats.append(seatDots(t, 24), el("span", "gt-cnt", `${n}/${t.seats}`),
    el("span", "csn-st" + (t.playing ? " playing" : ""), t.playing ? `● Round ${t.round}` : n ? "Between rounds" : "Waiting for players"));
  const go = el("a", "go gt-go", t.here ? "Open" : "Sit");
  go.href = `casino?c=${encodeURIComponent(t.id)}`;
  row.append(ic, bl, seats, go);
  return row;
}
function renderCasino() {
  const list = data.casino;
  const box = $("rd-casino");
  if (!list) {                                   // казино выключено (адрес #casino открыли руками)
    box.replaceChildren(el("p", "csn-rules", "The casino is closed."));
    $("csntables").replaceChildren();
    return;
  }
  const head = el("div", "rd-chead");
  const h = el("h2", "cp-h csn-h");
  h.append(casinoIcon(30), "Casino");
  head.append(h);
  const gh = el("div", "gt-head");
  gh.append(el("span", "", "Game"), el("span", "", "Bets"), el("span", "", "Seats"), el("span", ""));
  const rows = () => {
    const l = el("div", "gt-list");
    list.forEach((t, i) => { if (i) l.append(el("div", "gt-gap")); l.append(casinoRow(t)); });
    return l;
  };
  box.replaceChildren(head, el("div", "csn-grp", "Blackjack"), gh, rows(), el("p", "csn-rules", CASINO_RULES));
  $("csnphead").replaceChildren(casinoIcon(26), "Casino");
  $("csntables").replaceChildren(el("div", "csn-grp", "Blackjack"), rows());
}

// ---------- Cash: и компьютер, и телефон (телефон — 4 вкладки над списком) ----------
function renderCash() {
  renderCashTable();
  const page = currentCashPage();
  const info = CPAGES.find((p) => p.id === page);
  $("kinds").replaceChildren(...CPAGES.filter((p) => pageTables(p.id).length).map((p) => {
    const a = el("a", "kind cp-tab cp-" + p.id + (p.id === page ? " on" : ""));
    a.href = "#cash/" + p.id;
    a.setAttribute("role", "tab");
    a.setAttribute("aria-selected", p.id === page ? "true" : "false");
    const n = pagePlayers(p.id);
    const nm = el("span", "kname");
    nm.append(p.icon ? gameIcon(p.icon, 18) : el("span", "kcrown", "👑"), p.title);
    a.append(nm, el("span", "kcount" + (n ? " live" : ""), n ? `${n} playing` : "nobody"));
    return a;
  }));
  $("listtitle").textContent = `${info.title} tables`;
  document.querySelector("#view-cash .a-list").classList.toggle("is-vip", page === "vip");
  $("tables").replaceChildren(gtList(pageTables(page)));
  splitWhere(pageTables(page), info);
  renderQuick();
}

// «Who's where» на странице Cash: сначала кто за столами этой страницы, ниже — все остальные
function splitWhere(list, info) {
  const names = new Set(list.map((t) => t.name));
  const lis = [...$("wherelist").querySelectorAll("li.person")];
  if (!lis.length) return;
  const here = [], other = [];
  for (const li of lis) (names.has(li.dataset.where || "") ? here : other).push(li);
  const parts = [];
  if (here.length) { const u = el("ul", "people"); u.append(...here); parts.push(el("div", "sub", `At ${info.title} tables`), u); }
  if (other.length) { const u = el("ul", "people"); u.append(...other); parts.push(el("div", "sub", "Elsewhere"), u); }
  $("wherelist").replaceChildren(...parts);
}

// ---------- окно «Take a seat» в лобби (Саша 2026-11-29) ----------
// Sit → выбрал бай-ин → «Sit · Đ 10,000» → сервер сажает (те же проверки: место, 4 стола, баланс) → открывается окно стола,
// а ты уже сидишь. Окно стола в браузере открываем прямо в клике (пустое), адрес подставляем после ответа: иначе
// браузер заблокирует его как всплывающее. Программа для компьютера окна создаёт сама — там открываем после ответа.
let sitShown = null;                     // какой стол сейчас в окне
let sitSeq = 0;
const sitWait = new Map();               // номер запроса -> {code, win, timer}
const AOF_NOASK = "poker-aof-noask";
function sitClick(t) {
  if (tablesFull()) { toast(tooMany()); return; }
  if (t.aof && load(AOF_NOASK) && (!wal || wal.balance >= t.min_buyin)) { doSit(t, t.min_buyin); return; }   // «больше не спрашивать»
  openSit(t);
}
function closeSit() { const ov = $("lsit"); if (ov) ov.hidden = true; sitShown = null; }
function openSit(t, chosenWas) {
  let ov = $("lsit");
  if (!ov) {
    ov = el("div", "overlay lsit-ov");
    ov.id = "lsit";
    ov.onclick = (event) => { if (event.target === ov) closeSit(); };
    document.body.append(ov);
  }
  sitShown = t.id;
  const bal = wal ? wal.balance : Infinity;            // баланс выключен — бай-ин бесплатный, как раньше
  const g = gameKey(t);
  const card = el("section", "card dialog lsit" + (t.vip && !t.aof ? " vip" : "") + (t.aof ? " aof" : "") + (t.aof && t.vip ? " vipaof" : ""));
  card.setAttribute("role", "dialog");
  card.setAttribute("aria-modal", "true");
  card.setAttribute("aria-label", "Take a seat");
  const x = el("button", "close", "×");
  x.type = "button";
  x.setAttribute("aria-label", "Close");
  x.onclick = closeSit;
  const top = el("div", "ls-top");
  const tt = el("div", "ls-tt");
  const nm = el("b", "", (t.vip ? "👑 " : "") + t.name);
  tt.append(nm, el("span", "ls-meta", `${GNAME[g]} · ${fmt(t.sb)}/${fmt(t.bb)}` + (t.bomb ? ` · bomb ${t.bomb / t.bb} BB` : "")));
  top.append(gameIcon(g, 44), tt);
  const seats = el("div", "ls-seats");
  const who = el("span", "", t.seated.length ? `${t.seated.length}/${t.seats} · ${t.seated.map((p) => p.name).join(", ")}` : `empty · ${t.seats} seats`);
  if (t.seated.length) who.dataset.notr = "";          // ники не переводим; «empty · 7 seats» — переводим
  seats.append(seatDots(t, 26), who);
  const parts = [x, top, seats];
  const list = t.aof ? [t.min_buyin] : t.buyins || [t.min_buyin];
  const low = list[0] > bal;
  let chosen = list.includes(chosenWas) && chosenWas <= bal ? chosenWas : list.find((v) => v <= bal) || list[0];   // самый маленький, что по карману
  const sit = el("button", "gold ls-sit");
  sit.type = "button";
  sit.id = "lsitgo";
  const line = el("div", "balline" + (low ? " low" : ""));
  const row = (k, n) => { const r = el("div", "r"); r.append(el("span", "k", k), Dw.dAmt(n)); return r; };
  const paint = () => {
    if (!wal) {
      line.hidden = true;
      sit.replaceChildren("Sit · ", fmt(chosen));
      return;
    }
    if (low) {
      const warn = el("p", "warn");
      warn.append("Not enough for this table — the smallest buy-in is ", Dw.dAmt(list[0]), ".");
      const parts2 = [row("Your balance", bal), warn, sitCollect(t)];
      const cheaper = cashTables().filter((c) => !isHU(c) && buyinOf(c) <= bal).sort((a, b) => buyinOf(b) - buyinOf(a))[0];
      if (cheaper && !t.aof) {                         // ссылка — только если есть стол дешевле баланса
        const lower = el("a", "lower", "Pick a smaller table →");
        lower.href = "#cash/" + pageOf(cheaper);
        lower.onclick = closeSit;
        parts2.push(lower);
      }
      line.replaceChildren(...parts2);
      sit.disabled = true;
      sit.textContent = "Not enough balance";
    } else {
      line.replaceChildren(row("From your balance", chosen), row("Balance after", bal - chosen),
        ...(t.aof ? [el("p", "note", `Below ${fmt(t.min_buyin)} at the start of a hand — topped back up to ${fmt(t.min_buyin)} from your balance. Win more — you keep it.`)] : []));
      sit.disabled = false;
      sit.replaceChildren("Sit · ", Dw.dAmt(chosen));
    }
  };
  if (t.aof) {
    const one = el("div", "ls-one");
    one.append(el("span", "k", "Everyone sits with"), Dw.dAmt(list[0], { cls: "big" }), el("small", "", `${list[0] / t.bb} BB · auto rebuy`));
    parts.push(one);
  } else {
    parts.push(el("div", "ls-lab", "Buy-in"));
    const pick = el("div", "choices ls-choices");
    pick.setAttribute("role", "radiogroup");
    list.forEach((v) => {
      const b = el("button", "");
      b.type = "button";
      b.setAttribute("role", "radio");
      b.append(wal ? Dw.dAmt(v) : fmt(v), el("small", "", `${v / t.bb} BB`));
      const no = v > bal;
      b.disabled = no;
      b.classList.toggle("no", no);
      const on = v === chosen && !no;
      b.classList.toggle("on", on);
      b.setAttribute("aria-checked", String(on));
      b.onclick = () => {
        chosen = v;
        save("poker-buyin", v);
        [...pick.children].forEach((c) => { c.classList.toggle("on", c === b); c.setAttribute("aria-checked", String(c === b)); });
        paint();
      };
      pick.append(b);
    });
    parts.push(pick);
  }
  paint();
  sit.onclick = () => doSit(t, chosen);
  parts.push(line, sit);
  if (t.aof) {
    const ask = el("label", "ls-ask");
    const cb = el("input");
    cb.type = "checkbox";
    cb.checked = Boolean(load(AOF_NOASK));
    cb.onchange = () => save(AOF_NOASK, cb.checked ? "1" : "");
    ask.append(cb, " ", el("span", "", "Don't ask again for AoF"));
    parts.push(ask);
  }
  const watch = el("a", "ls-watch", "👁 Just watch the table");       // тихая ссылка: смотреть — редкое действие
  watch.href = tableLink(t);
  watch.addEventListener("click", closeSit);
  parts.push(watch);
  card.append(...parts);
  ov.replaceChildren(card);
  ov.hidden = false;
  sit.focus();
}
// не хватает баланса: Collect прямо в окне (или отсчёт до него)
function sitCollect(t) {
  const left = walletLeft();
  if (left > 0) {
    const w = el("div", "collect wait ls-collect");
    w.append("⏱ ", el("span", "t", "Next in "), el("b", "", Dw.mmss(Math.min(left, 5999))));
    clearTimeout(sitCollect.timer);
    sitCollect.timer = setTimeout(() => { if (sitShown === t.id && !$("lsit").hidden) openSit(t); }, 1000);
    return w;
  }
  const b = el("button", "collect ls-collect");
  b.type = "button";
  b.append("Collect ", Dw.dAmt(wal.claim));
  b.onclick = async () => {
    b.disabled = true;
    try {
      const r = await api("POST", "api/wallet/claim", {});
      setWallet(r.wallet);
      if (sitShown === t.id) openSit(t);
    } catch (e) { toast(e.message); b.disabled = false; }
  };
  return b;
}
function doSit(t, amount) {
  if (!lobbyWs || lobbyWs.readyState !== 1) { toast("No connection to the server. Try again in a moment."); return; }
  const go = $("lsitgo");
  if (go) { if (go.disabled) return; go.disabled = true; }              // двойной клик: второй запрос не уходит
  const req = ++sitSeq;
  let win = null;
  if (useWindows() && !window.__ndpDesktop) {
    win = window.open("", "ndp-" + t.id, "popup,width=960,height=720");   // в клике — иначе заблокирует
  }
  const timer = setTimeout(() => sitDone({ type: "sit_failed", req, text: "The server didn't answer. Try again." }), 8000);
  sitWait.set(req, { code: t.id, win, timer, amount });
  save("poker-buyin", amount);
  lobbyWs.send(JSON.stringify({ type: "sit_at", table: t.id, buyin: amount, req }));
}
function sitDone(msg) {
  const w = sitWait.get(msg.req);
  if (!w) return;
  sitWait.delete(msg.req);
  clearTimeout(w.timer);
  let blank = true;
  try { blank = !w.win || w.win.location.href === "about:blank"; } catch (e) { blank = false; }
  if (msg.type === "seated") {
    closeSit();
    const url = new URL(`table?t=${encodeURIComponent(msg.table)}`, location.href).href;
    if (w.win && !w.win.closed) {
      if (blank) w.win.location.href = url;
      w.win.focus();
    } else openTable(msg.table, false, true);       // телефон — эта вкладка; программа — своё окно; окна заблокированы — вкладка
    refresh();
    return;
  }
  if (w.win && !w.win.closed && blank) w.win.close();   // не сели — пустое окно стола закрываем
  toast(msg.text);
  const go = $("lsitgo");
  if (go && sitShown === w.code) go.disabled = false;
  refresh();
}
// Quick seat (компьютер и телефон, Cash и AoF) — то же окно «Take a seat»; срабатывает раньше общего обработчика ссылок
document.addEventListener("click", (event) => {
  const a = event.target.closest && event.target.closest("a.quickseat");
  if (!a || event.button !== 0) return;
  event.preventDefault();
  event.stopPropagation();
  const t = data && data.tables.find((x) => x.id === a.dataset.sit);
  if (t) sitClick(t);
  else toast(tablesFull() ? tooMany() : "All tables are full.");
}, true);
document.addEventListener("keydown", (event) => { if (event.key === "Escape" && $("lsit") && !$("lsit").hidden) closeSit(); });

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
    li.dataset.where = p.state !== "lobby" ? p.where || "" : "";       // Cash: делим на «за столами этой страницы» / остальные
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
        event.preventDefault();
        if (full) toast("This table is full.");
        else if (tablesFull()) toast(tooMany());
        else if (t.mtt || isMttCode(t.id)) openTable(t.id, true, true);
        else sitClick(t);                                  // сесть к другу — то же окно «Take a seat»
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
let lbMode = load("poker-lb") === "rich" ? "rich" : "diddy";   // вкладка рейтинга: Diddy points / Richest
// Рейтинг Diddy (кто переезжает фаворитов): на Home первые 5, «Full table» — все
function renderLeaders(me) {
  $("since").textContent = "";                 // «since …» убрано (решение Саши 2026-11-30)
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
$("mmhead").onclick = () => { closeMenu(); openProfile(); };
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
  // связь лобби всегда одна: прошлую отключаем совсем (иначе две живые связи — сообщения чата дважды)
  if (lobbyWs) { lobbyWs.onopen = lobbyWs.onmessage = lobbyWs.onclose = null; try { lobbyWs.close(); } catch (e) { /* уже закрыта */ } }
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
    if (msg.type === "lobby_chat") {
      if (chat.items.some((m) => m.id === msg.msg.id)) return;       // это сообщение уже есть — не повторяем
      chat.items.push(msg.msg); chat.items = chat.items.slice(-200); renderChat(true); return;
    }
    if (msg.type === "lobby_chat_deleted") { chat.items = chat.items.filter((m) => m.id !== msg.id); renderChat(false); return; }
    if (msg.type === "error") { toast(msg.text); return; }
    if (msg.type === "mtt_seat") { tableReady(msg.table); return; }      // рассадка / пересадка / ребай в турнире
    if (msg.type === "seated" || msg.type === "sit_failed") { sitDone(msg); return; }   // ответ на «Sit» из окна в лобби
    if (msg.type === "wallet") { if (!walScene) setWallet(msg.wallet); return; }   // баланс изменился (сел, встал, Collect)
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
  ws.onclose = () => {                     // переподключаемся, только если это и есть текущая связь
    if (lobbyWs !== ws) return;
    lobbyWs = null;
    setTimeout(() => { if (!lobbyWs) presence(); }, 3000);
  };
}

refresh();
setInterval(refresh, 5000);          // лидеры и стол обновляются сами

// ---------- вкладка MTT: турниры ----------
let mtt = null;
let mttLoading = false;
let mttAt = 0;                 // когда пришёл api/mtt (на вкладке Cash — для значка LIVE хватит раза в 30 с)
// Турниры в памяти сервера (открытые и только что закончившиеся). Старый сервер без live — один active.
const mttLive = () => (mtt ? mtt.live || (mtt.active ? [mtt.active] : []) : []);
const mttRunning = (a) => ["running", "paused"].includes(a.status);
const mttPlaying = (a) => Boolean(a.me && a.me.status === "playing" && a.me.table);
// Открытые турниры: где я играю → идущие → регистрация по времени старта (сервер уже прислал в этом порядке)
const mttOpen = () => mttLive().filter((a) => ["registration", "running", "paused"].includes(a.status));
// моё место по фишкам среди оставшихся (из списка игроков турнира)
const mttRank = (a) => (a.players || []).filter((p) => p.status === "playing").findIndex((p) => p.me) + 1;
// мой стол турнира из сводки My tables: «твой ход» и секунды
const mttMyRow = (a) => myList().find((x) => x.code && x.tid === a.id);
const mttGame = (a) => (a.game === "nlhe" ? "NLH" : String(a.game || "").toUpperCase());
const tableNo = (code) => String(code || "").split("-").pop();
// Значок LIVE у MTT в меню: горит, если идёт хоть один турнир; идёт больше одного — с числом
function navLive() {
  const a = document.querySelector('#nav a[data-view="mtt"]');
  const n = mttLive().filter(mttRunning).length;
  let b = a.querySelector(".navlive");
  if (!n) { if (b) b.remove(); return; }
  if (!b) { b = el("span", "navlive"); a.append(b); }
  b.replaceChildren(el("span", "nl-w", "LIVE"), ...(n > 1 ? [el("b", "nl-c", String(n))] : []));
  b.classList.toggle("multi", n > 1);
}
async function loadMtt() {
  if (mttLoading) return;
  mttLoading = true;
  try { mtt = await api("GET", "api/mtt"); mttAt = Date.now(); renderMtt(); navLive(); if (currentView() === "home") renderHome(); }
  catch (e) { /* лобби обновится через 5 секунд */ }
  finally { mttLoading = false; }
}
const nfmt = (n) => Number(n).toLocaleString("en-US");
// Деньги турниров: центы → «€25», «$12.50». cur — валюта турнира (старые без поля — доллары)
const CUR_SIGN = { USD: "$", EUR: "€" };
const usd = (cents, cur) => (cents < 0 ? "−" : "") + (CUR_SIGN[cur] || "$") + (Math.abs(cents) % 100 ? (Math.abs(cents) / 100).toFixed(2) : String(Math.abs(cents) / 100)).replace(/\B(?=(\d{3})+(?!\d))/g, ",");
function inDays(ts) {
  const d = Math.round((new Date(ts * 1000).setHours(0, 0, 0, 0) - new Date().setHours(0, 0, 0, 0)) / 86400000);
  return d <= 0 ? "today" : d === 1 ? "tomorrow" : `in ${d} days`;
}
async function mttAct(action, id) {
  try { await api("POST", `api/mtt/${id}/${action}`, {}); await loadMtt(); refresh(); }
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
// Законченные турниры для списков: прошлые + только что закончившиеся (они ещё в live)
function mttResults() {
  const res = mtt ? [...mtt.past] : [];
  for (const a of mttLive()) {
    if (a.status !== "finished" || !a.results || res.some((r) => r.id === a.id)) continue;
    const mine = a.results.find((r) => data.me && r.pid === data.me.id);
    res.unshift({ id: a.id, name: a.name, players: a.results.length, winner: (a.results.find((r) => r.place === 1) || {}).name,
                  me: mine ? { place: mine.place } : null });
  }
  return res;
}
const startsText = (a) => (a.starts_at ? `${inDays(a.starts_at)} ${new Date(a.starts_at * 1000).toLocaleTimeString("en-GB", { hour: "2-digit", minute: "2-digit" })}` : "start by the owner");
function renderHome() {
  // 1. «Сейчас»: строка на каждый открытый турнир (до 3), у каждой своя кнопка
  const top = $("rd-nowtop"), list = mttOpen(), multi = list.length > 1;
  top.classList.toggle("multi", multi);
  const rowOf = (a) => {
    const r = el("div", "now-row" + (mttPlaying(a) ? " mine" : ""));
    const left = el("div", "now-l");
    const nm = el("div", multi ? "rd-big small" : "rd-big");
    nm.append(cardLink(a.id, a.name));
    nm.dataset.notr = "";
    const me = a.me, my = mttMyRow(a), rank = mttRank(a);
    let st, meta;
    if (mttRunning(a)) {
      st = el("span", "st st-" + a.status, a.status === "paused" ? "Paused" : `Running · level ${a.level}`);
      meta = `${nfmt(a.sb)}/${nfmt(a.bb)} · ${a.left} of ${a.entrants} left` + (rank && mttPlaying(a) ? ` · you are ${ordinalEn(rank)}` : "");
    } else {
      st = el("span", "st st-coming", "Coming up");
      meta = `${startsText(a)} · ${a.entrants} registered`;
    }
    const stl = el("div", "now-st");
    stl.append(st);
    if (my && my.my_turn) stl.append(el("span", "now-turn", "Your turn"));
    left.append(stl, nm, el("span", "muted small", meta));
    let b = null;
    if (mttPlaying(a)) {
      b = el("a", "go", multi ? `Back to table ${tableNo(me.table)}` : "Back to table");
      b.href = `table?t=${encodeURIComponent(me.table)}`;
      if (my && my.my_turn) b.classList.add("hot");
    } else if (mttRunning(a)) { b = el("a", "go ghost", "Watch"); b.href = `#mtt/${a.id}`; }
    else if (me) b = el("span", "youin", "✓ You're in");
    else if (a.can_register) { b = el("button", "go", "Register"); b.type = "button"; b.onclick = () => mttAct("register", a.id); }
    r.append(left, ...(b ? [b] : []));
    return r;
  };
  if (list.length) top.replaceChildren(...list.map(rowOf));
  else top.replaceChildren(el("p", "muted rd-nonow", mtt ? "No tournament right now." : ""));
  // яркая кнопка — одна: у стола, где мой ход (или у первого турнира, где играю); остальные «Back to table» — контуром
  const gos = [...top.querySelectorAll(".now-row.mine .go")];
  const main = gos.find((g) => g.classList.contains("hot")) || gos[0];
  gos.forEach((g) => g.classList.toggle("ghost", g !== main));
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
  // 2. «Tournaments»: все открытые + 3 последних итога
  const rows = [];
  const row = (st, stTxt, id, name, right) => {
    const r = el("div", "rd-trow");
    const n = el("b");
    n.append(cardLink(id, name));
    n.dataset.notr = "";
    r.append(el("span", "st st-" + st, stTxt), n, el("span", "muted small", right));
    return r;
  };
  for (const a of list) {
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

// Список турниров: «Now» (идущие), «Coming up» (регистрация), «Results» (до 6 прошлых); выбранный подсвечен.
// У турнира, где я, — метка: Playing · table 2 · 5th of 9 / Your turn · table 1 / ✓ You're in
function mttMeTag(a) {
  if (mttPlaying(a)) {
    const my = mttMyRow(a), rank = mttRank(a), tag = el("span", "mt-me play");
    if (my && my.my_turn) { tag.classList.add("turn"); tag.append(el("b", "", "Your turn"), ` · table ${tableNo(a.me.table)}`); }
    else tag.append(el("b", "", "Playing"), ` · table ${tableNo(a.me.table)}` + (rank ? ` · ${ordinalEn(rank)} of ${a.left}` : ""));
    return tag;
  }
  if (a.me && a.me.status === "registered") return el("span", "mt-me in", "✓ You're in");
  return null;
}
function renderMtt() {
  if (!mtt) return;
  const sel = (/^#mtt\/(\d+)$/.exec(location.hash) || [])[1];
  const item = (id, st, stTxt, name, sub, right, tag) => {
    const x = el("a", "rd-mit" + (String(id) === sel ? " on" : "") + (tag ? (tag.classList.contains("in") ? " mine-in" : " mine") : ""));
    x.href = `#mtt/${id}`;
    const top = el("div", "rd-mtop");
    top.append(el("span", "st st-" + st, stTxt));
    if (right) top.append(el("span", "muted small", right));
    const n = el("b", "", name);
    n.dataset.notr = "";
    x.append(top, n, el("span", "muted small", sub));
    if (tag) x.append(tag);
    return x;
  };
  const head = el("div", "head");
  head.append(el("h2", "", "Tournaments"));
  if (data && data.mtt_admin) {                      // хозяин и админ турниров: вход в пульт турниров
    const adm = el("a", "rd-madmin", "🛠 Console");
    adm.href = data.owner ? "admin#tournaments" : "mtt-admin";
    head.append(adm);
  }
  const items = [];
  const list = mttOpen(), now = list.filter(mttRunning), soon = list.filter((a) => a.status === "registration");
  const prize = (a) => (a.buy_in ? usd(a.prize_pool + (a.pko ? a.bounty_pool || 0 : 0), a.currency) : "Free");   // PKO: весь фонд вместе с баунти
  if (now.length) {
    items.push(el("div", "rd-msec", now.length > 1 ? `Now · ${now.length}` : "Now"),
               ...now.map((a) => item(a.id, a.status, a.status === "paused" ? "Paused" : "Live", a.name,
                                      `level ${a.level} · ${nfmt(a.sb)}/${nfmt(a.bb)} · ${a.left} of ${a.entrants} left`, prize(a), mttMeTag(a))));
  }
  if (soon.length) {
    items.push(el("div", "rd-msec", "Coming up"),
               ...soon.map((a) => item(a.id, "coming", "Soon", a.name, `${startsText(a)} · ${a.entrants} registered`, prize(a), mttMeTag(a))));
  }
  if (!list.length) items.push(el("p", "muted small rd-mnone", "No tournaments planned. Ask Sanya to set one up!"));
  const res = mttResults();
  if (res.length) {
    items.push(el("div", "rd-msec", "Results"),
               ...res.slice(0, 6).map((r) => item(r.id, "finished", "Ended", r.name, `🏆 ${r.winner || "—"} · ${r.players} players`, r.me ? ordinalEn(r.me.place) : "")));
  }
  $("rd-mlist").replaceChildren(head, ...items);
  // компьютер: без номера в адресе открываем первый из списка (или последний закончившийся)
  placeMttCard();
  const first = list[0] ? list[0].id : res[0] && res[0].id;
  if (!sel && first && !matchMedia(PHONE_Q).matches && currentView() === "mtt") {
    history.replaceState(null, "", `#mtt/${first}`);
    if (window.syncMttCard) syncMttCard();
    $("rd-mlist").querySelectorAll(".rd-mit").forEach((x) => x.classList.toggle("on", x.getAttribute("href") === `#mtt/${first}`));
  }
  mttAlsoNote();
}
// Карточка турнира: «ты играешь и в другом турнире» — сверху полоса с кнопкой к тому столу
function mttAlsoNote() {
  const card = document.querySelector("#mttinfo .ticard");
  if (!card) return;
  const sel = Number((/^#mtt\/(\d+)$/.exec(location.hash) || [])[1]);
  const other = sel ? mttLive().filter((a) => a.id !== sel && mttPlaying(a) && mttRunning(a)) : [];
  let box = card.querySelector(".mt-also");
  if (!other.length) { if (box) box.remove(); return; }
  if (!box) { box = el("div", "mt-also"); card.prepend(box); }
  box.replaceChildren(...other.map((a) => {
    const line = el("div", "mt-also-row");
    const n = el("b", "", a.name);
    n.dataset.notr = "";
    const go = el("a", "go mt-also-go", "Back to that table");
    go.href = `table?t=${encodeURIComponent(a.me.table)}`;
    line.append(el("span", "mt-also-i", "♠"), el("span", "", "You're also playing "), n, el("span", "muted", ` · table ${tableNo(a.me.table)}`), go);
    return line;
  }));
}
window.addEventListener("hashchange", () => setTimeout(mttAlsoNote, 0));

// ---------- баланс Đ (кошелёк): карточка в меню, таблетка на телефоне, Collect, вкладка Richest ----------
// Сервер присылает {balance, left (секунд до Collect), claim, period}; отсчёт идёт от времени, когда пришло.
// Время следующего Collect решает только сервер — браузер лишь показывает отсчёт.
function walletLeft() { return wal ? Math.max(0, Math.ceil(wal.left - (performance.now() - walAt) / 1000)) : 0; }
function setWallet(w) {
  const was = wal ? wal.balance : null;
  wal = w || null;
  walAt = performance.now();
  if (wal && was != null && wal.balance !== was) walGlow = performance.now() + 1600;
  renderBalance();
}
function collectBtn(small) {
  const claim = wal.claim, left = walletLeft();
  if (walScene === "got") {
    const b = el("button", "collect got");
    b.type = "button";
    b.disabled = true;
    b.append("✓ ", "Collected");
    return b;
  }
  if (left <= 0) {
    const b = el("button", "collect");
    b.type = "button";
    if (small) b.append(Dw.dAmt(claim, { plus: true, short: true }));
    else b.append("Collect ", Dw.dAmt(claim));
    b.title = `Free ${fmt(claim)} play chips every hour`;
    b.onclick = () => collect(b);
    return b;
  }
  const w = el("div", "collect wait");
  w.title = `Next ${fmt(claim)} in ${Dw.mmss(left)}`;
  const t = el("span", "t");
  if (!small) t.append("Next in ");
  t.append(el("b", "", Dw.mmss(Math.min(left, 5999))));
  const bar = el("i", "bar"), fill = el("i");
  fill.style.width = `${Math.max(0, Math.min(100, Math.round(100 - (left / wal.period) * 100)))}%`;
  bar.append(fill);
  w.append("⏱ ", t, bar);
  return w;
}
function renderBalance() {
  const on = Boolean(wal && data && data.me);
  const top = document.querySelector(".top");
  let box = $("balbox"), pill = $("balpill");
  if (!box) { box = el("div", "balbox"); box.id = "balbox"; top.insertBefore(box, $("langspot")); }
  if (!pill) {
    pill = el("button", "balpill"); pill.id = "balpill"; pill.type = "button";
    pill.onclick = () => { location.hash = "#home"; setTimeout(() => { const r = $("balrow"); if (r) r.scrollIntoView({ block: "center", behavior: "smooth" }); }, 50); };
    top.insertBefore(pill, $("langspot"));
  }
  box.hidden = pill.hidden = !on;
  document.querySelector(".top .brand").classList.toggle("hasbal", on);
  let row = $("balrow");
  if (!on) {
    if (row) row.hidden = true;
    return;
  }
  const glow = performance.now() < walGlow ? " glow" : "";
  const head = el("div", "bal-head"), txt = el("div", "bal-txt");
  txt.append(el("span", "k", "Balance"), Dw.dAmt(wal.balance, { cls: "big" + glow }), Dw.dAmt(wal.balance, { short: true, cls: "mid" + glow }));
  head.append(Dw.coinEl(34), txt);
  const lg = collectBtn(false), sm = collectBtn(true);
  lg.classList.add("lg");
  sm.classList.add("sm");
  box.replaceChildren(head, lg, sm);
  pill.replaceChildren(Dw.coinEl(20), el("b", "", Dw.dShort(wal.balance)), ...(walletLeft() <= 0 && !walScene ? [el("span", "rdot")] : []));
  pill.setAttribute("aria-label", `Balance ${fmt(wal.balance)}`);
  // телефон: Collect — под приветствием на Home (плашек в шапке Home больше нет, Саша 2026-11-29)
  if (!row) { row = el("div", "balrow"); row.id = "balrow"; $("greetonline").after(row); }
  row.hidden = false;
  row.replaceChildren(collectBtn(false));
}
// раз в секунду — отсчёт до Collect (и конец подсветки)
setInterval(() => { if (wal) renderBalance(); }, 1000);

async function collect(btn) {
  btn.disabled = true;
  try {
    const r = await api("POST", "api/wallet/claim", {});
    const before = wal ? wal.balance : 0;
    walScene = "got";
    setWallet(r.wallet);
    flyCoins(r.wallet.claim, before, r.wallet.balance);
    setTimeout(() => { walScene = ""; renderBalance(); }, 1600);
  } catch (e) {
    toast(e.message);
    refresh();
  }
}
// 7 монет летят дугой от кнопки к сумме баланса (~0,8 с), над суммой «+Đ 500,000», сумма считается вверх
function flyCoins(claim, from, to) {
  const phoneNow = matchMedia("(max-width: 820px)").matches;
  const visible = (n) => n && n.offsetParent !== null;
  const src = [phoneNow ? document.querySelector("#balrow .collect") : null, document.querySelector(".balbox .collect.lg"),
               document.querySelector(".balbox .collect.sm"), document.querySelector("#balrow .collect")].find(visible);
  const dst = [phoneNow ? $("balpill") : null, document.querySelector(".balbox .damt.big"),
               document.querySelector(".balbox .damt.mid"), $("balpill")].find(visible);
  countUp(from, to);
  if (!src || !dst || matchMedia("(prefers-reduced-motion: reduce)").matches) return;
  const a = src.getBoundingClientRect(), b = dst.getBoundingClientRect();
  const x0 = a.left + a.width / 2, y0 = a.top + a.height / 2, x1 = b.left + 14, y1 = b.top + b.height / 2;
  for (let i = 0; i < 7; i++) {
    const c = Dw.coinEl(18 + i);
    c.className = "flycoin";
    document.body.append(c);
    const path = [];
    for (let k = 0; k <= 10; k++) {
      const t = k / 10;
      const x = x0 + (x1 - x0) * t + Math.sin(t * Math.PI) * (phoneNow ? 60 : 70), y = y0 + (y1 - y0) * t - Math.sin(t * Math.PI) * 40;
      path.push({ transform: `translate(${x - 10}px, ${y - 10}px)`, opacity: t < 0.9 ? 1 : 0 });
    }
    c.animate(path, { duration: 800, delay: i * 70, easing: "ease-in", fill: "both" }).onfinish = () => c.remove();
  }
  const plus = el("span", "flyplus");
  plus.append(Dw.dAmt(claim, { plus: true }));
  plus.style.left = Math.max(8, Math.min(innerWidth - 160, b.left)) + "px";
  plus.style.top = Math.max(4, b.top - 30) + "px";
  document.body.append(plus);
  setTimeout(() => plus.remove(), 1500);
}
function countUp(from, to) {
  const t0 = performance.now(), dur = 900;
  const step = () => {
    const k = Math.min(1, (performance.now() - t0) / dur);
    const v = Math.round(from + (to - from) * (1 - (1 - k) ** 3));
    document.querySelectorAll(".balbox .damt.big").forEach((n) => { n.lastChild.textContent = fmt(v); });
    if (k < 1) requestAnimationFrame(step);
  };
  requestAnimationFrame(step);
}

// Рейтинг: вкладки «Diddy points» / «Richest» (Richest — только когда баланс включён)
function renderRichTabs(me) {
  const card = document.querySelector(".a-leaders");
  const inner = card.querySelector(".inner");
  let tabs = $("lbtabs");
  if (!tabs) { tabs = el("div", "lbtabs"); tabs.id = "lbtabs"; tabs.setAttribute("role", "tablist"); inner.prepend(tabs); }
  const on = Boolean(wal && data.richest);
  tabs.hidden = !on;
  card.querySelector("h2").textContent = on ? "Leaderboard" : "Diddy leaderboard";
  if (!on) return;
  tabs.replaceChildren(...[["diddy", "Diddy points"], ["rich", "Richest"]].map(([k, title]) => {
    const b = el("button", k === lbMode ? "on" : "", title);
    b.type = "button";
    b.setAttribute("role", "tab");
    b.setAttribute("aria-selected", String(k === lbMode));
    b.onclick = () => { lbMode = k; save("poker-lb", k === "rich" ? "rich" : ""); render(); };
    return b;
  }));
  if (lbMode !== "rich") { $("lbhow").textContent = "Crack a 69%+ favourite in an all-in — cash or tournament. The bigger the favourite, the more Diddy points."; return; }
  $("lbhow").textContent = "Who has the most play chips on balance. Updates after every session.";
  $("since").textContent = "";
  const head = el("tr");
  for (const h of ["#", "Player", "Balance"]) head.append(el("th", "", h));
  $("lbhead").replaceChildren(head);
  const rows = data.richest;
  const limit = leadersAll ? rows.length : 5;
  $("leaders").replaceChildren(...rows.slice(0, limit).map((r, i) => {
    const tr = el("tr", r.id === me.id ? "me" : "");
    const who = el("td", "player"), pw = el("div", "pwho"), nm = el("span", "", r.name);
    nm.title = r.name;
    nm.dataset.notr = "";
    pw.append(avatar(r.name, r.avatar, 30), nm);
    who.append(pw);
    const b = el("td", "rich");
    b.append(Dw.dAmt(r.balance, { short: true }));
    tr.append(el("td", "rank", ["🥇", "🥈", "🥉"][i] || String(i + 1)), who, b);
    return tr;
  }));
  if (rows.length) {
    const nm = el("b", "", rows[0].name);
    nm.dataset.notr = "";
    $("leaderspeek").replaceChildren("🥇 ", nm, " ", Dw.dAmt(rows[0].balance, { short: true }));
  }
  $("fulltable").hidden = !rows.length;        // как у Diddy: кнопка есть всегда — карточки одного размера
  $("fulltable").textContent = leadersAll ? "Show less" : `Full table${rows.length > 5 ? ` (${rows.length})` : ""} →`;
  card.classList.remove("lb-diddy");
}
