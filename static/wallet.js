// Баланс игровых фишек Đ («Diddy dollar»): знак, монета, короткая запись сумм. Общий для лобби и стола.
// Знак — вариант B «двойная перекладина» (выбор Саши 2026-11-28): D и две короткие черты через ножку.
// Рисуется линиями (stroke = currentColor), поэтому берёт цвет текста и читается от 12 px.
(function () {
  const DM = '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.6" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M8 4h4a8 8 0 0 1 0 16H8z"/><path d="M3.5 10h8M3.5 14h8"/></svg>';
  let coinNo = 0;
  // монета (фишка): золотой круг с белыми «зубцами» по краю и тёмным знаком внутри
  const coinSvg = (size) => {
    const id = "dcg" + (++coinNo);
    return `<svg viewBox="0 0 48 48" width="${size}" height="${size}" aria-hidden="true"><defs><linearGradient id="${id}" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#ffe7a8"/><stop offset=".55" stop-color="#f2b744"/><stop offset="1" stop-color="#c8861f"/></linearGradient></defs><circle cx="24" cy="24" r="22.5" fill="url(#${id})" stroke="#7a4d0c" stroke-width="1.5"/><circle cx="24" cy="24" r="22.5" fill="none" stroke="#fff6dc" stroke-width="4.5" stroke-dasharray="7.06 10.6" transform="rotate(-11 24 24)" opacity=".9"/><circle cx="24" cy="24" r="15.5" fill="#2a1a05" opacity=".12" stroke="#7a4d0c" stroke-width="1.2" stroke-opacity=".55"/><g color="#4a2d04">${DM.replace("<svg ", '<svg x="11" y="11" width="26" height="26" ').replace('stroke-width="2.6"', 'stroke-width="2.9"')}</g></svg>`;
  };
  const span = (cls) => { const s = document.createElement("span"); s.className = cls; return s; };
  const fmt = (n) => Number(n).toLocaleString("en-US");
  // 1,485,000 → 1.48M; 485,000 → 485k; 12,400 → 12.4k (вниз, без округления вверх)
  function dShort(n) {
    const cut = (x) => String(Math.floor(x * 100 + 1e-9) / 100);
    // 1.25T / 6.68B / 3.5M / 12.3k — большие суммы влезают в плашки и табло
    return n >= 1e12 ? cut(n / 1e12) + "T" : n >= 1e9 ? cut(n / 1e9) + "B" : n >= 1e6 ? cut(n / 1e6) + "M" : n >= 1e4 ? cut(n / 1e3) + "k" : fmt(n);
  }
  function dmEl() { const s = span("dm"); s.innerHTML = DM; return s; }
  function coinEl(size) { const s = span("coin"); s.innerHTML = coinSvg(size); return s; }
  // «Đ 1,000,000»: знак золотой (или цвета кнопки), число — как текст вокруг
  function dAmt(n, opt = {}) {
    const s = span("damt" + (opt.cls ? " " + opt.cls : ""));
    s.dataset.notr = "";
    if (opt.plus) s.append("+");                          // «+Đ 500,000»
    // auto: целиком до 100M, дальше — коротко (полная сумма — во всплывающей подсказке)
    const sh = opt.short || (opt.auto && n >= 1e8);
    if (sh) s.title = fmt(n);
    s.append(dmEl(), sh ? dShort(n) : fmt(n));
    return s;
  }
  const mmss = (sec) => `${String(Math.floor(sec / 60)).padStart(2, "0")}:${String(sec % 60).padStart(2, "0")}`;
  window.Dw = { dmEl, coinEl, dAmt, dShort, mmss, fmt };
})();
