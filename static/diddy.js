// NoDiddyPoker — рисунки Diddy Rush (SVG строками, без внешних файлов): фигурка Дидди, такси, табличка с множителем.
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

