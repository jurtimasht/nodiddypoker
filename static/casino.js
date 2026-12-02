// NoDiddyPoker — стол блэкджека (вариант V1 «полукруг», выбор Саши 2026-12-01).
// Вся игра — на сервере (blackjack.py): браузер только показывает состояние и шлёт ходы.
// Тексты — по-английски; русский даёт i18n.js (словарь). Hit / Stand / Double / Split / Insure — по-английски и в RU.
"use strict";
const KEY_PROFILE = "poker-profile";
const KEY_REPEAT = "poker-bj-repeat";
const load = (k) => { try { return localStorage.getItem(k) || ""; } catch (e) { return ""; } };
const save = (k, v) => { try { localStorage.setItem(k, v); } catch (e) { /* приватное окно */ } };
const $ = (id) => document.getElementById(id);
const el = (tag, cls, text) => { const n = document.createElement(tag); if (cls) n.className = cls; if (text !== undefined) n.textContent = text; return n; };
const D = (n, plus) => Dw.dAmt(n, plus ? { plus: true } : {});
const fmt = (n) => Number(n).toLocaleString("en-US");
const short = (n) => (n >= 1000 && n % 1000 === 0 ? `${n / 1000}k` : fmt(n));
const CODE = (new URLSearchParams(location.search).get("c") || "bj1").replace(/[^a-z0-9]/g, "").slice(0, 12);
const SUIT = { s: "♠", h: "♥", d: "♦", c: "♣" };
const TIMES = { betting: 15, turns: 15, insurance: 8, done: 4 };      // как в blackjack.py (для колец и полосок)
const CHIPS = [[100, "ch1"], [500, "ch2"], [1000, "ch3"], [5000, "ch4"], [25000, "ch5"], [100000, "ch6"], [500000, "ch7"], [1000000, "ch8"]];
const chipLabel = (n) => (n >= 1000000 ? `${n / 1000000}M` : n >= 1000 ? `${n / 1000}k` : String(n));
// места на экране: сервер считает 0…6 по очереди хода, первое ходит справа (как «первая база» в казино)
const POS = [[1035, 322], [920, 425], [772, 494], [600, 516], [428, 494], [280, 425], [165, 322]];
const ICON = '<svg viewBox="0 0 32 32" width="26" height="26" aria-hidden="true"><rect x="4" y="4.5" width="15" height="21" rx="2.8" transform="rotate(-10 11.5 15)" fill="#241938" stroke="#4ee0c2" stroke-width="1.7"/><text x="11.3" y="18.6" text-anchor="middle" transform="rotate(-10 11.5 15)" font-family="Inter Tight" font-weight="900" font-size="9.5" fill="#4ee0c2">21</text><circle cx="22" cy="21.5" r="8.2" fill="#4ee0c2"/><circle cx="22" cy="21.5" r="5.9" fill="none" stroke="#160f26" stroke-width="2" stroke-dasharray="2.4 2.7"/></svg>';

let ws = null, retry = 1000, retryTimer = null;
let state = null, recvAt = 0, balance = null;
let selSeat = null;                 // на какое из моих мест сейчас ставлю
const draft = {};                   // место -> набранная, но ещё не отправленная ставка
// ---------- анимация раздачи (Саша: «animation on card dealing, so everything doesnt appear at once») ----------
// Сервер присылает карты сразу; браузер ставит новые в очередь: карта за картой вылетают из башмака по кругу, как в
// казино (место 1 … крупье, второй круг, закрытая карта крупье — рубашкой). Итоги показываются, когда всё долетело.
// Первое состояние после входа или переподключения — без анимации (карты уже на столе).
const DEAL_MS = 300;                // одна карта (сервер даёт на неё blackjack.CARD_ANIM = 0.3 с запаса)
const SHOE_AT = [840, 50];          // откуда летят карты (башмак на сцене)
const anim = new Map();             // ключ карты -> когда начинает лететь (performance.now)
let animEnd = 0, firstState = true, calmTimer = null;
function schedule(key) {
  if (anim.has(key)) return;
  if (firstState) { anim.set(key, -1e9); return; }
  const start = Math.max(performance.now(), animEnd);
  anim.set(key, start);
  animEnd = start + DEAL_MS;
}
const landed = (key) => (anim.has(key) ? anim.get(key) + DEAL_MS : 0) <= performance.now();
const calm = () => performance.now() >= animEnd;
function scheduleNew(st) {
  // порядок раздачи: по проходам — первая карта всем местам по порядку хода, потом крупье; вторая — так же
  const seats = st.seats.map((x, i) => i).filter((i) => st.seats[i] && st.seats[i].hands.length);
  const dc = st.dealer.cards;
  const longest = Math.max(dc.length, 0, ...seats.flatMap((i) => st.seats[i].hands.map((h) => h.cards.length)));
  for (let p = 0; p < longest; p++) {
    for (const i of seats) st.seats[i].hands.forEach((h, k) => { if (p < h.cards.length) schedule(`${st.round}:${i}:${k}:${p}:${h.cards[p]}`); });
    if (p < dc.length) schedule(`${st.round}:d:${p}:${dc[p]}`);
  }
  if (anim.size > 600) for (const k of [...anim.keys()].slice(0, 300)) anim.delete(k);      // старые раунды
  firstState = false;
  // когда всё долетит — перерисовать (показать суммы и итоги)
  clearTimeout(calmTimer);
  if (!calm()) calmTimer = setTimeout(() => { renderStage(); renderDock(); }, animEnd - performance.now() + 30);
}
let lastRound = -1, repeatSent = -1;

// ---------- связь ----------
function send(data) { if (ws && ws.readyState === 1) ws.send(JSON.stringify(data)); }
function connect() {
  if (ws) { ws.onopen = ws.onmessage = ws.onclose = null; try { ws.close(); } catch (e) { /* уже закрыта */ } }
  const proto = location.protocol === "https:" ? "wss:" : "ws:";
  const base = location.pathname.replace(/\/casino$/, "");
  ws = new WebSocket(`${proto}//${location.host}${base}/ws/casino?c=${CODE}`);
  ws.onopen = () => { retry = 1000; firstState = true; $("offline").hidden = true; send({ type: "hello", profile: load(KEY_PROFILE) }); };
  ws.onmessage = (event) => {
    const msg = JSON.parse(event.data);
    if (msg.type === "casino") {
      state = msg; recvAt = performance.now();
      if (msg.balance != null) balance = msg.balance;
      render();
      if (histOpen && msg.phase === "done" && msg.round !== histRound) { histRound = msg.round; send({ type: "history" }); }   // новый раунд — в историю
    } else if (msg.type === "wallet" && msg.wallet) { balance = msg.wallet.balance; renderTop(); renderDock(); }
    else if (msg.type === "fair") onFair(msg);
    else if (msg.type === "casino_history") renderHistory(msg);
    else if (msg.type === "error") toast(msg.text);
    else if (msg.type === "auth") location.href = "./";
    else if (msg.type === "too_many_tabs") toast(msg.text);
  };
  ws.onclose = () => {
    $("offline").hidden = false;
    clearTimeout(retryTimer);
    retryTimer = setTimeout(connect, retry);
    retry = Math.min(retry * 2, 10000);
  };
}
addEventListener("pagehide", () => send({ type: "bye" }));
// честный башмак: свой секрет — с первого своего места (так его ждёт сервер), тем же кодом, что в покере
function onFair(msg) {
  if (typeof Fair === "undefined" || !state) return;      // fair.js объявляет const Fair — это не window.Fair
  const mine = state.mine || [];
  const seat = state.seed_seat != null ? state.seed_seat : mine.length ? mine[0] : null;    // место — от сервера
  Fair.onNote(msg, { seat, send, warn: toast });
}

let toastTimer = null;
function toast(text) {
  const t = $("toast");
  t.textContent = text;
  t.hidden = false;
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => { t.hidden = true; }, 3500);
}

// ---------- карты, фишки, суммы ----------
function card(code, cw, key, from) {
  const c = el("div", "card " + (code === "back" ? "back" : code.slice(-1)));
  c.style.setProperty("--cw", cw + "px");
  const start = key && anim.get(key);
  if (start != null && performance.now() < start + DEAL_MS) {
    // закрытая карта крупье открывается — переворот на месте; остальные — полёт из башмака
    const hole = /:d:1:/.test(key) && code !== "back" && anim.has(key.replace(/:[^:]+$/, ":back"));
    c.classList.add(hole ? "flipin" : "fly");
    c.style.setProperty("--dl", `${Math.round(start - performance.now())}ms`);
    if (from) { c.style.setProperty("--fx", `${from[0]}px`); c.style.setProperty("--fy", `${from[1]}px`); }
  }
  if (code !== "back") {
    const r = code[0] === "T" ? "10" : code[0];
    c.append(el("span", "r", r), el("span", "u", SUIT[code.slice(-1)]), el("span", "R", r));
  }
  return c;
}
// at — примерно где на сцене лежит эта рука: карта летит из башмака к ней
function cardsEl(list, cw, key, at) {
  const w = el("div", "cards" + (list.length >= 4 ? " many" : ""));
  const from = at ? [SHOE_AT[0] - at[0], SHOE_AT[1] - at[1]] : null;
  list.forEach((x, i) => w.append(card(x, cw, key && `${key}:${i}:${x}`, from)));
  return w;
}
const handLanded = (key, cards) => cards.every((x, i) => landed(`${key}:${i}:${x}`));
function value(list) {
  let t = 0, a = 0;
  for (const x of list) {
    if (x === "back") continue;
    const r = x[0];
    t += r === "A" ? 11 : "TJQK".includes(r) ? 10 : Number(r);
    if (r === "A") a++;
  }
  while (t > 21 && a) { t -= 10; a--; }
  return { t, soft: a > 0 && t < 21 };
}
function totEl(list, bj, final) {
  if (bj) return el("span", "tot bj", "BJ");
  const v = value(list);
  return el("span", "tot" + (v.t > 21 ? " bust" : v.soft ? " soft" : ""), v.soft && !final ? `${v.t - 10}/${v.t}` : String(v.t));
}
// стопка на круге — настоящими фишками по номиналу (крупные снизу), как поставил: 2,600 = 1k + 1k + 500 + 100
const DEN = [[1000000, "ch8"], [500000, "ch7"], [100000, "ch6"], [25000, "ch5"], [5000, "ch4"], [1000, "ch3"], [500, "ch2"], [100, "ch1"]];
function discs(amount) {
  const list = [];
  let left = amount;
  for (const [v, c] of DEN) while (left >= v && list.length < 10) { list.push(c); left -= v; }
  if (!list.length) list.push("ch1");
  const box = el("div", "discs");
  const big = phone();                                // телефон: фишки крупнее (сцена там ужата вдвое)
  const ch = big ? 18 : 12, step = big ? 6 : 4;
  const h = ch + (list.length - 1) * step;
  box.style.height = h + "px";
  list.forEach((c, n) => { const d = el("i", c); d.style.top = (h - ch - n * step) + "px"; box.append(d); });
  return box;
}
function betEl(amount) { const s = el("div", "stack"); const a = el("span", "amt"); a.append(D(amount)); s.append(discs(amount), a); return s; }
const RESTXT = { win: "WIN", lose: "LOSE", push: "PUSH", blackjack: "BLACKJACK", bust: "BUST" };
// short — только сумма (цвет и так говорит, выиграл или нет): у рук после сплита и на телефоне у чужих рук,
// иначе длинные ярлыки («ВЫИГРЫШ +Đ5,000») закрывают друг друга (проверка дизайнера 2026-12-01)
function resEl(h, short) {
  const net = h.paid - h.bet;
  const r = el("span", "res " + h.result, short && net ? "" : RESTXT[h.result] || h.result);
  if (net) { const b = el("b"); if (net < 0) b.append("−"); b.append(D(Math.abs(net), net > 0)); r.append(b); }
  if (short) r.classList.add("short");
  return r;
}

// ---------- часы: сколько осталось до конца ставок / хода / страховки ----------
const phone = () => matchMedia("(max-height: 500px)").matches;
const leftNow = () => (state && state.left != null ? Math.max(0, state.left - (performance.now() - recvAt) / 1000) : null);
function ring(red) {
  const r = el("div", "ring" + (red ? " red" : ""));
  r.dataset.timer = "ring";
  r.append(el("span", "", ""));
  return r;
}
function timebar() { const tb = el("div", "tb"); const i = el("i"); i.dataset.timer = "bar"; tb.append(i); return tb; }
function tickTimers() {
  const total = (state && TIMES[state.phase]) || 15;
  // сервер даёт запас на полёт карт (срок = долетели + 15 с): часы показывают время с момента, как карты легли
  const raw = leftNow();
  const left = raw == null ? null : Math.min(raw, total);
  document.querySelectorAll("[data-timer]").forEach((n) => {
    const p = left == null ? 0 : Math.min(1, left / total);
    if (n.dataset.timer === "ring") { n.style.setProperty("--p", p); n.firstChild.textContent = left == null ? "" : String(Math.ceil(left)); }
    else if (n.dataset.timer === "bar") n.style.width = `${p * 100}%`;
    else if (n.dataset.timer === "secs") n.textContent = left == null ? "" : `${Math.ceil(left)}s`;
  });
}
setInterval(tickTimers, 200);

// ---------- шапка ----------
function renderTop() {
  if (!state) return;
  const t = $("ttl");
  t.innerHTML = ICON;
  const nm = el("span", "", state.name || "Blackjack");
  nm.dataset.notr = "";
  t.append(nm, el("small", "", state.max ? `bets ${short(state.min)} – ${short(state.max)}` : `bets from ${short(state.min)}`));
  document.title = `${state.name || "Blackjack"} — NoDiddyPoker`;
  const b = $("bal");
  b.replaceChildren(Dw.coinEl(32), Dw.dAmt(balance || 0, { auto: true }));
}

// ---------- стол ----------
const myPid = () => { const m = state.mine || []; return m.length ? state.seats[m[0]].pid : null; };
function myNet() {
  // итог раунда для меня: выплаты − ставки − страховка (+ страховка 2:1, если у крупье блэкджек)
  const dealerBJ = state.dealer.cards.length === 2 && value(state.dealer.cards).t === 21;
  let net = 0, hands = 0;
  for (const i of state.mine || []) {
    const s = state.seats[i];
    if (!s || !s.hands.length) continue;
    for (const h of s.hands) { net += h.paid - h.bet; hands++; }
    if (s.insurance) net += dealerBJ ? 2 * s.insurance : -s.insurance;
  }
  return hands ? { net, hands } : null;
}
function seatNote(s, i) {
  const ph = state.phase;
  if (s.leaving) return "leaving";
  if (!s.online) return "away";
  if (ph === "turns" && state.turn && state.turn[0] === i) return null;     // таймер ставит seatTimer
  if (ph === "insurance" && s.hands.length) return s.insurance == null ? "Deciding…" : s.insurance ? "Insured" : "No insurance";
  if ((ph === "betting" || ph === "idle") && !s.bet) return "betting…";
  if (ph === "turns" && s.hands.length && s.hands.every((h) => h.done)) {
    const h = s.hands[s.hands.length - 1];
    return h.value > 21 ? "" : `Stand · ${h.value}`;
  }
  return "";
}
function renderStage() {
  const stage = $("stage");
  stage.replaceChildren();
  stage.append(el("div", "felt"));
  const lg = el("img", "logo"); lg.src = "static/logo.webp"; lg.alt = ""; stage.append(lg);
  stage.append(el("div", "tray", "discards"));
  if (state.shoe) {
    const pct = Math.round((state.shoe.left / 312) * 100);
    const shoe = el("div", "shoe");
    const inner = el("span");
    inner.append(el("b", "", `${pct}%`), el("span", "", "shoe left"));
    shoe.append(inner);
    shoe.title = `Shoe ${state.shoe.no} · fingerprint ${state.shoe.fp || "—"}`;
    stage.append(shoe);
  }
  stage.append(el("div", "rail"));
  stage.insertAdjacentHTML("beforeend", `<svg class="arc" viewBox="0 0 1200 640" aria-hidden="true"><defs>
    <path id="a1" d="M 330 110 A 270 140 0 0 0 870 110"/><path id="a2" d="M 370 110 A 230 104 0 0 0 830 110"/></defs>
    <text font-size="21"><textPath href="#a1" startOffset="50%" text-anchor="middle">BLACKJACK PAYS 3 TO 2</textPath></text>
    <text class="t2"><textPath href="#a2" startOffset="50%" text-anchor="middle">DEALER STANDS ON SOFT 17 · INSURANCE PAYS 2 TO 1</textPath></text></svg>`);
  // крупье
  const d = el("div", "dealer");
  const dc = state.dealer.cards;
  if (dc.length) {
    d.append(cardsEl(dc, phone() ? 86 : 70, `${state.round}:d`, [600, 90]));
    const lbl = el("div", "lbl", "Dealer");
    const shown = dc.filter((c) => c !== "back");
    const tot = totEl(shown, shown.length === 2 && dc.length === 2 && value(shown).t === 21, !dc.includes("back"));
    if (!handLanded(`${state.round}:d`, dc)) tot.style.visibility = "hidden";      // сумма — когда карты долетели
    lbl.append(tot);
    d.append(lbl);
  } else {
    const msg = state.phase === "shuffle" ? "Shuffling… · new shoe" : state.phase === "paused" ? "The table is stopped"
      : state.phase === "dealer" ? "" : "Place your bets";
    d.append(el("div", "msg", msg), el("div", "lbl", "Dealer"));
  }
  stage.append(d);
  // места
  const mine = state.mine || [];
  state.seats.forEach((s, i) => {
    const isMe = mine.includes(i);
    const turn = state.phase === "turns" && state.turn && state.turn[0] === i;
    const seat = el("div", "seat" + (isMe ? " me" : "") + (turn ? " turn" : "") + (!s ? " free" : "") + (isMe && i === selSeat && betting() ? " sel" : "")
      + (s && (!s.online || s.leaving) ? " off" : ""));
    seat.style.left = (phone() ? 600 + (POS[i][0] - 600) * 1.07 : POS[i][0]) + "px";   // телефон: места чуть шире — плашки крупнее
    seat.style.top = POS[i][1] + "px";
    seat.dataset.i = i;
    // моя ставка, которую я набираю фишками, лежит в моём круге сразу (ещё не отправлена — пунктир)
    const drafting = isMe && betting() && draft[i] != null && draft[i] !== s.bet;
    const amount = s ? (s.hands.length ? s.hands.reduce((x, h) => x + h.bet, 0) : drafting ? draft[i] : s.bet) : 0;
    const spot = el("div", "spot" + (!amount ? " empty" : "") + (s && !s.hands.length && (s.bet || drafting) ? " pending" : ""));
    spot.dataset.n = i + 1;
    // после сплита итог места — на круге ставки вместо суммы ставки (зелёный / красный), а не ярлыком над руками
    // телефон — так у всех мест: летающие ярлыки итога там налезали на соседние руки (проверка дизайнера)
    const splitDone = calm() && s && (s.hands.length > 1 || phone()) && s.hands.length > 0 && s.hands.every((h) => h.result);
    if (splitDone) {
      const net = s.hands.reduce((sum, h) => sum + h.paid - h.bet, 0);
      const st = el("div", "stack");
      const a = el("span", "amt net " + (net > 0 ? "win" : net < 0 ? "lose" : "push"));
      if (net < 0) a.append("−");
      a.append(net ? D(Math.abs(net), net > 0) : "PUSH");
      st.append(discs(amount), a);
      spot.append(st);
    } else if (amount) spot.append(betEl(amount));
    if (s && s.insurance) spot.append(el("span", "tag ins", "INS"));
    if (isMe && betting() && (state.can.bet || []).includes(i)) {
      spotDrag(spot, i);                              // фишку с круга можно утащить обратно в лоток
      if (amount) {                                   // ✕ на стопке — очистить только этот круг
        const x = el("button", "spotx", "✕");
        x.type = "button";
        x.title = "Clear this circle";
        x.setAttribute("aria-label", "Clear this circle");
        x.onpointerdown = (e) => e.stopPropagation();
        x.onclick = (e) => { e.stopPropagation(); clearSeats([i]); };
        spot.append(x);
      }
    }
    const pl = el("div", "plate");
    if (!s) {
      pl.append(el("div", "nm", state.can.sit ? "Sit here" : `seat ${i + 1}`));
      if (state.can.sit) {
        pl.append(el("div", "st", `seat ${i + 1}`));
        seat.classList.add("open");
        seat.title = "Take this seat";
        seat.onclick = () => send({ type: "sit", seat: i });
      }
    } else {
      const nm = el("div", "nm", isMe ? (mine.length > 1 ? `You · ${i + 1}` : "You") : s.name);
      if (!isMe) nm.dataset.notr = "";
      pl.append(nm);
      const note = seatNote(s, i);
      if (turn) {
        const st = el("div", "st");
        if (isMe) st.append(el("span", "yt", "your turn ·"), " ");      // на телефоне — только секунды (не влезало)
        st.append(el("span", "", ""));
        st.lastChild.dataset.timer = "secs";
        pl.append(st, timebar());
      } else if (note) pl.append(el("div", "st", note));
      if (state.phase === "insurance" && s.hands.length && s.insurance == null) pl.append(timebar());
      if ((state.phase === "betting") && !s.bet) pl.append(timebar());
      if (isMe) {
        seat.title = mine.length > 1 ? `Your seat ${i + 1}` : "Your seat";
        seat.onclick = () => { if (betting()) { selSeat = i; render(); } };
        if (!s.hands.length || state.phase === "done") {
          const x = el("button", "x", "✕");
          x.type = "button";
          x.title = "Leave this seat";
          x.setAttribute("aria-label", "Leave this seat");
          x.onclick = (e) => { e.stopPropagation(); send({ type: "leave", seat: i }); };
          pl.append(x);
        }
      }
    }
    seat.append(spot, pl);
    if (s && s.hands.length) {
      const n = s.hands.length, split = n > 1;
      // после сплита (проверка дизайнера 2026-12-01): руки сеткой по 2 в ряд (3-я и 4-я — рядом выше), итог руки —
      // цветом её суммы, а сумма денег — одним ярлыком над всеми руками места. У мест справа руки — к центру стола
      const x = POS[i][0];
      const hs = el("div", "hands" + (split ? " split" + (x > 640 ? " toleft" : x < 560 ? " toright" : "") + (x < 300 || x > 900 ? " edge" + (n > 2 ? " tall" : "") : "") : ""));
      const big = isMe ? (phone() ? 84 : 64) : (phone() ? 68 : 54);
      const cw = split ? Math.round(big * (n > 2 ? (phone() ? 0.6 : 0.68) : 0.8)) : big;
      const short = phone();                       // телефон: в ярлыке только сумма (крупный итог — в панели справа)
      s.hands.forEach((h, k) => {
        const cur = turn && state.turn[1] === k;
        const hand = el("div", "hand" + (cur ? " cur" : "") + (state.phase === "turns" && h.done ? " done" : ""));
        if (split) { hand.style.gridRow = n > 2 && k < 2 ? 2 : 1; hand.style.gridColumn = (x > 640 ? 1 - (k % 2) : k % 2) + 1; }
        const tot = totEl(h.cards, h.blackjack, h.done || state.phase === "done");
        const show = calm();                       // итог руки — когда все карты (и крупье) долетели
        if ((split || phone()) && h.result && show) tot.classList.add("r-" + h.result);
        if (!handLanded(`${state.round}:${i}:${k}`, h.cards)) tot.style.visibility = "hidden";
        const at = [phone() ? 600 + (x - 600) * 1.07 : x, POS[i][1] - 110 - (split && n > 2 && k >= 2 ? 110 : 0)];
        hand.append(cardsEl(h.cards, cw, `${state.round}:${i}:${k}`, at), tot);
        if (h.result && !split && !phone() && show) hand.append(resEl(h, short));
        hs.append(hand);
      });
      seat.append(hs);
    }
    stage.append(seat);
  });
  // итог раунда у меня
  // (у меня 3–4 руки после сплита — второй ряд рук стоит как раз под плашкой: тогда итог только в панели)
  const tall = (state.mine || []).some((i) => state.seats[i] && state.seats[i].hands.length > 2);
  if (state.phase === "done" && !tall && calm()) {
    const r = myNet();
    if (r) {
      const t = el("div", "toast" + (r.net > 0 ? "" : r.net < 0 ? " lose" : " even"));
      if (r.net) { const v = el("span"); if (r.net < 0) v.append("−"); v.append(D(Math.abs(r.net), r.net > 0)); t.append(v); } else t.append("Push");
      if (r.hands > 1) t.append(el("small", "", `${r.hands} hands`));
      stage.append(t);
    }
  }
}

// ---------- полёт фишки: из панели в мой круг на столе (и обратно по Clear) ----------
const spotOf = (i) => document.querySelector(`.seat[data-i="${i}"] .spot`);
function flyChip(cls, from, to, done) {
  if (!from || !to || matchMedia("(prefers-reduced-motion: reduce)").matches) { if (done) done(); return; }
  const a = from.getBoundingClientRect(), b = to.getBoundingClientRect();
  const chip = el("div", "flychip " + cls);
  const size = 34;
  chip.style.left = `${a.left + a.width / 2 - size / 2}px`;
  chip.style.top = `${a.top + a.height / 2 - size / 2}px`;
  document.body.append(chip);
  requestAnimationFrame(() => {
    chip.style.transform = `translate(${b.left + b.width / 2 - a.left - a.width / 2}px, ${b.top + b.height / 2 - a.top - a.height / 2}px) scale(.8)`;
  });
  setTimeout(() => { chip.remove(); if (done) done(); }, 340);
}

// ---------- панель ----------
const betting = () => state && ["idle", "betting"].includes(state.phase) && (state.can.bet || []).length > 0;
function pickSeat() {
  const can = state.can.bet || [];
  if (!can.includes(selSeat)) selSeat = can.find((i) => !state.seats[i].bet) ?? can[0] ?? null;
  return selSeat;
}
function myBetsTotal(except) {
  return (state.mine || []).reduce((x, i) => x + (i === except ? 0 : state.seats[i].bet || 0), 0);
}
// ---------- ставки: черновик по местам, одна кнопка Place bet на все, перетаскивание фишек ----------
let sending = false;                // Place bet отправлен, ждём ответ стола (кнопка неактивна)
const amountOf = (i) => (draft[i] != null ? draft[i] : (state.seats[i] && state.seats[i].bet) || 0);
function addDraft(i, n) {
  if (!state || !betting() || !(state.can.bet || []).includes(i)) return;     // ставки уже закрылись — фишку не кладём
  draft[i] = Math.max(0, amountOf(i) + n);
  selSeat = i;
  renderStage(); renderDock();
}
function placeAll() {
  // все изменённые круги — одним сообщением: сервер ставит всё или ничего (не хватает на все — ни одной)
  const bets = {};
  for (const j of state.can.bet || []) if (draft[j] != null && draft[j] !== (state.seats[j].bet || 0)) bets[j] = draft[j];
  if (!Object.keys(bets).length) return;
  sending = true;
  send({ type: "bets", bets });
  setTimeout(() => { sending = false; renderDock(); }, 1500);
  renderDock();
}
function clearSeats(list) {
  const tray = document.querySelector(".chipbtn");
  const zero = {};
  for (const j of list) {
    const top = topChip(amountOf(j));
    if (top) flyChip(bigChip(amountOf(j)), spotOf(j), tray, null);   // улетает настоящая фишка стопки (самая крупная)
    draft[j] = 0;
    if (state.seats[j].bet) zero[j] = 0;
  }
  if (Object.keys(zero).length) send({ type: "bets", bets: zero });
  renderStage(); renderDock();
}
const bigChip = (amount) => (DEN.find(([v]) => amount >= v) || DEN[DEN.length - 1])[1];
// верхняя фишка стопки (самая мелкая из разложенных по номиналу) — её снимает перетаскивание обратно в лоток
function topChip(amount) {
  let left = amount, last = null;
  for (const [v, c] of DEN) while (left >= v) { last = [v, c]; left -= v; }
  return last;
}
// Перетаскивание мышью и пальцем: фишка из лотка — на любой мой круг; фишка с круга — обратно в лоток.
// Короткое нажатие без движения — как клик: фишка летит в выбранный круг.
function dragGhost(cls, x, y) {
  const g = el("div", "flychip dragchip " + cls);
  g.style.left = `${x - 17}px`; g.style.top = `${y - 17}px`; g.style.transition = "none";
  document.body.append(g);
  return g;
}
function dropSeat(x, y) {
  const hit = document.elementFromPoint(x, y);
  const seat = hit && hit.closest(".seat.me");
  const i = seat ? Number(seat.dataset.i) : null;
  return i != null && (state.can.bet || []).includes(i) ? i : null;
}
// Слежение за перетаскиванием — через окно, а не кнопку: панель перерисовывается (пришло новое состояние стола),
// кнопка исчезает, а палец ещё на экране. Один перенос за раз; «призрак» убирается всегда.
let dragging = null;
function startDrag(e, cls, onTap, onDrop, target) {
  e.preventDefault();
  if (dragging) dragging.end(null);
  const x0 = e.clientX, y0 = e.clientY;
  const st = { ghost: null, over: null };
  const mark = (i) => {
    document.querySelectorAll(".seat.drop").forEach((n) => n.classList.remove("drop"));
    if (i != null) { const n = document.querySelector(`.seat[data-i="${i}"]`); if (n) n.classList.add("drop"); }
  };
  const move = (ev) => {
    if (!st.ghost && Math.hypot(ev.clientX - x0, ev.clientY - y0) < 6) return;
    if (!st.ghost) st.ghost = dragGhost(cls, ev.clientX, ev.clientY);
    st.ghost.style.left = `${ev.clientX - 17}px`; st.ghost.style.top = `${ev.clientY - 17}px`;
    st.over = target ? target(ev.clientX, ev.clientY) : null;
    mark(st.over);
  };
  const end = (ev) => {
    removeEventListener("pointermove", move);
    removeEventListener("pointerup", end);
    removeEventListener("pointercancel", end);
    mark(null);
    dragging = null;
    if (!st.ghost) { if (ev && ev.type === "pointerup") onTap(); return; }
    st.ghost.remove();
    if (ev && ev.type === "pointerup" && betting()) onDrop(ev.clientX, ev.clientY, st.over);
  };
  addEventListener("pointermove", move);
  addEventListener("pointerup", end);
  addEventListener("pointercancel", end);
  dragging = { end };
}
function chipDrag(b, cls, value) {
  b.onclick = (e) => { if (e.detail === 0) flyChip(cls, b, spotOf(pickSeat()), () => addDraft(pickSeat(), value)); };   // клавиатура
  b.onpointerdown = (e) => {
    if (b.disabled || e.button > 0) return;
    startDrag(e, cls,
      () => { const i = pickSeat(); flyChip(cls, b, spotOf(i), () => addDraft(i, value)); },   // нажатие — в выбранный круг
      (x, y, over) => { if (over != null) addDraft(over, value); },                            // бросил на мой круг
      dropSeat);
  };
}
// фишка с моего круга — обратно в лоток (в панель): убирается верхняя фишка стопки
function spotDrag(spot, i) {
  spot.onpointerdown = (e) => {
    if (!betting() || e.button > 0 || !amountOf(i)) return;
    const top = topChip(amountOf(i));
    if (!top) return;
    startDrag(e, top[1],
      () => { selSeat = i; renderStage(); renderDock(); },                                    // нажатие — выбрать круг
      (x, y) => { const hit = document.elementFromPoint(x, y); if (hit && hit.closest("#dock")) addDraft(i, -top[0]); },
      null);
  };
}

function sendRepeat() {
  // «Repeat my bet»: прошлые ставки на всех моих местах — одним сообщением (всё или ничего)
  const bets = {};
  for (const i of state.mine || []) {
    const s = state.seats[i];
    if (s.last_bet && !s.bet) bets[i] = s.last_bet;
  }
  if (Object.keys(bets).length) send({ type: "bets", bets });
}
function info(k, v, s) {
  const box = el("div", "info");
  box.append(el("span", "k", k));
  if (v != null) { const n = el("span", "v"); n.append(v); box.append(n); }
  if (s != null) { const n = el("span", "s"); n.append(...[].concat(s)); box.append(n); }
  return box;
}
function standUp() {
  const b = el("button", "btn", "Stand up");
  b.type = "button";
  b.onclick = () => send({ type: "leave" });
  return b;
}
function renderDock() {
  const dock = $("dock");
  if (!state) return;
  const mine = state.mine || [];
  const ph = state.phase;
  const mid = el("div", "mid"), right = el("div", "right");
  let left;
  if (!mine.length) {
    left = info("Blackjack", null, null);
    mid.append(el("span", "note", state.can.sit ? "Click a free seat to play." : "The table is full — you are watching."));
  } else if (ph === "paused") {
    left = info("Blackjack", null, null);
    mid.append(el("span", "note", "The table is stopped. Try again later."));
  } else if (ph === "shuffle") {
    left = info("New shoe", "Shuffling…", "your seed goes into the shoe");
  } else if (betting()) {
    // Ставки раскладываю фишками по всем своим кругам (клик — в выбранный, перетаскивание — в любой), потом ОДНА
    // кнопка Place bet ставит всё сразу (Саша: «I DONT WANT TO PRESS place bet for every hand»)
    const i = pickSeat(), s = state.seats[i];
    const seatsB = state.can.bet || [];
    const total = seatsB.reduce((x, j) => x + amountOf(j), 0) + mine.filter((j) => !seatsB.includes(j)).reduce((x, j) => x + (state.seats[j].bet || 0), 0);
    const free = Math.max(0, (balance || 0) - total);                  // сколько ещё можно разложить
    const amount = amountOf(i);
    const cap = state.max ? Math.min(state.max, amount + free) : amount + free;   // на это место — до баланса
    left = info(seatsB.length > 1 ? "Your bets" : "Your bet", D(total), ["Balance after:", D(free)]);
    for (const [n, c] of CHIPS) {
      const b = el("button", "chipbtn " + c, chipLabel(n));
      b.type = "button";
      b.disabled = n > free || (state.max && amount + n > state.max && seatsB.length < 2);
      b.dataset.value = n;
      chipDrag(b, c, n);
      mid.append(b);
    }
    const mx = el("button", "btn maxbtn", "Max");
    mx.type = "button";
    mx.title = "Everything you can bet on this seat";
    const maxv = Math.floor(cap / 100) * 100;
    mx.disabled = maxv < state.min || maxv === amount;
    mx.onclick = () => flyChip("ch8", mx, spotOf(i), () => addDraft(i, maxv - amountOf(i)));
    mid.append(mx);
    const f = el("label", "field hidephone");
    const inp = el("input");
    inp.inputMode = "numeric";
    inp.value = fmt(amount);
    inp.setAttribute("aria-label", "Bet amount");
    inp.title = mine.length > 1 ? `Seat ${i + 1}` : "";
    inp.onchange = () => {
      const v = Math.floor(Number(inp.value.replace(/[^0-9]/g, "")) / 100) * 100;       // шаг 100
      addDraft(i, Math.min(v, maxv) - amountOf(i));
    };
    f.append(Dw.dmEl(), inp);
    mid.append(f);
    const clear = el("button", "btn wide-only", "Clear");
    clear.disabled = !total;
    clear.onclick = () => clearSeats(seatsB);                          // все мои круги
    const rep = {};
    for (const j of seatsB) if (state.seats[j].last_bet) rep[j] = state.seats[j].last_bet;
    if (Object.keys(rep).length && seatsB.some((j) => amountOf(j) !== (rep[j] || 0))) {
      const sum = Object.values(rep).reduce((x, y) => x + y, 0);
      const rb = el("button", "btn", "Repeat");
      rb.title = `Repeat ${fmt(sum)}`;
      rb.disabled = sum > (balance || 0);
      rb.onclick = () => { for (const j of seatsB) draft[j] = rep[j] || 0; placeAll(); };      // все места разом
      right.append(rb);
    }
    const changed = seatsB.filter((j) => draft[j] != null && draft[j] !== (state.seats[j].bet || 0));
    const placed = seatsB.some((j) => state.seats[j].bet);
    const go = el("button", "btn gold", !changed.length && placed ? "Bets placed" : "Place bet");
    go.disabled = !changed.length || changed.some((j) => draft[j] && draft[j] < state.min) || sending;
    go.onclick = placeAll;
    right.prepend(clear);
    right.append(go);
    // ещё одно место — кликом по «Sit here» на столе (до 3 мест)
    if (ph === "betting") right.append(ring(false));
    else right.append(el("span", "rl hidephone", "The round starts when everyone has bet"));
    // встать во время ставок — ✕ на плашке своего места (в панели с фишками до 1M не помещалось); после раунда — Stand up
  } else if (ph === "insurance") {
    const can = state.can.insurance || [];
    if (can.length) {
      const i = can[0], cost = state.seats[i].hands[0].bet / 2;
      const q = el("span", "q", "Dealer shows an Ace");
      q.append(el("small", "", "Pays 2 to 1 if the dealer has Blackjack"));
      left = info(mine.length > 1 ? `Insurance? · seat ${i + 1}` : "Insurance?", q, null);
      const yes = el("button", "btn gold act");
      yes.append("Insure"); const ys = el("small"); ys.append(D(cost)); yes.append(ys);
      yes.onclick = () => send({ type: "insurance", seat: i, value: true });
      const no = el("button", "btn act no", "No thanks");
      no.onclick = () => send({ type: "insurance", seat: i, value: false });
      mid.append(yes, no);
      right.append(ring(true), el("span", "rl hidephone", "No answer = no insurance"));
    } else {
      left = info("Insurance", null, null);
      mid.append(el("span", "note", "Waiting for the other players…"));
    }
  } else if (["turns", "insurance"].includes(ph) && !calm()) {      // карты ещё летят — сумму и кнопки покажем, когда лягут
    left = info("Round " + state.round, null, null);
    mid.append(el("span", "note", "Dealing…"));
  } else if (ph === "turns" && state.turn && mine.includes(state.turn[0])) {
    const [i, k] = state.turn, h = state.seats[i].hands[k];
    const sum = h.cards.map((c) => (c[0] === "T" ? "10" : c[0])).join(" + ") + ` = ${h.value}`;
    const up = state.dealer.cards[0];
    left = info(mine.length > 1 || state.seats[i].hands.length > 1 ? `Your turn · seat ${i + 1}${state.seats[i].hands.length > 1 ? ` · hand ${k + 1}` : ""}` : "Your turn",
      sum, `Dealer shows ${!up ? "?" : up[0] === "A" ? "A" : value([up]).t}`);
    const can = state.can;
    const mk = (cls, label, key, kind, price) => {
      const b = el("button", "btn act " + cls);
      b.type = "button";
      b.append(label);
      b.dataset.notr = "";                         // Hit / Stand / Double / Split — по-английски и на русском сайте
      if (price) { const x = el("small"); x.append("+", D(price)); b.append(x); }
      b.append(el("kbd", "", key));
      b.onclick = () => send({ type: kind, n: state.n });
      b.dataset.kind = kind;
      return b;
    };
    if (can.hit) mid.append(mk("hit", "Hit", "H", "hit"));
    if (can.stand) mid.append(mk("stand", "Stand", "S", "stand"));
    if (can.double) mid.append(mk("dbl", "Double", "D", "double", h.bet));
    if (can.split) mid.append(mk("split", "Split", "P", "split", h.bet));
    right.append(ring(false), el("span", "rl hidephone", "Time's up = Stand"));
  } else if (ph === "turns") {
    const i = state.turn ? state.turn[0] : null, who = i != null && state.seats[i] ? state.seats[i].name : "";
    left = info("Round " + state.round, null, null);
    const n = el("span", "note", "Waiting for ");
    const b = el("b", "", who); b.dataset.notr = "";
    n.append(b, "…");
    mid.append(n);
  } else if (ph === "dealer") {
    left = info("Round " + state.round, null, null);
    mid.append(el("span", "note", "Dealer plays…"));
  } else if (ph === "done" && !calm()) {                  // карты крупье ещё летят — итог чуть позже
    left = info("Round " + state.round, null, null);
    mid.append(el("span", "note", "Dealer plays…"));
  } else if (ph === "done") {
    const r = myNet();
    const v = r ? el("span", "big" + (r.net > 0 ? " win" : r.net < 0 ? " lose" : "")) : null;
    if (v) { if (r.net < 0) v.append("−"); v.append(r.net ? D(Math.abs(r.net), r.net > 0) : "Push"); }
    left = info(`Round ${state.round} · result`, v, r && r.hands > 1 ? `${r.hands} hands` : null);
    const chk = el("label", "chk");
    const box = el("input"); box.type = "checkbox"; box.checked = load(KEY_REPEAT) === "1";
    box.onchange = () => save(KEY_REPEAT, box.checked ? "1" : "");
    chk.append(box, "Repeat my bet");
    mid.append(chk);
    right.append(el("span", "rl", "Next round soon"), standUp());
  } else {
    left = info("Blackjack", null, null);
  }
  dock.replaceChildren(left, mid, right);
  document.documentElement.style.setProperty("--dockh", `${dock.offsetHeight}px`);   // история не закрывает панель ставок
  tickTimers();
}

// ---------- всё вместе ----------
function render() {
  if (!state) return;
  scheduleNew(state);
  for (const j of state.mine || []) if (draft[j] != null && state.seats[j] && draft[j] === (state.seats[j].bet || 0)) delete draft[j];   // стол принял
  if (!betting()) for (const k of Object.keys(draft)) delete draft[k];   // ставки закрылись — неотправленные фишки не тянутся в следующий раунд
  if (state.mine && state.mine.every((j) => draft[j] == null)) sending = false;
  if (state.round !== lastRound) { lastRound = state.round; for (const k of Object.keys(draft)) delete draft[k]; }
  // «Repeat my bet»: новый приём ставок — повторить прошлые ставки на всех моих местах (один раз за раунд)
  if (betting() && load(KEY_REPEAT) === "1" && repeatSent !== state.round) { repeatSent = state.round; sendRepeat(); }
  renderTop();
  renderStage();
  renderDock();
}
// ---------- история раундов и проверка башмака ----------
const CS = (c) => (c === "back" ? "🂠" : (c[0] === "T" ? "10" : c[0]) + SUIT[c.slice(-1)]);
const signed = (n) => `${n > 0 ? "+" : n < 0 ? "−" : ""}Đ ${fmt(Math.abs(n))}`;
let histOpen = false, histRound = -1;
function toggleHistory(open) {
  histOpen = open;
  $("hist").hidden = !open;
  $("histbtn").setAttribute("aria-expanded", String(open));
  if (open) send({ type: "history" });
}
$("histbtn").onclick = () => toggleHistory(!histOpen);
$("histclose").onclick = () => toggleHistory(false);
addEventListener("keydown", (e) => { if (e.key === "Escape" && histOpen) toggleHistory(false); });
function renderHistory(msg) {
  const me = msg.mine || { rounds: 0 };
  const line = $("histme");
  line.replaceChildren();
  if (me.rounds) {
    const net = el("b", me.net > 0 ? "up" : me.net < 0 ? "down" : "", signed(me.net));
    line.append("You, all time: ", el("b", "", fmt(me.rounds)), " hands · bet ", el("b", "", `Đ ${fmt(me.wagered)}`), " · result ", net);
  } else line.append("You haven't played here yet.");
  const list = $("histlist");
  list.replaceChildren(...msg.items.map((r) => {
    const row = el("div", "hr");
    const top = el("div", "hr-top");
    top.append(el("span", "", `Round ${r.no}`));
    if (r.dealer) top.append(el("span", "", `· Dealer ${r.dealer.map(CS).join(" ")}`));
    top.append(el("span", "hr-t", r.t ? new Date(r.t * 1000).toLocaleTimeString("en-GB", { hour: "2-digit", minute: "2-digit" }) : ""));
    row.append(top);
    if (r.void) row.append(el("div", "hr-void", "Cancelled — bets returned"));
    for (const st of r.seats || []) {
      const ln = el("div", "hr-line" + (st.me ? " me" : ""));
      const many = (r.seats || []).filter((x) => x.me).length > 1;
      const who = el("span", "who", st.me ? (many ? `You · ${st.seat + 1}` : "You") : st.name);
      if (!st.me) who.dataset.notr = "";
      const cs = el("span", "cs", st.hands.map((h) => h.cards.map(CS).join(" ") + (h.doubled ? " ×2" : "")).join("  |  ")
        + (st.insurance ? "  · INS" : ""));
      cs.dataset.notr = "";
      ln.append(who, cs, el("span", "net " + (st.net > 0 ? "up" : st.net < 0 ? "down" : ""), st.net ? signed(st.net) : "±0"));
      row.append(ln);
    }
    if (r.shoe_id && r.shoe) {
      const sh = el("div", "hr-shoe");
      sh.append(`Shoe ${r.shoe || ""}`);
      if (r.proof) {
        const b = el("button", "", "Verify shoe");
        b.type = "button";
        b.onclick = () => verifyShoe(r.shoe_id, row, b);
        sh.append(b);
      } else sh.append(el("span", "", "· can be checked when the shoe is finished"));
      row.append(sh);
    }
    return row;
  }));
  if (!msg.items.length) list.append(el("div", "hr-void", "No rounds yet."));
}
const VF = { lock: "Locked before the seeds", server: "Server seed fits the lock", mine: "Your seed is in the shoe",
  seeds: "Seeds match their hashes", people: "A player's seed is in", pick: "The seeds give this shoe", cards: "Every card dealt matches",
  retries: "No reshuffles", format: "Proof format" };
async function verifyShoe(id, row, btn) {
  btn.disabled = true;
  const old = row.querySelector(".vf");
  if (old) old.remove();
  const box = el("div", "vf");
  row.append(box);
  try {
    const res = await fetch(`api/casino/proof/${id}`, { headers: { "X-Profile": load(KEY_PROFILE) } });
    if (!res.ok) throw new Error(res.status === 404 ? "The shoe is still in play." : "Could not load the proof.");
    const proof = await res.json();
    const out = typeof Fair !== "undefined" && Fair.ok() ? await Fair.verify(proof, Fair.record(id)) : null;
    if (!out) { box.append(el("div", "na", "This browser can't check it (needs https). Download the proof and run verify_hand.py.")); }
    else {
      const bad = out.some((x) => x.ok === false);
      box.append(el("div", "sum " + (bad ? "bad" : "ok"), bad ? "✗ Something does not match" : "✓ Everything that can be checked matches"));
      for (const x of out) {
        const n = x.n != null && x.key === "cards" ? ` (${x.n})` : x.n != null && x.key === "people" ? ` (${x.n})` : "";
        const line = el("div", x.ok === true ? "ok" : x.ok === false ? "bad" : "na");      // значок отдельно — подпись переводится
        const label = x.key === "mine" && x.ok == null ? "Your seed: checked only in the browser that sent it" : VF[x.key] || x.key;
        line.append(el("span", "", x.ok === true ? "✓ " : x.ok === false ? "✗ " : "— "), el("span", "", label), n);
        box.append(line);
      }
    }
    const a = el("a", "", "Download proof");
    a.href = URL.createObjectURL(new Blob([JSON.stringify(proof, null, 1)], { type: "application/json" }));
    a.download = `blackjack-shoe-${proof.shoe}-${id.slice(0, 8)}.json`;
    box.append(a);
  } catch (e) { box.append(el("div", "bad", e.message)); }
  btn.disabled = false;
}

// клавиши: H S D P — ход, когда он мой
addEventListener("keydown", (e) => {
  if (e.ctrlKey || e.metaKey || e.altKey || histOpen || /INPUT|TEXTAREA/.test(document.activeElement.tagName)) return;
  const kind = { h: "hit", s: "stand", d: "double", p: "split" }[e.key.toLowerCase()];
  const b = kind && document.querySelector(`.btn.act[data-kind="${kind}"]`);
  if (b) { e.preventDefault(); b.click(); }
});
// масштаб сцены под окно; телефон вертикально — просим повернуть (можно играть и так)
function fit() {
  const w = $("wrap"), s = $("stage");
  const k = Math.min(w.clientWidth / 1200, w.clientHeight / 640);
  s.style.transform = `translateX(-50%) scale(${k})`;
  $("rotate").hidden = !(innerHeight > innerWidth && innerWidth < 700) || load("poker-bj-upright") === "1";
}
$("rotatekeep").onclick = () => { save("poker-bj-upright", "1"); fit(); };
addEventListener("resize", () => { fit(); if (state) renderStage(); });
fit();
connect();
