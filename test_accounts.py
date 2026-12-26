"""Проверки аккаунтов: регистрация по коду приглашения, вход, пароли, инструменты хозяина.
Запуск: /opt/poker/.venv/bin/python test_accounts.py   (его же запускает test_engine.py в конце)
Работает на временной пустой базе — настоящие аккаунты не трогает."""
import asyncio
import time

import aiohttp
import atexit
import json
import os
import shutil
import sqlite3
import tempfile

TEMP_DIRS = []


def temp_dir(prefix):
    """Временная папка теста. В конце прогона — и при падении тоже — удаляется (atexit), чтобы /tmp не забивался:
    раньше каждый прогон оставлял свою базу, и сотни папок заполнили /tmp до 100 %."""
    d = tempfile.mkdtemp(prefix=prefix)
    TEMP_DIRS.append(d)
    return d


@atexit.register
def _clean_temp_dirs():
    for d in TEMP_DIRS:
        shutil.rmtree(d, ignore_errors=True)


os.environ["POKER_DATA"] = temp_dir("poker-test-")   # до import profiles/server!
os.environ.pop("POKER_DEV", None)
# Столы — из примера в репозитории (9 столов: #1, #2 на 7 мест и Heads-up на 2), а не из настроек сервера
os.environ["POKER_CONFIG"] = os.path.join(os.path.dirname(os.path.abspath(__file__)), "config.example.json")

from aiohttp.test_utils import TestClient, TestServer   # noqa: E402

os.environ["POKER_SHOW_PARKED"] = "1"      # казино, AoF и баланс на сайте убраны (PARKED), но их код проверяем дальше
import server   # noqa: E402

# Ошибки в фоне (такт, сохранения) сервер только печатает и работает дальше. «Диск полон» так прятаться не должен:
# запоминаем такие ошибки, и в конце прогон падает (main).
DISK_ERRORS = []
_log_error = server.log_error


def _log_error_watch(where, exc):
    if isinstance(exc, sqlite3.OperationalError) and ("full" in str(exc) or "disk" in str(exc)):
        DISK_ERRORS.append(f"{where}: {exc}")
    _log_error(where, exc)


server.log_error = _log_error_watch

OWNER = {"X-Auth-User": "site:sanya"}


async def run():
    server.fails.clear()
    async with TestClient(TestServer(server.make_app())) as c:
        async def post(path, body, token="", headers=None):
            r = await c.post(path, json=body, headers={"X-Profile": token, **(headers or {})})
            return r.status, await r.json()

        async def me(token, headers=None):
            r = await c.get("/api/lobby", headers={"X-Profile": token, **(headers or {})})
            return (await r.json())["me"]

        # без кода приглашения регистрироваться нельзя; хозяину код не нужен
        st, _ = await post("/api/register", {"name": "Fox", "password": "secret1", "invite": "x"})
        assert st == 400
        st, r = await post("/api/register", {"name": "Owner", "password": "ownerpw1"}, headers=OWNER)
        assert st == 200, r
        # код задаёт только хозяин
        assert (await post("/api/admin", {"action": "invite", "code": "royal flush"}))[0] == 403
        assert (await post("/api/admin", {"action": "invite", "code": "Royal Flush"}, headers=OWNER))[0] == 200
        # страница Admin и её данные — только хозяину; лобби инструменты хозяина больше не отдаёт
        assert (await c.get("/admin")).status == 404
        assert (await c.get("/admin", headers=OWNER)).status == 200
        assert (await c.get("/api/admin/state")).status == 403
        r = await c.get("/api/admin/state", headers=OWNER)
        assert r.status == 200 and (await r.json())["admin"]["invite"] == "Royal Flush"
        r = await c.get("/api/lobby", headers=OWNER)
        assert "admin" not in await r.json()
        st, r = await post("/api/register", {"name": "Fox", "password": "123", "invite": "royal flush"})
        assert st == 400 and "Password" in r["error"]
        st, r = await post("/api/register", {"name": "Fox", "password": "secret1", "invite": " ROYAL  flush "})
        assert st == 200, r
        t1 = r["token"]
        assert (await post("/api/register", {"name": "fox", "password": "secret1", "invite": "royal flush"}))[0] == 400
        # вход с другого устройства — тот же аккаунт
        assert (await post("/api/login", {"name": "Fox", "password": "nope"}))[0] == 401
        st, r = await post("/api/login", {"name": "FOX", "password": "secret1"})
        assert st == 200 and r["me"]["name"] == "Fox" and r["token"] != t1
        t2 = r["token"]
        assert (await me(t1))["id"] == (await me(t2))["id"]
        assert await me("") is None and await me("bogus") is None
        # не вошёл — лобби пустое, без лидеров
        r = await (await c.get("/api/lobby")).json()
        assert set(r) == {"me", "owner", "need_invite"}
        # смена пароля: это устройство остаётся, другие выходят
        assert (await post("/api/password", {"old": "x", "new": "newpass1"}, t1))[0] == 400
        assert (await post("/api/password", {"old": "secret1", "new": "newpass1"}, t1))[0] == 200
        assert await me(t1) and await me(t2) is None
        assert (await post("/api/login", {"name": "Fox", "password": "newpass1"}))[0] == 200
        # инструменты хозяина: не хозяину — нельзя
        fox = (await me(t1))["id"]
        assert (await post("/api/admin", {"action": "reset_password", "id": fox}, t1))[0] == 403
        st, r = await post("/api/admin", {"action": "reset_password", "id": fox}, headers=OWNER)
        assert st == 200 and await me(t1) is None
        st, r = await post("/api/login", {"name": "Fox", "password": r["password"]})
        assert st == 200
        t3 = r["token"]
        assert (await post("/api/logout", {}, t3))[0] == 200 and await me(t3) is None
        st, r = await post("/api/login", {"name": "Fox", "password": "newpass1"})
        assert st == 401                        # старый пароль после сброса не работает
        assert (await post("/api/admin", {"action": "delete", "id": fox}, headers=OWNER))[0] == 200
        assert (await post("/api/register", {"name": "Fox", "password": "secret1", "invite": "royal flush"}))[0] == 200
        # подбор пароля: после 8 неудач на ник — пауза
        server.fails.clear()
        codes = [(await post("/api/login", {"name": "Fox", "password": f"bad{i}"}))[0] for i in range(9)]
        assert codes[:8] == [401] * 8 and codes[8] == 429, codes
        # запрос не-JSON (подделка с чужого сайта) — отказ
        assert (await c.post("/api/login", data={"name": "Fox", "password": "secret1"})).status == 400
        # WebSocket без входа — сервер просит войти и закрывает связь
        ws = await c.ws_connect("/ws?t=" + server.DEFAULT_TABLE)
        await ws.send_json({"type": "hello", "profile": "bogus"})
        assert (await ws.receive_json())["type"] == "auth"
        await ws.close()
    server.fails.clear()


async def lobby_chat():
    """Общий чат лобби: пишут только вошедшие, 200 символов, не чаще раза в 0,7 с, хранится в базе, удаляет хозяин."""
    server.fails.clear()
    async with TestClient(TestServer(server.make_app())) as c:
        async def account(name, headers=None):
            r = await c.post("/api/register", json={"name": name, "password": "secret12", "invite": "Royal Flush"},
                             headers=headers or {})
            return (await r.json())["token"]

        async def lobby(token, headers=None):
            ws = await c.ws_connect("/ws", headers=headers or {})
            await ws.send_json({"type": "hello", "lobby": True, "profile": token})
            assert (await ws.receive_json())["type"] == "presence"
            return ws

        async def next_of(ws, kind):
            for _ in range(10):
                m = await ws.receive_json(timeout=3)
                if m["type"] == kind:
                    return m
            raise AssertionError(kind)

        fox = await account("ChatFox")
        boss = await account("ChatBoss", OWNER)
        a = await lobby(fox)
        b = await lobby(boss, OWNER)
        await a.send_json({"type": "lobby_chat_history"})
        hist = await next_of(a, "lobby_chat_history")
        assert hist["owner"] is False
        start = len(hist["items"])
        await a.send_json({"type": "lobby_chat", "text": "  hi   <b>all</b> " + "x" * 300})
        got = await next_of(b, "lobby_chat")                     # видят все, у кого открыто лобби
        assert got["msg"]["name"] == "ChatFox" and got["msg"]["text"].startswith("hi <b>all</b> x")
        assert len(got["msg"]["text"]) == 200
        await a.send_json({"type": "lobby_chat", "text": "too fast"})
        assert (await next_of(a, "error"))["text"].startswith("Slow down")
        assert len(server.profiles.lobby_chat_recent()) == start + 1          # хранится в базе
        mid = got["msg"]["id"]
        await a.send_json({"type": "lobby_chat_delete", "id": mid})          # не хозяин — нельзя
        assert "owner" in (await next_of(a, "error"))["text"]
        await b.send_json({"type": "lobby_chat_delete", "id": mid})
        assert (await next_of(a, "lobby_chat_deleted"))["id"] == mid
        assert len(server.profiles.lobby_chat_recent()) == start
        # с не-лобби соединения писать в чат лобби нельзя (ничего не сохраняется)
        t = await c.ws_connect("/ws")
        await t.send_json({"type": "hello", "profile": fox})
        await t.send_json({"type": "lobby_chat", "text": "from a table"})
        await asyncio.sleep(0.2)
        assert len(server.profiles.lobby_chat_recent()) == start
        # хранятся только последние 200; удалённый аккаунт уносит свои сообщения
        fid = server.profiles.by_name("ChatFox")["id"]
        for i in range(205):
            server.profiles.lobby_chat_add(fid, f"m{i}")
        recent = server.profiles.lobby_chat_recent()
        assert len(recent) == 200 and recent[-1]["text"] == "m204"
        server.profiles.delete_profile(fid)
        assert server.profiles.lobby_chat_recent() == []
        for ws in (a, b, t):
            await ws.close()


async def news():
    """Новости: «новый игрок» и «новый №1» пишутся сами; хозяин пишет, закрепляет одну, удаляет."""
    server.fails.clear()
    P = server.profiles
    async with TestClient(TestServer(server.make_app())) as c:
        async def post(body, headers=None, token=""):
            r = await c.post("/api/news", json=body, headers={"X-Profile": token, **(headers or {})})
            return r.status, await r.json()

        r = await c.post("/api/register", json={"name": "NewsOwl", "password": "secret12"}, headers=OWNER)
        owl = (await r.json())["token"]
        r = await c.get("/api/lobby", headers={"X-Profile": owl})
        items = (await r.json())["news"]
        assert items[0]["kind"] == "player" and items[0]["text"] == "NewsOwl joined NoDiddyPoker"
        assert (await post({"action": "post", "text": "hi"}, token=owl))[0] == 403       # не хозяин
        st, res = await post({"action": "post", "text": "  Friday 21:00 — Bomb Pot  ", "pin": True}, OWNER)
        assert st == 200 and res["news"][0]["pinned"] and res["news"][0]["text"] == "Friday 21:00 — Bomb Pot"
        first = res["news"][0]["id"]
        st, res = await post({"action": "post", "text": "second pinned", "pin": True}, OWNER)
        assert [n["text"] for n in res["news"] if n["pinned"]] == ["second pinned"]          # закреплена только одна
        assert (await post({"action": "post", "text": "   "}, OWNER))[0] == 400
        st, res = await post({"action": "pin", "id": first, "pin": True}, OWNER)
        assert res["news"][0]["id"] == first
        st, res = await post({"action": "delete", "id": first}, OWNER)
        assert st == 200 and all(n["id"] != first for n in res["news"])
        assert (await post({"action": "delete", "id": first}, OWNER))[0] == 404
        # новый №1 после раздачи
        owl_id = P.by_name("NewsOwl")["id"]
        P.reset_stats()
        hand = {"players": [{"pid": owl_id, "seat": 0, "stack": 1000, "end": 1500}], "winners": [0], "pot": 1000}
        before = len(P.news_list(100))
        P.record_hand(hand)                                   # выиграл, но никого не переехал — новости нет (рейтинг только Diddy)
        assert len(P.news_list(100)) == before
        hand["badbeats"] = [{"seat": 1, "equity": 84, "by": {0: 1.0}}]
        P.record_hand(hand)
        newest = [n for n in P.news_list() if not n["pinned"]][0]
        assert newest["kind"] == "leader" and newest["text"] == "NewsOwl is the new #1 on the Diddy leaderboard (2.5 Diddy points)", newest
        before = len(P.news_list(100))
        P.record_hand(hand)                                   # всё ещё №1 — новой записи нет
        assert len(P.news_list(100)) == before
        P.delete_profile(owl_id)                              # события о нём уходят вместе с аккаунтом
        assert not [n for n in P.news_list(100) if "NewsOwl" in n["text"]]


async def diddy():
    """Diddy factor: очки за силу bad beat'а, делёж, места, обнуление, что видно в лобби."""
    P = server.profiles
    assert [P.diddy_points(e) for e in (69, 79, 89, 99)] == [100, 200, 300, 400]
    assert P.diddy_points(80, .5) == 105 and P.diddy_points(69, 1 / 3) == 33
    assert [P.diddy_factor(x) for x in (0, 100, 105, 155, 1234)] == [0, 1.0, 1.1, 1.6, 12.3]
    server.fails.clear()
    async with TestClient(TestServer(server.make_app())) as c:
        ids, tokens = {}, {}
        for name in ("DiddyA", "DiddyB", "DiddyC"):
            r = await c.post("/api/register", json={"name": name, "password": "secret12", "invite": "Royal Flush"})
            tokens[name] = (await r.json())["token"]
            ids[name] = P.by_name(name)["id"]
        a, b, d = ids.values()
        P.reset_stats()
        since = P.diddy_since()

        def play(*beats, pids=(a, b, d)):
            """Раздача на троих (места 0, 1, 2); beats — (шансы жертвы, {место: доля})."""
            P.record_hand({"players": [{"pid": p, "seat": s, "stack": 1000, "end": 1000} for s, p in enumerate(pids)],
                           "winners": [0], "pot": 500,
                           "badbeats": [{"seat": 2, "equity": e, "by": by} for e, by in beats]})

        def board():
            return {x["name"]: (x["diddy"], x["badbeats"], x["sickest"]) for x in P.leaderboard()}
        play()
        assert set(board().values()) == {(0, 0, 0)} and P.current_leader() is None      # все с нулём, первого нет
        play((79, {0: 1.0}))
        assert board()["DiddyA"] == (2.0, 1, 79) and P.current_leader()["id"] == a
        play((89, {0: .5, 1: .5}))                                    # поделили банк — поделили очки
        assert board()["DiddyA"] == (3.5, 2, 89) and board()["DiddyB"] == (1.5, 1, 89)
        play((69, {1: 1.0}), (99, {1: 1.0}))                          # за раздачу переехал двоих
        assert board()["DiddyB"] == (6.5, 3, 99) and board()["DiddyC"] == (0, 0, 0)
        assert [x["name"] for x in P.leaderboard("diddy")] == ["DiddyB", "DiddyA", "DiddyC"]
        was = board()
        play((99, {0: 1.0, 1: 1.0, 5: 1.0}), pids=(None, -7, d))      # без аккаунта, бот, неизвестное место — мимо
        assert board() == was
        # ничья по очкам: у кого больше bad beat'ов, тот выше; порядок не скачет — и новостей нет
        P.reset_stats()
        play((79, {0: 1.0}))
        play((69, {1: 1.0}), (69, {1: 1.0}))
        assert [x["name"] for x in P.leaderboard("diddy")][:2] == ["DiddyB", "DiddyA"]
        news = len(P.news_list(100))
        play(); play()
        assert len(P.news_list(100)) == news
        # лобби: рейтинг Diddy, по порядку Diddy, дата — с начала Diddy
        r = await (await c.get("/api/lobby", headers={"X-Profile": tokens["DiddyA"]})).json()
        assert [x["name"] for x in r["leaders"]][:2] == ["DiddyB", "DiddyA"], r["leaders"]
        assert r["since"] == P.diddy_since() > since
        # прибыль в базе по-прежнему копится
        P.record_hand({"players": [{"pid": a, "seat": 0, "stack": 1000, "end": 1700}], "winners": [0], "pot": 900})
        row = P.db.execute("SELECT profit, best_pot FROM stats WHERE pid = ?", (a,)).fetchone()
        assert (row["profit"], row["best_pot"]) == (700, 900)
        P.reset_stats()
        assert P.leaderboard() == [] and P.current_leader() is None
        for pid in ids.values():
            P.delete_profile(pid)


def old_database():
    """База до Diddy factor: столбцы дописываются, старые числа остаются; второй запуск ничего не портит."""
    import pathlib
    import sqlite3
    P = server.profiles
    path = pathlib.Path(temp_dir("poker-old-")) / "poker.db"
    con = sqlite3.connect(path)
    con.executescript("""
        CREATE TABLE profiles (id INTEGER PRIMARY KEY, name TEXT NOT NULL, name_key TEXT NOT NULL UNIQUE,
            password TEXT NOT NULL, avatar TEXT NOT NULL DEFAULT '', created REAL NOT NULL);
        CREATE TABLE stats (pid INTEGER PRIMARY KEY, hands INTEGER NOT NULL DEFAULT 0, wins INTEGER NOT NULL DEFAULT 0,
            profit INTEGER NOT NULL DEFAULT 0, best_pot INTEGER NOT NULL DEFAULT 0, last REAL NOT NULL DEFAULT 0);
        CREATE TABLE settings (key TEXT PRIMARY KEY, value TEXT NOT NULL);
        INSERT INTO settings VALUES ('stats_since', '1000.0');
        INSERT INTO stats VALUES (7, 120, 30, -4500, 9000, 55.0);""")
    con.close()
    real, P.DB_PATH = P.DB_PATH, path
    try:
        for _ in range(2):
            db = P.open_db()
            assert tuple(db.execute("SELECT * FROM stats").fetchone()) == (7, 120, 30, -4500, 9000, 55.0, 0, 0, 0)
            since = dict(db.execute("SELECT key, value FROM settings").fetchall())
            assert since["stats_since"] == "1000.0" and float(since["diddy_since"]) > 1000
            db.close()
    finally:
        P.DB_PATH = real


def mtt_storage():
    """Турниры в базе: настройки, снимок, итоги; таблица лидеров без пробных; удалённый аккаунт — обезличен."""
    import tournament
    P = server.profiles
    tid = P.mtt_create("Friday", tournament.default_config(stack=1000, seats=4), test=False, status="registration")
    assert P.mtt_active()["id"] == tid and P.mtt_get(tid)["config"]["stack"] == 1000
    a = P.by_name("ChatBoss") or P.by_name("Owner")
    d = tournament.Director(tid, "Friday", P.mtt_get(tid)["config"], save=lambda st: P.mtt_save_state(tid, st),
                            bot_delay=(0, 0))
    d.register(a["id"], a["name"])
    d.register(-5, "Ghost")
    d.start(0.0)
    d.maybe_save(1.0, force=True)
    row = P.mtt_get(tid)
    assert row["status"] == "running" and row["state"]["entries"][0]["chips"] == 1000
    r = tournament.Director.restore(row["state"], 10.0)
    assert r.status == "paused" and r.chips_in_play() == 2000
    P.mtt_record_results(tid, [{"pid": a["id"], "name": a["name"], "place": 1, "points": 10, "trophy": 1, "rebuys": 0,
                                "prize": 5000, "paid": 2500},
                               {"pid": -5, "name": "Ghost", "place": 2, "points": 6, "trophy": 0, "rebuys": 0,
                                "prize": 0, "paid": 2500}])
    P.mtt_update(tid, status="finished")
    assert P.mtt_active() is None
    test_tid = P.mtt_create("Bots", {}, test=True, status="finished")
    P.mtt_record_results(test_tid, [{"pid": a["id"], "name": a["name"], "place": 1, "points": 99, "trophy": 1, "rebuys": 0}],
                         test=True)
    lb = P.mtt_leaderboard()
    me = next(x for x in lb if x["id"] == a["id"])
    assert me["points"] == 10 and me["trophies"] == 1 and me["played"] == 1, me   # пробный не считается
    assert me["won"] == 5000 and me["profit"] == 2500, me                           # деньги: выиграл $50, итог +$25
    # Delete законченного: пропадает из списков, рейтинг и деньги игроков те же
    before = P.mtt_leaderboard()
    assert P.mtt_hide(tid) and P.mtt_get(tid)["status"] == "deleted"
    assert all(t["id"] != tid for t in P.mtt_list(50) + P.mtt_list(50, drafts=True))
    assert P.mtt_leaderboard() == before and P.mtt_results(tid)
    assert not P.mtt_hide(tid), "дважды — нет"
    draft = P.mtt_create("Draft", {}, status="draft")
    assert all(t["id"] != draft for t in P.mtt_list())
    P.mtt_delete(draft)
    assert P.mtt_get(draft) is None
    P.delete_profile(a["id"])
    assert P.mtt_results(tid)[0]["name"] == "Deleted player" and P.mtt_results(tid)[0]["pid"] is None
    assert not [x for x in P.mtt_leaderboard() if x["id"] == a["id"]]


def holds_ok(where=""):
    """Инвариант: у каждого человека за столом connections = числу вкладок, которые держат его место,
    table_conns = из них вкладок со столом (не лобби)."""
    for t in server.all_tables():
        for p in t.players():
            if p.bot:
                continue
            held = [c for c in server.connections if any(q is p for q in server.held_by(c))]
            want = (len(held), sum(1 for c in held if not c.lobby))
            assert (p.connections, p.table_conns) == want, (where, p.name, p.connections, p.table_conns, want)


def client_ips():
    """Адрес для лимитов: только X-Real-IP (ставит nginx), CF-Connecting-IP не читаем; IPv6 — по сети /64."""
    class R:
        def __init__(self, headers, remote="127.0.0.1"):
            self.headers, self.remote = headers, remote
    ip = server.client_ip
    assert ip(R({"CF-Connecting-IP": "9.9.9.9"})) == "127.0.0.1", "поддельный CF-Connecting-IP не читаем"
    assert ip(R({"CF-Connecting-IP": "9.9.9.9", "X-Real-IP": "5.6.7.8"})) == "5.6.7.8"
    assert ip(R({})) == "127.0.0.1" and ip(R({}, remote=None)) == "?", "локально (без nginx) — адрес соединения"
    a = ip(R({"X-Real-IP": "2001:db8:1:2:aaaa::1"}))
    b = ip(R({"X-Real-IP": "2001:db8:1:2:ffff:1:2:3"}))
    assert a == b == "2001:db8:1:2::/64", (a, b)
    assert ip(R({"X-Real-IP": "2001:db8:1:3::1"})) != a, "другая сеть /64 — другой адрес"
    assert ip(R({"X-Real-IP": "::ffff:1.2.3.4"})) == "1.2.3.4"
    print("адрес для лимитов: X-Real-IP, IPv6 по /64")


async def holds():
    """Какие вкладки держат место: стол, лобби, вторая вкладка стола, закрытие, возврат, уход — числа всегда сходятся."""
    server.fails.clear()
    server.MTTS.clear()
    for t in server.TABLES.values():
        for p in t.players():
            t.remove_player(p)
    t1 = server.TABLES["1"]
    async with TestClient(TestServer(server.make_app())) as c:
        r = await c.post("/api/register", json={"name": "HoldAnn", "password": "secret12", "invite": "Royal Flush"})
        tok = (await r.json())["token"]
        pid = server.profiles.by_name("HoldAnn")["id"]

        async def until(ws, kind):
            for _ in range(20):
                m = await ws.receive_json(timeout=3)
                if m["type"] == kind:
                    return m
            raise AssertionError("нет " + kind)

        async def settle():
            await asyncio.sleep(0.15)                   # вкладка закрылась — сервер дорабатывает finally

        w1 = await c.ws_connect("/ws?t=1")
        await w1.send_json({"type": "hello", "profile": tok})
        await until(w1, "chat_history")
        await w1.send_json({"type": "sit", "buyin": t1.min_buyin})
        seat_token = (await until(w1, "token"))["token"]
        me = next(p for p in t1.players() if p.pid == pid)
        holds_ok("сел")
        assert (me.connections, me.table_conns) == (1, 1)
        lobby = await c.ws_connect("/ws")
        await lobby.send_json({"type": "hello", "profile": tok, "token": seat_token, "lobby": True})
        await until(lobby, "presence")
        holds_ok("лобби")
        assert (me.connections, me.table_conns) == (2, 1)
        w2 = await c.ws_connect("/ws?t=1")                # вторая вкладка того же стола
        await w2.send_json({"type": "hello", "profile": tok, "token": seat_token})
        await until(w2, "chat_history")
        holds_ok("вторая вкладка")
        assert (me.connections, me.table_conns) == (3, 2)
        await w2.close()
        await settle()
        holds_ok("закрыл вторую")
        assert (me.connections, me.table_conns) == (2, 1)
        await w1.close()
        await settle()
        holds_ok("закрыл стол, лобби открыто")
        assert (me.connections, me.table_conns) == (1, 0) and me.offline_since is None
        await lobby.close()
        await settle()
        holds_ok("закрыл всё")
        assert me.connections == 0 and me.offline_since is not None, "через 15 с встанет"
        w3 = await c.ws_connect("/ws?t=1")                # вернулся
        await w3.send_json({"type": "hello", "profile": tok, "token": seat_token})
        await until(w3, "chat_history")
        holds_ok("вернулся")
        assert (me.connections, me.table_conns) == (1, 1) and me.offline_since is None
        await w3.send_json({"type": "leave"})
        await until(w3, "token")
        holds_ok("встал")
        await w3.close()
        await settle()
        holds_ok("ушёл")
        # Два места одного профиля на двух кэш-столах (места заводит тест напрямую): окно каждого стола
        # находит своё место по профилю, без ключа места, и никуда не уезжает
        t2 = server.TABLES["2"]
        a1, err1 = t1.add_player("k1", "HoldAnn", t1.min_buyin, pid)
        a2, err2 = t2.add_player("k2", "HoldAnn", t2.min_buyin, pid)
        assert not err1 and not err2, (err1, err2)
        wa = await c.ws_connect("/ws?t=1")
        await wa.send_json({"type": "hello", "profile": tok})
        assert (await wa.receive_json(timeout=3))["type"] == "chat_history"
        wb = await c.ws_connect("/ws?t=2")
        await wb.send_json({"type": "hello", "profile": tok, "token": "k1"})     # чужой ключ (стола 1) не уводит
        assert (await wb.receive_json(timeout=3))["type"] == "chat_history"
        await settle()
        holds_ok("два стола")
        assert (a1.connections, a1.table_conns, a2.connections, a2.table_conns) == (1, 1, 1, 1)
        # лобби открыто, окна столов закрыты — лобби держит ОБА места (через 15 с никто не встаёт)
        lob = await c.ws_connect("/ws")
        await lob.send_json({"type": "hello", "profile": tok, "lobby": True})
        await until(lob, "presence")
        await wa.close()
        await wb.close()
        await settle()
        holds_ok("лобби держит оба")
        assert (a1.connections, a2.connections) == (1, 1) and a1.offline_since is None and a2.offline_since is None
        for t in (t1, t2):
            t.tick()
        assert a1 in t1.players() and a2 in t2.players() and not a1.leaving and not a2.leaving
        # закрыл и лобби — через KICK_AFTER оба встают
        # лимиты сокетов: 11-я вкладка одного профиля закрывается; 31 сокет на сервер — можно (раньше лимит был 30)
        tabs = []
        for i in range(server.MAX_PER_PROFILE - 1):       # лобби + ещё 9 = 10
            w = await c.ws_connect("/ws?t=3")
            await w.send_json({"type": "hello", "profile": tok})
            assert (await w.receive_json(timeout=3))["type"] == "chat_history"
            tabs.append(w)
        extra = await c.ws_connect("/ws?t=3")
        await extra.send_json({"type": "hello", "profile": tok})
        m = await extra.receive_json(timeout=3)
        assert m["type"] == "too_many_tabs" and "tabs" in m["text"], m
        await extra.close()
        await settle()
        # сокеты без входа: не больше MAX_NO_LOGIN на сервер, следующий — 503; всего на сервере можно больше 30
        r = await c.post("/api/register", json={"name": "HoldBob", "password": "secret12", "invite": "Royal Flush"})
        bob = await c.ws_connect("/ws?t=3")
        await bob.send_json({"type": "hello", "profile": (await r.json())["token"]})
        assert (await bob.receive_json(timeout=3))["type"] == "chat_history"
        tabs.append(bob)
        for _ in range(server.MAX_NO_LOGIN):
            tabs.append(await c.ws_connect("/ws"))
        try:
            await c.ws_connect("/ws")
            raise AssertionError("21-й сокет без входа принят")
        except aiohttp.WSServerHandshakeError as e:
            assert e.status == 503
        await settle()
        assert len(server.connections) >= 31, len(server.connections)
        await asyncio.sleep(server.LOGIN_WAIT + 0.5)         # кто не вошёл за 3 с — закрыт
        assert sum(1 for x in server.connections if x.profile is None) == 0
        for w in tabs + [lob]:                              # закрыл сам: страницы говорят «ухожу» (pagehide)
            try:
                await w.send_json({"type": "bye"})
            except Exception:
                pass
        await asyncio.sleep(0.1)
        for w in tabs:
            await w.close()
        await lob.close()
        await settle()
        holds_ok("закрыл всё")
        assert a1.connections == 0 and a2.connections == 0 and a1.offline_since and a2.offline_since
        a1.offline_since -= 16
        a2.offline_since -= 16
        t1.tick()
        t2.tick()
        assert a1 not in t1.players() or a1.leaving
        assert a2 not in t2.players() or a2.leaving
    for t in server.TABLES.values():
        for p in t.players():
            t.remove_player(p)


async def multi_tables():
    """Мультитейблинг: до MAX_TABLES (8) столов сразу (кэш + турнир). Запись в турнир занимает слот, старт никого не поднимает."""
    import tournament
    server.fails.clear()
    server.MTTS.clear()
    for t in server.TABLES.values():
        for p in t.players():
            t.remove_player(p)
    N = server.MAX_TABLES
    cash = list(server.TABLES.values())[:N + 1]
    assert len(cash) == N + 1, "для теста нужно больше кэш-столов в config.example.json"
    async with TestClient(TestServer(server.make_app())) as c:
        async def account(name):
            r = await c.post("/api/register", json={"name": name, "password": "secret12", "invite": "Royal Flush"})
            return (await r.json())["token"]
        tok, tok2 = await account("MultiAnn"), await account("MultiBob")
        pid = server.profiles.by_name("MultiAnn")["id"]

        async def answer(ws, kinds=("token", "error")):
            for _ in range(20):
                m = await ws.receive_json(timeout=3)
                if m["type"] in kinds:
                    return m
            raise AssertionError("нет ответа")

        async def sit(t, token=tok):
            ws = await c.ws_connect(f"/ws?t={t.code}")
            await ws.send_json({"type": "hello", "profile": token})
            await answer(ws, ("chat_history",))
            await ws.send_json({"type": "sit", "buyin": t.buyins[0] if t.buyins else t.min_buyin})
            return ws, await answer(ws)

        tabs = []
        for t in cash[:N]:
            ws, m = await sit(t)
            assert m["type"] == "token", (t.code, m)
            tabs.append(ws)
        assert server.slots(pid) == N
        ws5, m = await sit(cash[N])
        assert m["type"] == "error" and f"at most {N}" in m["text"], m
        await ws5.close()
        ws_again, m = await sit(cash[0])
        assert m["type"] == "error" and "already" in m["text"], "дважды за один стол — нельзя"
        await ws_again.close()
        await asyncio.sleep(0.15)
        holds_ok(f"{N} столов")
        assert all(any(p.pid == pid for p in t.players()) for t in cash[:N])
        r = await c.get("/api/lobby", headers={"X-Profile": tok})
        lob = await r.json()
        assert lob["slots"] == N and lob["max_tables"] == N and sorted(x["code"] for x in lob["my"]) == sorted(t.code for t in cash[:N])
        # «Sit out all» из лобби: отошёл на всех столах сразу, и обратно
        lw = await c.ws_connect("/ws")
        await lw.send_json({"type": "hello", "profile": tok, "lobby": True})
        await answer(lw, ("presence",))
        calls = []
        real_broadcast = server.broadcast

        async def spy(table=None):
            calls.append(table)
            return await real_broadcast(table)
        server.broadcast = spy
        try:
            await lw.send_json({"type": "away_all", "value": True})
            await asyncio.sleep(0.2)
            mine = [p for t in cash[:N] for p in t.players() if p.pid == pid]
            assert len(mine) == N and all(p.away for p in mine) and calls.count(None) == 1
            await lw.send_json({"type": "away_all", "value": True})       # уже отошёл везде — ничего не рассылаем
            await asyncio.sleep(0.2)
            assert calls.count(None) == 1, "away_all без изменений разослал столы"
            await lw.send_json({"type": "away_all", "value": False})
            await asyncio.sleep(0.2)
            assert not any(p.away for p in mine) and calls.count(None) == 2
        finally:
            server.broadcast = real_broadcast
        await asyncio.sleep(1.1)
        # не больше MSG_PER_SECOND сообщений в секунду с вкладки: из 60 подряд обработано не больше 20
        for _ in range(60):
            await lw.send_json({"type": "lobby_chat_history"})
        got = 0
        try:
            while True:
                m = await lw.receive_json(timeout=0.5)
                got += m["type"] == "lobby_chat_history"
        except asyncio.TimeoutError:
            pass
        assert 0 < got <= server.MSG_PER_SECOND, got
        await lw.close()
        # турнир: при N кэш-столах записаться нельзя; встал из-за одного — можно
        cfg = tournament.default_config(stack=1000, seats=3, level_seconds=60, turn_seconds=15, rebuy_level=5, late_reg_level=5)
        r = await c.post("/api/mtt/admin", json={"action": "create", "name": "Multi", "config": cfg}, headers=OWNER)
        tid = (await r.json())["id"]
        await c.post("/api/mtt/admin", json={"action": "open", "id": tid}, headers=OWNER)

        async def player(action, token=tok):
            r = await c.post(f"/api/mtt/{tid}/{action}", json={}, headers={"X-Profile": token})
            return r.status, await r.json()
        st, r = await player("register")
        assert st == 409 and f"at most {N}" in r["error"], r
        await tabs[N - 1].send_json({"type": "leave"})
        await answer(tabs[N - 1])
        await asyncio.sleep(0.15)
        assert server.slots(pid) == N - 1
        assert (await player("register"))[0] == 200 and server.slots(pid) == N, "запись заняла слот"
        _, m = await sit(cash[N - 1])
        assert m["type"] == "error" and f"at most {N}" in m["text"], "N-1 кэшей + запись = N"
        assert (await player("register", tok2))[0] == 200
        # старт: с кэш-столов никого не поднимаем
        assert (await c.post("/api/mtt/admin", json={"action": "start", "id": tid}, headers=OWNER)).status == 200
        await asyncio.sleep(0.3)
        assert sum(1 for t in cash[:N - 1] for p in t.players() if p.pid == pid and not p.leaving) == N - 1
        assert server.featured_mtt().find(pid=pid).status == "playing" and server.slots(pid) == N
        holds_ok("турнир + N-1 кэшей")
        # вылетел — слот свободен; ребай снова занимает (при N занятых — нельзя)
        d = server.featured_mtt()
        e = d.find(pid=pid)
        # в турнире всего двое: пока Ann «вылетела», фоновый такт сервера (раз в 0.25 с) закончил бы турнир
        # (один живой = победитель), и отмена в конце получила бы 409. Замораживаем такт этого турнира.
        d.tick = lambda now: False
        e.status = "out"
        assert server.slots(pid) == N - 1
        _, m = await sit(cash[N - 1])
        assert m["type"] == "token", "вылетел из турнира — сел за N-й кэш"
        st, r = await player("rebuy")
        assert st == 409 and f"at most {N}" in r["error"], r
        e.status = "playing"
        del d.tick                      # такт снова настоящий
        assert (await c.post("/api/mtt/admin", json={"action": "cancel", "id": tid}, headers=OWNER)).status == 200
        for ws in tabs:
            await ws.close()
    server.MTTS.clear()
    for t in server.TABLES.values():
        for p in t.players():
            t.remove_player(p)


async def my_tables_push():
    """Сводка «мои столы»: ход на столе A — лобби и окно стола B того же игрока получают my_turn для A.
    Без изменений повторно не шлётся."""
    server.fails.clear()
    server.MTTS.clear()
    for t in server.TABLES.values():
        for p in t.players():
            t.remove_player(p)
    A, B = server.TABLES["4"], server.TABLES["5"]
    fair_was = (A.fair, B.fair)
    A.fair = B.fair = False                    # раздачу ведёт тест: без честной перемешки (секретов от игроков)
    async with TestClient(TestServer(server.make_app())) as c:
        async def account(name):
            r = await c.post("/api/register", json={"name": name, "password": "secret12", "invite": "Royal Flush"})
            return (await r.json())["token"]
        tok, tok2 = await account("TurnAnn"), await account("TurnBob")
        pid = server.profiles.by_name("TurnAnn")["id"]

        async def until(ws, test, tries=40):
            for _ in range(tries):
                m = await ws.receive_json(timeout=3)
                if test(m):
                    return m
            raise AssertionError("не дождались")

        async def sit(t, token):
            ws = await c.ws_connect(f"/ws?t={t.code}")
            await ws.send_json({"type": "hello", "profile": token})
            await until(ws, lambda m: m["type"] == "chat_history")
            await ws.send_json({"type": "sit", "buyin": t.buyins[0] if t.buyins else t.min_buyin})
            await until(ws, lambda m: m["type"] == "token")
            return ws
        wa, wb, wbob = await sit(A, tok), await sit(B, tok), await sit(A, tok2)
        lobby = await c.ws_connect("/ws")
        await lobby.send_json({"type": "hello", "profile": tok, "lobby": True})
        m = await until(lobby, lambda m: m["type"] == "my_tables")
        assert sorted(x["code"] for x in m["tables"]) == sorted([A.code, B.code]), m
        assert all(x["window"] for x in m["tables"]), "окна обоих столов открыты"
        # довести раздачу на A до хода Ann
        if not A.running:
            assert A.start_hand()
        ann = next(p for p in A.players() if p.pid == pid)
        for _ in range(20):
            if A.actor == ann.seat:
                break
            if A.actor is None:                           # пауза перед улицей — «перематываем»
                A.street_end_at = A.next_street_at = 0
                A.tick()
                continue
            q = A.seats[A.actor]
            A.act(q, "check" if A.options(q)["check"] else "call")
        assert A.running and A.actor == ann.seat
        await server.broadcast(A)
        for ws in (lobby, wb):                            # лобби и окно ДРУГОГО стола
            m = await until(ws, lambda m: m["type"] == "my_tables" and any(x["code"] == A.code and x["my_turn"] for x in m["tables"]))
            a = next(x for x in m["tables"] if x["code"] == A.code)
            assert a["left"] and a["left"] > 0 and not next(x for x in m["tables"] if x["code"] == B.code)["my_turn"]
        await server.push_my_tables()                     # ничего не изменилось — не шлём
        try:
            m = await lobby.receive_json(timeout=0.4)
            assert m["type"] != "my_tables", "повтор без изменений"
        except asyncio.TimeoutError:
            pass
        await wb.close()                                  # закрыл окно стола B — лобби узнаёт (плашка «стол готов» снова нужна)
        m = await until(lobby, lambda m: m["type"] == "my_tables" and not next(x for x in m["tables"] if x["code"] == B.code)["window"])
        assert next(x for x in m["tables"] if x["code"] == A.code)["window"]
        for ws in (wa, wbob, lobby):
            await ws.close()
    A.fair, B.fair = fair_was
    for t in server.TABLES.values():
        if t.running:
            t.running = False
        for p in t.players():
            t.remove_player(p)


async def cash_restart():
    """Перезапуск сервера: кэш-столы из базы — те же люди на тех же местах с теми же фишками и итогами вечера;
    кто не вернулся за RESTORE_GRACE — встал, фишки в итогах."""
    server.fails.clear()
    server.MTTS.clear()
    for t in server.TABLES.values():
        for p in t.players():
            t.remove_player(p)
    A = server.TABLES["4"]
    fair_was = A.fair
    A.fair = False
    async with TestClient(TestServer(server.make_app())) as c:
        socks = []
        for n in ("RstAnn", "RstBob"):
            r = await c.post("/api/register", json={"name": n, "password": "secret12", "invite": "Royal Flush"})
            tok = (await r.json())["token"]
            ws = await c.ws_connect(f"/ws?t={A.code}")
            await ws.send_json({"type": "hello", "profile": tok})
            await ws.send_json({"type": "sit", "buyin": A.buyins[0] if A.buyins else A.min_buyin})
            socks.append(ws)
        await asyncio.sleep(0.5)
        assert len(A.players()) == 2
        if not A.running:
            A.start_hand()
        before = {p.name: p.stack + p.total for p in A.players()}
        ledger = {k: dict(v) for k, v in A.ledger.items()}
        assert server.save_cash(force=True) or server._cash_saved["key"]
        for ws in socks:
            await ws.close()
    # «перезапуск»: столы пустые, как у нового процесса, и восстановление из базы
    A.seats = [None] * len(A.seats)
    A.running = False
    A.ledger = {}
    server._cash_restored = False
    server.restore_cash()
    assert {p.name: p.stack for p in A.players()} == before, (A.players(), before)
    assert A.ledger == ledger
    for p in A.players():
        assert p.offline_since and p.offline_grace == server.RESTORE_GRACE
        p.offline_since -= server.RESTORE_GRACE + 1
    while A.players():
        assert A.tick()
    out_saved = sum(v["out"] for v in ledger.values())            # в итогах стола были и прошлые игроки
    assert sum(v["out"] for v in A.ledger.values()) - out_saved == sum(before.values())
    # снимок старше RESTORE_MAX_AGE (сервер долго лежал): никого не сажаем, фишки — сразу в итоги вечера
    p, _ = A.add_player("old-tok", "RstOld", A.buyins[0] if A.buyins else A.min_buyin)
    server.save_cash(force=True)
    server.profiles.db.execute("UPDATE cash_tables SET saved = 0 WHERE code = ?", (A.code,))
    server.profiles.db.commit()
    stack = p.stack
    A.seats = [None] * len(A.seats)
    A.ledger = {}
    server._cash_restored = False
    server.restore_cash()
    assert not A.players() and A.book("RstOld")["out"] == stack, "старый снимок: в итоги, а не за стол"
    server.save_cash(force=True)                        # пустые столы — в базе тоже пусто
    assert all(not st["players"] for st, _ in server.profiles.cash_load() if st["code"] == A.code)
    A.fair = fair_was
    print("перезапуск: кэш-столы и итоги вечера восстановлены, не вернувшиеся встали с фишками в итогах: OK")


async def tab_roles():
    """Вкладка лобби — без своего стола: её sit / chat ничего не делают за столом. Окно несуществующего стола — «gone»,
    а не чужой стол Main."""
    server.fails.clear()
    server.MTTS.clear()
    for t in server.TABLES.values():
        for p in t.players():
            t.remove_player(p)
    async with TestClient(TestServer(server.make_app())) as c:
        r = await c.post("/api/register", json={"name": "RoleRita", "password": "secret12", "invite": "Royal Flush"})
        tok = (await r.json())["token"]
        main = server.TABLES[server.DEFAULT_TABLE]
        chat_before = len(main.chat)
        lobby = await c.ws_connect("/ws")
        await lobby.send_json({"type": "hello", "profile": tok, "lobby": True})
        await lobby.send_json({"type": "sit", "buyin": main.buyins[0] if main.buyins else main.min_buyin})
        await lobby.send_json({"type": "chat", "text": "from the lobby"})
        await asyncio.sleep(0.3)
        assert not any(p.name == "RoleRita" for t in server.TABLES.values() for p in t.players()), "лобби посадило за стол"
        assert len(main.chat) == chat_before, "лобби написало в чат стола"
        gone = await c.ws_connect("/ws?t=m9-9")
        await gone.send_json({"type": "hello", "profile": tok})
        m = await gone.receive_json(timeout=3)
        assert m["type"] == "gone", m
        await gone.send_json({"type": "sit", "buyin": 10000})
        await asyncio.sleep(0.2)
        assert not any(p.name == "RoleRita" for t in server.TABLES.values() for p in t.players()), "окно без стола посадило"
        for w in (lobby, gone):
            await w.close()
    print("вкладка лобби не играет за столом; несуществующий стол — gone: OK")


async def window_close():
    """Закрыл окно стола (сокет окна пропал дольше WINDOW_GRACE) — встал из-за кэш-стола, хотя лобби открыто.
    Открыл окно снова раньше (обновил страницу) — сидит. Обычная вкладка (не окно) и второе окно того же стола — не встаёт."""
    import engine
    server.fails.clear()
    server.MTTS.clear()
    for t in server.TABLES.values():
        for p in t.players():
            t.remove_player(p)
    A = server.TABLES["4"]
    fair_was = A.fair
    A.fair = False
    async with TestClient(TestServer(server.make_app())) as c:
        r = await c.post("/api/register", json={"name": "WinAnn", "password": "secret12", "invite": "Royal Flush"})
        tok = (await r.json())["token"]
        pid = server.profiles.by_name("WinAnn")["id"]

        async def until(ws, test, tries=40):
            for _ in range(tries):
                m = await ws.receive_json(timeout=3)
                if test(m):
                    return m
            raise AssertionError("не дождались")

        async def open_table(window, sit=False):
            ws = await c.ws_connect(f"/ws?t={A.code}")
            await ws.send_json({"type": "hello", "profile": tok, **({"window": True} if window else {})})
            await until(ws, lambda m: m["type"] == "chat_history")
            if sit:
                await ws.send_json({"type": "sit", "buyin": A.buyins[0] if A.buyins else A.min_buyin})
                await until(ws, lambda m: m["type"] == "token")
            return ws

        def ann():
            return next((p for p in A.players() if p.pid == pid), None)

        async def closed(ws, bye=True):
            if bye:                                   # страница закрывается сама (pagehide) — «ухожу»
                await ws.send_json({"type": "bye"})
                await asyncio.sleep(0.05)
            await ws.close()
            for _ in range(50):                       # сервер закрывает сокет у себя чуть позже
                if ann() is None or ann().table_conns == 0:
                    return
                await asyncio.sleep(0.02)

        def expire(secs=None):                        # «прошло» больше WINDOW_GRACE секунд
            if ann() is not None and ann().window_gone_at is not None:
                ann().window_gone_at -= (engine.WINDOW_GRACE if secs is None else secs) + 1
            A.tick()

        lobby = await c.ws_connect("/ws")
        await lobby.send_json({"type": "hello", "profile": tok, "lobby": True})
        await until(lobby, lambda m: m["type"] == "presence")
        # 1) обновил страницу окна: сокет пропал и вернулся до срока — сидит
        w = await open_table(True, sit=True)
        stack = ann().stack
        await closed(w)
        assert ann().window_gone_at is not None, "окно закрыто — пошёл отсчёт"
        w = await open_table(True)
        assert ann().window_gone_at is None, "окно вернулось — отсчёт сброшен"
        expire()
        assert ann() is not None, "вернулся вовремя — сидит"
        # 2) второе окно того же стола: закрыл одно — второе держит место
        w2 = await open_table(True)
        await closed(w)
        assert ann().table_conns == 1 and ann().window_gone_at is None
        expire()
        assert ann() is not None
        # 2б) обрыв связи (страница не сказала «ухожу»): 12 с мало — ждём DROP_GRACE, браузер успеет переподключиться
        await closed(w2, bye=False)
        assert ann().window_gone_at is not None and ann().window_grace == engine.DROP_GRACE
        expire()
        assert ann() is not None, "обрыв связи — через 12 с ещё сидит"
        w2 = await open_table(True)
        assert ann().window_gone_at is None, "переподключился — отсчёт сброшен"
        # 3) закрыл последнее окно и не вернулся — встал, фишки ушли в итоги (лобби при этом открыто)
        await closed(w2)
        assert ann().window_gone_at is not None and ann().connections == 1
        expire()
        assert ann() is None, "закрыл окно стола — встал из-за стола"
        assert A.book("WinAnn")["out"] >= stack
        # 3б) лобби об этом узнаёт: таймер после tick() рассылает стол (broadcast), и в лобби приходит
        # сводка «мои столы» уже без этого стола (раньше её слали только тем, кто ещё сидит, — лобби врало до перезагрузки)
        async def last_tables():
            got = None
            while True:
                try:
                    m = await lobby.receive_json(timeout=0.3)
                except asyncio.TimeoutError:
                    return got
                if m["type"] == "my_tables":
                    got = [x["code"] for x in m["tables"]]
        seen = await last_tables()
        assert seen is None or A.code in seen, f"до рассылки лобби ещё думает, что он за столом: {seen}"
        await server.broadcast(A)
        seen = await last_tables()
        assert seen is not None and A.code not in seen, f"лобби не узнало, что он встал: {seen}"
        # 4) обычная вкладка (не окно: телефон, стол по ссылке) — ушёл в лобби, место остаётся
        tab = await open_table(False, sit=True)
        await closed(tab)
        assert ann() is not None and ann().window_gone_at is None
        expire()
        assert ann() is not None, "из обычной вкладки ушёл в лобби — место осталось"
        await lobby.close()
    A.fair = fair_was
    for t in server.TABLES.values():
        if t.running:
            t.running = False
        for p in t.players():
            t.remove_player(p)


async def mtt_server():
    """Турнир на сервере: права, статусы, запись, health, нельзя в кэш во время турнира, место ищется по профилю."""
    import tournament
    server.fails.clear()
    server.MTTS.clear()
    for t in server.TABLES.values():                 # прошлые тесты могли оставить кого-то за кэш-столом
        for p in t.players():
            t.remove_player(p)
    async with TestClient(TestServer(server.make_app())) as c:
        async def admin(body, headers=OWNER):
            r = await c.post("/api/mtt/admin", json=body, headers=headers)
            return r.status, await r.json()

        async def account(name):
            r = await c.post("/api/register", json={"name": name, "password": "secret12", "invite": "Royal Flush"})
            return (await r.json())["token"]

        tok = await account("MttAnn")
        tok2 = await account("MttBob")
        # не хозяин — нельзя ничего
        assert (await c.get("/api/mtt/admin", headers={"X-Profile": tok})).status == 403
        r = await c.get("/api/mtt/admin", headers=OWNER)
        assert (await r.json())["templates"]["regular"]["levels"][0]["ante"] > 0, "шаблоны для формы — с анте с 1-го уровня"
        assert (await admin({"action": "create", "name": "x", "config": {}}, {"X-Profile": tok}))[0] == 403
        assert (await c.get("/api/mtt")).status == 401                       # без входа
        # плохие настройки
        st, r = await admin({"action": "create", "name": "Bad", "config": {"seats": 12}})
        assert st == 400 and "seats" in r["error"]
        cfg = tournament.default_config(stack=1000, seats=3, level_seconds=60, turn_seconds=15)
        st, r = await admin({"action": "create", "name": "Friday", "config": cfg})
        assert st == 200
        tid = r["id"]
        assert (await admin({"action": "start", "id": tid}))[0] == 404            # черновик ещё не открыт
        st, r = await admin({"action": "update", "id": tid, "name": "Friday night", "config": cfg})
        assert st == 200
        st, r = await admin({"action": "open", "id": tid})
        assert st == 200 and r["active"]["status"] == "registration" and r["active"]["name"] == "Friday night"
        st, r = await admin({"action": "create", "name": "Other", "config": cfg})
        st, r = await admin({"action": "open", "id": r["id"]})
        assert st == 409, "второй активный турнир нельзя"
        assert (await admin({"action": "add_bots", "id": tid, "n": 3}))[0] == 409, "боты только в пробном"

        async def player(action, token):
            r = await c.post(f"/api/mtt/{tid}/{action}", json={}, headers={"X-Profile": token})
            return r.status, await r.json()
        assert (await player("register", tok))[0] == 200
        assert (await player("register", tok))[0] == 409
        assert (await player("unregister", tok))[0] == 200
        assert (await player("register", tok))[0] == 200
        assert (await player("register", tok2))[0] == 200
        r = await c.get("/api/mtt", headers={"X-Profile": tok})
        view = (await r.json())["active"]
        assert view["entrants"] == 2 and view["me"]["status"] == "registered"
        assert all(x["pid"] is None for x in view["players"]), "игрокам pid других не показываем"
        cash_ws = await c.ws_connect("/ws?t=2")          # открыто кэш-окно: рассадка турнира его не уводит
        await cash_ws.send_json({"type": "hello", "profile": tok})
        assert (await cash_ws.receive_json(timeout=3))["type"] == "chat_history"
        assert (await admin({"action": "start", "id": tid}))[0] == 200
        assert server.featured_mtt().status == "running" and server.profiles.mtt_get(tid)["status"] == "running"
        for _ in range(10):
            try:
                m = await cash_ws.receive_json(timeout=0.3)
            except asyncio.TimeoutError:
                break
            assert m["type"] != "elsewhere", "кэш-окно ушло на стол турнира"
        await cash_ws.close()
        holds_ok("старт турнира")
        assert (await player("unregister", tok))[0] == 409
        assert (await admin({"action": "delete", "id": tid}))[0] == 409, "идущий турнир удалить нельзя — сначала Cancel"
        assert (await admin({"action": "delete", "id": tid}, {"X-Profile": tok}))[0] == 403, "удалять может только хозяин"
        # health считает участников турнира — Update site подождёт конца
        r = await c.get("/api/health")
        assert (await r.json())["seated"] == 2
        ann = server.profiles.by_name("MttAnn")["id"]
        t = server.table_of_pid(ann)
        assert t is not None and t.mtt and t.on_hand_end is None, "статистика кэша для турнира не пишется"
        # броски работают и за столом турнира (только тут же, сообщение уходит этому столу)
        me_p = next(p for p in t.players() if p.pid == ann)
        target = next(p for p in t.players() if p is not me_p)
        server.last_throws.clear()
        assert server.throw(t, me_p, "clap", target.seat) is None
        assert server.outbox and server.outbox[-1][0] is t
        server.outbox.clear()
        # стол кэша во время турнира: вкладка остаётся на кэш-столе (никуда не уводит), игрок там зритель
        ws = await c.ws_connect("/ws?t=1")
        await ws.send_json({"type": "hello", "profile": tok})
        msg = await ws.receive_json(timeout=3)
        assert msg["type"] == "chat_history", msg
        await ws.close()
        ws = await c.ws_connect(f"/ws?t={t.code}")
        await ws.send_json({"type": "hello", "profile": tok})
        for _ in range(5):
            m = await ws.receive_json(timeout=3)
            if m["type"] == "state":
                assert m["mtt"]["name"] == "Friday night" and m["mtt"]["left"] == 2 and m["you"] is not None
                break
        else:
            raise AssertionError("нет состояния стола турнира")
        await ws.send_json({"type": "leave"})
        for _ in range(5):
            m = await ws.receive_json(timeout=3)
            if m["type"] == "error":
                assert "tournament" in m["text"]
                break
        else:
            raise AssertionError("встать из-за стола турнира нельзя")
        await ws.close()
        # кэш-стол во время турнира открывается (окно не уводит на турнир)
        ws = await c.ws_connect("/ws?t=1")
        await ws.send_json({"type": "hello", "profile": tok2})
        assert (await ws.receive_json(timeout=3))["type"] == "chat_history"
        await ws.close()
        assert (await admin({"action": "pause", "id": tid}))[0] == 200 and server.featured_mtt().status == "paused"
        assert (await admin({"action": "pause", "id": tid}))[0] == 409
        assert (await admin({"action": "resume", "id": tid}))[0] == 200
        assert (await admin({"action": "extend_reg", "id": tid, "level": 99}))[0] == 409
        # «перезапуск сервера»: турнир поднимается из базы на паузе и сам продолжится через 5 минут
        server.featured_mtt().maybe_save(time.time(), force=True)
        server.MTTS.clear()
        server.mtt_load()
        assert server.featured_mtt().tid == tid and server.featured_mtt().status == "paused" and server.featured_mtt().auto_resume_at
        assert server.featured_mtt().chips_in_play() == 2000 and server.table_of_pid(ann) is not None
        assert (await admin({"action": "cancel", "id": tid}))[0] == 200
        r = await c.get("/api/health")
        assert (await r.json())["seated"] == 0, "отменённый турнир не держит Update site"
        assert server.table_of_pid(ann) is None
        assert server.profiles.mtt_get(tid)["status"] == "cancelled"
        holds_ok("отмена турнира")
        # Delete отменённого: пропадает из списков игроков и админки, карточка — 404
        assert (await admin({"action": "delete", "id": tid}, {"X-Profile": tok}))[0] == 403
        st, r = await admin({"action": "delete", "id": tid})
        assert st == 200 and all(t["id"] != tid for t in r["list"])
        assert server.profiles.mtt_get(tid)["status"] == "deleted" and server.featured_mtt() is None
        r = await c.get("/api/mtt", headers={"X-Profile": tok})
        j = await r.json()
        assert j["active"] is None and all(t["id"] != tid for t in j["past"])
        assert (await c.get(f"/api/mtt/{tid}", headers={"X-Profile": tok})).status == 404
        assert (await admin({"action": "delete", "id": tid}))[0] == 404
        # пробный турнир с ботами
        st, r = await admin({"action": "create", "name": "Bots", "config": {**cfg, "test": True}})
        bid = r["id"]
        assert (await admin({"action": "open", "id": bid}))[0] == 200
        assert (await admin({"action": "add_bots", "id": bid, "n": 3}))[0] == 200
        assert server.featured_mtt().find(name="Bot#1") is not None
        assert (await admin({"action": "remove_bots", "id": bid}))[0] == 200 and not server.featured_mtt().entries
        assert (await admin({"action": "cancel", "id": bid}))[0] == 200
    server.MTTS.clear()


async def mtt_api_many():
    """API при нескольких открытых турнирах (лимит в тесте временно 2): /api/mtt и пульт отдают live — все турниры,
    active — первый из live (для старых вкладок); запись, карточка и действия пульта — по номеру турнира;
    прошлые не повторяют турниры из live; сверх лимита — 409."""
    import tournament
    server.fails.clear()
    server.MTTS.clear()
    keep = server.MAX_LIVE_MTT
    server.MAX_LIVE_MTT = 2
    try:
        async with TestClient(TestServer(server.make_app())) as c:
            async def admin(body):
                r = await c.post("/api/mtt/admin", json=body, headers=OWNER)
                return r.status, await r.json()
            r = await c.post("/api/register", json={"name": "ManyCid", "password": "secret12", "invite": "Royal Flush"})
            me = {"X-Profile": (await r.json())["token"]}
            cfg = tournament.default_config(stack=1000, seats=4, level_seconds=60, turn_seconds=15, test=True)
            tids = []
            for name in ("Early", "Late", "Third"):
                st, r = await admin({"action": "create", "name": name, "config": cfg})
                tids.append(r["id"])
            a, b, third = tids
            assert (await admin({"action": "open", "id": a}))[0] == 200
            st, r = await admin({"action": "open", "id": b})
            assert st == 200 and [x["id"] for x in r["live"]] == [a, b] and r["active"]["id"] == b
            assert (await admin({"action": "open", "id": third}))[0] == 409, "сверх лимита — нельзя"
            for tid in (a, b):
                r = await c.post(f"/api/mtt/{tid}/register", json={}, headers=me)
                body = await r.json()
                assert r.status == 200 and body["active"]["id"] == tid, (r.status, body, sorted(server.MTTS))
            assert (await admin({"action": "add_bots", "id": b, "n": 3}))[0] == 200
            st, r = await admin({"action": "start", "id": b})
            assert st == 200 and r["active"]["id"] == b and r["active"]["status"] == "running"
            r = await (await c.get("/api/mtt", headers=me)).json()
            assert [x["id"] for x in r["live"]] == [b, a], "сначала турнир, где я играю"
            assert r["active"]["id"] == a, "active — как раньше: первый открытый"
            assert not {x["id"] for x in r["past"]} & {a, b}
            for tid in (a, b):
                card = await (await c.get(f"/api/mtt/{tid}", headers=me)).json()
                assert card["id"] == tid
            r = await (await c.get("/api/mtt/admin", headers=OWNER)).json()
            assert {x["id"] for x in r["live"]} == {a, b}
            assert server.slots(server.profiles.by_name("ManyCid")["id"]) == 2
            st, r = await admin({"action": "pause", "id": b})
            assert st == 200 and server.MTTS[b].status == "paused" and server.MTTS[a].status == "registration"
            for tid in (a, b):
                assert (await admin({"action": "cancel", "id": tid}))[0] == 200
            assert (await admin({"action": "open", "id": third}))[0] == 200, "отменённые место не держат"
            assert (await admin({"action": "cancel", "id": third}))[0] == 200
    finally:
        server.MAX_LIVE_MTT = keep
        server.MTTS.clear()
    print("API нескольких турниров: live и active, запись/карточка/пульт по номеру, лимит открытых — 409: OK")


async def mtt_windows_many():
    """Один игрок в двух идущих турнирах: пересадка в турнире A уводит только окно стола A (окно B и место,
    которое держит лобби, не трогает); окно закрытого стола турнира B ведёт за стол в B; в «мои столы» — номер турнира."""
    import random
    from tournament import Director, default_config
    server.fails.clear()
    server.MTTS.clear()
    for t in server.TABLES.values():
        for p in t.players():
            t.remove_player(p)
    async with TestClient(TestServer(server.make_app())) as c:
        r = await c.post("/api/register", json={"name": "TwoWin", "password": "secret12", "invite": "Royal Flush"})
        tok = (await r.json())["token"]
        pid = server.profiles.by_name("TwoWin")["id"]
        ds = []
        for tid in (701, 702):
            d = Director(tid, f"Win {tid}", default_config(stack=800, seats=4, level_seconds=600, test=True),
                         rnd=random.Random(tid), save=None, bot_delay=(60, 60))
            d.register(pid, "TwoWin")
            d.add_bots(6)
            d.start(time.time())
            server.MTTS[tid] = d
            ds.append(d)
        A, B = ds
        pa, pb = A.find(pid=pid).player, B.find(pid=pid).player

        async def window(code):
            ws = await c.ws_connect(f"/ws?t={code}")
            await ws.send_json({"type": "hello", "profile": tok, "window": True})
            return ws

        async def drain(ws, secs=0.4):
            got = []
            try:
                while True:
                    got.append(await ws.receive_json(timeout=secs))
            except (asyncio.TimeoutError, TypeError):
                return got
        lobby = await c.ws_connect("/ws")
        await lobby.send_json({"type": "hello", "profile": tok, "lobby": True})
        wa = await window(A.find(pid=pid).table)
        wb = await window(B.find(pid=pid).table)
        states = [m for m in await drain(wa) if m["type"] == "state"]
        assert states and states[-1]["mtt"]["id"] == 701, "табло своего турнира"
        assert [m for m in await drain(wb) if m["type"] == "state"][-1]["mtt"]["id"] == 702
        lob = [m for m in await drain(lobby)]
        mt = [m for m in lob if m["type"] == "my_tables"]
        assert mt and {x.get("tid") for x in mt[-1]["tables"] if x["code"]} == {701, 702}, mt[-1:]
        assert all(x["level"] == 1 and 1 <= x["rank"] <= x["of"] == 7 for x in mt[-1]["tables"] if x["code"]), "уровень и место"
        lconn = next(x for x in server.connections if x.lobby and x.profile and x.profile["id"] == pid)
        held = lconn.player
        assert held in (pa, pb)
        # пересадка в A: окно A уходит за новый стол, окно B — нет
        other_a = next(code for code in A.tables if code != A.find(pid=pid).table)
        A.moves.append((pa, other_a))
        await server.mtt_after_tick(A)
        ga, gb = await drain(wa), await drain(wb)
        assert any(m["type"] == "elsewhere" and m["table"] == other_a for m in ga), ga
        assert not any(m["type"] == "elsewhere" for m in gb), "окно другого турнира не уводим"
        # пересадка в B: окно A на месте, лобби не бросает место в другом турнире
        other_b = next(code for code in B.tables if code != B.find(pid=pid).table)
        B.moves.append((pb, other_b))
        await server.mtt_after_tick(B)
        ga, gb = await drain(wa), await drain(wb)
        assert any(m["type"] == "elsewhere" and m["table"] == other_b for m in gb)
        assert not any(m["type"] == "elsewhere" for m in ga)
        if held is pa:
            assert lconn.player is pa, "лобби держит место в A, пересадка в B его не забирает"
        # окно закрытого стола турнира B — за стол в B (не в A)
        ws = await window("m702-99")
        m = [x for x in await drain(ws) if x["type"] in ("elsewhere", "gone")]
        assert m == [{"type": "elsewhere", "table": B.find(pid=pid).table}], m
        await ws.close()
        ws = await window("m799-1")
        assert [x["type"] for x in await drain(ws) if x["type"] in ("elsewhere", "gone")] == ["gone"], "турнира нет — стол закрыт"
        for w in (ws, wa, wb, lobby):
            await w.close()
    server.MTTS.clear()
    print("два турнира у одного игрока: пересадка уводит только окно своего турнира, лобби держит место: OK")


async def mtt_rebuy_seat():
    """Место «Rebuy?» на сервере: вылетевший видит его в состоянии стола (me — у себя), Leave освобождает место;
    сервер говорит директору, кто на сайте (adopt): без сайта место ждёт только 30 секунд."""
    import random
    from tournament import Director, default_config
    server.fails.clear()
    server.MTTS.clear()
    async with TestClient(TestServer(server.make_app())) as c:
        r = await c.post("/api/register", json={"name": "GhostCat", "password": "secret12", "invite": "Royal Flush"})
        tok = (await r.json())["token"]
        pid = server.profiles.by_name("GhostCat")["id"]
        d = Director(801, "Ghosts", default_config(stack=800, seats=4, level_seconds=600, test=True, rebuy_level=3, rebuy_seconds=60),
                     rnd=random.Random(801), bot_delay=(60, 60))
        d.register(pid, "GhostCat")
        d.add_bots(3)
        d.start(time.time())
        server.adopt(d)
        t = next(iter(d.tables.values()))
        assert d.online(pid) is False, "сайт не открыт"
        e = d.find(pid=pid)
        seat = e.player.seat
        # вылет между раздачами: фишки другому (сумма та же), директор убирает его — место «Rebuy?»
        t.running = False
        other = next(p for p in t.players() if p is not e.player)
        other.stack += e.player.stack
        e.player.stack = 0
        t.show_until = None
        d.tick(time.time())
        assert e.status == "out" and t.ghosts.get(seat, {}).get("pid") == pid and d.chips_in_play() == d.chips_total()
        ws = await c.ws_connect(f"/ws?t={t.code}")
        await ws.send_json({"type": "hello", "profile": tok, "window": True})
        got = None
        for _ in range(8):
            m = await ws.receive_json(timeout=3)
            if m["type"] == "state":
                got = m
                break
        g = got and got["ghosts"] and dict(got["ghosts"][0])
        assert g and 0 < g.pop("left") <= d.rebuy_seconds(), got and got.get("ghosts")
        assert len(got["ghosts"]) == 1 and g == {"seat": seat, "name": "GhostCat", "avatar": "", "me": True,
                                                 "price": d.cfg["buy_in"], "stack": d.cfg["stack"]}, g
        assert got["mtt"]["rebuy_seconds"] == d.rebuy_seconds() and got["mtt"]["stack"] == d.cfg["stack"]
        assert d.online(pid) is True
        await ws.send_json({"type": "mtt_leave"})
        for _ in range(8):
            m = await ws.receive_json(timeout=3)
            if m["type"] == "state" and not m["ghosts"]:
                break
        else:
            raise AssertionError("Leave не освободил место")
        assert d.ghost_of(pid) is None and e.status == "out"
        assert d.rebuy(pid=pid) is None and e.status == "playing"      # ребай после Leave — можно (из лобби)
        await ws.close()
    server.MTTS.clear()
    print("место «Rebuy?»: в состоянии стола, Leave освобождает, ребай после Leave — можно: OK")


async def chat_ids():
    """Чат стола: у каждого сообщения свой номер (id), в истории те же номера — браузер отбрасывает повторы
    (раньше при переподключении бывало две живые связи и сообщение показывалось дважды)."""
    server.fails.clear()
    async with TestClient(TestServer(server.make_app())) as c:
        r = await c.post("/api/register", json={"name": "ChatIds", "password": "secret12", "invite": "Royal Flush"})
        tok = (await r.json())["token"]
        code = next(iter(server.TABLES))
        ws = await c.ws_connect(f"/ws?t={code}")
        await ws.send_json({"type": "hello", "profile": tok})
        got = []
        for text in ("one", "two"):
            await ws.send_json({"type": "chat", "text": text})
            for _ in range(10):
                m = await ws.receive_json(timeout=3)
                if m["type"] == "chat" and m["msg"]["text"] == text:
                    got.append(m["msg"])
                    break
            await asyncio.sleep(0.8)                       # не чаще раза в 0,7 с
        assert len(got) == 2 and got[0]["id"] < got[1]["id"], got
        await ws.close()
        ws = await c.ws_connect(f"/ws?t={code}")
        await ws.send_json({"type": "hello", "profile": tok})
        for _ in range(10):
            m = await ws.receive_json(timeout=3)
            if m["type"] == "chat_history":
                ids = [x.get("id") for x in m["items"] if x["text"] in ("one", "two")]
                assert ids[-2:] == [got[0]["id"], got[1]["id"]], ids
                break
        else:
            raise AssertionError("нет истории чата")
        await ws.close()
    print("чат стола: у сообщений номера, в истории те же — повторы браузер отбрасывает: OK")


def stale_seat():
    """Вкладка помнит место, где игрока уже нет (вылетел/пересажен/ушёл), — ходить за нового игрока нельзя."""
    t = __import__("engine").Table("stale", 5, 10, min_buyin=10, max_buyin=10_000)
    a, _ = t.add_player("ta", "Alice", 100)
    conn = server.Conn(None)
    conn.profile = {"id": -1, "name": "Alice"}
    conn.table, conn.player = t, a
    a.connections = a.table_conns = 1
    t.remove_player(a)                                    # Alice встала/вылетела, на её место садится Carol
    c, _ = t.add_player("tc", "Carol", 100)
    b, _ = t.add_player("tb", "Bob", 100)
    for p in (b, c):
        p.connections = p.table_conns = 1
    assert c.seat == a.seat
    assert t.start_hand()
    while t.actor != c.seat:                              # дождаться хода Carol
        t.act(t.seats[t.actor], "call" if not t.options(t.seats[t.actor])["check"] else "check")
    assert t.act(a, "fold") is not None and t.options(a) is None, "движок: чужой ход не проходит"
    error, _ = server.handle(conn, {"type": "act", "action": "fold"})
    assert error == "Take a seat first." and conn.player is None and a.connections == 0
    assert t.running and t.actor == c.seat and not c.folded, "ход Carol на месте"


async def mtt_inputs():
    """Плохие числа от хозяина: NaN/бесконечность во времени старта, огромные стеки, блайнды и очки."""
    import tournament
    assert tournament.validate_config({"stack": float("inf")})[1]
    assert tournament.validate_config({"stack": 1e400})[1]
    assert tournament.validate_config({"levels": [{"sb": 1, "bb": 10 ** 12, "ante": 0}]})[1]
    assert tournament.validate_config({"points": [10 ** 20]})[1]
    server.MTTS.clear()
    async with TestClient(TestServer(server.make_app())) as c:
        for bad in ("NaN", "Infinity", 1e300, 1.0):
            body = '{"action": "create", "name": "x", "config": {}, "starts_at": %s}' % bad
            r = await c.post("/api/mtt/admin", data=body, headers={**OWNER, "Content-Type": "application/json"})
            assert r.status == 400, (bad, r.status)
    server.MTTS.clear()


def seats_from_config():
    """Число мест берётся из конфига: heads-up — 2, остальные — 7. Старые номера столов 1/2/3 на месте."""
    seats = {t.name: len(t.seats) for t in server.TABLES.values()}
    assert len(seats) == 21 and seats["Hold'em Heads-up"] == 2 and seats["Bomb Pot #2"] == 7, seats
    # ставки: 100/200 и 200/400; VIP 500/1000 и 1000/2000; бай-ины 100/150/200 BB; VIP помечены, остальные нет
    vip = {c for c, t in server.TABLES.items() if t.vip}
    assert vip == {"15", "16", "17", "10", "21"}, vip          # VIP-кэш и AoF 500/1000, 1000/2000
    for c in ("11", "12", "13", "14", "15", "16", "17"):
        t = server.TABLES[c]
        assert t.buyins == [t.bb * 100, t.bb * 150, t.bb * 200] and t.min_buyin == t.bb * 100, (c, t.buyins)
    assert {(server.TABLES[c].sb, server.TABLES[c].bb) for c in ("11", "13", "15", "17")} == {(10, 20), (20, 40), (50, 100), (100, 200)}   # ÷10 (2026-11-29)
    assert all(server.TABLES[c].buyins == [1000, 1500, 2000] and server.TABLES[c].bb == 10 for c in "123456789")
    # All-in or Fold: те же ставки, что в кэше (Саша 2026-11-29) — везде 5 мест, стек 10 BB, вход только стек, 10 с на ход
    aof = {c: t for c, t in server.TABLES.items() if t.aof}
    assert set(aof) == {"10", "18", "19", "20", "21"}, set(aof)
    assert sorted((t.sb, t.bb) for t in aof.values()) == [(50, 100), (100, 200), (200, 400), (500, 1000), (1000, 2000)]
    assert {c: (t.bb, t.vip) for c, t in aof.items()} == {"18": (100, False), "19": (200, False), "20": (400, False),
                                                        "10": (1000, True), "21": (2000, True)}
    for t in aof.values():
        assert len(t.seats) == 5 and t.aof_stack == 10 * t.bb and t.buyins == [t.aof_stack] and t.turn_seconds == 10, t.code
        assert t.check_buyin(t.aof_stack) == (t.aof_stack, None) and t.check_buyin(t.aof_stack + t.bb)[1], t.code
        assert t.vip == (t.bb >= 1000), t.code                    # AoF 500/1000 и 1000/2000 — VIP (Саша 2026-11-29)
    assert [server.TABLES[i].name for i in ("1", "2", "3")] == ["Hold'em #1", "Omaha #1", "Bomb Pot #1"]


async def health():
    """/api/health: число сидящих — только для запроса с самого сервера, не через Cloudflare."""
    async with TestClient(TestServer(server.make_app())) as c:
        r = await c.get("/api/health")
        assert r.status == 200 and await r.json() == {"ok": True, "seated": 0}
        t = next(iter(server.TABLES.values()))
        p, error = t.add_player("health-test", "Bob", t.min_buyin, 999)
        assert p, error
        r = await c.get("/api/health")
        assert (await r.json())["seated"] == 1
        t.remove_player(p)
        for h in ({"CF-Connecting-IP": "1.2.3.4"}, {"X-Real-IP": "1.2.3.4"}, {"X-Forwarded-For": "1.2.3.4"},
                  {"Host": "alexandertarakanov.app"}):
            r = await c.get("/api/health", headers=h)
            assert r.status == 404, h


async def throws():
    """Броски предметов: только сидящий, только в другого сидящего, не чаще раза в 1,5 с; видят все за этим столом."""
    server.fails.clear()
    server.last_throws.clear()
    t, t2 = list(server.TABLES.values())[:2]
    async with TestClient(TestServer(server.make_app())) as c:
        async def next_of(ws, kind):
            for _ in range(60):
                m = await ws.receive_json(timeout=3)
                if m["type"] == kind:
                    return m
                assert m["type"] != "throw", m               # лишних бросков быть не должно
            raise AssertionError(kind)

        async def join(name, sit=True, table=t):
            r = await c.post("/api/register", json={"name": name, "password": "secret12", "invite": "Royal Flush"})
            ws = await c.ws_connect(f"/ws?t={table.code}")
            await ws.send_json({"type": "hello", "profile": (await r.json())["token"]})
            await next_of(ws, "chat_history")
            if sit:
                await ws.send_json({"type": "sit", "buyin": t.buyins[0] if t.buyins else t.min_buyin})
                await next_of(ws, "token")
            return ws

        async def refused(ws, text, **data):
            await ws.send_json({"type": "throw", **data})
            assert text in (await next_of(ws, "error"))["text"], data

        a, b = await join("ThrowA"), await join("ThrowB")
        w = await join("ThrowW", sit=False)
        other = await join("ThrowO", sit=False, table=t2)
        seat = {p.name: p.seat for p in t.players()}
        sa, sb = seat["ThrowA"], seat["ThrowB"]
        free = next(i for i, p in enumerate(t.seats) if p is None)

        async def lands(thrower, item, src, dst):                    # бросок видят все за столом, и зритель тоже
            await thrower.send_json({"type": "throw", "item": item, "seat": dst})
            for ws in (a, b, w):
                assert await next_of(ws, "throw") == {"type": "throw", "item": item, "from": src, "to": dst}

        for bad in ("x", "", None, ["clap"], {"a": 1}):
            await refused(a, "can't throw", item=bad, seat=sb)
        for bad in ("1", None, True, 1.0, -1, 99, [sb]):
            await refused(a, "can't throw", item="clap", seat=bad)
        await refused(a, "nobody", item="clap", seat=sa)             # в себя нельзя
        await refused(a, "nobody", item="clap", seat=free)           # в пустое место нельзя
        await refused(w, "Take a seat", item="clap", seat=sb)        # зритель не кидает
        await lands(a, "clap", sa, sb)                               # отказы выше паузу не включают
        await refused(a, "Slow down", item="poop", seat=sb)          # слишком часто
        await lands(b, "poop", sb, sa)                               # у другого игрока своя пауза
        server.last_throws.clear()                                   # пауза прошла — снова можно
        await lands(a, "poop", sa, sb)
        await other.send_json({"type": "chat", "text": "hi"})        # за другим столом бросков не видно
        await next_of(other, "chat")
        server.last_throws.clear()
        pa, t.seats[sa] = t.seats[sa], None                          # стол высадил, а вкладка ещё открыта
        assert server.throw(t, pa, "clap", sb) == "Take a seat first."
        t.seats[sa] = pa
        assert not server.outbox
        for ws in (a, b, w, other):
            await ws.close()


async def fair_shuffle():
    """Честная перемешка через WebSocket: двое присылают секреты, зритель и лобби — нет; раздача и доказательство."""
    import fair
    import verify_hand
    server.fails.clear()
    tables = [t for t in server.TABLES.values() if not t.players() and len(t.seats) == 7 and not t.bomb_bb]
    t = tables[-1]
    assert all(x.fair for x in server.TABLES.values())
    async with TestClient(TestServer(server.make_app())) as c:
        async def join(name, sit=True, lobby=False):
            r = await c.post("/api/register", json={"name": name, "password": "secret12", "invite": "Royal Flush"})
            ws = await c.ws_connect(f"/ws?t={t.code}")
            await ws.send_json({"type": "hello", "lobby": lobby, "profile": (await r.json())["token"]})
            await next_of(ws, "presence" if lobby else "chat_history")
            if sit:
                await ws.send_json({"type": "sit", "buyin": t.buyins[0] if t.buyins else t.min_buyin})
                await next_of(ws, "token")
            return ws

        async def next_of(ws, kind, phase=None):
            for _ in range(200):
                m = await ws.receive_json(timeout=8)
                if m["type"] == kind and phase in (None, m.get("phase")):
                    return m
            raise AssertionError(kind)

        a, b = await join("FairA"), await join("FairB")
        w, lob = await join("FairW", sit=False), await join("FairL", sit=False, lobby=True)
        seats = {p.name: p.seat for p in t.players()}
        mine = {}
        for ws, name in ((a, "FairA"), (b, "FairB"), (w, None)):
            note = await next_of(ws, "fair", "commit")
            seed = fair.H("ndp/phrase", "x", bytes(32))
            seat = seats.get(name, 0)
            value = fair.seed_hash(bytes.fromhex(note["id"]), bytes.fromhex(note["root"]), seat, seed).hex()
            if name is None:            # зритель участвовать не может
                await ws.send_json({"type": "seed_commit", "id": note["id"], "value": value})
                assert "Take a seat" in (await next_of(ws, "error"))["text"]
                continue
            mine[name] = (ws, note, seed, value)
        for ws, note, seed, value in mine.values():
            await ws.send_json({"type": "seed_commit", "id": note["id"], "value": {"bad": 1}})     # мусор ничего не ломает
            await ws.send_json({"type": "seed_commit", "id": note["id"], "value": value})
        for name, (ws, note, seed, value) in mine.items():
            m = await next_of(ws, "fair", "reveal")
            assert m["id"] == note["id"] and m["root"] == note["root"]
            assert m["hashes"][str(seats[name])] == {"hash": value, "by": "player"} and "seeds" not in m
        for ws, note, seed, value in mine.values():
            await ws.send_json({"type": "seed_reveal", "id": note["id"], "value": seed.hex()})
        for ws in (a, b, w):
            m = await next_of(ws, "fair", "ready")
            assert set(m["seeds"]) == {str(s) for s in seats.values()}
        for _ in range(60):
            if t.running:
                break
            await asyncio.sleep(.1)
        assert t.running and t.shuffle_played.fingerprint() == m["fp"]
        assert set(t.shuffle_played.by.values()) == {"player"}
        await a.send_json({"type": "leave"})                     # раздача кончилась: доказательство — каждому своё
        await next_of(a, "token")
        assert not t.running
        for ws, sees in ((b, t.hole_count), (w, 0)):
            await ws.send_json({"type": "history_hand", "no": t.hand_no})
            proof = (await next_of(ws, "history_hand"))["hand"]["proof"]
            assert len(proof["open"]) == sees, (sees, proof["open"], proof["seen"])
            assert not any(ok is False for _, ok, _ in verify_hand.verify(proof))
        await lob.send_json({"type": "seed_commit", "id": note["id"], "value": value})             # из лобби — мимо
        for ws in (a, b, w, lob):
            await ws.close()


def hand_log():
    """Статистика игроков: каждая раздача (кэш и турнир) в базе, флажки игроков, показ карт после раздачи;
    ключа места (token) и перемешки (fair) в базе нет нигде."""
    import json, random, zlib
    import engine
    import test_mtt
    from tournament import Director, default_config
    db = server.profiles.db
    server.MTTS.clear()
    for t in server.TABLES.values():
        for p in t.players():
            t.remove_player(p)
    A = server.TABLES["4"]
    fair_was = A.fair
    A.fair = False
    pids = []
    for n in ("LogAnn", "LogBob", "LogCat"):
        prof = server.profiles.by_name(n)
        if prof is None:
            asyncio.run(server.profiles.register(n, "secret12", None, owner=True))
            prof = server.profiles.by_name(n)
        pids.append(prof["id"])
    ps = [A.add_player(f"secret-token-{i}-xyzzy", n, A.buyins[0] if A.buyins else A.min_buyin, pid)[0]
          for i, (n, pid) in enumerate(zip(("LogAnn", "LogBob", "LogCat"), pids))]
    for p in ps:
        p.connections = p.table_conns = 1
    before = db.execute("SELECT COUNT(*) FROM hands").fetchone()[0]
    A.running = False
    assert A.start_hand()
    while A.running:                                    # все проверяют / уравнивают до вскрытия
        if A.runout or A.street_end_at is not None:
            A.next_street_at = A.street_end_at = 0
            A.tick()
            continue
        p = A.seats[A.actor]
        o = A.options(p)
        assert A.act(p, "check" if o["check"] else "call") is None
    row = db.execute("SELECT * FROM hands ORDER BY id DESC LIMIT 1").fetchone()
    assert db.execute("SELECT COUNT(*) FROM hands").fetchone()[0] == before + 1
    assert row["kind"] == "cash" and row["tbl"] == A.code and row["dealt"] == 3 and row["tid"] is None and row["test"] == 0
    hp = db.execute("SELECT * FROM hand_players WHERE hand_id = ?", (row["id"],)).fetchall()
    assert sorted(r["pid"] for r in hp) == sorted(pids)
    assert all(r["saw_flop"] == 1 and r["wtsd"] == 1 for r in hp), [dict(r) for r in hp]
    assert sum(r["wsd"] for r in hp) >= 1 and sum(r["net"] for r in hp) == 0
    raw = server.profiles.hand_load(row["id"])
    assert all("token" not in pl for pl in raw["players"]) and "fair" not in raw and "hole" not in raw
    assert {int(k): v for k, v in raw["shown"].items()} == {p.seat: p.cards for p in ps}, "открытые на вскрытии — есть"
    assert all(e.get("a") for e in raw["events"] if e["k"] == "act")
    # показал карты кнопкой уже после раздачи (тот, кто их не открывал) — в базе тоже
    A2 = server.TABLES["1"]
    A2.fair = False
    for p in A2.players():
        A2.remove_player(p)
    qa, _ = A2.add_player("secret-token-q-xyzzy", "LogAnn", A2.buyins[0] if A2.buyins else A2.min_buyin, pids[0])
    qb, _ = A2.add_player("secret-token-r-xyzzy", "LogBob", A2.buyins[0] if A2.buyins else A2.min_buyin, pids[1])
    for p in (qa, qb):
        p.connections = p.table_conns = 1
    A2.running = False
    assert A2.start_hand()
    folder = A2.seats[A2.actor]
    assert A2.act(folder, "fold") is None and not A2.running
    hid = A2.logged[1]
    r = db.execute("SELECT sd_shown FROM hand_players WHERE hand_id = ? AND pid = ?", (hid, folder.pid)).fetchone()
    assert r["sd_shown"] == 0
    # сброшенные карты (и непоказанные карты того, кто забрал банк) в базе не существуют
    text = zlib.decompress(db.execute("SELECT raw FROM hands WHERE id = ?", (hid,)).fetchone()["raw"]).decode()
    raw2 = json.loads(text)
    assert "hole" not in raw2 and not raw2["shown"], raw2["shown"]
    assert all(f'"{c}"' not in text for q in (qa, qb) for c in q.cards), "непоказанные карты в базе"
    assert A2.show(folder, 0) is None
    r = db.execute("SELECT sd_shown FROM hand_players WHERE hand_id = ? AND pid = ?", (hid, folder.pid)).fetchone()
    shown = server.profiles.hand_load(hid)["shown"][str(folder.seat)]
    assert r["sd_shown"] == 1 and shown == [folder.cards[0], "back"], shown      # показал одну карту — есть только она
    assert server.profiles.hand_shown(hid, A2.history[-1], folder.seat) is False   # не поменялось — без записи
    # All-in or Fold: раздача пишется с kind=aof; итоги и Diddy points идут в общую статистику, как у кэша
    F = server.TABLES["10"]
    F.fair = False
    for p in F.players():
        F.remove_player(p)
    fa, _ = F.add_player("secret-token-s-xyzzy", "LogAnn", F.buyins[0], pids[0])
    fb, _ = F.add_player("secret-token-t-xyzzy", "LogBob", F.buyins[0], pids[1])
    for p in (fa, fb):
        p.connections = p.table_conns = 1
    hands_was = {pid: server.profiles.db.execute("SELECT hands FROM stats WHERE pid = ?", (pid,)).fetchone()[0] for pid in pids[:2]}
    F.running = False
    assert F.start_hand()
    assert F.act(F.seats[F.actor], "call") and F.act(F.seats[F.actor], "allin") is None     # Call — отказ; All-in — да
    assert F.act(F.seats[F.actor], "fold") is None and not F.running
    row = db.execute("SELECT * FROM hands ORDER BY id DESC LIMIT 1").fetchone()
    assert row["kind"] == "aof" and row["tbl"] == "10" and row["seats"] == 5, dict(row)
    assert {r["kind"] for r in db.execute("SELECT kind FROM hand_players WHERE hand_id = ?", (row["id"],))} == {"aof"}
    for pid in pids[:2]:
        assert server.profiles.db.execute("SELECT hands FROM stats WHERE pid = ?", (pid,)).fetchone()[0] == hands_was[pid] + 1
    for p in F.players():
        F.remove_player(p)
    F.fair = True                                       # как было: у кэш-столов честная перемешка
    # турнир: раздачи пишутся с kind=mtt, номером турнира и «пробный»; у ботов строк игроков нет
    d = Director(77, "Log MTT", default_config(stack=500, seats=4, level_seconds=30, test=True), rnd=random.Random(5), bot_delay=(0, 0))
    d.register(pids[2], "LogCat")
    d.add_bots(5)
    d.start(0.0)
    human = d.find(pid=pids[2]).player
    human.bot = True                                    # пусть за него ходит директор, как за бота
    server.MTTS[d.tid] = d
    # второй турнир в то же время (их может быть несколько): у его раздач свой номер турнира
    d2 = Director(78, "Log MTT 2", default_config(stack=500, seats=4, level_seconds=30, test=True), rnd=random.Random(6), bot_delay=(0, 0))
    d2.add_bots(6)
    d2.start(0.0)
    server.MTTS[d2.tid] = d2
    assert {t.tid for t in d.tables.values()} == {77} and {t.tid for t in d2.tables.values()} == {78}
    for dd in (d, d2):
        for t in dd.tables.values():
            t.on_hand_log, t.on_show_log = server.log_hand, server.log_shown
    hook = lambda dd, now: [setattr(t, "on_hand_log", server.log_hand) for t in dd.tables.values()]
    test_mtt.run(d2, random.Random(6), on_tick=hook)
    test_mtt.run(d, random.Random(5), on_tick=hook)
    mh = db.execute("SELECT * FROM hands WHERE kind = 'mtt' AND tid = 77").fetchall()
    assert mh and all(r["test"] == 1 for r in mh), len(mh)
    mh2 = db.execute("SELECT tid, tbl FROM hands WHERE kind = 'mtt' AND tid IN (77, 78)").fetchall()
    assert any(r["tid"] == 78 for r in mh2)
    assert all(r["tbl"].startswith(f"m{r['tid']}-") for r in mh2), "раздача записана своему турниру"
    hpm = db.execute("SELECT DISTINCT pid FROM hand_players WHERE hand_id IN (SELECT id FROM hands WHERE tid = 77)").fetchall()
    assert [r["pid"] for r in hpm] == [pids[2]], [r["pid"] for r in hpm]         # боты без строк
    server.MTTS.clear()
    # ключи мест нигде в базе: ни в таблицах, ни в сжатых раздачах
    for (name,) in db.execute("SELECT name FROM sqlite_master WHERE type = 'table'").fetchall():
        for rr in db.execute(f"SELECT * FROM {name}").fetchall():
            for v in rr:
                text = zlib.decompress(v).decode() if name == "hands" and isinstance(v, bytes) else str(v)
                assert "xyzzy" not in text, (name, text[:200])
    for t in (A, A2):
        for p in t.players():
            t.remove_player(p)
    A.fair = fair_was
    A2.fair = True
    print(f"раздачи в базе: кэш и турнир ({len(mh)} раздач MTT), флажки, показ после раздачи, без ключей мест: OK")


def mtt_many_core():
    """Несколько турниров в памяти сервера: каждый стол находит своего директора, слоты считаются по всем
    открытым турнирам, «Signed up» — по каждому турниру в регистрации; закончившийся слот не занимает."""
    import random
    from tournament import Director, default_config
    server.MTTS.clear()
    ds = []
    for tid in (501, 502, 503):
        d = Director(tid, f"Many {tid}", default_config(stack=500, seats=4, test=True), rnd=random.Random(tid), bot_delay=(0, 0))
        assert d.register(4242, "Multi") is None
        d.add_bots(5)
        server.MTTS[tid] = d
        ds.append(d)
    a, b, c = ds
    assert server.slots(4242) == 3, "каждый открытый турнир — свой слот"
    assert [r["name"] for r in server.my_tables(4242) if r.get("registered")] == ["Many 501", "Many 502", "Many 503"]
    a.start(0.0)
    b.start(0.0)
    assert server.featured_mtt() is a and server.mtt_live()
    for d in (a, b):
        for code, t in d.tables.items():
            assert server.director_of(t) is d and server.find_table(code) is t
    assert not set(a.tables) & set(b.tables)
    assert len(server.all_tables(active_only=True)) == len(server.TABLES) + len(a.tables) + len(b.tables)
    assert server.slots(4242) == 3 and [r["name"] for r in server.my_tables(4242) if r.get("registered")] == ["Many 503"]
    mine = [r for r in server.my_tables(4242) if r["code"]]
    assert {r["code"].split("-")[0] for r in mine} == {"m501", "m502"}, "места в двух идущих турнирах"
    # табло стола — своего турнира
    t2 = next(iter(b.tables.values()))
    assert server.tournament.table_banner(server.director_of(t2), t2, 4242, 1.0)["name"] == "Many 502"
    c.cancel(1.0)
    assert server.slots(4242) == 2, "отменённый турнир слот не держит"
    assert server.director_of(server.engine.Table("x", small_blind=1, big_blind=2, min_buyin=0, max_buyin=100)) is None
    server.MTTS.clear()
    assert server.featured_mtt() is None and not server.mtt_live()
    print("несколько турниров в памяти: столы, слоты, «Signed up», табло — каждый у своего турнира: OK")


def mtt_restart_many():
    """Перезапуск сервера, когда открыто несколько турниров: из базы поднимаются все (регистрация — как была,
    идущие — на паузе со своими фишками и автопродолжением), законченный — нет; снимок прежнего формата читается."""
    import random
    from tournament import Director, default_config
    P = server.profiles
    server.MTTS.clear()
    made = {}
    for name, n in (("Reg", 0), ("Run A", 6), ("Run B", 9), ("Done", 3)):
        cfg = default_config(stack=700, seats=4, level_seconds=30, test=True)
        tid = P.mtt_create(name, cfg, test=True)
        d = Director(tid, name, cfg, rnd=random.Random(tid), save=server.mtt_save, bot_delay=(0, 0))
        d.register(5151, "Twice")
        if n:
            d.add_bots(n)
            d.start(time.time())
            for _ in range(40):
                d.tick(time.time())
                for t in d.tables.values():
                    t.tick()
        if name == "Done":
            d.cancel(time.time())
        d.maybe_save(time.time(), force=True)
        made[name] = (tid, d.chips_in_play())
    assert [r["id"] for r in P.mtt_active_all()] == [made[k][0] for k in ("Reg", "Run A", "Run B")]
    server.MTTS.clear()
    server.mtt_load()
    assert sorted(server.MTTS) == sorted(made[k][0] for k in ("Reg", "Run A", "Run B")), "подняты все открытые"
    assert server.MTTS[made["Reg"][0]].status == "registration" and server.MTTS[made["Reg"][0]].find(pid=5151)
    for k in ("Run A", "Run B"):
        d = server.MTTS[made[k][0]]
        assert d.status == "paused" and d.auto_resume_at and d.error is None
        assert d.chips_in_play() == d.chips_total() == made[k][1], "фишки после перезапуска"
        assert all(t.tid == d.tid for t in d.tables.values())
    assert server.slots(5151) == 3
    for d in server.MTTS.values():
        d.cancel(time.time())
        d.maybe_save(time.time(), force=True)
    server.MTTS.clear()
    print("перезапуск с несколькими турнирами: подняты все открытые, идущие на паузе, фишки сходятся: OK")


def mtt_diddy():
    """Diddy points из турнира: bad beat в турнирной раздаче добавляет только Diddy-столбцы (не раздачи, победы,
    фишки); пробный турнир и боты — ничего; игрок только с турнирными очками есть в рейтинге."""
    import types
    import engine
    asyncio.run(server.profiles.register("MttDiddy", "secret12", None, owner=True))
    pid = server.profiles.by_name("MttDiddy")["id"]
    st = lambda: server.profiles.db.execute("SELECT hands, wins, profit, best_pot, diddy, badbeats, sickest FROM stats WHERE pid = ?", (pid,)).fetchone()
    t = engine.Table("m99-1", small_blind=50, big_blind=100, min_buyin=0, max_buyin=10 ** 9, mtt=True)
    hand = {"no": 1, "bb": 100, "pot": 2000, "players": [{"seat": 0, "pid": pid, "pos": "BTN", "stack": 1000, "end": 2000},
                                                       {"seat": 1, "pid": None, "pos": "BB", "stack": 1000, "end": 0}],
            "events": [], "board": [], "winners": [0], "badbeats": [{"seat": 1, "equity": 80, "by": {0: 1}}]}
    t.tid = 99
    was = dict(server.MTTS)
    try:
        server.MTTS[99] = types.SimpleNamespace(tid=99, cfg={"test": True})
        server.log_hand(t, dict(hand))
        assert tuple(st()) == (0, 0, 0, 0, 0, 0, 0), tuple(st())                 # пробный турнир — ничего
        server.MTTS[99] = types.SimpleNamespace(tid=99, cfg={"test": False})
        server.log_hand(t, dict(hand))
        r = st()
        assert (r["hands"], r["wins"], r["profit"], r["best_pot"]) == (0, 0, 0, 0), tuple(r)   # фишки турнира — не в кэш
        assert r["diddy"] == server.profiles.diddy_points(80) and r["badbeats"] == 1 and r["sickest"] == 80
        lb = server.profiles.leaderboard()
        assert any(x["id"] == pid and x["diddy"] > 0 for x in lb), "игрок только с турнирными Diddy points — в рейтинге"
    finally:
        server.MTTS.clear()
        server.MTTS.update(was)
    print("Diddy points из турниров: только bad beat'ы, пробные и боты не считаются, рейтинг видит турнирных: OK")


async def stats_api():
    """Окно статистики: цифры из флажков (только кэш или только турнир, без пробных и бомб-потов), в ответе нет
    раздач и карт; заметки видит только автор (длина, цвет, удаление вместе с аккаунтом)."""
    import time as _t
    P = server.profiles
    async with TestClient(TestServer(server.make_app())) as c:
        toks, pids = {}, {}
        for n in ("StatAnn", "StatBob"):
            r = await c.post("/api/register", json={"name": n, "password": "secret12", "invite": "Royal Flush"})
            toks[n] = (await r.json())["token"]
            pids[n] = P.by_name(n)["id"]
        ann = pids["StatAnn"]

        def hand(kind, test=0, bomb=0, **fl):
            meta = {"t": _t.time(), "kind": kind, "tid": 5 if kind == "mtt" else None, "test": test, "tbl": "x", "no": 1, "game": "nlhe",
                    "seats": 7, "dealt": 2, "bomb": bomb, "boards": 1, "bb": 100}
            h = {"no": 1, "players": [{"seat": 0, "pid": ann, "pos": "BTN"}], "net": {0: 0}, "events": [], "board": [], "shown": {}}
            P.hand_save(meta, h, {0: {k: 1 for k in fl}}, 1)
        for vp in (1, 1, 0):                              # кэш: 3 раздачи, VPIP 2 из 3
            hand("cash", **({"pf_opp": 1, "vpip": 1} if vp else {"pf_opp": 1}))
        hand("cash", bomb=1, pf_opp=1, vpip=1, saw_flop=1, wtsd=1)          # бомб-пот — не считается
        hand("mtt", pf_opp=1, pfr=1, vpip=1, saw_flop=1, wtsd=1, wsd=1)     # турнир
        hand("mtt", test=1, pf_opp=1, vpip=1)                               # пробный турнир — не считается
        H = {"X-Profile": toks["StatBob"]}
        r = await c.get(f"/api/player/{ann}/stats?kind=cash", headers=H)
        d = await r.json()
        assert r.status == 200 and d["hands"] == 3 and d["stats"]["vpip"] == [2, 3] and d["stats"]["wtsd"] == [0, 0], d
        assert set(d) == {"id", "name", "avatar", "kind", "period", "since", "hands", "stats", "casino", "rush", "slot"}, set(d)   # ни раздач, ни карт
        assert d["casino"] is None or set(d["casino"]) == {"rounds", "wagered", "net"}       # казино: только итог за всё время
        r = await c.get(f"/api/player/{ann}/stats?kind=mtt&period=7d", headers=H)
        d = await r.json()
        assert d["hands"] == 1 and d["stats"]["pfr"] == [1, 1] and d["stats"]["wsd"] == [1, 1], d
        assert (await c.get(f"/api/player/{ann}/stats?kind=cash")).status == 401
        assert (await c.get(f"/api/player/{ann}/stats?kind=poker", headers=H)).status == 400
        assert (await c.get("/api/player/999999/stats?kind=cash", headers=H)).status == 404
        # заметки: только автор видит и меняет; длина, цвет; о себе нельзя
        A = {"X-Profile": toks["StatAnn"], "Content-Type": "application/json"}
        B = {"X-Profile": toks["StatBob"], "Content-Type": "application/json"}
        bob = pids["StatBob"]
        r = await c.post(f"/api/notes/{bob}", json={"color": "#e0283a", "text": "bluffs rivers"}, headers=A)
        assert r.status == 200 and (await r.json())["notes"][str(bob)] == {"color": "#e0283a", "text": "bluffs rivers"}
        assert (await (await c.get("/api/notes", headers=B)).json())["notes"] == {}, "чужие заметки не видны"
        assert (await c.post(f"/api/notes/{bob}", json={"text": "x" * 251}, headers=A)).status == 400
        assert (await c.post(f"/api/notes/{bob}", json={"color": "red", "text": "x"}, headers=A)).status == 400
        assert (await c.post(f"/api/notes/{ann}", json={"text": "me"}, headers=A)).status == 400
        assert (await c.post(f"/api/notes/{bob}", json={"text": "x"})).status == 401
        r = await c.post(f"/api/notes/{bob}", json={"color": "", "text": "  "}, headers=A)       # пусто — удалить
        assert (await r.json())["notes"] == {}
        await c.post(f"/api/notes/{ann}", json={"color": "#3ee08a", "text": "nit"}, headers=B)
        assert P.notes_of(bob) == {ann: {"color": "#3ee08a", "text": "nit"}}
        P.delete_profile(ann)                                                # удалили аккаунт — и заметки о нём
        assert P.notes_of(bob) == {} and not P.db.execute("SELECT 1 FROM hand_players WHERE pid = ?", (ann,)).fetchone()
    # место за столом знает pid (для клика), у бота — None
    t = server.engine.Table("pidt", small_blind=5, big_blind=10, min_buyin=10, max_buyin=1000)
    a, _ = t.add_player("k1", "PidA", 100, pid=7)
    b, _ = t.add_player("k2", "PidBot", 100)
    v = t.view(a)
    assert [x["pid"] for x in v["seats"] if x] == [7, None]
    print("окно статистики: цифры кэш/турнир, без раздач и карт; заметки только автору: OK")


def names_look_alike():
    """Новые ники: не смесь алфавитов, не служебные слова, не двойник чужого ника. Старые ники не трогаем."""
    async def go():
        prof, _, err = await server.profiles.register("LookAnn", "secret12", "Royal Flush")
        assert not err, err
        for bad in ("\uff33\uff41\uff4e\uff59\uff41", "\u1d00\u1d05\u1d0d\u026a\u0274", "\u0391\u039d\u039d", "L\u043e\u043ekAnn", "L.o.o.k.Ann", "Owner", "Admin7", "TheOwner", "NoDiddyKing", "M0derator"):
            _, _, err = await server.profiles.register(bad, "secret12", "Royal Flush")
            assert err, bad
        for good in ("Badminton", "Ваня", "LookAnna"):
            _, _, err = await server.profiles.register(good, "secret12", "Royal Flush")
            assert not err, (good, err)
        assert server.profiles.rename(prof["id"], "Admin") is not None
        assert server.profiles.rename(prof["id"], "lookann") is None      # свой ник другими буквами регистра — можно
    asyncio.run(go())
    print("ники: смесь алфавитов, служебные слова и двойники отклоняются: OK")


def wallet_store():
    """Баланс Đ в базе: старт, Collect раз в период (два подряд — один), в минус нельзя, журнал = остаток,
    движение + снимок стола — одной транзакцией (минус в одном движении — не записано ничего)."""
    P = server.profiles
    P.wallet_setup(start=1_000_000, claim=500_000, hours=1)
    pids = []
    for n in ("WalA", "WalB"):
        P.db.execute("INSERT INTO profiles (name, name_key, password, created) VALUES (?, ?, 'x', ?)", (n, n.casefold(), time.time()))
        pids.append(P.by_name(n)["id"])
    P.db.commit()
    a, b = pids
    assert P.wallet_get(a)["balance"] == 1_000_000 and P.wallet_get(a)["balance"] == 1_000_000, "старт выдаётся один раз"
    # окна Collect — по часам на часах (UTC): 19:00–20:00, 20:00–21:00 … В каждом окне — один сбор
    h19 = (int(time.time()) // 3600) * 3600 + 3600 * 5           # какое-то «19:00» в будущем (начало часа)
    bal, e = P.wallet_claim(a, h19 + 10 * 60)                    # 19:10
    assert e is None and bal == 1_500_000
    bal, e = P.wallet_claim(a, h19 + 10 * 60 + 1)
    assert e == "too early" and bal == 1_500_000, "два сбора подряд — только один"
    bal, e = P.wallet_claim(a, h19 + 59 * 60)                    # 19:59 — тот же час
    assert e == "too early", "два сбора в одном часе — только один"
    assert P.wallet_claim_left(P.wallet_get(a)["last_claim"], h19 + 59 * 60) == 60, "отсчёт — до начала следующего часа"
    assert P.wallet_claim_left(P.wallet_get(a)["last_claim"], h19 + 3600) == 0
    bal, e = P.wallet_claim(a, h19 + 3600)                       # 20:00 — новый час
    assert e is None and bal == 2_000_000
    h21 = h19 + 2 * 3600
    assert P.wallet_claim(a, h21 + 3599)[1] is None and P.wallet_claim(a, h21 + 3600)[1] is None, "21:59:59 и 22:00 — оба"
    bal, e = P.wallet_claim(a, h21 + 3600 * 5)
    assert e is None and bal == 3_500_000, "пропущенные часы не копятся: +500k, а не +1.5M"
    assert P.wallet_owner("set", "test", a, 2_000_000) is None     # дальше проверки — от 2 000 000
    try:
        P.wallet_commit([(a, -2_000_001, "buyin", "1")])
        raise AssertionError("в минус нельзя")
    except P.WalletShort:
        pass
    try:                                        # CHECK в самой базе тоже держит
        P.db.execute("UPDATE wallet SET balance = -1 WHERE pid = ?", (a,))
        raise AssertionError("CHECK balance >= 0")
    except P.sqlite3.IntegrityError:
        P.db.rollback()
    # одна транзакция: первое движение возможно, второе нет — не записано ни одно, и снимок тоже
    before = P.cash_load()
    try:
        P.wallet_commit([(a, -10_000, "buyin", "1"), (b, -5_000_000, "buyin", "1")],
                        states=[{"code": "zz-test", "players": []}])
        raise AssertionError("WalletShort")
    except P.WalletShort:
        pass
    assert P.wallet_get(a)["balance"] == 2_000_000 and P.cash_load() == before, "откат целиком"
    after = P.wallet_commit([(a, -10_000, "buyin", "1"), (a, 3_000, "cashout", "1")])
    assert after[a] == 1_993_000
    audit = P.wallet_audit()
    assert audit["journal_ok"] and audit["drift"] == -7_000, audit   # 7 000 «за столом» — нужно передать at_tables
    assert P.wallet_audit(at_tables=7_000)["drift"] == 0
    # хозяин: выдать / поставить / сброс — всё в журнале с ref
    assert P.wallet_owner("grant", "sanya", a, 0) and P.wallet_owner("grant", "sanya", 999999, 5) == "No such player."
    assert P.wallet_owner("grant", "sanya", b, 250) is None and P.wallet_get(b)["balance"] == 1_000_250
    assert P.wallet_owner("set", "sanya", b, 42) is None and P.wallet_get(b)["balance"] == 42
    assert P.wallet_owner("set", "sanya", b, -1)
    log = P.wallet_moves(b)
    assert [m["reason"] for m in log[:3]] == ["owner_set", "owner_grant", "start"] and log[0]["ref"] == "sanya"
    assert log[0]["balance_after"] == 42
    assert P.wallet_richest()[0]["id"] == a or P.wallet_richest()[0]["balance"] >= 1_993_000
    assert P.wallet_owner("reset", "sanya") is None
    assert P.wallet_get(a)["balance"] == 1_000_000 and P.wallet_get(b)["balance"] == 1_000_000
    assert P.wallet_claim(a)[1] is None, "после сброса Collect снова доступен"
    assert P.wallet_audit(at_tables=0)["journal_ok"]
    P.delete_profile(b)
    assert P.wallet_audit()["journal_ok"] and P.db.execute("SELECT COUNT(*) FROM chip_moves WHERE pid = ?", (b,)).fetchone()[0] > 0
    P.delete_profile(a)
    assert P.wallet_audit()["drift"] == -7_000, P.wallet_audit()    # те 7 000 так и «за столом» по журналу
    print("баланс Đ: старт, Collect раз в час, без минуса, одна транзакция со снимком, журнал сходится: OK")


async def wallet_api():
    """Баланс Đ в лобби и Collect через сайт: выключен — его нет; включён — два Collect сразу (двойной клик,
    две вкладки) дают только один; вкладка получает {"type": "wallet"}."""
    server.fails.clear()
    async with TestClient(TestServer(server.make_app())) as c:
        r = await c.post("/api/register", json={"name": "WalApi", "password": "secret12", "invite": "Royal Flush"})
        tok = (await r.json())["token"]
        H = {"X-Profile": tok}
        server.WALLET_ON = False
        lob = await (await c.get("/api/lobby", headers=H)).json()
        assert lob["wallet"] is None and lob["richest"] is None, "выключатель off — баланса нет"
        assert (await c.post("/api/wallet/claim", json={}, headers=H)).status == 404
        server.WALLET_ON = True
        try:
            lob = await (await c.get("/api/lobby", headers=H)).json()
            w = lob["wallet"]
            assert w["balance"] == 1_000_000 and w["left"] == 0 and w["claim"] == 500_000 and w["period"] == 3600, w
            assert any(x["name"] == "WalApi" for x in lob["richest"])
            assert (await c.post("/api/wallet/claim", data="{}", headers=H)).status == 400, "только JSON (чужие сайты)"
            assert (await c.post("/api/wallet/claim", json={})).status == 401
            ws = await c.ws_connect("/ws")
            await ws.send_json({"type": "hello", "lobby": True, "profile": tok})
            for _ in range(10):
                m = await ws.receive_json(timeout=3)
                if m.get("type") == "wallet":
                    break
            assert m["type"] == "wallet" and m["wallet"]["balance"] == 1_000_000
            rs = await asyncio.gather(*[c.post("/api/wallet/claim", json={}, headers=H) for _ in range(5)])
            codes = sorted(x.status for x in rs)
            assert codes == [200, 409, 409, 409, 409], codes
            ok = next(x for x in rs if x.status == 200)
            w = (await ok.json())["wallet"]
            nxt = (int(time.time()) // 3600 + 1) * 3600                  # отсчёт — до начала следующего часа (UTC)
            assert w["balance"] == 1_500_000 and abs(w["left"] - (nxt - time.time())) <= 3, w
            late = await next(x for x in rs if x.status == 409).json()
            assert "Too early" in late["error"] and late["wallet"]["balance"] == 1_500_000
            lob = await (await c.get("/api/lobby", headers=H)).json()
            assert lob["wallet"]["balance"] == 1_500_000
            await ws.close()
        finally:
            server.WALLET_ON = False
    print("баланс Đ в лобби: выключатель, Collect один раз из пяти одновременных, сообщение вкладке: OK")


def wallet_paid_at_tables():
    """Сколько фишек игроков с баланса сейчас за кэш-столами (стек + вложенное в раздачу)."""
    return sum(p.stack + p.total for t in server.TABLES.values() for p in t.players() if p.paid)


def wallet_ok(where):
    server.save_cash(force=True)
    a = server.profiles.wallet_audit(at_tables=wallet_paid_at_tables())
    assert a["journal_ok"] and a["drift"] == 0, (where, a)


async def wallet_tables():
    """Баланс Đ за столами: вход и докупка списываются, встал — вернулось; не хватает — не сесть; долив AoF — с баланса
    (нечем — sit out); перезапуск посреди раздачи, старый снимок, стол убран из настроек — фишки не пропали и не задвоились."""
    P = server.profiles
    server.fails.clear()
    server.MTTS.clear()
    for t in server.TABLES.values():
        for p in t.players():
            t.remove_player(p)
        t.cashouts.clear()
    server.save_cash(force=True)
    C = server.TABLES["4"]                    # кэш, бай-ин из списка
    A = server.TABLES["10"]                   # All-in or Fold 500/1000, стек 10 000
    fair = (C.fair, A.fair)
    C.fair = A.fair = False
    server.WALLET_ON = True
    base = P.wallet_audit()["drift"]          # прошлые проверки оставили «за столами» по журналу — считаем от этого
    def ok(where):
        server.save_cash(force=True)
        a = P.wallet_audit(at_tables=wallet_paid_at_tables())
        assert a["journal_ok"] and a["drift"] == base, (where, a, base)
    try:
        async with TestClient(TestServer(server.make_app())) as c:
            async def account(n):
                r = await c.post("/api/register", json={"name": n, "password": "secret12", "invite": "Royal Flush"})
                return (await r.json())["token"]
            async def until(ws, test, tries=40):
                for _ in range(tries):
                    m = await ws.receive_json(timeout=3)
                    if test(m):
                        return m
                raise AssertionError("не дождались")
            toks = {n: await account(n) for n in ("WtAnn", "WtBob", "WtCid")}
            pid = {n: P.by_name(n)["id"] for n in toks}
            buy = C.buyins[0]
            socks = {}
            for n in ("WtAnn", "WtBob"):
                ws = await c.ws_connect(f"/ws?t={C.code}")
                await ws.send_json({"type": "hello", "profile": toks[n]})
                await ws.send_json({"type": "sit", "buyin": buy})
                await until(ws, lambda m: m.get("type") == "token" and m["token"])
                m = await until(ws, lambda m: m.get("type") == "wallet" and m["wallet"]["balance"] == 1_000_000 - buy)
                socks[n] = ws
            assert all(p.paid for p in C.players()) and len(C.players()) == 2
            assert P.wallet_get(pid["WtAnn"])["balance"] == 1_000_000 - buy
            assert P.wallet_moves(pid["WtAnn"])[0]["reason"] == "buyin" and P.wallet_moves(pid["WtAnn"])[0]["ref"] == C.code
            snap = next(st for st, _ in P.cash_load() if st["code"] == C.code)
            assert {ps["name"] for ps in snap["players"] if ps["paid"]} == {"WtAnn", "WtBob"}, "снимок записан вместе со списанием"
            ok("сели")
            # не хватает: сесть нельзя, баланс и стол не изменились
            assert P.wallet_owner("set", "test", pid["WtCid"], buy - 1) is None
            ws = await c.ws_connect(f"/ws?t={C.code}")
            await ws.send_json({"type": "hello", "profile": toks["WtCid"]})
            await ws.send_json({"type": "sit", "buyin": buy})
            m = await until(ws, lambda m: m.get("type") == "error")
            assert "Not enough balance" in m["text"] and len(C.players()) == 2
            assert P.wallet_get(pid["WtCid"])["balance"] == buy - 1
            await ws.close()
            # сумма не из списка — отказ до баланса (как раньше)
            # докупка: проиграл всё — докупка с баланса
            bob = next(p for p in C.players() if p.name == "WtBob")
            ann = next(p for p in C.players() if p.name == "WtAnn")
            ann.stack += bob.stack
            bob.stack = 0
            await socks["WtBob"].send_json({"type": "rebuy", "amount": buy})
            await until(socks["WtBob"], lambda m: m.get("type") == "wallet" and m["wallet"]["balance"] == 1_000_000 - 2 * buy)
            assert bob.stack == buy and P.wallet_moves(pid["WtBob"])[0]["reason"] == "rebuy"
            ok("докупка")
            # встал — стек вернулся на баланс, вкладке — «back»
            back = ann.stack
            await socks["WtAnn"].send_json({"type": "leave"})
            m = await until(socks["WtAnn"], lambda m: m.get("type") == "wallet" and m.get("back"))
            assert m["back"] == back and m["wallet"]["balance"] == 1_000_000 - buy + back
            assert P.wallet_moves(pid["WtAnn"])[0]["reason"] == "cashout"
            ok("встал")
            # долив AoF: с баланса; на балансе мало — sit out
            for n in ("WtAnn", "WtCid"):
                if n == "WtCid":
                    P.wallet_owner("set", "test", pid[n], 25_000)
                ws = await c.ws_connect(f"/ws?t={A.code}")
                await ws.send_json({"type": "hello", "profile": toks[n]})
                await ws.send_json({"type": "sit", "buyin": A.aof_stack})
                await until(ws, lambda m: m.get("type") == "token" and m["token"])
                socks["aof" + n] = ws
            aa = next(p for p in A.players() if p.name == "WtAnn")
            cc = next(p for p in A.players() if p.name == "WtCid")
            assert P.wallet_get(pid["WtCid"])["balance"] == 15_000
            aa.stack, cc.stack = 3_000, 17_000
            A.auto_topup()
            assert aa.stack == A.aof_stack and A.wallet_debits == [(pid["WtAnn"], -7_000, "topup", A.code)]
            ok("долив")
            assert P.wallet_moves(pid["WtAnn"])[0]["reason"] == "topup"
            P.wallet_owner("set", "test", pid["WtAnn"], 6_999)
            cc.stack += aa.stack - 3_000              # проиграла 7 000 соседу (фишки не берём из воздуха)
            aa.stack = 3_000
            A.auto_topup()
            assert aa.stack == 3_000 and aa.away and not A.wallet_debits, "долить нечем — sit out, без долива"
            ok("нечем долить")
            # «перезапуск» посреди раздачи AoF: в базе — стек + вложенное; кошельки не тронуты; потом все встают
            aa.away = False
            P.wallet_owner("set", "test", pid["WtAnn"], 500_000)
            assert A.start_hand() and A.running
            ok("раздача идёт")
            for ws in socks.values():
                await ws.close()
        for t in (C, A):
            t.seats = [None] * len(t.seats)
            t.running = False
            t.ledger = {}
            t.cashouts.clear()
            t.wallet_debits.clear()
        server._cash_restored = False
        server.restore_cash()
        assert {p.name for p in A.players()} == {"WtAnn", "WtCid"} and all(p.paid for p in A.players())
        ok("после перезапуска")
        for t in (C, A):
            for p in t.players():
                p.offline_since -= server.RESTORE_GRACE + 1
            while t.players():
                assert t.tick()
        ok("не вернулись — встали, фишки на балансе")
        assert not wallet_paid_at_tables()
        # снимок старше 3 часов: никого не сажаем — фишки сразу на баланс
        p, _ = C.add_player("old", "WtBob", buy, pid["WtBob"])
        p.paid = True
        server.save_cash(force=True, extra=[(pid["WtBob"], -buy, "buyin", C.code)])
        bal = P.wallet_get(pid["WtBob"])["balance"]
        P.db.execute("UPDATE cash_tables SET saved = 0 WHERE code = ?", (C.code,))
        P.db.commit()
        C.seats = [None] * len(C.seats)
        C.ledger = {}
        server._cash_restored = False
        server.restore_cash()
        assert not C.players()
        ok("старый снимок")
        assert P.wallet_get(pid["WtBob"])["balance"] == bal + buy and P.wallet_moves(pid["WtBob"])[0]["reason"] == "restore"
        # стол убрали из настроек: его снимок — на баланс и удалён
        P.wallet_commit([(pid["WtBob"], -buy, "buyin", "gone")], states=[{"code": "gone", "players": [
            {"seat": 0, "name": "WtBob", "pid": pid["WtBob"], "stack": buy, "paid": True}, {"seat": 1, "name": "Free", "pid": None, "stack": 5, "paid": False}]}])
        server._cash_restored = False
        server.restore_cash()
        assert P.wallet_get(pid["WtBob"])["balance"] == bal + buy and all(st["code"] != "gone" for st, _ in P.cash_load())
        ok("стол убран")
    finally:
        server.WALLET_ON = False
        C.fair, A.fair = fair
    print("баланс Đ за столами: вход, докупка, кэшаут, долив AoF, перезапуск, старый снимок, убранный стол — сходится: OK")


def wallet_fuzz(hands=2000):
    """2 000 случайных раздач AoF и кэша с балансом: садятся, встают, докупаются, доливаются, «падает» сервер
    (память стола теряется, всё берём из базы). Каждый раз: журнал = балансы, выдано = балансы + за столами."""
    import random
    P = server.profiles
    rnd = random.Random(11)
    server.WALLET_ON = True
    C, A = server.TABLES["4"], server.TABLES["10"]
    fair = (C.fair, A.fair)
    C.fair = A.fair = False
    base = P.wallet_audit()["drift"]
    names = [f"Fz{i}" for i in range(6)]
    for n in names:
        if P.by_name(n) is None:
            P.db.execute("INSERT INTO profiles (name, name_key, password, created) VALUES (?, ?, 'x', ?)", (n, n.casefold(), time.time()))
    P.db.commit()
    pids = {n: P.by_name(n)["id"] for n in names}
    def check(where):
        server.save_cash(force=True)
        a = P.wallet_audit(at_tables=sum(p.stack + p.total for t in (C, A) for p in t.players() if p.paid))
        assert a["journal_ok"] and a["drift"] == base, (where, a, base)
    def sit(t, n):
        if any(p.name == n for tt in (C, A) for p in tt.players()):
            return
        amount = t.buyins[0] if t.buyins else t.min_buyin
        if server.wallet_available(pids[n]) < amount:
            P.wallet_claim(pids[n], time.time() + rnd.randint(4000, 9000))
            return
        p, err = t.add_player("tok" + n, n, amount, pids[n])
        if err:
            return
        p.paid = True
        p.offload = rnd.random() < 0.5                  # Auto offload у половины — фишки тоже должны сходиться
        p.connections = p.table_conns = 1
        server.save_cash(extra=[(pids[n], -amount, "buyin", t.code)])
    played = 0
    try:
        while played < hands:
            t = rnd.choice((C, A))
            if not t.running:
                for _ in range(rnd.randint(0, 2)):
                    sit(t, rnd.choice(names))
                for p in t.players():
                    if rnd.random() < 0.04:
                        t.leave(p)
                    elif rnd.random() < 0.05:
                        p.away = not p.away
                    elif p.stack == 0 and t.buyins and not t.aof and rnd.random() < 0.5 and server.wallet_available(p.pid) >= t.buyins[0]:
                        assert t.rebuy(p, t.buyins[0]) is None
                        server.save_cash(extra=[(p.pid, -t.buyins[0], "rebuy", t.code)])
                server.save_cash()
                if not t.start_hand():
                    for p in t.players():
                        p.away = False
                    server.save_cash()
                    continue
                played += 1
            steps = 0
            while t.running:
                steps += 1
                assert steps < 200
                if t.runout or t.street_end_at is not None or t.next_street_at is not None:
                    t.street_end_at = t.next_street_at = 0
                    if t.runout:
                        t.runout_at = 0
                    t.tick()
                    continue
                p = t.seats[t.actor]
                o = t.options(p)
                a = rnd.choice(["fold", "allin", "allin"] + (["check"] if o["check"] else []) + (["call"] if not t.aof else []))
                if t.act(p, a) is not None:
                    t.act(p, "fold")
                if rnd.random() < 0.01:          # «падение» сервера посреди раздачи (без сохранения): что в базе — то и правда
                    for tt in (C, A):
                        tt.seats = [None] * len(tt.seats)
                        tt.running = False
                        tt.ledger = {}
                        tt.cashouts.clear()
                        tt.wallet_debits.clear()
                    server._cash_restored = False
                    server.restore_cash()
                    for tt in (C, A):
                        for q in tt.players():
                            q.connections = q.table_conns = 1
                    break
            if played % 100 == 0:
                check(f"раздача {played}")
        for t in (C, A):
            for p in list(t.players()):
                t.leave(p)
        check("все встали")
        assert not any(t.players() for t in (C, A))
    finally:
        server.WALLET_ON = False
        C.fair, A.fair = fair
    print(f"баланс Đ: {hands} случайных раздач с посадками, докупками, доливами и «падениями» — фишки сходятся: OK")


async def wallet_owner_api():
    """Инструменты хозяина для баланса Đ: не хозяину — 403; выдать / поставить / сброс — в журнале с именем хозяина."""
    P = server.profiles
    server.fails.clear()
    async with TestClient(TestServer(server.make_app())) as c:
        r = await c.post("/api/register", json={"name": "WoAnn", "password": "secret12", "invite": "Royal Flush"})
        tok = (await r.json())["token"]
        pid = P.by_name("WoAnn")["id"]
        H = {"X-Profile": tok}
        assert (await c.get("/api/wallet/admin", headers=H)).status == 403
        assert (await c.post("/api/wallet/admin", json={"action": "grant", "pid": pid, "amount": 5}, headers=H)).status == 403
        assert P.wallet_get(pid)["balance"] == 1_000_000
        async def owner(body):
            r = await c.post("/api/wallet/admin", json=body, headers=OWNER)
            return r.status, await r.json()
        st, v = await owner({"action": "grant", "pid": pid, "amount": 250_000})
        assert st == 200 and next(x for x in v["players"] if x["id"] == pid)["balance"] == 1_250_000
        assert v["moves"][0]["reason"] == "owner_grant" and v["moves"][0]["ref"] == "sanya"
        assert (await owner({"action": "grant", "pid": pid, "amount": -5}))[0] == 400
        assert (await owner({"action": "grant", "pid": pid, "amount": "9"}))[0] == 400
        assert (await owner({"action": "grant", "pid": True, "amount": 9}))[0] == 404
        assert (await owner({"action": "steal", "pid": pid, "amount": 9}))[0] == 400
        st, v = await owner({"action": "set", "pid": pid, "amount": 42})
        assert st == 200 and P.wallet_get(pid)["balance"] == 42 and v["moves"][0]["reason"] == "owner_set"
        st, v = await owner({"action": "reset"})
        assert st == 200 and P.wallet_get(pid)["balance"] == P.WALLET["start"]
        r = await c.get(f"/api/wallet/admin?pid={pid}", headers=OWNER)
        v = await r.json()
        assert r.status == 200 and [m["reason"] for m in v["moves"][:4]] == ["owner_reset", "owner_set", "owner_grant", "start"]
        assert v["audit"]["journal_ok"]
    print("баланс Đ, хозяин: 403 не хозяину, выдать / поставить / сброс — в журнале: OK")


async def wallet_stuck_queue():
    """Движение из очереди, которое записать нельзя (хозяин поменял баланс, пока долив ждал записи; профиль удалили,
    пока кэш-аут ждал записи), не застревает: хозяйские действия сначала пишут очередь, а страховка в save_cash
    убирает невозможное — снимки и посадки дальше работают, журнал сходится."""
    P = server.profiles
    server.fails.clear()
    server.MTTS.clear()
    A, C = server.TABLES["10"], server.TABLES["4"]
    for t in server.TABLES.values():
        for p in t.players():
            t.remove_player(p)
        t.cashouts.clear()
        t.wallet_debits.clear()
    server.save_cash(force=True)
    server.WALLET_ON = True
    base = P.wallet_audit()["drift"]
    def ok(where):
        server.save_cash(force=True)
        a = P.wallet_audit(at_tables=wallet_paid_at_tables())
        assert a["journal_ok"] and a["drift"] == base, (where, a, base)
    names = ("WsAnn", "WsBob", "WsCid")
    for n in names:
        P.db.execute("INSERT INTO profiles (name, name_key, password, created) VALUES (?, ?, 'x', ?)", (n, n.casefold(), time.time()))
    P.db.commit()
    pid = {n: P.by_name(n)["id"] for n in names}
    def sit(t, n, amount):
        p, e = t.add_player("tok" + n, n, amount, pid[n])
        assert not e, e
        p.paid = True
        p.connections = p.table_conns = 1
        server.save_cash(extra=[(pid[n], -amount, "buyin", t.code)])
        return p
    try:
        a = sit(A, "WsAnn", A.aof_stack)
        b = sit(A, "WsBob", A.aof_stack)
        # (а) страховка: долив ждёт записи, а баланс уже 0 (хозяин поменял его в обход очереди)
        b.stack += a.stack - 3_000
        a.stack = 3_000
        A.auto_topup()
        assert A.wallet_debits and a.stack == A.aof_stack
        assert P.wallet_owner("set", "test", pid["WsAnn"], 0) is None
        assert server.save_cash(force=True)                    # не падает: невозможный долив убран
        assert not A.wallet_debits and a.stack == 3_000 and a.away, "долив снят со стека, игрок в sit out"
        saved = next(st for st, _ in P.cash_load() if st["code"] == A.code)
        assert next(ps["stack"] for ps in saved["players"] if ps["name"] == "WsAnn") == a.stack == 3_000, "в базе — стек без долива"
        ok("долив убран")
        c = sit(C, "WsCid", C.buyins[0])                       # посадки снова работают
        assert c.paid and P.wallet_moves(pid["WsCid"])[0]["reason"] == "buyin"
        # (б) страховка: кэш-аут ждёт записи, а профиль уже удалён
        C.leave(c)
        assert C.cashouts
        P.delete_profile(pid["WsCid"])
        assert server.save_cash(force=True) and not C.cashouts, "кэш-аут на удалённый профиль убран, снимки пишутся"
        assert P.wallet_audit()["journal_ok"]
        base -= C.buyins[0]                                    # его стек ушёл вместе с профилем (в журнале ошибок)
        ok("кэш-аут убран")
        # хозяйские действия сначала пишут очередь: долив записан до «set 0», а не потерян
        a.away = False
        P.wallet_owner("set", "test", pid["WsAnn"], 50_000)
        A.auto_topup()
        assert A.wallet_debits
        async with TestClient(TestServer(server.make_app())) as cl:
            r = await cl.post("/api/wallet/admin", json={"action": "set", "pid": pid["WsAnn"], "amount": 0}, headers=OWNER)
            assert r.status == 200, await r.text()
            assert not A.wallet_debits and a.stack == A.aof_stack and not a.away
            assert [m["reason"] for m in P.wallet_moves(pid["WsAnn"])[:2]] == ["owner_set", "topup"]
            ok("хозяин после записи очереди")
            # удаление профиля: его кэш-аут записывается раньше
            A.leave(b)
            assert A.cashouts
            r = await cl.post("/api/admin", json={"action": "delete", "id": pid["WsBob"]}, headers=OWNER)
            assert r.status == 200 and not A.cashouts
            assert any(m["reason"] == "cashout" for m in P.wallet_moves(pid["WsBob"]))
        for p in list(A.players()):
            A.leave(p)
        server.save_cash(force=True)
        a2 = P.wallet_audit(at_tables=wallet_paid_at_tables())
        assert a2["journal_ok"], a2
    finally:
        server.WALLET_ON = False
    print("баланс Đ: невозможное движение в очереди не застревает, хозяин сначала пишет очередь: OK")


async def lobby_sit():
    """Окно «Take a seat» в лобби: sit_at сажает за стол (с балансом — списывает один раз, даже при двойном клике),
    отказ — sit_failed с текстом; окно стола потом находит своё место по профилю."""
    P = server.profiles
    server.fails.clear()
    server.MTTS.clear()
    C = server.TABLES["1"]
    for t in server.TABLES.values():
        for p in t.players():
            t.remove_player(p)
        t.cashouts.clear()
    server.save_cash(force=True)
    server.WALLET_ON = True
    try:
        async with TestClient(TestServer(server.make_app())) as c:
            r = await c.post("/api/register", json={"name": "LsAnn", "password": "secret12", "invite": "Royal Flush"})
            tok = (await r.json())["token"]
            pid = P.by_name("LsAnn")["id"]
            first = P.db.execute("SELECT COALESCE(MAX(id), 0) FROM chip_moves").fetchone()[0]   # номер профиля мог достаться от удалённого
            lobby = await c.ws_connect("/ws")
            await lobby.send_json({"type": "hello", "profile": tok, "lobby": True})
            async def answer(req):
                for _ in range(30):
                    m = await lobby.receive_json(timeout=3)
                    if m.get("type") in ("seated", "sit_failed") and m.get("req") == req:
                        return m
                raise AssertionError("нет ответа")
            buy = C.buyins[0]
            await lobby.send_json({"type": "sit_at", "table": "nope", "buyin": buy, "req": 1})
            assert (await answer(1))["text"] == "No such table."
            await lobby.send_json({"type": "sit_at", "table": C.code, "buyin": 123, "req": 2})
            assert (await answer(2))["type"] == "sit_failed"
            await lobby.send_json({"type": "sit_at", "table": C.code, "buyin": buy, "req": 3})   # двойной клик
            await lobby.send_json({"type": "sit_at", "table": C.code, "buyin": buy, "req": 4})
            m3, m4 = await answer(3), await answer(4)
            assert m3["type"] == "seated" and m3["table"] == C.code, m3
            assert m4["type"] == "sit_failed" and "already" in m4["text"], m4
            assert [p.name for p in C.players()] == ["LsAnn"] and C.players()[0].paid
            assert P.wallet_get(pid)["balance"] == 1_000_000 - buy, "списано один раз"
            assert sum(1 for m in P.wallet_moves(pid) if m["reason"] == "buyin" and m["id"] > first) == 1
            # окно стола находит своё место по профилю
            win = await c.ws_connect(f"/ws?t={C.code}")
            await win.send_json({"type": "hello", "profile": tok, "window": True})
            for _ in range(20):
                m = await win.receive_json(timeout=3)
                if m.get("type") == "state":
                    break
            assert m["you"] and m["seats"][m["you"]["seat"]]["name"] == "LsAnn", "в окне стола уже сидишь"
            # не хватает баланса — отказ, ничего не списано
            P.wallet_owner("set", "test", pid, buy - 1)
            D = server.TABLES["2"]
            await lobby.send_json({"type": "sit_at", "table": D.code, "buyin": buy, "req": 5})
            m5 = await answer(5)
            assert m5["type"] == "sit_failed" and "Not enough balance" in m5["text"] and not D.players()
            for w in (win, lobby):
                await w.close()
    finally:
        server.WALLET_ON = False
        for t in server.TABLES.values():
            for p in t.players():
                t.remove_player(p)
            t.cashouts.clear()
        server.save_cash(force=True)
    print("посадка из лобби: sit_at, двойной клик — одно списание, отказ — sit_failed, окно стола видит место: OK")


async def wallet_offload():
    """Auto offload с балансом: включается с окна стола (настройка профиля), после раздачи лишнее — на баланс одной
    записью со снимком (строка журнала «offload»); «падение» сервера между раздачей и записью ничего не удваивает;
    без баланса включить нельзя."""
    P = server.profiles
    server.fails.clear()
    server.MTTS.clear()
    C = server.TABLES["4"]
    for t in server.TABLES.values():
        for p in t.players():
            t.remove_player(p)
        t.cashouts.clear()
    server.save_cash(force=True)
    fair_was = C.fair
    C.fair = False
    server.WALLET_ON = True
    base = P.wallet_audit()["drift"]
    def ok(where):
        server.save_cash(force=True)
        a = P.wallet_audit(at_tables=wallet_paid_at_tables())
        assert a["journal_ok"] and a["drift"] == base, (where, a, base)
    try:
        async with TestClient(TestServer(server.make_app())) as c:
            async def until(ws, test, tries=40):
                for _ in range(tries):
                    m = await ws.receive_json(timeout=3)
                    if test(m):
                        return m
                raise AssertionError("не дождались")
            socks, pid = {}, {}
            for n in ("OfAnn", "OfBob"):
                r = await c.post("/api/register", json={"name": n, "password": "secret12", "invite": "Royal Flush"})
                tok = (await r.json())["token"]
                pid[n] = P.by_name(n)["id"]
                ws = await c.ws_connect(f"/ws?t={C.code}")
                await ws.send_json({"type": "hello", "profile": tok})
                if n == "OfAnn":
                    await ws.send_json({"type": "offload", "value": True})
                    assert (await until(ws, lambda m: m.get("type") == "offload"))["value"] is True
                    assert P.by_id(pid[n])["offload"] == 1, "настройка — в профиле"
                    writes = []
                    real = P.set_offload
                    P.set_offload = lambda *a: (writes.append(a), real(*a))
                    try:                                         # то же значение ещё раз — в базу не пишем
                        await ws.send_json({"type": "offload", "value": True})
                        await until(ws, lambda m: m.get("type") == "offload")
                        assert writes == [], writes
                    finally:
                        P.set_offload = real
                await ws.send_json({"type": "sit", "buyin": C.buyins[0]})
                await until(ws, lambda m: m.get("type") == "token" and m["token"])
                socks[n] = ws
            a = next(p for p in C.players() if p.name == "OfAnn")
            b = next(p for p in C.players() if p.name == "OfBob")
            assert a.offload and not b.offload and a.offload_level == C.buyins[0]
            m = await until(socks["OfAnn"], lambda m: m.get("type") == "state")
            assert m["offload_me"] is True
            bal = P.wallet_get(pid["OfAnn"])["balance"]
            def hand_with_extra(extra):
                b.stack -= extra
                a.stack += extra                     # Ann «выиграла» extra у Bob (фишки не из воздуха)
                C.next_hand_at = 0
                assert C.start_hand()
                while C.running:
                    q = C.seats[C.actor]
                    assert C.act(q, "fold") is None
                return a.stack
            x1 = C.buyins[0] * 2 // 5
            hand_with_extra(x1)
            assert a.stack == C.buyins[0] or a.stack < C.buyins[0] + x1
            got = sum(x[1] for x in C.cashouts if x[0] == pid["OfAnn"] and x[2] == "offload")
            assert got > 0
            ok("после раздачи")
            assert P.wallet_get(pid["OfAnn"])["balance"] == bal + got and P.wallet_moves(pid["OfAnn"])[0]["reason"] == "offload"
            # «падение» между раздачей и записью: в базе — снимок с полным стеком (из конца раздачи), баланс прежний
            bal = P.wallet_get(pid["OfAnn"])["balance"]
            hand_with_extra(C.buyins[0] * 3 // 10)
            assert any(x[2] == "offload" for x in C.cashouts)
            C.seats = [None] * len(C.seats)
            C.running = False
            C.ledger = {}
            C.cashouts.clear()
            server._cash_restored = False
            server.restore_cash()
            ra = next(p for p in C.players() if p.name == "OfAnn")
            assert P.wallet_get(pid["OfAnn"])["balance"] == bal and ra.offload and ra.stack > C.buyins[0], "не удвоилось"
            ok("после падения")
            for ws in socks.values():
                await ws.close()
        server.WALLET_ON = False
        async with TestClient(TestServer(server.make_app())) as c:
            r = await c.post("/api/login", json={"name": "OfBob", "password": "secret12"})
            ws = await c.ws_connect(f"/ws?t={C.code}")
            await ws.send_json({"type": "hello", "profile": (await r.json())["token"]})
            await ws.send_json({"type": "offload", "value": True})
            for _ in range(20):
                m = await ws.receive_json(timeout=3)
                if m.get("type") in ("error", "offload"):
                    break
            assert m["type"] == "error" and P.by_id(pid["OfBob"])["offload"] == 0, "без баланса — нельзя"
            # баланс выключили, а за столом сидит игрок с баланса и с offload (восстановлен из снимка) — не переводим
            q, err = C.add_player("tok-off", "OfOld", C.buyins[0], 999_999)
            assert q, err
            q.paid, q.offload, q.stack = True, True, C.buyins[0] * 2
            C.cashouts.clear()
            C.auto_offload()
            assert q.stack == C.buyins[0] * 2 and not C.cashouts, "без баланса offload не работает"
            C.remove_player(q)
            C.cashouts.clear()
            await ws.close()
    finally:
        server.WALLET_ON = False
        C.fair = fair_was
        for p in C.players():
            C.remove_player(p)
        C.cashouts.clear()
        server.save_cash(force=True)
    print("Auto offload с балансом: настройка в профиле, лишнее — на баланс со снимком, падение не удваивает: OK")


def rescale_script():
    """rescale_balances.py на копии базы: без --yes ничего не меняет; отказ, пока покер запущен; с --yes — копия базы,
    сидящие с баланса встают (стек — на баланс, «restore»), сидящие бесплатно — без возврата, снимки пустые, потом
    балансы // 10 со строками «rescale»; сходимость та же; второй запуск — отказ."""
    import shutil, socket, sqlite3, subprocess, sys
    P = server.profiles
    work = temp_dir("poker-rescale-")
    with sqlite3.connect(os.path.join(work, "poker.db")) as dst:
        P.db.backup(dst)
    con = sqlite3.connect(os.path.join(work, "poker.db"))
    con.row_factory = sqlite3.Row
    con.execute("DELETE FROM cash_tables")
    pids = {}
    for n, bal in (("RsAnn", 1234567), ("RsBob", 500_000), ("RsCid", 70_000)):
        con.execute("INSERT INTO profiles (name, name_key, password, created) VALUES (?, ?, 'x', 0)", (n, n.casefold()))
        pid = con.execute("SELECT id FROM profiles WHERE name_key = ?", (n.casefold(),)).fetchone()[0]
        pids[n] = pid
        con.execute("INSERT OR REPLACE INTO wallet (pid, balance, last_claim) VALUES (?, ?, 0)", (pid, bal))
        con.execute("INSERT INTO chip_moves (pid, t, delta, reason, ref, balance_after) VALUES (?, 0, ?, 'start', '', ?)", (pid, bal, bal))
    # Bob сидит с баланса со стеком 25 000 (бай-ин 20 000 уже списан с баланса), Cid — бесплатно (без paid) с 9 000
    con.execute("UPDATE wallet SET balance = balance - 20000 WHERE pid = ?", (pids["RsBob"],))
    con.execute("INSERT INTO chip_moves (pid, t, delta, reason, ref, balance_after) VALUES (?, 0, -20000, 'buyin', '1', 480000)", (pids["RsBob"],))
    con.execute("INSERT INTO cash_tables (code, state, saved) VALUES ('1', ?, 0)", (json.dumps({"code": "1", "players": [
        {"seat": 0, "name": "RsBob", "pid": pids["RsBob"], "stack": 25_000, "paid": True},
        {"seat": 1, "name": "RsCid", "pid": pids["RsCid"], "stack": 9_000, "paid": False}]}),))
    con.commit()
    def books():
        bad = con.execute("""SELECT w.pid FROM wallet w LEFT JOIN chip_moves m ON m.pid = w.pid GROUP BY w.pid
                             HAVING COALESCE(SUM(m.delta), 0) != w.balance""").fetchall()
        return not bad
    assert books()
    before = {r["pid"]: r["balance"] for r in con.execute("SELECT pid, balance FROM wallet")}
    here = os.path.dirname(os.path.abspath(__file__))
    free = socket.socket()
    free.bind(("127.0.0.1", 0))
    port = free.getsockname()[1]
    free.close()
    env = {**os.environ, "POKER_DATA": work, "POKER_PORT": str(port), "POKER_IGNORE_SERVICE": "1"}
    run = lambda *a: subprocess.run([sys.executable, os.path.join(here, "rescale_balances.py"), *a], env=env, capture_output=True, text=True, cwd=here)
    r = run()
    assert r.returncode == 0 and "dry run" in r.stdout, r.stdout + r.stderr
    assert {x["pid"]: x["balance"] for x in con.execute("SELECT pid, balance FROM wallet")} == before, "без --yes ничего не меняется"
    assert con.execute("SELECT COUNT(*) FROM cash_tables").fetchone()[0] == 1
    busy = socket.socket()                                  # «покер запущен» — кто-то слушает порт
    busy.bind(("127.0.0.1", port))
    busy.listen()
    try:
        r = run("--yes")
        assert r.returncode == 3 and "running" in r.stdout, r.stdout
    finally:
        busy.close()
    r = run("--yes")
    assert r.returncode == 0 and "done" in r.stdout, r.stdout + r.stderr
    after = {x["pid"]: x["balance"] for x in con.execute("SELECT pid, balance FROM wallet")}
    want = dict(before)
    want[pids["RsBob"]] += 25_000                           # стек вернулся на баланс, потом поделился
    assert after == {k: v // 10 for k, v in want.items()}, (after, want)
    assert after[pids["RsAnn"]] == 123456 and after[pids["RsBob"]] == 50_500 and after[pids["RsCid"]] == 7_000
    assert con.execute("SELECT COUNT(*) FROM cash_tables").fetchone()[0] == 0, "снимки столов очищены"
    reasons = [m["reason"] for m in con.execute("SELECT reason FROM chip_moves WHERE pid = ? ORDER BY id", (pids["RsBob"],))]
    assert reasons[-2:] == ["restore", "rescale"], reasons
    assert books(), "журнал сходится с балансами"
    assert any(f.startswith("poker.db.bak-rescale-") for f in os.listdir(work)), "копия базы сделана"
    r = run("--yes")                                        # второй запуск — отказ, ничего не меняется
    assert r.returncode == 7 and "already rescaled" in r.stdout, r.stdout
    assert {x["pid"]: x["balance"] for x in con.execute("SELECT pid, balance FROM wallet")} == after
    con.close()
    shutil.rmtree(work, ignore_errors=True)
    print("rescale_balances.py: пробный запуск, отказ при запущенном покере, сидящие встают (с баланса — с возвратом), ÷10, повтор — отказ: OK")

async def mtt_admin_role():
    """Админ турниров (mtt_admins): пульт турниров — можно, всё остальное хозяйское — 403/404. Пустой список — как раньше."""
    import tournament
    server.fails.clear()
    server.MTTS.clear()
    keep = server.MTT_ADMINS
    try:
        async with TestClient(TestServer(server.make_app())) as c:
            async def account(name):
                r = await c.post("/api/register", json={"name": name, "password": "secret12", "invite": "Royal Flush"})
                return (await r.json())["token"]

            adm, plain = await account("TourBoss"), await account("TourPleb")
            A, P = {"X-Profile": adm}, {"X-Profile": plain}
            r = await c.get("/api/lobby", headers=A)
            adm_id = (await r.json())["me"]["id"]
            cfg = {**tournament.default_config(stack=1000, seats=3, level_seconds=60, turn_seconds=15), "test": True}

            async def owner_only(h):
                """Все хозяйские адреса: не пускают."""
                codes = [(await c.get("/admin", headers=h)).status,
                         (await c.get("/api/admin/state", headers=h)).status,
                         (await c.get("/api/wallet/admin", headers=h)).status,
                         (await c.post("/api/wallet/admin", json={"action": "grant", "pid": adm_id, "amount": 5}, headers=h)).status,
                         (await c.post("/api/admin", json={"action": "invite", "code": "hacked code"}, headers=h)).status,
                         (await c.post("/api/news", json={"action": "post", "text": "hi"}, headers=h)).status,
                         (await c.post("/api/stats/reset", json={}, headers=h)).status,
                         (await c.post("/api/update", json={}, headers=h)).status]
                assert codes == [404, 403, 403, 403, 403, 403, 403, 403], codes

            # пустой mtt_admins — как раньше: никому, кроме хозяина
            server.MTT_ADMINS = frozenset()
            for h in (A, P):
                assert (await c.get("/api/mtt/admin", headers=h)).status == 403
                assert (await c.post("/api/mtt/admin", json={"action": "create", "name": "x", "config": cfg}, headers=h)).status == 403
                assert (await c.get("/mtt-admin", headers=h)).status == 200     # пустая оболочка, данные — только через API
                assert (await (await c.get("/api/lobby", headers=h)).json())["mtt_admin"] is False
                await owner_only(h)
            assert (await c.get("/mtt-admin", headers=OWNER)).status == 200

            # админ турниров
            server.MTT_ADMINS = frozenset({adm_id})
            assert (await (await c.get("/api/lobby", headers=A)).json())["mtt_admin"] is True
            assert (await (await c.get("/api/lobby", headers=P)).json())["mtt_admin"] is False
            page = await (await c.get("/mtt-admin", headers=P)).text()
            assert "Players" not in page and "Invite" not in page and "Balance" not in page   # хозяйских разделов в оболочке нет
            r = await c.get("/api/mtt/admin", headers=A)
            assert r.status == 200
            got = await r.json()
            assert set(got) == {"live", "active", "max_live", "list", "defaults", "templates"}, got.keys()   # ничего хозяйского
            assert (await c.get("/api/mtt/admin", headers=P)).status == 403
            r = await c.post("/api/mtt/admin", json={"action": "create", "name": "Boss Cup", "config": cfg}, headers=A)
            assert r.status == 200
            tid = (await r.json())["id"]
            assert (await c.post("/api/mtt/admin", json={"action": "open", "id": tid}, headers=P)).status == 403
            r = await c.post("/api/mtt/admin", json={"action": "open", "id": tid}, headers=A)
            assert r.status == 200
            r = await c.post("/api/mtt/admin", json={"action": "add_bots", "id": tid, "n": 3}, headers=A)
            assert r.status == 200, await r.text()
            r = await c.post("/api/mtt/admin", json={"action": "start", "id": tid}, headers=A)
            assert r.status == 200, await r.text()
            r = await c.post("/api/mtt/admin", json={"action": "pause", "id": tid}, headers=A)
            assert r.status == 200
            log = [e["text"] for e in (await r.json())["active"]["log"]]
            for want in ("👤 TourBoss · open registration", "👤 TourBoss · added 3 bots", "👤 TourBoss · start", "👤 TourBoss · pause"):
                assert want in log, (want, log)
            # хозяин тоже пишется в лог (ник его профиля или owner)
            r = await c.post("/api/mtt/admin", json={"action": "resume", "id": tid}, headers=OWNER)
            assert r.status == 200 and "👤 owner · resume" in [e["text"] for e in (await r.json())["active"]["log"]]
            # обычный игрок: в api/mtt лога и id игроков нет
            r = await c.get("/api/mtt", headers=P)
            act = (await r.json())["active"]
            assert act["log"] is None and all(p["pid"] is None for p in act["players"])
            r = await c.post("/api/mtt/admin", json={"action": "cancel", "id": tid}, headers=A)
            assert r.status == 200
            # всё хозяйское админу турниров закрыто, хозяину — открыто
            await owner_only(A)
            await owner_only(P)
            assert (await c.get("/admin", headers=OWNER)).status == 200
            assert (await c.get("/api/admin/state", headers=OWNER)).status == 200
    finally:
        server.MTT_ADMINS = keep
        server.MTTS.clear()
    print("mtt admin role ok")


async def mtt_edit_and_currency():
    """Пульт: правка названия и валюты у идущего и законченного турнира; призы и итоги не меняются. Новые турниры — в евро."""
    import tournament
    profiles = server.profiles
    server.fails.clear()
    server.MTTS.clear()
    keep = server.MTT_ADMINS
    try:
        async with TestClient(TestServer(server.make_app())) as c:
            async def account(name):
                r = await c.post("/api/register", json={"name": name, "password": "secret12", "invite": "Royal Flush"})
                return (await r.json())["token"]

            async def admin(body, headers=OWNER):
                r = await c.post("/api/mtt/admin", json=body, headers=headers)
                return r.status, await r.json()

            boss, pleb = await account("EditBoss"), await account("EditPleb")
            A, P = {"X-Profile": boss}, {"X-Profile": pleb}
            boss_id = (await (await c.get("/api/lobby", headers=A)).json())["me"]["id"]
            server.MTT_ADMINS = frozenset({boss_id})
            # новый турнир — в евро; без поля в базе (старый) — в долларах
            cfg = tournament.default_config(stack=1000, seats=3, level_seconds=60, turn_seconds=15)
            cfg.pop("currency", None)
            st, r = await admin({"action": "create", "name": "Euro Cup", "config": {**cfg, "buy_in": 1225}})
            assert st == 200
            euro = r["id"]
            assert profiles.mtt_get(euro)["config"]["currency"] == "EUR"
            assert (await admin({"action": "create", "name": "x", "config": {**cfg, "currency": "GBP"}}))[0] == 400
            assert tournament.usd(1225, "EUR") == "€12.25" and tournament.usd(2500, "EUR") == "€25" and tournament.usd(2500) == "$25"
            # «старый» законченный турнир в долларах с итогами
            old = profiles.mtt_create("Old Cup", {**cfg, "buy_in": 2500}, status="finished")
            assert "currency" not in profiles.mtt_get(old)["config"]
            profiles.mtt_put_state(old, {"name": "Old Cup", "config": {**cfg, "buy_in": 2500}, "events": [], "entries": []})
            results = [{"pid": boss_id, "name": "EditBoss", "place": 1, "points": 10, "trophy": 1, "rebuys": 0, "prize": 5000, "paid": 2500},
                       {"pid": None, "name": "Bot#1", "place": 2, "points": 6, "trophy": 0, "rebuys": 0, "prize": 0, "paid": 2500}]
            profiles.mtt_record_results(old, results)
            before = profiles.mtt_results(old)
            card = await (await c.get(f"/api/mtt/{old}", headers=P)).json()
            assert card["currency"] == "USD", card.get("currency")
            # обычный игрок — нельзя; черновик и чужой статус — нельзя этим действием
            assert (await admin({"action": "rename", "id": old, "name": "Hack", "currency": "EUR"}, P))[0] == 403
            assert (await admin({"action": "rename", "id": euro, "name": "Draft new"}))[0] == 404       # черновик правят формой
            assert (await admin({"action": "rename", "id": old, "name": "  ", "currency": "EUR"}))[0] == 400
            assert (await admin({"action": "rename", "id": old, "name": "Old", "currency": "GBP"}))[0] == 400
            for bad in (["EUR"], {"EUR": 1}, 1, None, True):
                st, r = await admin({"action": "rename", "id": old, "name": "Old", "currency": bad})
                assert st == 400 and r["error"] == "Unknown currency.", (bad, st, r)
                st, r = await admin({"action": "create", "name": "x", "config": {**cfg, "currency": bad}})
                assert st == 400 and r["error"] == "Unknown currency.", (bad, st, r)
            # админ турниров: название и валюта; лишние поля (бай-ин, призы) игнорируются
            st, r = await admin({"action": "rename", "id": old, "name": "Old  Cup 2025", "currency": "EUR", "buy_in": 1,
                                 "config": {"buy_in": 1}, "prize": 999999}, A)
            assert st == 200, r
            row = profiles.mtt_get(old)
            assert row["name"] == "Old Cup 2025" and row["config"]["currency"] == "EUR" and row["config"]["buy_in"] == 2500
            assert row["status"] == "finished"
            assert profiles.mtt_results(old) == before, "итоги и призы не меняются"
            assert row["state"]["events"][-1]["text"] == "👤 EditBoss · renamed Old Cup → Old Cup 2025 · currency $ → €"
            card = await (await c.get(f"/api/mtt/{old}", headers=P)).json()
            assert card["name"] == "Old Cup 2025" and card["currency"] == "EUR"
            assert [p["prize"] for p in card["players"]] == [5000, 0]
            # идущий (регистрация): название в живом директоре и в логе
            assert (await admin({"action": "update", "id": euro, "name": "Euro Cup", "config": {**cfg, "buy_in": 1225, "test": True}}))[0] == 200
            assert (await admin({"action": "open", "id": euro}))[0] == 200
            st, r = await admin({"action": "rename", "id": euro, "name": "Euro Cup XL", "currency": "EUR"}, A)
            assert st == 200 and r["active"]["name"] == "Euro Cup XL" and r["active"]["currency"] == "EUR"
            assert r["active"]["log"][0]["text"] == "👤 EditBoss · renamed Euro Cup → Euro Cup XL"
            assert r["active"]["buy_in"] == 1225
            assert profiles.mtt_get(euro)["name"] == "Euro Cup XL"
            # без изменений — в лог не пишем
            n = len(server.featured_mtt().events)
            assert (await admin({"action": "rename", "id": euro, "name": "Euro Cup XL", "currency": "EUR"}, A))[0] == 200
            assert len(server.featured_mtt().events) == n
            assert (await admin({"action": "cancel", "id": euro}))[0] == 200
    finally:
        server.MTT_ADMINS = keep
        server.MTTS.clear()
    print("пульт: правка названия и валюты (и у законченного), итоги не меняются; новые турниры в евро: OK")


def casino_store():
    """Казино в базе: ставки, доплаты и выплаты блэкджека пишутся сразу (BjBank), сверка сходится; сбой посреди
    раунда — при запуске возврат ровно один раз; нехватка — ничего не записано; номер раунда после перезапуска
    продолжается; зерно сервера не отдаётся, пока башмак открыт; удалённый посреди раунда — без выплаты, без сбоя."""
    import random
    import blackjack
    import verify_hand
    P = server.profiles
    pids = []
    for n in ("BjA", "BjB", "BjC"):
        P.db.execute("INSERT INTO profiles (name, name_key, password, created) VALUES (?, ?, 'x', ?)", (n, n.casefold(), time.time()))
        pids.append(P.by_name(n)["id"])
    P.db.commit()
    base = P.wallet_audit()["drift"]
    bank = P.BjBank()
    rnd = random.Random(5)
    now = [1000.0]

    def table():
        t = blackjack.Table("bjt", bank)
        t.round_no, t.shoe_no = P.bj_last("bjt")
        for pid in pids:
            if P.by_id(pid) is not None:
                t.sit(pid, f"P{pid}")      # секретов башмака не присылают — за них их делает сервер
        if P.by_id(pids[0]) is not None:
            t.sit(pids[0], f"P{pids[0]}")  # первый играет два места сразу (одна строка bj_bets на место)
        return t

    def play(t, rounds, stop_in_middle=False):
        done = 0
        for _ in range(rounds * 50):
            now[0] += rnd.choice([0.5, 2.0, 16.0])
            if t.phase in ("idle", "betting"):
                for i, s in enumerate(t.seats):
                    if s is None:
                        continue
                    if P.by_id(s.pid) is not None and bank.available(s.pid) < 100_000:
                        P.wallet_owner("grant", "test", s.pid, 300_000)       # проигрались — хозяин выдал ещё
                    t.act(s.pid, {"type": "bet", "amount": rnd.choice([100, 1000, 25_000, 100_000]), "seat": i}, now[0])
            elif t.phase == "insurance":
                for i, s in enumerate(t.seats):
                    if s is not None:
                        t.act(s.pid, {"type": "insurance", "value": rnd.random() < 0.4, "seat": i}, now[0])
            elif t.phase == "turns":
                if stop_in_middle:
                    return t
                pid = t.seats[t.turn[0]].pid
                t.act(pid, {"type": rnd.choice(["hit", "stand", "double", "split"]), "n": t.n}, now[0])
            before = t.phase
            t.tick(now[0])
            done += before == "done" and t.phase != "done"
            if done >= rounds and not stop_in_middle:
                return t
        raise AssertionError("стол встал")

    t = play(table(), 300)
    a = P.wallet_audit()
    assert a["journal_ok"] and a["drift"] == base and a["casino"] != 0, a
    audit = P.bj_audit()
    assert audit["rounds"] >= 300 and not audit["bad"] and not audit["open"], audit
    two = P.db.execute("SELECT COUNT(*) FROM (SELECT ref FROM bj_bets WHERE pid = ? GROUP BY ref HAVING COUNT(*) = 2)",
                       (pids[0],)).fetchone()[0]
    assert two > 50, "два места одного игрока в одном раунде"
    reasons = {r["reason"] for r in P.db.execute("SELECT DISTINCT reason FROM chip_moves WHERE ref LIKE 'bjt:%'")}
    assert {"bj_bet", "bj_win", "bj_double", "bj_split", "bj_insurance"} <= reasons, reasons
    # своя статистика = сумма журнала казино
    for pid in pids:
        mine = P.db.execute("SELECT COALESCE(SUM(delta), 0) FROM chip_moves WHERE pid = ? AND reason LIKE 'bj_%'", (pid,)).fetchone()[0]
        assert P.bj_my_stats(pid)["net"] == mine
    # закрытый башмак: доказательство сходится; открытый — зерна сервера не отдаём
    closed = P.db.execute("SELECT id FROM bj_shoes WHERE status = 'closed'").fetchall()
    assert closed
    res = verify_hand.verify(P.bj_shoe_proof(closed[0]["id"]))
    assert not any(ok is False for _, ok, _ in res), res
    # нехватка: ничего не записано (ни строки раунда, ни движения)
    n_moves = P.db.execute("SELECT COUNT(*) FROM chip_moves").fetchone()[0]
    try:
        P.bj_open_round("bjt:x", [(pids[0], -100, "bj_bet"), (pids[1], -10**15, "bj_bet")], {"table": "bjt", "round": 0})
        raise AssertionError("Short")
    except blackjack.Short as e:
        assert e.pid == pids[1]
    assert P.db.execute("SELECT COUNT(*) FROM chip_moves").fetchone()[0] == n_moves
    assert P.db.execute("SELECT COUNT(*) FROM bj_rounds WHERE ref = 'bjt:x'").fetchone()[0] == 0
    try:
        P.bj_charge("bjt:1", pids[0], 100, "bj_double")
        raise AssertionError("доплата в закрытый раунд")
    except ValueError:
        pass
    # «сбой»: раунд посреди хода (ставки и доплаты списаны), сервер упал — стол пропал вместе с памятью
    t = play(t, 50, stop_in_middle=True)
    while t.phase != "turns":
        t = play(t, 1)
        t = play(t, 50, stop_in_middle=True)
    ref = t.ref
    pid = t.seats[t.turn[0]].pid
    t.act(pid, {"type": "double", "n": t.n}, now[0])
    balances = {pid: P.wallet_get(pid)["balance"] - P.db.execute(
        "SELECT COALESCE(SUM(delta), 0) FROM chip_moves WHERE ref = ? AND pid = ?", (ref, pid)).fetchone()[0] for pid in pids}
    shoe_id = t.shoe.shuffle.id.hex()
    assert P.bj_shoe_proof(shoe_id) is None, "башмак ещё идёт — зерно сервера не отдаём"
    del t
    assert P.bj_audit()["open"] == [ref]
    assert P.bj_recover() == (1, 1)
    assert {pid: P.wallet_get(pid)["balance"] for pid in pids} == balances, "вернули ровно списанное"
    assert P.bj_recover() == (0, 0) and {pid: P.wallet_get(pid)["balance"] for pid in pids} == balances, "второй раз — ничего"
    proof = P.bj_shoe_proof(shoe_id)
    assert proof["recovered"] and not any(ok is False for _, ok, _ in verify_hand.verify(proof))
    # после перезапуска номера продолжаются, ref не повторяется
    t = table()
    assert t.round_no >= 300 and t.shoe_no >= 2
    t = play(t, 20)
    # удалили профиль посреди раунда: его выплаты нет, остальным платим, сверки сходятся
    t = play(t, 50, stop_in_middle=True)
    while t.phase != "turns":
        t = play(t, 1)
        t = play(t, 50, stop_in_middle=True)
    gone = next(s.pid for s in t.players() if s.playing)
    P.delete_profile(gone)
    for _ in range(30):
        now[0] += 16
        t.tick(now[0])
    a, audit = P.wallet_audit(), P.bj_audit()
    assert a["journal_ok"] and a["drift"] == base and not audit["bad"] and not audit["open"], (a, audit)
    for pid in pids:
        if P.by_id(pid) is not None:
            P.delete_profile(pid)
    # база с bj_bets первой версии (ключ ref + pid): при открытии переделывается на ref + seat, строки остаются
    import sqlite3
    old_path = P.DB_PATH
    P.DB_PATH = old_path.with_name("bj-migrate.db")
    try:
        con = sqlite3.connect(P.DB_PATH)
        con.executescript("""CREATE TABLE bj_bets (ref TEXT NOT NULL, pid INTEGER NOT NULL, seat INTEGER NOT NULL, bet INTEGER NOT NULL,
            extra INTEGER NOT NULL, payout INTEGER NOT NULL, net INTEGER NOT NULL, t REAL NOT NULL, PRIMARY KEY (ref, pid));
            INSERT INTO bj_bets VALUES ('bj1:1', 5, 2, 100, 0, 200, 100, 1.0);""")
        con.commit()
        con.close()
        con = P.open_db()
        pk = [r["name"] for r in sorted(con.execute("PRAGMA table_info(bj_bets)"), key=lambda r: r["pk"]) if r["pk"]]
        assert pk == ["ref", "seat"] and con.execute("SELECT COUNT(*) FROM bj_bets").fetchone()[0] == 1
        con.execute("INSERT INTO bj_bets VALUES ('bj1:1', 5, 3, 100, 0, 0, -100, 1.0)")      # второе место того же игрока
        con.close()
    finally:
        P.DB_PATH = old_path
    # номер удалённого игрока новому не достаётся (иначе к новому «прилипли» бы чужие строки журнала)
    gone = max(pids)
    assert P.by_id(gone) is None and P.next_pid() > gone
    print("казино в базе: ставки и выплаты сразу, сверка по картам, сбой = возврат один раз, нехватка = ничего, "
          "номера после перезапуска, зерно сервера скрыто до конца башмака: OK")


async def pid_not_reused():
    """Новый игрок не получает номер удалённого: иначе старые строки журнала баланса (chip_moves) удалённого
    достались бы новому, и его журнал не сходился бы с балансом."""
    P = server.profiles
    server.fails.clear()
    async with TestClient(TestServer(server.make_app())) as c:
        async def account(name):
            r = await c.post("/api/register", json={"name": name, "password": "secret12", "invite": "Royal Flush"})
            assert r.status == 200, await r.text()
            return P.by_name(name)["id"]
        a = await account("IdOld")
        assert a == max(r[0] for r in P.db.execute("SELECT id FROM profiles")), "самый новый"
        P.wallet_get(a)                                   # стартовые фишки — строка журнала
        P.wallet_owner("grant", "test", a, 777)
        P.delete_profile(a)
        assert P.db.execute("SELECT COUNT(*) FROM chip_moves WHERE pid = ?", (a,)).fetchone()[0] >= 2
        b = await account("IdNew")
        assert b > a, (a, b)
        assert P.db.execute("SELECT COUNT(*) FROM chip_moves WHERE pid = ?", (b,)).fetchone()[0] == 0, "чужой журнал"
        P.wallet_get(b)
        assert P.wallet_audit()["journal_ok"], P.wallet_audit()
        P.delete_profile(b)
    print("номер удалённого игрока новому не достаётся, журнал баланса нового сходится: OK")
async def casino_server():
    """Казино на сервере (шаг 5): выключено — ни страницы, ни сокета, ни списка в лобби. Включено — игрок по сокету
    садится на два места (один слот столов), ставит, участвует в перемешке башмака, играет раунд; деньги в базе
    сходятся; плохие сообщения — ошибки, не сбой; остановка сервера посреди раунда — ставки вернулись; доказательство
    открытого башмака не отдаётся; ушёл с сайта сам — место ждёт 60 с, обрыв — 3 мин."""
    import fair
    P = server.profiles
    keep = server.CASINO_ON, server.CASINO_CFG, server.WALLET_ON
    server.fails.clear()
    try:
        server.CASINO_ON = False
        async with TestClient(TestServer(server.make_app())) as c:
            r = await c.post("/api/register", json={"name": "CasOff", "password": "secret12", "invite": "Royal Flush"})
            tok = (await r.json())["token"]
            assert (await c.get("/casino")).status == 404
            assert (await c.get("/ws/casino?c=bj1")).status == 404
            assert (await c.get("/api/casino/proof/" + "ab" * 16, headers={"X-Profile": tok})).status == 404
            assert (await (await c.get("/api/lobby", headers={"X-Profile": tok})).json())["casino"] is None
        server.CASINO_ON, server.WALLET_ON = True, True
        server.CASINO_CFG = {"enabled": True, "tables": [{"id": "bj1", "name": "Blackjack"}, {"id": "Bad id!"}]}
        async with TestClient(TestServer(server.make_app())) as c:
            assert list(server.CASINO) == ["bj1"], "id стола — только буквы и цифры"
            t = server.CASINO["bj1"]
            r = await c.post("/api/register", json={"name": "CasOn", "password": "secret12", "invite": "Royal Flush"})
            tok = (await r.json())["token"]
            pid = P.by_name("CasOn")["id"]
            assert (await c.get("/casino")).status == 200
            assert (await c.get("/ws/casino?c=nope")).status == 404
            lob = await (await c.get("/api/lobby", headers={"X-Profile": tok})).json()
            assert lob["casino"][0]["id"] == "bj1" and lob["casino"][0]["seats"] == 7
            ws = await c.ws_connect("/ws/casino?c=bj1")
            await ws.send_json({"type": "bet", "amount": 100})          # без входа — молча не принимается
            await ws.send_json({"type": "hello", "profile": tok})

            async def until(cond, what, secs=12):
                for _ in range(int(secs * 20)):
                    try:
                        m = await ws.receive_json(timeout=0.05)
                    except asyncio.TimeoutError:
                        m = None
                    if m and m.get("type") == "fair" and m.get("phase") in ("commit", "reveal"):
                        await shoe(m)
                    if m and m.get("type") == "casino":
                        last[0] = m
                    if cond(m):
                        return m
                raise AssertionError(what)
            last, mine_seed = [None], {}

            async def shoe(note):                       # браузер: свой секрет для башмака, как fair.js
                if note["phase"] == "commit":
                    seed = fair.H("ndp/phrase", "test", os.urandom(32))
                    seat = min(t.seats_of(pid))
                    mine_seed[note["id"]] = seed
                    h = fair.seed_hash(bytes.fromhex(note["id"]), bytes.fromhex(note["root"]), seat, seed).hex()
                    await ws.send_json({"type": "seed_commit", "id": note["id"], "value": h})
                elif note["id"] in mine_seed:
                    await ws.send_json({"type": "seed_reveal", "id": note["id"], "value": mine_seed[note["id"]].hex()})
            m = await until(lambda m: m and m.get("type") == "casino", "нет состояния стола")
            assert m["me"] is None and m["balance"] == P.wallet_get(pid)["balance"]
            for bad in ({"type": "sit", "seat": True}, {"type": "sit", "seat": "1"}, {"type": "bet", "amount": "1e9"},
                        {"type": "leave", "seat": 99}, {"type": "zzz"}):
                await ws.send_json(bad)
                await until(lambda m: m and m.get("type") == "error", f"нет ошибки на {bad}")
            await ws.send_json({"type": "sit", "seat": 2})
            await ws.send_json({"type": "sit", "seat": 5})
            await until(lambda m: m and m.get("type") == "casino" and m["mine"] == [2, 5], "не сел на два места")
            assert server.slots(pid) == 1, "стол казино — один слот, сколько бы мест ни было"
            lob = await (await c.get("/api/lobby", headers={"X-Profile": tok})).json()
            assert lob["casino"][0]["here"] is True and len(lob["casino"][0]["seated"]) == 2
            start = P.wallet_get(pid)["balance"]
            await ws.send_json({"type": "bets", "bets": {"2": 1000, "5": 10**9}})        # пачка: не хватает — ничего
            await until(lambda m: m and m.get("type") == "error" and m["text"] == "Not enough balance.", "нет отказа пачке")
            assert t.seats[2].bet == 0 and t.seats[5].bet == 0
            await ws.send_json({"type": "bets", "bets": {"2": 1000, "5": 2000}})         # все мои места — одним сообщением
            # обмен секретами башмака, раздача; ходы — Stand, пока раунд не кончится
            m = await until(lambda m: m and m.get("type") == "casino" and m["phase"] in ("insurance", "turns", "dealer", "done"),
                            "раунд не начался")
            assert t.shoe.shuffle.by[2] == "player", "мой секрет вошёл в башмак"
            assert P.bj_shoe_proof(t.shoe.shuffle.id.hex()) is None
            assert (await c.get(f"/api/casino/proof/{t.shoe.shuffle.id.hex()}")).status == 401
            assert (await c.get(f"/api/casino/proof/{t.shoe.shuffle.id.hex()}", headers={"X-Profile": tok})).status == 404
            health = await (await c.get("/api/health")).json()
            assert health["seated"] >= 2 or t.phase == "done", health
            if t.busy():                                      # стол на паузе после сбоя обновление сайта не держит
                t.paused = True
                assert (await (await c.get("/api/health")).json())["seated"] == health["seated"] - 2
                t.paused = False
            assert m.get("seed_seat") in (None, 2)
            for _ in range(40):
                v = last[0]
                if v["phase"] == "insurance":
                    for seat in v["can"]["insurance"]:
                        await ws.send_json({"type": "insurance", "value": False, "seat": seat})
                elif v["phase"] == "turns" and v["turn"] and v["turn"][0] in (2, 5):
                    await ws.send_json({"type": "stand", "n": v["n"]})
                elif v["phase"] in ("done", "betting", "idle"):
                    break
                await until(lambda m: m and m.get("type") == "casino" and m is not v, "стол не двигается", 20)
            assert t.history and "void" not in t.history[-1], "раунд сыгран"
            res = t.history[-1]
            assert P.wallet_get(pid)["balance"] == start + sum(st["net"] for st in res["seats"])
            assert not P.bj_audit()["bad"] and P.wallet_audit()["journal_ok"], (P.bj_audit(), P.wallet_audit())
            # шаг 7: история стола (карты и итоги — всем за столом), свои цифры, «My tables», итоги в окне игрока, журнал хозяина
            await ws.send_json({"type": "history"})
            h = await until(lambda m: m and m.get("type") == "casino_history", "нет истории")
            top = h["items"][0]
            assert top["no"] == res["no"] and top["dealer"] == res["dealer"] and not top["proof"], "башмак ещё идёт — проверки нет"
            assert [x["me"] for x in top["seats"]] == [True, True] and sum(x["net"] for x in top["seats"]) == sum(st["net"] for st in res["seats"])
            assert h["mine"]["rounds"] == 2 and h["mine"]["net"] == sum(st["net"] for st in res["seats"])
            assert "pid" not in json.dumps(h), "номера игроков в историю не уходят"
            lob = await (await c.get("/api/lobby", headers={"X-Profile": tok})).json()
            row = next(x for x in lob["my"] if x.get("casino"))
            assert row["code"] == "bj1" and row["seats"] == 2 and not row["my_turn"]
            ps = await (await c.get(f"/api/player/{pid}/stats", headers={"X-Profile": tok})).json()
            assert ps["casino"] == P.bj_my_stats(pid) and ps["casino"]["rounds"] == 2
            assert any(m["reason"].startswith("bj_") for m in P.wallet_moves(pid, 50))
            assert not any(m["reason"].startswith("bj_") for m in P.wallet_moves(pid, 50, casino=False))
            adm = await (await c.get("/api/wallet/admin?casino=0", headers=OWNER)).json()
            assert adm["casino"] and not adm["bj_audit"]["bad"] and not any(m["reason"].startswith("bj_") for m in adm["moves"])
            # второй раунд — сервер останавливается посреди него: ставка вернулась сразу
            # блэкджек крупье при десятке сверху (~2.4 %) кончает раунд сразу, без «середины» — тогда ещё раунд
            for _ in range(6):
                await until(lambda m: m and m.get("type") == "casino" and m["phase"] in ("betting", "idle"), "нет приёма ставок", 10)
                before = P.wallet_get(pid)["balance"]
                await ws.send_json({"type": "bet", "amount": 5000, "seat": 2})
                await ws.send_json({"type": "bet", "amount": 5000, "seat": 5})
                await until(lambda m: m and m.get("type") == "casino" and m["phase"] in ("insurance", "turns", "dealer", "done"),
                            "второй раунд", 12)
                if t.phase in ("insurance", "turns", "dealer"):
                    break
            assert t.phase in ("insurance", "turns", "dealer"), "шесть раундов подряд кончились сразу"
            ref = t.ref
            assert P.wallet_get(pid)["balance"] == before - 10_000
            await ws.send_json({"type": "bye"})
            await ws.close()
            await asyncio.sleep(0.2)
            assert server.casino_bye.get(pid) is True
            server.casino_online(t, time.time())
            assert all(not t.seats[i].online and t.seats[i].grace == server.CASINO_GRACE_BYE for i in t.seats_of(pid))
            server.casino_bye[pid] = False
            server.casino_online(t, time.time())
            assert all(t.seats[i].grace == server.CASINO_GRACE_DROP for i in t.seats_of(pid))
        assert P.db.execute("SELECT status FROM bj_rounds WHERE ref = ?", (ref,)).fetchone()[0] == "void"
        server.casino_setup()                                 # «перезапуск»: история стола — из базы
        hist = list(server.CASINO["bj1"].history)
        assert hist[-1].get("void") and any(r.get("no") == res["no"] and r.get("dealer") == res["dealer"] for r in hist)
        assert P.wallet_get(pid)["balance"] == before, "остановка посреди раунда — ставки вернулись"
        assert P.wallet_audit()["journal_ok"] and not P.bj_audit()["bad"]
    finally:
        server.CASINO_ON, server.CASINO_CFG, server.WALLET_ON = keep
        server.CASINO.clear()
    print("казино на сервере: выключено — 404; включено — два места один слот, перемешка с моим секретом, раунд, "
          "деньги сходятся, остановка = возврат, офлайн 60 с / 3 мин: OK")


def rush_store():
    """Diddy Rush в базе: ставка списана и раунд открыт одной транзакцией; плохие ставки и чужой отпечаток зерна —
    ничего не записано; не хватает фишек — ничего; один открытый раунд на игрока; машина — проигрыш на её полосе;
    последняя полоса — выигрыш сам; забрать дважды нельзя; сверки сходятся; удалённый посреди раунда — без сбоя."""
    import random
    import rush
    P = server.profiles
    pids = []
    for n in ("RushA", "RushB"):
        P.db.execute("INSERT INTO profiles (name, name_key, password, created) VALUES (?, ?, 'x', ?)", (n, n.casefold(), time.time()))
        pids.append(P.by_name(n)["id"])
    P.db.commit()
    a, b = pids
    base = P.wallet_audit()["drift"]
    seed = lambda: os.urandom(32).hex()          # noqa: E731
    lock = P.rush_lock(a)
    assert lock == P.rush_lock(a) and len(lock) == 64, "отпечаток не меняется, пока не сыграли"
    start_bal = P.wallet_get(a)["balance"] if P.wallet_get(a) else None
    for bad in [("nope", 100), ("easy", 99), ("easy", True), ("easy", "100"), ("easy", 100.0), ("easy", -5)]:
        try:
            P.rush_start(a, bad[0], bad[1], seed(), lock)
            raise AssertionError(f"ставка {bad} прошла")
        except P.RushError:
            pass
    for cs, lk in [("zz" * 32, lock), (seed()[:62], lock), (seed(), "ab" * 32), (seed(), None)]:
        try:
            P.rush_start(a, "easy", 100, cs, lk)
            raise AssertionError("плохой секрет или чужой отпечаток прошли")
        except P.RushError:
            pass
    assert P.rush_open(a) is None and P.db.execute("SELECT COUNT(*) FROM rush_rounds").fetchone()[0] == 0
    bal = P.wallet_get(a)["balance"]
    assert start_bal in (None, bal)
    try:
        P.rush_start(a, "easy", bal + 1, seed(), lock)
        raise AssertionError("ставка больше баланса прошла")
    except P.WalletShort:
        pass
    assert P.wallet_get(a)["balance"] == bal and P.rush_lock(a) == lock and P.rush_open(a) is None, "нехватка — ничего не записано"

    r = P.rush_start(a, "medium", 1000, seed(), lock)
    assert r["status"] == "open" and r["step"] == 0 and P.wallet_get(a)["balance"] == bal - 1000
    assert P.rush_lock(a) != lock, "после ставки — новое зерно"
    try:
        P.rush_start(a, "easy", 100, seed(), P.rush_lock(a))
        raise AssertionError("второй раунд при открытом")
    except P.RushError:
        pass
    try:
        P.rush_cashout(a)
        raise AssertionError("забрать до первого прыжка")
    except P.RushError:
        pass
    assert P.rush_proof(r["ref"]) is None, "зерно идущего раунда не отдаём"

    rnd = random.Random(11)
    played = {"won": 0, "lost": 0, "top": 0}
    for i in range(160):
        pid = pids[i % 2]
        if P.rush_open(pid) is None:
            mode = rnd.choice(list(rush.MODES)) if i % 5 else "easy"
            P.rush_start(pid, mode, rnd.choice([100, 150, 999, 5000]), seed(), P.rush_lock(pid))
        r = P.rush_open(pid)
        want = rush.lanes(r["mode"]) + 5 if r["mode"] == "easy" and i % 5 == 0 else rnd.randint(1, 6)   # easy: до конца
        while r["status"] == "open" and r["step"] < want:
            before = r["step"]
            r = P.rush_step(pid)
            assert r["step"] == before + 1
        if r["status"] == "open":
            r = P.rush_cashout(pid)
            assert r["payout"] == rush.payout(r["bet"], r["mode"], r["step"])
        played[r["status"]] += 1
        if r["status"] == "lost":
            assert r["step"] == r["crash"] and r["payout"] == 0
        elif r["step"] == rush.lanes(r["mode"]):
            played["top"] += 1                    # последняя полоса: выигрыш забран сам
        try:
            P.rush_step(pid)
            raise AssertionError("прыжок после конца раунда")
        except P.RushError:
            pass
        try:
            P._rush_finish(r, "won", r["step"], 10 ** 9, time.time())
            raise AssertionError("раунд закончили дважды")
        except P.RushError:
            pass
        assert rush.check(P.rush_proof(r["ref"])) == []
    assert played["won"] and played["lost"] and played["top"], played
    for pid in pids:
        moves = P.db.execute("SELECT COALESCE(SUM(delta), 0) FROM chip_moves WHERE pid = ? AND reason LIKE 'rush_%'", (pid,)).fetchone()[0]
        st = P.rush_my_stats(pid)
        assert st["net"] == moves, (st, moves)
        assert all(rush.check(p) == [] for p in P.rush_history(pid))
    assert P.wallet_audit()["journal_ok"] and P.wallet_audit()["drift"] == base, P.wallet_audit()
    assert not P.rush_audit()["bad"]
    # подделка в базе ловится сверкой
    rid = P.db.execute("SELECT id FROM rush_rounds WHERE status = 'won' LIMIT 1").fetchone()[0]
    P.db.execute("UPDATE rush_rounds SET payout = payout + 1 WHERE id = ?", (rid,))
    assert P.rush_audit()["bad"]
    P.db.execute("UPDATE rush_rounds SET payout = payout - 1 WHERE id = ?", (rid,))
    P.db.commit()
    assert not P.rush_audit()["bad"]
    # удалили игрока посреди раунда: сверки без сбоя, его зерна больше нет
    if P.rush_open(b) is None:
        P.rush_start(b, "easy", 100, seed(), P.rush_lock(b))
    P.delete_profile(b)
    assert not P.rush_audit()["bad"] and P.wallet_audit()["journal_ok"]
    assert P.db.execute("SELECT COUNT(*) FROM rush_next WHERE pid = ?", (b,)).fetchone()[0] == 0
    print(f"Diddy Rush в базе: ставка/прыжок/забрать, нехватка и плохие ставки без записи, {played} — сверки сходятся: OK")


async def rush_server():
    """Diddy Rush на сервере: выключен — 404 и в лобби None; включён — страница, состояние, ставка с отпечатком зерна,
    зерно и полоса машины не видны, пока раунд идёт; пять «забрать» сразу — платят один раз; после «перезапуска»
    раунд ждёт игрока на той же полосе; доказательство законченного раунда проверяется."""
    import rush
    P = server.profiles
    keep = server.RUSH_ON, server.RUSH_CFG, server.WALLET_ON
    server.fails.clear()
    try:
        server.RUSH_ON = False
        async with TestClient(TestServer(server.make_app())) as c:
            r = await c.post("/api/register", json={"name": "RushOff", "password": "secret12", "invite": "Royal Flush"})
            H = {"X-Profile": (await r.json())["token"]}
            r = await c.get("/rush", allow_redirects=False)            # страница: в лобби на NDP Originals, не голый 404
            assert r.status == 302 and r.headers["Location"] == "./#originals"
            assert (await c.get("/api/rush", headers=H)).status == 404
            assert (await c.post("/api/rush/start", json={}, headers=H)).status == 404
            assert (await (await c.get("/api/lobby", headers=H)).json())["rush"] is None
        server.RUSH_ON, server.WALLET_ON, server.RUSH_CFG = True, True, {"enabled": True}
        async with TestClient(TestServer(server.make_app())) as c:
            r = await c.post("/api/register", json={"name": "RushOn", "password": "secret12", "invite": "Royal Flush"})
            H = {"X-Profile": (await r.json())["token"]}
            pid = P.by_name("RushOn")["id"]
            assert (await c.get("/rush")).status == 200
            assert (await c.get("/api/rush")).status == 401
            st = await (await c.get("/api/rush", headers=H)).json()
            assert st["rtp"] == 98 and st["min"] == 100 and st["round"] is None and st["modes"]["hard"]["lanes"] == 20
            assert st["modes"]["medium"]["table"][0] == 111 and st["modes"]["diddy"]["chance"] == 40
            bal = st["wallet"]["balance"]
            assert (await c.post("/api/rush/start", data="{}", headers=H)).status == 400, "только JSON"
            assert (await c.post("/api/rush/nope", json={}, headers=H)).status == 404
            body = {"mode": "medium", "bet": 1000, "client_seed": os.urandom(32).hex(), "lock": "ab" * 32}
            r = await c.post("/api/rush/start", json=body, headers=H)
            assert r.status == 409 and "seed changed" in (await r.json())["error"]
            r = await c.post("/api/rush/start", json={**body, "bet": bal + 1, "lock": st["lock"]}, headers=H)
            assert r.status == 409 and "Not enough" in (await r.json())["error"]
            r = await c.post("/api/rush/start", json={**body, "bet": 10 ** 30, "lock": st["lock"]}, headers=H)
            assert r.status == 409 and "too big" in (await r.json())["error"], "нелепая ставка — понятный отказ, не 500"

            async def run_to_step_one():
                """Ставки, пока первый прыжок не окажется удачным (на medium машина на 1-й полосе — 12%)."""
                for _ in range(40):
                    st = await (await c.get("/api/rush", headers=H)).json()
                    r = await c.post("/api/rush/start", json={**body, "lock": st["lock"], "client_seed": os.urandom(32).hex()}, headers=H)
                    assert r.status == 200, await r.text()
                    j = await r.json()
                    assert "server_seed" not in json.dumps(j) and "crash" not in j["round"], "зерно и полоса тайные, пока раунд идёт"
                    assert j["round"]["status"] == "open" and j["wallet"]["balance"] == P.wallet_get(pid)["balance"]
                    r = await c.post("/api/rush/step", json={}, headers=H)
                    j = await r.json()
                    if j["round"]["status"] == "open":
                        assert j["round"]["cashout"] == 1110
                        return j["round"]
                    assert j["round"]["status"] == "lost" and rush.check(j["round"]["proof"]) == []
                raise AssertionError("40 раз подряд сбили на первой полосе")
            rd = await run_to_step_one()
            lob = await (await c.get("/api/lobby", headers=H)).json()
            assert lob["rush"]["playing"] >= 1
            no = rd["ref"].split(":")[1]
            assert (await c.get(f"/api/rush/proof/{no}", headers=H)).status == 404, "идущий раунд — без доказательства"
            before = P.wallet_get(pid)["balance"]
            rs = await asyncio.gather(*[c.post("/api/rush/cashout", json={}, headers=H) for _ in range(5)])
            assert sorted(x.status for x in rs) == [200, 409, 409, 409, 409]
            assert P.wallet_get(pid)["balance"] == before + 1110, "забрали один раз"
            proof = await (await c.get(f"/api/rush/proof/{no}", headers=H)).json()
            assert proof["status"] == "won" and rush.check(proof) == []
            r = await c.post("/api/register", json={"name": "RushOther", "password": "secret12", "invite": "Royal Flush"})
            H2 = {"X-Profile": (await r.json())["token"]}
            assert (await c.get(f"/api/rush/proof/{no}", headers=H2)).status == 404, "чужой раунд по номеру не открывается"
            rd = await run_to_step_one()                     # раунд, который «переживёт перезапуск»
        async with TestClient(TestServer(server.make_app())) as c:     # «перезапуск»: раунд ждёт на той же полосе
            st = await (await c.get("/api/rush", headers=H)).json()
            assert st["round"] and st["round"]["ref"] == rd["ref"] and st["round"]["step"] == 1 and st["round"]["status"] == "open"
            assert any(p["status"] == "won" for p in st["history"]) and st["mine"]["rounds"] >= 1
            r = await c.post("/api/rush/cashout", json={}, headers=H)
            assert r.status == 200 and (await r.json())["round"]["payout"] == 1110
            stats = await (await c.get(f"/api/player/{pid}/stats?kind=cash", headers=H)).json()
            assert stats["rush"]["rounds"] == st["mine"]["rounds"] + 1
        assert P.wallet_audit()["journal_ok"] and not P.rush_audit()["bad"]
    finally:
        server.RUSH_ON, server.RUSH_CFG, server.WALLET_ON = keep
    print("Diddy Rush на сервере: выключен — 404; ставка с отпечатком, тайное зерно, пять «забрать» — один раз, "
          "раунд ждёт после перезапуска, доказательство: OK")


def slot_store():
    """Le Diddy в базе: спин — списание, запись и выигрыш одной транзакцией; плохие ставки, чужой отпечаток и нехватка
    фишек — ничего не записано; каждый способ играть (5) списывает свою цену; сверки сходятся; подделка ловится."""
    import slot
    P = server.profiles
    P.db.execute("INSERT INTO profiles (name, name_key, password, created) VALUES (?, ?, 'x', ?)", ("SlotA", "slota", time.time()))
    P.db.commit()
    pid = P.by_name("SlotA")["id"]
    base = P.wallet_audit()["drift"]
    seed = lambda: os.urandom(32).hex()          # noqa: E731
    lock = P.slot_lock(pid)
    assert lock == P.slot_lock(pid) and len(lock) == 64
    for bad in [("nope", 100), ("spin", 99), ("spin", True), ("spin", "100"), ("spin", 100.0), ("spin", 10**30), ("white", 10**12 + 1)]:
        try:
            P.slot_spin(pid, bad[0], bad[1], seed(), lock)
            raise AssertionError(f"ставка {bad} прошла")
        except P.SlotError:
            pass
    for cs, lk in [("zz" * 32, lock), (seed(), "ab" * 32), (seed(), None)]:
        try:
            P.slot_spin(pid, "spin", 100, cs, lk)
            raise AssertionError("плохой секрет или чужой отпечаток")
        except P.SlotError:
            pass
    bal = P.wallet_get(pid)["balance"]
    try:
        P.slot_spin(pid, "white", bal // 250 + 1, seed(), lock)
        raise AssertionError("бонус дороже баланса")
    except P.WalletShort:
        pass
    assert P.wallet_get(pid)["balance"] == bal and P.slot_lock(pid) == lock
    assert P.db.execute("SELECT COUNT(*) FROM slot_spins").fetchone()[0] == 0
    spent = won = 0
    for i in range(60):
        mode = ["spin", "hunt", "spot", "after", "white"][i % 5] if i < 10 else "spin"
        before = P.wallet_get(pid)["balance"]
        row, res = P.slot_spin(pid, mode, 100 + i, seed(), P.slot_lock(pid))
        assert row["cost"] == (100 + i) * slot.MODES[mode] and row["payout"] == slot.payout(100 + i, res["x100"])
        assert P.wallet_get(pid)["balance"] == before - row["cost"] + row["payout"]
        assert (res["bonus"] is not None) == bool(row["bonus"]) and slot.check(P.slot_proof(row["ref"])) == []
        spent += row["cost"]
        won += row["payout"]
    st = P.slot_my_stats(pid)
    assert st["rounds"] == 60 and st["net"] == won - spent and st["wagered"] == spent
    assert len(P.slot_history(pid)) == 20 and P.slot_history(pid)[0]["ref"] == row["ref"]
    assert P.wallet_audit()["journal_ok"] and P.wallet_audit()["drift"] == base
    assert not P.slot_audit()["bad"]
    P.db.execute("UPDATE slot_spins SET x100 = x100 + 1 WHERE id = (SELECT MAX(id) FROM slot_spins)")
    assert P.slot_audit()["bad"], "подделку итога ловит пересчёт из зёрен"
    P.db.execute("UPDATE slot_spins SET x100 = x100 - 1, payout = payout + 5 WHERE id = (SELECT MAX(id) FROM slot_spins)")
    assert P.slot_audit()["bad"], "подделку выплаты ловит сверка денег"
    P.db.execute("UPDATE slot_spins SET payout = payout - 5 WHERE id = (SELECT MAX(id) FROM slot_spins)")
    P.db.commit()
    assert not P.slot_audit()["bad"]
    P.delete_profile(pid)
    assert not P.slot_audit()["bad"] and P.db.execute("SELECT COUNT(*) FROM slot_next WHERE pid = ?", (pid,)).fetchone()[0] == 0
    print("Le Diddy в базе: спин одной транзакцией, 5 способов играть, нехватка и плохие ставки без записи, сверки: OK")


async def slot_server():
    """Le Diddy на сервере: выключен — 404 и в лобби None; включён — страница, состояние с таблицей выплат, спин
    с отпечатком зерна, ответ — весь розыгрыш; пять спинов сразу с одним отпечатком — проходит один; повтор своего
    спина — тот же розыгрыш, чужого — нет; доказательство проверяется."""
    import slot
    P = server.profiles
    keep = server.SLOT_ON, server.SLOT_CFG, server.WALLET_ON
    server.fails.clear()
    try:
        server.SLOT_ON = False
        async with TestClient(TestServer(server.make_app())) as c:
            r = await c.post("/api/register", json={"name": "SlotOff", "password": "secret12", "invite": "Royal Flush"})
            H = {"X-Profile": (await r.json())["token"]}
            r = await c.get("/slot", allow_redirects=False)
            assert r.status == 302 and r.headers["Location"] == "./#originals", "выключен — в лобби, на NDP Originals"
            assert (await c.get("/api/slot", headers=H)).status == 404
            assert (await c.post("/api/slot/spin", json={}, headers=H)).status == 404
            assert (await (await c.get("/api/lobby", headers=H)).json())["slot"] is None
        server.SLOT_ON, server.WALLET_ON, server.SLOT_CFG = True, True, {"enabled": True}
        async with TestClient(TestServer(server.make_app())) as c:
            r = await c.post("/api/register", json={"name": "SlotOn", "password": "secret12", "invite": "Royal Flush"})
            H = {"X-Profile": (await r.json())["token"]}
            r = await c.post("/api/register", json={"name": "SlotOther", "password": "secret12", "invite": "Royal Flush"})
            H2 = {"X-Profile": (await r.json())["token"]}
            pid = P.by_name("SlotOn")["id"]
            assert (await c.get("/slot")).status == 200
            assert (await c.get("/api/slot")).status == 401
            st = await (await c.get("/api/slot", headers=H)).json()
            assert st["rtp"] == 98 and st["min"] == 100 and st["max_x"] == 10_000 and st["modes"]["white"] == 250
            assert len(st["pay"]["shades"]) == 7 and st["history"] == []
            assert (await c.post("/api/slot/spin", data="{}", headers=H)).status == 400
            assert (await c.post("/api/slot/spin", data="")).status == 401, "без входа — 401, даже с пустым телом"
            r = await c.post("/api/slot/spin", json={"mode": "spin", "bet": 10**30, "client_seed": os.urandom(32).hex(), "lock": st["lock"]}, headers=H)
            assert r.status == 409 and "too big" in (await r.json())["error"], "огромная ставка — понятный отказ, не 500"
            body = {"mode": "spin", "bet": 100, "client_seed": os.urandom(32).hex(), "lock": "ab" * 32}
            r = await c.post("/api/slot/spin", json=body, headers=H)
            assert r.status == 409 and "seed changed" in (await r.json())["error"]
            bal = P.wallet_get(pid)["balance"]
            rs = await asyncio.gather(*[c.post("/api/slot/spin", json={**body, "lock": st["lock"]}, headers=H) for _ in range(5)])
            assert sorted(x.status for x in rs) == [200, 409, 409, 409, 409], "один отпечаток — один спин"
            j = await next(x for x in rs if x.status == 200).json()
            assert j["spin"]["base"]["grid"] and j["proof"]["ref"].startswith("slot:") and slot.check(j["proof"]) == []
            assert j["wallet"]["balance"] == bal - 100 + j["proof"]["payout"] == P.wallet_get(pid)["balance"]
            assert j["lock"] != st["lock"]
            r = await c.post("/api/slot/spin", json={"mode": "after", "bet": 100, "client_seed": os.urandom(32).hex(), "lock": j["lock"]}, headers=H)
            k = await r.json()
            assert r.status == 200 and k["spin"]["bonus"]["kind"] == "after" and k["proof"]["cost"] == 10_000
            no = k["proof"]["ref"].split(":")[1]
            rp = await (await c.get(f"/api/slot/replay/{no}", headers=H)).json()
            assert rp["spin"] == k["spin"], "повтор — тот же розыгрыш"
            assert (await c.get(f"/api/slot/replay/{no}", headers=H2)).status == 404, "чужой спин не повторить"
            assert (await (await c.get(f"/api/slot/proof/{no}", headers=H)).json())["x100"] == k["spin"]["x100"]
            assert (await c.get(f"/api/slot/proof/{no}", headers=H2)).status == 404, "чужое доказательство по номеру — нет"
            server.fails[f"slotreplay:{pid}"] = [time.time()] * 600
            assert (await c.get(f"/api/slot/replay/{no}", headers=H)).status == 429, "повторы — не чаще 600 за 10 минут"
            server.fails.pop(f"slotreplay:{pid}")
            lob = await (await c.get("/api/lobby", headers=H)).json()
            assert lob["slot"]["playing"] >= 1
            stats = await (await c.get(f"/api/player/{pid}/stats?kind=cash", headers=H)).json()
            assert stats["slot"]["rounds"] == 2
        assert P.wallet_audit()["journal_ok"] and not P.slot_audit()["bad"]
    finally:
        server.SLOT_ON, server.SLOT_CFG, server.WALLET_ON = keep
    print("Le Diddy на сервере: выключен — 404; спин и покупка бонуса, один отпечаток — один спин, повтор, доказательство: OK")


def parked_games():
    """Казино, AoF и баланс Đ убраны с сайта (PARKED): даже если в настройке живого сайта они включены."""
    import subprocess, sys
    conf = json.load(open(os.environ["POKER_CONFIG"], encoding="utf-8"))
    conf.update(wallet=True, casino={"enabled": True}, rush={"enabled": True}, slot={"enabled": True})
    d = temp_dir("poker-parked-")
    path = os.path.join(d, "config.json")
    with open(path, "w", encoding="utf-8") as f:
        json.dump(conf, f)
    code = ("import server as s; s.casino_setup(); "
            "print(s.WALLET_ON, s.CASINO_ON, s.RUSH_ON, s.SLOT_ON, len(s.CASINO), sum(t.aof for t in s.TABLES.values()), len(s.TABLES))")
    env = {**os.environ, "POKER_CONFIG": path, "POKER_DATA": d}
    cash = sum(not t.get("aof") for t in conf["tables"])
    for show, want in (("", f"False False False False 0 0 {cash}"), ("1", f"True True True True 1 {len(conf['tables']) - cash} {len(conf['tables'])}")):
        out = subprocess.run([sys.executable, "-c", code], env={**env, "POKER_SHOW_PARKED": show}, capture_output=True, text=True,
                             cwd=os.path.dirname(os.path.abspath(__file__)))
        assert out.returncode == 0 and out.stdout.split("\n")[-2] == want, (show, out.stdout, out.stderr[-500:])
    print("казино, AoF и баланс убраны с сайта и возвращаются одним выключателем: OK")


def stats_reset():
    """Сброс статистики: цифры игрока, счётчики и лидеры турниров — с нуля; раздачи, итоги и баланс остаются."""
    P = server.profiles
    asyncio.run(P.register("ResetMe", "secret12", None, owner=True))
    pid, now = P.by_name("ResetMe")["id"], time.time()

    def hand(t):
        hid = P.db.execute("INSERT INTO hands (t, kind, tid, test, tbl, no, game, seats, dealt, bomb, boards, bb, v, raw) "
                           "VALUES (?, 'cash', NULL, 0, '1', 1, 'nlhe', 7, 2, 0, 1, 10, 1, x'00')", (t,)).lastrowid
        cols = [r[1] for r in P.db.execute("PRAGMA table_info(hand_players)")]
        val = {"hand_id": hid, "pid": pid, "t": t, "kind": "cash", "game": "nlhe", "pos": "BTN"}
        P.db.execute(f"INSERT INTO hand_players ({', '.join(cols)}) VALUES ({', '.join('?' * len(cols))})", [val.get(c, 0) for c in cols])
        P.db.commit()

    def cup(name):
        tid = P.mtt_create(name, {}, status="draft")
        P.mtt_record_results(tid, [{"pid": pid, "name": "ResetMe", "place": 1, "points": 5, "trophy": 1, "rebuys": 0,
                                    "prize": 1000, "paid": 500}])
        P.mtt_update(tid, status="finished")
        return tid
    hand(now)
    old = cup("Before reset")
    P.db.execute("INSERT INTO stats (pid, hands, wins, profit) VALUES (?, 5, 2, 300) "
                 "ON CONFLICT(pid) DO UPDATE SET hands = 5, wins = 2, profit = 300", (pid,))
    P.db.commit()
    balance = P.wallet_get(pid)
    hands = P.db.execute("SELECT COUNT(*) FROM hands").fetchone()[0]
    assert P.player_stats_cached(pid, "cash", "all", 0)["hands"] == 1
    assert [x for x in P.mtt_leaderboard() if x["id"] == pid]
    time.sleep(0.01)
    P.reset_stats()
    assert P.player_stats_cached(pid, "cash", "all", 0)["hands"] == 0, "и память цифр тоже сброшена"
    assert P.player_stats(pid, "cash", now - 3600)["hands"] == 0
    assert not P.mtt_leaderboard() and P.hands_since() == P.stats_since()
    assert tuple(P.db.execute("SELECT hands, wins, profit FROM stats WHERE pid = ?", (pid,)).fetchone()) == (0, 0, 0)
    assert P.db.execute("SELECT COUNT(*) FROM hands").fetchone()[0] == hands and P.mtt_results(old), "история остаётся"
    assert P.wallet_get(pid) == balance, "баланс не меняется"
    time.sleep(0.01)
    hand(time.time())
    cup("After reset")
    assert P.player_stats(pid, "cash")["hands"] == 1
    assert [x["played"] for x in P.mtt_leaderboard() if x["id"] == pid] == [1]
    print("сброс статистики: всё с нуля, раздачи, итоги турниров и балансы на месте: OK")


def main():
    asyncio.run(run())
    asyncio.run(health())
    seats_from_config()
    asyncio.run(lobby_chat())
    asyncio.run(news())
    asyncio.run(throws())
    asyncio.run(diddy())
    old_database()
    mtt_storage()
    client_ips()
    asyncio.run(holds())
    asyncio.run(multi_tables())
    asyncio.run(my_tables_push())
    asyncio.run(window_close())
    asyncio.run(tab_roles())
    asyncio.run(cash_restart())
    names_look_alike()
    hand_log()
    mtt_many_core()
    mtt_restart_many()
    mtt_diddy()
    asyncio.run(stats_api())
    asyncio.run(mtt_server())
    asyncio.run(mtt_api_many())
    asyncio.run(mtt_windows_many())
    asyncio.run(mtt_rebuy_seat())
    asyncio.run(chat_ids())
    stale_seat()
    asyncio.run(mtt_inputs())
    asyncio.run(fair_shuffle())
    wallet_store()
    asyncio.run(wallet_api())
    asyncio.run(wallet_tables())
    wallet_fuzz()
    asyncio.run(wallet_owner_api())
    asyncio.run(wallet_stuck_queue())
    asyncio.run(lobby_sit())
    asyncio.run(wallet_offload())
    rescale_script()
    asyncio.run(pid_not_reused())
    casino_store()
    asyncio.run(casino_server())
    rush_store()
    asyncio.run(rush_server())
    slot_store()
    asyncio.run(slot_server())
    asyncio.run(mtt_admin_role())
    asyncio.run(mtt_edit_and_currency())
    parked_games()
    stats_reset()                                # последним: сбрасывает статистику всей тестовой базы
    assert not DISK_ERRORS, "база не смогла записать (диск полон?): " + "; ".join(DISK_ERRORS[:3])
    print("accounts ok")


if __name__ == "__main__":
    main()
