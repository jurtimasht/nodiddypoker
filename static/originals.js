// NoDiddyPoker — вкладка NDP Originals: витрина игр казино плитками (как у онлайн-казино).
// Грузится после lobby.js и diddy.js и берёт оттуда общее: data, el, $, toast, NICONS, NCOL, ndpoDiddy, ndpoCar, ndpoPlate.
// Столов блэкджека здесь нет (решение Саши 2026-12-02): только плитка, она ведёт прямо за стол.
// Список игр — здесь (ORIGINALS). Новая игра: запись с картинкой; live() говорит, включил ли её сервер.
// Вкладка видна, когда включено казино или Diddy Rush — фишки для игр берутся с баланса Đ.

// ---------- картинки плиток (SVG 240×320, без внешних файлов) ----------
const NDPO_ART = {
  // Diddy Rush: дорога из четырёх полос, таблички с множителями, такси сверху, Дидди перебегает
  // k — своя приставка для id внутри SVG: картинка есть и в шапке, и на плитке
  // в шапке (k = "h") картинку обрезаем снизу: голова Дидди всегда видна
  rush: (k = "t") => `<svg viewBox="0 0 240 320" preserveAspectRatio="xMidYMin slice" aria-hidden="true">`
    + `<defs><pattern id="ndpo-hatch-${k}" width="8" height="8" patternUnits="userSpaceOnUse" patternTransform="rotate(45)">`
    + `<rect width="4" height="8" fill="#ffffff22"/></pattern>`
    + `<linearGradient id="ndpo-rush-bg-${k}" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#6a33c2"/><stop offset="1" stop-color="#3b1675"/></linearGradient>`
    + `<radialGradient id="ndpo-rush-glow-${k}" cx=".5" cy=".42" r=".5"><stop offset="0" stop-color="#ff5a9e" stop-opacity=".45"/><stop offset="1" stop-color="#ff5a9e" stop-opacity="0"/></radialGradient></defs>`
    + `<rect width="240" height="320" fill="url(#ndpo-rush-bg-${k})"/>`
    + [60, 120, 180].map((x) => `<path d="M${x} 0V320" stroke="#ffffffb3" stroke-width="3" stroke-dasharray="16 12"/>`).join("")
    + `<rect width="240" height="320" fill="url(#ndpo-rush-glow-${k})"/>`
    + ndpoPlate(30, 44, "1.2×", false, `ndpo-hatch-${k}`) + ndpoPlate(150, 48, "2.0×", false, `ndpo-hatch-${k}`)
    + ndpoPlate(210, 150, "2.6×", true, `ndpo-hatch-${k}`)
    + ndpoCar(210, 30)
    + ndpoDiddy(96, 128, 1.35)
    + `</svg>`,
  // Le Diddy: кусок поля слота в золотой раме, большие очки, золотые клетки и фишка; Дидди снизу
  slot: () => `<svg viewBox="0 0 240 320" preserveAspectRatio="xMidYMid slice" aria-hidden="true">`
    + `<defs><radialGradient id="ndpo-slot-bg" cx=".5" cy=".35" r=".8"><stop offset="0" stop-color="#7a3fd0"/><stop offset="1" stop-color="#1d0f36"/></radialGradient></defs>`
    + `<rect width="240" height="320" fill="url(#ndpo-slot-bg)"/>`
    + `<rect x="18" y="26" width="204" height="170" rx="16" fill="#120a22" stroke="#c8961f" stroke-width="5"/>`
    + [["shades", "a", "oil"], ["k", "wild", "q"], ["cash", "j", "spot"]].map((row, r) => row.map((sym, c) => {
      const x = 28 + c * 64, y = 34 + r * 52, gold = (r === 1 && c !== 2) || (r === 0 && c === 1);
      return (gold ? `<rect x="${x}" y="${y}" width="56" height="48" rx="8" fill="#ffd27a33" stroke="#ffd27a99" stroke-width="2"/>` : "")
        + `<svg x="${x + 4}" y="${y}" width="48" height="48" viewBox="0 0 100 100">${LD_CARD[sym] ? LD_ART.card(sym) : LD_ART[sym]()}</svg>`;
    }).join("")).join("")
    + `<svg x="150" y="150" width="70" height="70" viewBox="0 0 100 100">${LD_ART.chip("gold", "50×")}</svg>`
    + ndpoDiddy(70, 238, 0.95)
    + `</svg>`,
  // Blackjack: зелёное сукно, туз и король, стопка фишек
  blackjack: () => `<svg viewBox="0 0 240 320" preserveAspectRatio="xMidYMid slice" aria-hidden="true">`
    + `<defs><radialGradient id="ndpo-felt" cx=".5" cy=".35" r=".75"><stop offset="0" stop-color="#18a888"/><stop offset="1" stop-color="#06392f"/></radialGradient></defs>`
    + `<rect width="240" height="320" fill="url(#ndpo-felt)"/>`
    + `<path d="M-20 214Q120 120 260 214" fill="none" stroke="#ffffff30" stroke-width="2"/>`
    + `<path d="M-20 228Q120 134 260 228" fill="none" stroke="#ffffff1c" stroke-width="1.5"/>`
    + `<g transform="translate(92 112) rotate(-12)"><rect x="-34" y="-48" width="68" height="96" rx="9" fill="#fbf8ff"/>`
    + `<text x="-24" y="-24" font-family="${NDPO_FONT}" font-weight="900" font-size="22" fill="#160f26">A</text>`
    + `<path d="${SPADE}" transform="translate(0 6) scale(3.2)" fill="#160f26"/></g>`
    + `<g transform="translate(148 104) rotate(10)"><rect x="-34" y="-48" width="68" height="96" rx="9" fill="#fbf8ff"/>`
    + `<text x="-24" y="-24" font-family="${NDPO_FONT}" font-weight="900" font-size="22" fill="#d6203a">K</text>`
    + `<path d="M0 12C-12 2-18-4-18-11C-18-17-13-21-8-21C-4-21-1-18 0-15C1-18 4-21 8-21C13-21 18-17 18-11C18-4 12 2 0 12Z" transform="translate(0 4)" fill="#d6203a"/></g>`
    + [0, 1, 2, 3].map((i) => `<g transform="translate(60 ${206 - i * 7})"><ellipse rx="22" ry="8" fill="#9a1528"/><ellipse rx="22" ry="8" fill="${i === 3 ? "#e0283a" : "#c41e33"}"/>`
      + `<ellipse rx="15" ry="5" fill="none" stroke="#fff" stroke-width="2.4" stroke-dasharray="4 4"/></g>`).join("")
    + [0, 1, 2].map((i) => `<g transform="translate(182 ${210 - i * 7})"><ellipse rx="20" ry="7.5" fill="${i === 2 ? "#4ee0c2" : "#2fb89c"}"/>`
      + `<ellipse rx="13.5" ry="4.6" fill="none" stroke="#062a22" stroke-width="2.2" stroke-dasharray="4 4"/></g>`).join("")
    + `</svg>`,
};

// ---------- список игр ----------
// live(): можно играть (сервер включил игру); href(): куда ведёт плитка; playing(): сколько людей играют
// rtp — возврат игроку, пишем на плитке (решение Саши: Diddy Rush — 98%, и это должно быть видно)
const ORIGINALS = [
  { id: "rush", name: "Diddy Rush", color: "#ff5a9e", rtp: 98,
    live: () => Boolean(data.rush), href: () => "rush", playing: () => (data.rush ? data.rush.playing : 0) },
  { id: "slot", name: "Le Diddy", color: "#ffd27a", rtp: 98,
    live: () => Boolean(data.slot), href: () => "slot", playing: () => (data.slot ? data.slot.playing : 0) },
  { id: "blackjack", name: "Blackjack", color: "#4ee0c2",
    live: () => Boolean(data.casino),
    href: () => { const t = ndpoBjTable(); return t ? `casino?c=${encodeURIComponent(t.id)}` : "#originals"; },
    playing: () => (data.casino ? new Set(data.casino.flatMap((t) => t.seated.map((p) => p.name))).size : 0) },
];

// стол блэкджека для плитки: где я уже сижу, иначе первый со свободным местом, иначе первый
function ndpoBjTable() {
  const tables = data.casino || [];
  return tables.find((t) => t.here) || tables.find((t) => t.seated.length < t.seats) || tables[0] || null;
}

function ndpoOpen(game, a) {
  if (!game.live()) {
    a.href = "#originals";
    a.addEventListener("click", (e) => { e.preventDefault(); toast(`${game.name} is coming soon.`); });
    return;
  }
  a.href = game.href();
}

function ndpoTile(game) {
  const wrap = el("div", "ndpo-item");
  const soon = !game.live();
  const a = el("a", `ndpo-tile g-${game.id}` + (soon ? " soon" : ""));
  a.style.setProperty("--g", game.color);
  a.setAttribute("aria-label", `${game.name} — ${soon ? "coming soon" : "play"}`);
  const art = el("div", "ndpo-art");
  art.innerHTML = NDPO_ART[game.id]();
  const cap = el("div", "ndpo-cap");
  const nm = el("b", "ndpo-name", game.name);
  nm.dataset.notr = "";                                   // название игры — имя собственное, не переводим
  cap.append(nm, el("span", "ndpo-brand", "NDP Originals"));
  a.append(art, cap);
  if (soon) a.append(el("span", "ndpo-badge", "Soon"));
  ndpoOpen(game, a);
  const n = soon ? 0 : game.playing();
  const meta = el("div", "ndpo-meta" + (n ? " live" : ""));
  meta.append(el("i", "ndpo-dot"), el("span", "", soon ? "Coming soon" : n ? `${n} playing` : "Nobody playing"));
  if (game.rtp) {
    const r = el("span", "ndpo-rtp", `${game.rtp}% RTP`);
    r.title = "Return to player: 98% of all bets come back as wins over time.";
    meta.append(r);
  }
  wrap.append(a, meta);
  return wrap;
}

// плитка-заглушка «скоро ещё»
function ndpoMore() {
  const wrap = el("div", "ndpo-item");
  const box = el("div", "ndpo-tile ndpo-more");
  box.append(el("span", "ndpo-plus", "+"), el("span", "ndpo-mt", "More originals on the way"));
  wrap.append(box, el("div", "ndpo-meta", " "));
  return wrap;
}

function ndpoHero() {
  const h = $("ndpohero");
  const text = el("div", "ndpo-ht");
  const eb = el("span", "ndpo-eyebrow");
  eb.append(el("i", "ndpo-new", "New"), data.rush ? "Diddy Rush is live — cross for a higher ×" : "Diddy Rush is on the way");
  const title = el("h2", "ndpo-title");
  title.append("NDP ", el("b", "", "Originals"));
  text.append(eb, title, el("p", "ndpo-lede", "Our own house games. Play chips only — the house is a bot, the bragging rights are real."));
  const art = el("div", "ndpo-hart");
  art.innerHTML = NDPO_ART.rush("h");
  h.replaceChildren(text, art);
}

function renderOriginals() {
  if (!data.casino && !data.rush && !data.slot) {              // все игры выключены (адрес #originals открыли руками)
    $("ndpohero").replaceChildren();
    $("ndpogrid").replaceChildren(el("p", "ndpo-closed", "NDP Originals are closed."));
    $("ndpocount").textContent = "";
    return;
  }
  ndpoHero();
  const head = $("ndpohead");
  const ic = el("span", "gicon-w");
  ic.innerHTML = `<svg class="gicon" viewBox="0 0 32 32" width="26" height="26" aria-hidden="true">${NICONS.originals(NCOL.originals)}</svg>`;
  head.replaceChildren(ic, "NDP Originals");
  const live = ORIGINALS.filter((g) => g.live()).length;
  $("ndpocount").textContent = live === ORIGINALS.length ? `${live} ${live === 1 ? "game" : "games"} live` : `${live} live · ${ORIGINALS.length - live} coming soon`;
  $("ndpogrid").replaceChildren(...ORIGINALS.map(ndpoTile), ndpoMore());
}
