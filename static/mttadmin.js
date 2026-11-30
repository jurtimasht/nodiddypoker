// NoDiddyPoker (mttadmin.js) — пульт турниров для админа турниров (страница mtt-admin).
// Берёт только /api/mtt/admin: никаких хозяйских данных (игроки, баланс, новости, код приглашения, обновления).

async function refresh() {
  try {
    data = { ...data, mtt: await api("GET", "api/mtt/admin") };
    if (mttView() === "form" && mttui.form) {         // форму не перерисовываем — сотрётся то, что печатаешь
      const live = data.mtt.list.filter((t) => ["running", "paused"].includes(t.status)).length;
      $("livecount").hidden = !live;
      $("livecount").textContent = `${live} live`;
    } else if (mttui.editRow == null) renderTournaments();   // правку названия не перерисовываем — сотрётся то, что печатаешь
  } catch (e) {
    if (e.status === 403 || e.status === 401) {     // не админ турниров: данных нет, только надпись
      clearInterval(timer);
      const box = $("mttlistview");
      box.replaceChildren(el("p", "muted", "Only tournament admins can open this page."), el("a", "more", "← Lobby"));
      box.lastChild.href = "./#mtt";
      $("mttform").hidden = $("mttconsole").hidden = true;
      box.hidden = false;
      return;
    }
    toast(e.message);
  }
}
window.addEventListener("hashchange", () => window.scrollTo(0, 0));

const timer = setInterval(refresh, 5000);
refresh();
