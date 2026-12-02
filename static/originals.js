// NoDiddyPoker — вкладка NDP Originals: витрина игр казино плитками (как у онлайн-казино), под ней — столы блэкджека.
// Грузится после lobby.js и берёт оттуда общее: data, el, $, toast, NICONS, NCOL.
// Столов блэкджека здесь нет (решение Саши 2026-12-02): только плитка, она ведёт прямо за стол.
// Список игр — здесь (ORIGINALS). Новая игра: добавить запись с картинкой, а когда она готова — status "live" и href.
// Вкладка видна, только когда казино включено (data.casino != null) — фишки для игр берутся с баланса Đ.

// ---------- картинки плиток (SVG 240×320, без внешних файлов) ----------
const NDPO_FONT = "Inter Tight, Inter, sans-serif";

// Табличка с множителем на дороге (как люк): тёмная, с косой штриховкой
function ndpoPlate(x, y, text, gold, id) {
  return `<g transform="translate(${x} ${y})">`
    + `<rect x="-25" y="-21" width="50" height="42" rx="7" fill="#2a1052" stroke="${gold ? "#ffd27a" : "#ffffff2e"}" stroke-width="${gold ? 2.4 : 1.4}"/>`
    + `<rect x="-20" y="-16" width="40" height="32" rx="4" fill="url(#${id})" opacity=".55"/>`
    + `<text x="0" y="5" text-anchor="middle" font-family="${NDPO_FONT}" font-weight="900" font-size="14" fill="${gold ? "#ffe6a3" : "#fff"}">${text}</text></g>`;
}

// Фигурка «Дидди» в прыжке через полосу: белый костюм, тёмные очки, золотая цепь. Центр — у пояса.
function ndpoDiddy(x, y, s) {
  const SKIN = "#7a4a2c", SUIT = "#f6f2fb", SHADE = "#d9d0ea", HAIR = "#1b110b";
  return `<g transform="translate(${x} ${y}) scale(${s})">`
    // линии скорости за спиной
    + `<path d="M-58 -20H-36M-64 -4H-38M-56 12H-34" stroke="#ffffff66" stroke-width="3.2" stroke-linecap="round"/>`
    // задняя нога и задняя рука (в тени)
    + `<path d="M-5 18L-20 34L-34 44" fill="none" stroke="${SHADE}" stroke-width="12" stroke-linecap="round" stroke-linejoin="round"/>`
    + `<ellipse cx="-38" cy="46" rx="9" ry="5.5" transform="rotate(-25 -38 46)" fill="#151018"/>`
    + `<path d="M-15 -14L-30 -2L-26 13" fill="none" stroke="${SHADE}" stroke-width="10" stroke-linecap="round" stroke-linejoin="round"/>`
    + `<circle cx="-26" cy="15" r="5.5" fill="${SKIN}"/>`
    // корпус: пиджак, чёрная рубашка, лацканы
    + `<path d="M-19 -20Q0 -27 19 -20L17 22Q0 27 -17 22Z" fill="${SUIT}"/>`
    + `<path d="M-7 -21L0 -6L7 -21Z" fill="#15101c"/>`
    + `<path d="M-8 -21L-2 2M8 -21L2 2" stroke="#b9aed0" stroke-width="2" stroke-linecap="round"/>`
    + `<path d="M-17 21Q0 26 17 21" fill="none" stroke="#b9aed0" stroke-width="2"/>`
    // золотая цепь с медальоном
    + `<path d="M-9 -19Q0 -2 9 -19" fill="none" stroke="#ffd27a" stroke-width="3" stroke-linecap="round"/>`
    + `<circle cx="0" cy="-8.5" r="3.6" fill="#ffd27a" stroke="#b8862b" stroke-width="1"/>`
    // передняя нога (вытянута вперёд) и передняя рука (вверх)
    + `<path d="M6 18L22 28L22 46" fill="none" stroke="${SUIT}" stroke-width="12" stroke-linecap="round" stroke-linejoin="round"/>`
    + `<ellipse cx="27" cy="48" rx="10" ry="5.5" fill="#151018"/><path d="M19 49H34" stroke="#fff" stroke-width="1.6"/>`
    + `<path d="M16 -14L32 -4L40 -20" fill="none" stroke="${SUIT}" stroke-width="10" stroke-linecap="round" stroke-linejoin="round"/>`
    + `<circle cx="41" cy="-23" r="5.5" fill="${SKIN}"/>`
    // голова: шея, лицо, короткая стрижка, борода, очки, улыбка
    + `<rect x="-5" y="-30" width="10" height="9" rx="3" fill="${SKIN}"/>`
    + `<circle cx="0" cy="-44" r="17" fill="${SKIN}"/>`
    + `<path d="M-16.5 -47Q-15 -63 0 -63Q15 -63 16.5 -47Q10 -55 0 -55Q-10 -55 -16.5 -47Z" fill="${HAIR}"/>`
    + `<path d="M-15 -40Q-14 -26 0 -26Q14 -26 15 -40Q12 -31 0 -31Q-12 -31 -15 -40Z" fill="${HAIR}" opacity=".85"/>`
    + `<rect x="-15" y="-49" width="30" height="4" rx="2" fill="#0d0a12"/>`
    + `<rect x="-14" y="-48" width="12.5" height="9" rx="3.5" fill="#0d0a12"/><rect x="1.5" y="-48" width="12.5" height="9" rx="3.5" fill="#0d0a12"/>`
    + `<path d="M-11 -46L-6 -46M4.5 -46L9.5 -46" stroke="#9d6bff" stroke-width="1.6" stroke-linecap="round"/>`
    + `<path d="M-6 -35Q0 -30 6 -35Z" fill="#fff"/>`
    + `</g>`;
}

// Машинка сверху (жёлтое такси) — едет вниз по полосе
function ndpoCar(x, y) {
  return `<g transform="translate(${x} ${y})">`
    + `<rect x="-24" y="-38" width="48" height="76" rx="11" fill="#ffc94a"/>`
    + `<rect x="-24" y="-38" width="48" height="76" rx="11" fill="none" stroke="#a0731a" stroke-width="2"/>`
    + `<rect x="-18" y="14" width="36" height="14" rx="4" fill="#3a2a5a"/>`
    + `<rect x="-18" y="-24" width="36" height="10" rx="3" fill="#3a2a5a"/>`
    + `<rect x="-17" y="-10" width="34" height="22" rx="3" fill="#f0b632"/>`
    + `<rect x="-8" y="-4" width="16" height="7" rx="2" fill="#160f26"/>`
    + `<circle cx="-15" cy="34" r="3" fill="#fff6c8"/><circle cx="15" cy="34" r="3" fill="#fff6c8"/>`
    + `</g>`;
}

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
// status: live — играют сейчас; soon — плитка есть, игры ещё нет (план: Diddy Rush)
// rtp — возврат игроку, пишем на плитке (решение Саши: Diddy Rush — 98%, и это должно быть видно)
const ORIGINALS = [
  { id: "rush", name: "Diddy Rush", status: "soon", color: "#ff5a9e", rtp: 98 },
  { id: "blackjack", name: "Blackjack", status: "live", color: "#4ee0c2" },
];

function ndpoPlaying(game) {
  if (game.id !== "blackjack" || !data.casino) return 0;
  return new Set(data.casino.flatMap((t) => t.seated.map((p) => p.name))).size;
}

// стол блэкджека для плитки: где я уже сижу, иначе первый со свободным местом, иначе первый
function ndpoBjTable() {
  const tables = data.casino || [];
  return tables.find((t) => t.here) || tables.find((t) => t.seated.length < t.seats) || tables[0] || null;
}

function ndpoOpen(game, a) {
  if (game.status !== "live") {
    a.href = "#originals";
    a.addEventListener("click", (e) => { e.preventDefault(); toast(`${game.name} is coming soon.`); });
    return;
  }
  const t = ndpoBjTable();
  a.href = t ? `casino?c=${encodeURIComponent(t.id)}` : "#originals";
}

function ndpoTile(game) {
  const wrap = el("div", "ndpo-item");
  const a = el("a", `ndpo-tile g-${game.id}` + (game.status === "soon" ? " soon" : ""));
  a.style.setProperty("--g", game.color);
  a.setAttribute("aria-label", `${game.name} — ${game.status === "soon" ? "coming soon" : "play"}`);
  const art = el("div", "ndpo-art");
  art.innerHTML = NDPO_ART[game.id]();
  const cap = el("div", "ndpo-cap");
  const nm = el("b", "ndpo-name", game.name);
  nm.dataset.notr = "";                                   // название игры — имя собственное, не переводим
  cap.append(nm, el("span", "ndpo-brand", "NDP Originals"));
  a.append(art, cap);
  if (game.status === "soon") a.append(el("span", "ndpo-badge", "Soon"));
  ndpoOpen(game, a);
  const n = ndpoPlaying(game);
  const meta = el("div", "ndpo-meta" + (n ? " live" : ""));
  meta.append(el("i", "ndpo-dot"), el("span", "", game.status === "soon" ? "Coming soon" : n ? `${n} playing` : "Nobody playing"));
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
  eb.append(el("i", "ndpo-new", "New"), "Diddy Rush is on the way");
  const title = el("h2", "ndpo-title");
  title.append("NDP ", el("b", "", "Originals"));
  text.append(eb, title, el("p", "ndpo-lede", "Our own house games. Play chips only — the house is a bot, the bragging rights are real."));
  const art = el("div", "ndpo-hart");
  art.innerHTML = NDPO_ART.rush("h");
  h.replaceChildren(text, art);
}

function renderOriginals() {
  if (!data.casino) {                            // казино выключено (адрес #originals открыли руками)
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
  const live = ORIGINALS.filter((g) => g.status === "live").length;
  $("ndpocount").textContent = `${live} live · ${ORIGINALS.length - live} coming soon`;
  $("ndpogrid").replaceChildren(...ORIGINALS.map(ndpoTile), ndpoMore());
}
