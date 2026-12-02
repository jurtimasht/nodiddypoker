// NoDiddyPoker — рисунки NDP Originals (SVG строками, без внешних файлов): Diddy Rush (фигурка, такси, табличка) и Le Diddy (символы слота).
// Общие для плитки в лобби (originals.js) и страницы игры (rush.js). Фигурку одобрил Саша (2026-12-02).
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


// ---------- Le Diddy (слот): символы 100×100. Карты 10–A, цепь, микрофон, детское масло, пачка денег, очки,
// портрет Дидди (wild), пакетик (scatter), прожектор; что открывают золотые клетки: фишки Đ, шампанское, сейф.
// Символы и их порядок выбрал Саша (2026-12-02). Без брендов и надписей фирм.
const LD_CARD = { t: ["10", "#4cc9ff"], j: ["J", "#3ee08a"], q: ["Q", "#ff7ab6"], k: ["K", "#ffb347"], a: ["A", "#c9a0ff"] };
const ldHead = (x, y, s) => `<g transform="translate(${x} ${y}) scale(${s})">`
  + `<circle cx="0" cy="0" r="17" fill="#7a4a2c"/>`
  + `<path d="M-16.5 -3Q-15 -19 0 -19Q15 -19 16.5 -3Q10 -11 0 -11Q-10 -11 -16.5 -3Z" fill="#1b110b"/>`
  + `<path d="M-15 4Q-14 18 0 18Q14 18 15 4Q12 13 0 13Q-12 13 -15 4Z" fill="#1b110b" opacity=".85"/>`
  + `<rect x="-15" y="-5" width="30" height="4" rx="2" fill="#0d0a12"/>`
  + `<rect x="-14" y="-4" width="12.5" height="9" rx="3.5" fill="#0d0a12"/><rect x="1.5" y="-4" width="12.5" height="9" rx="3.5" fill="#0d0a12"/>`
  + `<path d="M-11 -2L-6 -2M4.5 -2L9.5 -2" stroke="#9d6bff" stroke-width="1.6" stroke-linecap="round"/>`
  + `<path d="M-6 9Q0 14 6 9Z" fill="#fff"/></g>`;
// звезда-вспышка (как burst в lobby.js; страница слота lobby.js не грузит)
function ldBurst(cx, cy, r1, r2, n) {
  const pts = [];
  for (let i = 0; i < n * 2; i++) {
    const r = i % 2 ? r1 : r2, a = (Math.PI * i) / n - Math.PI / 2;
    pts.push(`${(cx + r * Math.cos(a)).toFixed(2)} ${(cy + r * Math.sin(a)).toFixed(2)}`);
  }
  return "M" + pts.join("L") + "Z";
}
const LD_ART = {
  card: (k) => `<text x="50" y="68" text-anchor="middle" font-family="${NDPO_FONT}" font-weight="900" font-size="${k === "t" ? 50 : 60}"`
    + ` fill="${LD_CARD[k][1]}" stroke="#160f26" stroke-width="7" paint-order="stroke" letter-spacing="-2">${LD_CARD[k][0]}</text>`,
  // золотая цепь: звенья по дуге и медальон
  chain: () => Array.from({ length: 11 }, (_, i) => {
    const a = Math.PI * (0.08 + 0.84 * i / 10), x = 50 - 34 * Math.cos(a), y = 22 + 40 * Math.sin(a);
    return `<ellipse cx="${x.toFixed(1)}" cy="${y.toFixed(1)}" rx="6.5" ry="4.2" transform="rotate(${(a * 180 / Math.PI - 90).toFixed(0)} ${x.toFixed(1)} ${y.toFixed(1)})" fill="none" stroke="#f2b744" stroke-width="3.4"/>`;
  }).join("") + `<circle cx="50" cy="74" r="14" fill="#ffd27a" stroke="#a8721f" stroke-width="3"/>`
    + `<text x="50" y="80" text-anchor="middle" font-family="${NDPO_FONT}" font-weight="900" font-size="17" fill="#7a4d0c">Đ</text>`,
  // микрофон: сетка-голова и ручка
  mic: () => `<rect x="43" y="50" width="14" height="38" rx="6" fill="#241938" stroke="#9d6bff" stroke-width="2"/>`
    + `<rect x="40" y="46" width="20" height="8" rx="3" fill="#c9c2da"/>`
    + `<circle cx="50" cy="30" r="20" fill="#d9d4e6" stroke="#6f6788" stroke-width="2.5"/>`
    + `<path d="M34 24H66M31 31H69M34 38H66M44 11V49M56 11V49" stroke="#8a82a3" stroke-width="1.6"/>`
    + `<circle cx="43" cy="22" r="4" fill="#fff" opacity=".7"/>`,
  // детское масло: бутылочка с крышкой и этикеткой
  oil: () => `<rect x="40" y="8" width="20" height="12" rx="3" fill="#ff7ab6"/>`
    + `<path d="M36 20H64L70 34V86Q70 92 64 92H36Q30 92 30 86V34Z" fill="#fff4d6" stroke="#e0b96a" stroke-width="2.5"/>`
    + `<path d="M33 56H67V88Q67 90 64 90H36Q33 90 33 88Z" fill="#ffe08f" opacity=".75"/>`
    + `<rect x="35" y="38" width="30" height="26" rx="5" fill="#ff9ec7"/>`
    + `<text x="50" y="49" text-anchor="middle" font-family="${NDPO_FONT}" font-weight="900" font-size="9" fill="#fff">BABY</text>`
    + `<text x="50" y="59" text-anchor="middle" font-family="${NDPO_FONT}" font-weight="900" font-size="9" fill="#fff">OIL</text>`
    + `<path d="M38 24V34" stroke="#fff" stroke-width="3" stroke-linecap="round" opacity=".8"/>`,
  // пачка денег с бандеролью
  cash: () => [0, 1, 2].map((i) => `<rect x="${14 + i * 3}" y="${58 - i * 11}" width="64" height="30" rx="4" fill="${i === 2 ? "#5fd08f" : "#3fae72"}" stroke="#1d6b42" stroke-width="2"/>`).join("")
    + `<circle cx="55" cy="51" r="8" fill="none" stroke="#1d6b42" stroke-width="2"/>`
    + `<text x="55" y="55" text-anchor="middle" font-family="${NDPO_FONT}" font-weight="900" font-size="11" fill="#1d6b42">Đ</text>`
    + `<rect x="34" y="34" width="9" height="34" fill="#ffd27a" stroke="#a8721f" stroke-width="1.5"/>`,
  // тёмные очки (самый дорогой символ)
  shades: () => `<path d="M8 36H92" stroke="#ffd27a" stroke-width="5" stroke-linecap="round"/>`
    + `<path d="M10 38H46Q46 64 28 64Q10 64 10 38Z" fill="#0d0a12" stroke="#ffd27a" stroke-width="3"/>`
    + `<path d="M54 38H90Q90 64 72 64Q54 64 54 38Z" fill="#0d0a12" stroke="#ffd27a" stroke-width="3"/>`
    + `<path d="M16 44L26 44M60 44L70 44" stroke="#c9a0ff" stroke-width="3" stroke-linecap="round"/>`
    + `<path d="M46 40Q50 36 54 40" fill="none" stroke="#ffd27a" stroke-width="3"/>`,
  // wild: портрет Дидди в золотой рамке
  wild: () => `<rect x="10" y="8" width="80" height="84" rx="10" fill="#3a1a6b" stroke="#ffd27a" stroke-width="5"/>`
    + `<rect x="16" y="14" width="68" height="60" rx="6" fill="#5b2a9e"/>`
    + ldHead(50, 44, 1.35)
    + `<rect x="18" y="70" width="64" height="18" rx="4" fill="#ffd27a"/>`
    + `<text x="50" y="84" text-anchor="middle" font-family="${NDPO_FONT}" font-weight="900" font-size="14" fill="#3a1a05" letter-spacing="1">WILD</text>`,
  // scatter: пакетик с белым порошком
  bag: () => `<path d="M24 22H76L80 86Q80 92 74 92H26Q20 92 20 86Z" fill="#ffffff2e" stroke="#e9e4f5" stroke-width="2.5"/>`
    + `<path d="M22 54Q36 48 50 54T78 54L80 86Q80 92 74 92H26Q20 92 20 86Z" fill="#f4f1fb"/>`
    + `<path d="M30 62Q40 58 46 64M56 70Q64 66 70 72" stroke="#d9d0ea" stroke-width="2" fill="none"/>`
    + `<rect x="22" y="14" width="56" height="10" rx="3" fill="#ff3b5c"/>`
    + `<path d="M30 30V44" stroke="#fff" stroke-width="3" stroke-linecap="round" opacity=".6"/>`
    + `<path d="${ldBurst(80, 18, 3, 9, 4)}" fill="#ffd27a"/>`,
  // прожектор: лампа и луч
  spot: () => `<path d="M50 50L8 96H92Z" fill="#fff3b0" opacity=".85"/><path d="M50 50L30 96H70Z" fill="#fffbe6"/>`
    + `<path d="M34 10H66L62 46H38Z" fill="#2a2140" stroke="#ffd27a" stroke-width="3"/>`
    + `<ellipse cx="50" cy="46" rx="14" ry="6" fill="#fff6c8"/>`
    + `<path d="M28 20H22M78 20H72M50 4V0" stroke="#ffd27a" stroke-width="3" stroke-linecap="round"/>`
    + `<path d="${ldBurst(50, 74, 4, 11, 4)}" fill="#fff"/>`,
  // золотая клетка открылась: фишка Đ (бронза / серебро / золото) с суммой в ставках
  chip: (tier, label) => {
    const c = { bronze: ["#d08a52", "#5a2a08"], silver: ["#dfe5ef", "#3f4859"], gold: ["#ffd27a", "#6b4208"] }[tier];
    const fs = label.length > 5 ? 17 : label.length > 4 ? 20 : 25;
    return `<circle cx="50" cy="50" r="42" fill="${c[0]}" stroke="${c[1]}" stroke-width="4"/>`
      + `<circle cx="50" cy="50" r="42" fill="none" stroke="#fff" stroke-width="7" stroke-dasharray="11 11" opacity=".55"/>`
      + `<circle cx="50" cy="50" r="30" fill="none" stroke="${c[1]}" stroke-width="2" opacity=".6"/>`
      + `<text x="50" y="${50 + fs * 0.36}" text-anchor="middle" font-family="${NDPO_FONT}" font-weight="900" font-size="${fs}" fill="${c[1]}">${label}</text>`;
  },
  // шампанское: бутылка с пробкой в полёте и множителем
  pop: (label) => `<path d="M44 34H56V44Q66 50 66 62V90Q66 94 62 94H38Q34 94 34 90V62Q34 50 44 44Z" fill="#1f6b3f" stroke="#0e3a22" stroke-width="2"/>`
    + `<rect x="43" y="26" width="14" height="10" fill="#ffd27a"/>`
    + `<path d="${ldBurst(52, 16, 4, 13, 6)}" fill="#fff6c8" opacity=".9"/>`
    + `<rect x="47" y="4" width="9" height="10" rx="3" fill="#c98b4a" transform="rotate(25 51 9)"/>`
    + `<text x="50" y="80" text-anchor="middle" font-family="${NDPO_FONT}" font-weight="900" font-size="20" fill="#ffd27a">${label}</text>`,
  // сейф: стальной ящик с колесом
  safe: () => `<rect x="12" y="14" width="76" height="72" rx="8" fill="#6f6788" stroke="#2a2140" stroke-width="3"/>`
    + `<rect x="20" y="22" width="60" height="56" rx="5" fill="#8a82a3"/>`
    + `<circle cx="50" cy="50" r="16" fill="#d9d4e6" stroke="#2a2140" stroke-width="3"/>`
    + `<path d="M50 36V64M36 50H64M40 40L60 60M60 40L40 60" stroke="#2a2140" stroke-width="2.5"/>`
    + `<rect x="74" y="40" width="6" height="20" rx="2" fill="#ffd27a"/>`
    + `<rect x="18" y="84" width="12" height="6" fill="#2a2140"/><rect x="70" y="84" width="12" height="6" fill="#2a2140"/>`,
};
// Символ слота строкой SVG: id из slot.py (t j q k a chain mic oil cash shades wild bag spot)
function ldSymbol(id) {
  const body = LD_CARD[id] ? LD_ART.card(id) : LD_ART[id]();
  return `<svg viewBox="0 0 100 100" aria-hidden="true">${body}</svg>`;
}
// сумма фишки в ставках: 40 (сотые) → «0.4×», 2500 → «25×»
function ldX(x100) {
  const v = x100 / 100;
  return `${v >= 100 ? Math.round(v) : Number(v.toFixed(2))}×`;
}
// Что открылось в золотой клетке: ["bronze", 40] / ["pop", 5] / ["safe", 0]
function ldReveal(item) {
  const [kind, v] = item;
  const body = kind === "pop" ? LD_ART.pop(`×${v}`) : kind === "safe" ? LD_ART.safe() : LD_ART.chip(kind, ldX(v));
  return `<svg viewBox="0 0 100 100" aria-hidden="true">${body}</svg>`;
}
