"""Покер для друзей — сервер. Несколько постоянных столов (кэш-игра), список — в config.json.

Адреса (nginx добавляет спереди /poker; общего пароля больше нет — у каждого свой аккаунт):
  /                 лобби: вход / регистрация (по коду приглашения), ник, фото, таблица лидеров
  /table?t=<id>     страница стола
  /ws?t=<id>        «живая» связь со столом (WebSocket)
  /api/...          лобби: аккаунт, фото, лидеры, инструменты хозяина
  /avatar/<файл>    фото профилей
  /static/...       стили и скрипты страниц

Настройки столов (название, блайнды, минимальный вход, время на ход): /etc/poker/config.json
Столы живут в памяти: после перезапуска службы столы пустые, все садятся заново.
Один игрок может сидеть только за одним столом.
"""
import asyncio
import collections
import ipaddress
import itertools
import json
import math
import os
from collections import deque
import re
import secrets
import time
import traceback
from pathlib import Path

from aiohttp import WSMsgType, web

import blackjack
import rush
import slot
import profiles
import tournament
import engine
import handstats
from engine import Table, equity

BASE = Path(__file__).resolve().parent
STATIC = BASE / "static"
# Настройки столов. На сервере — /etc/poker/config.json; у разработчика на своём компьютере
# (если того файла нет) берётся config.example.json из этой папки. Можно указать свой: POKER_CONFIG=путь
CONFIG = Path(os.environ.get("POKER_CONFIG") or "/etc/poker/config.json")
if not CONFIG.exists():
    CONFIG = BASE / "config.example.json"
HOST, PORT = "127.0.0.1", int(os.environ.get("POKER_PORT", "5300"))
# POKER_DEV=1 — режим разработки на своём компьютере: ты считаешься хозяином (можно обнулять итоги и статистику).
# На сервере эта переменная не задана — хозяина определяет вход через сайт.
DEV = os.environ.get("POKER_DEV") == "1"
MAX_CONNECTIONS = 120          # сокетов на весь сервер (7 друзей × (лобби + до 8 столов) = 63 + запасные вкладки)
MAX_PER_PROFILE = 12           # открытых вкладок одного профиля (после входа): лобби + 8 столов + 3 запасные
MAX_PER_IP = 40                # сокетов с одного адреса (до входа; несколько друзей бывают за одним роутером)
MAX_NO_LOGIN = 20              # сокетов без входа на весь сервер (честная вкладка входит сразу)
LOGIN_WAIT = 3                 # сколько секунд ждать «hello» с ключом входа, потом закрыть
MSG_PER_SECOND = 20            # сообщений в секунду с одной вкладки; лишние отбрасываем (живой игрок шлёт 1–2)

cfg = json.loads(CONFIG.read_text(encoding="utf-8"))
# Казино (NDP Originals), All-in or Fold и баланс Đ убраны с сайта (решение Саши 2026-12-26, переделка сайта). Код и данные
# (в том числе суммы игроков) целы: вернуть — PARKED = False. Настройку живого сайта менять не нужно.
# Тесты включают их через POKER_SHOW_PARKED=1.
PARKED = os.environ.get("POKER_SHOW_PARKED") != "1"
# Баланс игровых фишек Đ (кошелёк): выключатель "wallet": true/false (по умолчанию выключен). Выключен — столы
# бесплатные, как раньше. Сумма старта, сколько и раз в сколько часов можно забрать — тоже в настройке.
WALLET_ON = cfg.get("wallet") is True and not PARKED
# Админы турниров (решение Саши): id игроков, которым можно ТОЛЬКО пульт турниров (/mtt-admin).
# Всё остальное хозяйское (баланс, новости, приглашения, игроки, обновление сайта) — по-прежнему только хозяину.
MTT_ADMINS = frozenset(x for x in (cfg.get("mtt_admins") or []) if isinstance(x, int) and not isinstance(x, bool))
profiles.wallet_setup(start=cfg.get("wallet_start", 100_000), claim=cfg.get("wallet_claim", 50_000),
                      hours=cfg.get("wallet_claim_hours", 1))
# Список столов. Старый формат (один стол без "tables") тоже понимаем.
TABLE_CFG = cfg.get("tables") or [{"id": "main", "name": "Main", "small_blind": cfg["small_blind"],
                                   "big_blind": cfg["big_blind"], "min_buyin": cfg["min_buyin"]}]
TABLES = {}
for tc in TABLE_CFG:
    if PARKED and tc.get("aof"):
        continue                           # фишки, оставшиеся за таким столом, вернёт на баланс restore_cash
    try:
        t = Table(tc["id"], tc["small_blind"], tc["big_blind"], tc["min_buyin"],
                  tc.get("max_buyin", cfg.get("max_buyin", 1_000_000)), tc.get("turn_seconds", cfg.get("turn_seconds", 10)),
                  game=tc.get("game", "nlhe"), bomb_bb=tc.get("bomb_bb", 0), double_board=tc.get("double_board", False),
                  seats=tc.get("seats", cfg.get("seats", 7)),      # мест за столом: 7, у heads-up — 2
                  aof=tc.get("aof", False), aof_stack=tc.get("aof_stack", 0))   # All-in or Fold: фиксированный стек
    except (KeyError, TypeError, ValueError, AssertionError) as exc:
        # Ошибка в настройке одного стола не роняет весь сайт: этот стол пропускаем, остальные работают
        print(f"config: table {tc.get('id')!r} skipped: {exc}", flush=True)
        continue
    t.name = tc.get("name", tc["id"])
    t.vip = bool(tc.get("vip"))            # VIP-стол: крупные ставки, свой вид (сукно Ember); ходы обычные
    # варианты входа/докупки, например [10000, 15000, 20000]; у AoF — только его стек
    t.buyins = [t.aof_stack] if t.aof else tc.get("buyins", cfg.get("buyins"))
    t.chat = deque(maxlen=60)              # последние сообщения чата этого стола (в памяти, как и стол)
    t.equity_task = None
    t.fair = True                          # честная перемешка: секреты игроков + доказательство (fair.py)
    t.on_hand_end = lambda hand: hand_done(hand)   # (hand_done ниже) после каждой раздачи — в статистику за всё время и снимок стола
    t.on_hand_log = lambda table, hand: log_hand(table, hand)          # вся раздача — в базу (статистика игроков)
    t.on_show_log = lambda table, hand, seat: log_shown(table, hand, seat)
    t.wallet_debits = []                   # баланс Đ: доливы AoF, ещё не записанные в базу (пишутся вместе со снимком)
    t.pay_topup = (lambda tt: lambda p, amount: pay_topup(tt, p, amount))(t)
    t.offload_ok = lambda: WALLET_ON       # баланс выключили — Auto offload у уже сидящих тоже не работает   # (pay_topup ниже) долив AoF — с баланса
    TABLES[t.code] = t
DEFAULT_TABLE = next(iter(TABLES))
connections = set()
outbox = []                     # (стол, сообщение) — разослать всем за этим столом (например, новое в чате)
lobby_outbox = []               # сообщение — разослать всем, у кого открыто лобби (общий чат)
LOBBY_CHAT_PER_MINUTE = 20      # не больше 20 сообщений в минуту от одного человека (со всех вкладок)
lobby_chat_times = {}           # pid -> времена последних сообщений
THROWABLES = ("clap", "poop")   # чем можно кинуть в соперника (рисунки — в throwables.js, те же названия)
THROW_PAUSE = 1.5               # кидать не чаще раза в 1,5 с (со всех вкладок)
last_throws = {}                # pid -> когда кинул последний раз


# ---------- казино: блэкджек (план architect_casino-blackjack_2026-12-01) ----------
# Выключатель "casino": {"enabled": false, "tables": [{"id": "bj1", "name": "Blackjack", "min": 100, "max": 100000}]}.
# Работает только вместе с балансом Đ (wallet): ставки — с баланса. Выключено — ни страницы, ни сокета, ни списка.
# Деньги пишет profiles.BjBank сразу и ДО изменения стола; сбой посреди раунда — при запуске раунд отменён, ставки
# вернулись (bj_recover, решение Саши). Места после перезапуска не восстанавливаем.
CASINO_CFG = cfg.get("casino") if isinstance(cfg.get("casino"), dict) else {}
CASINO_ON = CASINO_CFG.get("enabled") is True and WALLET_ON
CASINO = {}                     # код стола -> blackjack.Table
CASINO_GRACE_BYE = 60           # закрыл сайт сам — место за столом казино ждёт 60 с (решение Саши 2026-12-01)
CASINO_GRACE_DROP = 180         # связь оборвалась — 3 минуты; посреди своего раунда доигрывает по таймеру
casino_bye = {}                 # pid -> последняя закрытая вкладка сказала «ухожу» (True) или связь оборвалась
casino_sent = {}                # код стола -> (версия стола, шаг перемешки), что уже разослали
casino_bal = {}                 # pid -> последний разосланный баланс (казино его меняет — шлём лобби и вкладкам)


def casino_setup():
    """Столы казино из настройки (id стабильные: по ним ref раундов в журнале). Номера раундов и башмаков —
    продолжаем после перезапуска, чтобы ref не повторялся."""
    CASINO.clear()
    if not CASINO_ON:
        return
    bank = profiles.BjBank()
    for tc in CASINO_CFG.get("tables") or [{"id": "bj1", "name": "Blackjack"}]:
        code = str(tc.get("id") or "")
        if not re.fullmatch(r"[a-z0-9]{1,12}", code) or code in CASINO:
            continue
        t = blackjack.Table(code, bank, name=str(tc.get("name") or "Blackjack")[:40],
                            min_bet=int(tc.get("min", 100)), max_bet=int(tc.get("max") or 0) or None)   # нет max / 0 — без предела
        t.round_no, t.shoe_no = profiles.bj_last(code)
        t.history.extend(profiles.bj_recent(code, blackjack.HISTORY))   # история раундов переживает перезапуск
        t.on_error = log_error          # сбой стола — в журнал; раунд при этом отменяется с возвратом
        CASINO[code] = t


def casino_of(pid):
    """За каким столом казино сидит игрок (одно или несколько мест), или None."""
    for t in CASINO.values():
        if t.seats_of(pid):
            return t
    return None


def casino_view(conn):
    t = conn.casino
    pid = conn.profile["id"] if conn.profile else None
    data = {"type": "casino", **t.view(pid)}
    # от какого моего места сервер ждёт секрет башмака (браузер подписывает им свой секрет)
    sh = t.shuffle
    data["seed_seat"] = next((i for i in t.seats_of(pid) if sh and i in sh.people), None) if pid is not None else None
    data["balance"] = t.bank.available(pid) if pid is not None else None
    return data


async def casino_broadcast(t):
    for conn in list(connections):
        if conn.casino is t and conn.profile is not None:
            await send(conn, casino_view(conn))


async def casino_after(t):
    """После любого изменения стола: шаг перемешки (если новый), стол всем, кто его смотрит, и новый баланс
    игрокам (лобби тоже показывает баланс)."""
    sh = t.shuffle
    key = (t.version, (sh.id, sh.phase) if sh else None)
    if casino_sent.get(t.code) == key:
        return
    old = casino_sent.get(t.code)
    casino_sent[t.code] = key
    await casino_broadcast(t)               # сначала стол (в нём seed_seat), потом шаг перемешки
    if sh is not None and (old is None or old[1] != key[1]):
        for conn in list(connections):
            if conn.casino is t and conn.profile is not None:
                await send(conn, sh.note())
    for pid in {s.pid for s in t.players()}:
        bal = t.bank.available(pid)
        if casino_bal.get(pid) != bal:
            casino_bal[pid] = bal
            wallet_notes.append((pid, {}))
    await send_wallet_notes()


def casino_online(t, now):
    """Есть ли у игрока хоть одна вкладка сайта (лобби, стол, казино). Нет — через 60 с / 3 мин встаёт."""
    here = {c.profile["id"] for c in connections if c.profile is not None}
    for pid in {s.pid for s in t.players()}:
        grace = CASINO_GRACE_BYE if casino_bye.get(pid, True) else CASINO_GRACE_DROP
        t.set_online(pid, pid in here, now, grace)


def casino_handle(conn, data):
    """Сообщение со страницы казино. Возвращает (ошибка, личный ответ)."""
    kind = data.get("type")
    t = conn.casino
    now = time.time()
    if kind == "hello":
        conn.profile = profiles.by_secret(str(data.get("profile") or ""))
        if conn.profile is None:
            return None, {"type": "auth"}
        mine = sum(1 for c in connections if c is not conn and c.profile and c.profile["id"] == conn.profile["id"])
        if mine >= MAX_PER_PROFILE:
            conn.profile = None
            return None, {"type": "too_many_tabs", "text": "Too many open tabs. Close some and reload this one."}
        t.set_online(conn.profile["id"], True, now)
        return None, casino_view(conn)
    pid, name = conn.profile["id"], conn.profile["name"]
    if kind == "sit":
        seat = data.get("seat")
        if seat is not None and (not isinstance(seat, int) or isinstance(seat, bool)):
            return "No such seat.", None
        other = casino_of(pid)
        if other is not None and other is not t:
            return "You are already at another blackjack table.", None
        if not t.seats_of(pid) and slots(pid) >= MAX_TABLES:      # стол казино — один слот, сколько бы мест ни занял
            return TOO_MANY_TABLES, None
        _, error = t.sit(pid, name, seat=seat, avatar=profiles.avatar_url(conn.profile["avatar"]))
        return error, None
    if kind == "leave":
        seat = data.get("seat")
        if seat is not None and (not isinstance(seat, int) or isinstance(seat, bool)):
            return "No such seat.", None
        return t.leave(pid, now, seat=seat), None
    if kind in ("bet", "bets", "insurance", "hit", "stand", "double", "split"):
        return t.act(pid, data, now), None
    if kind == "history":
        return None, casino_history(t, pid)
    if kind in ("seed_commit", "seed_reveal"):
        # секрет башмака: за игрока — его первое место (ключ места знает только сервер, вход — по профилю)
        sh, mine = t.shuffle, t.seats_of(pid)
        if sh is None or not mine or data.get("id") != sh.id.hex():
            return None, None
        seat = next((i for i in mine if i in sh.people), None)
        if seat is not None:
            fn = sh.commit if kind == "seed_commit" else sh.reveal
            fn(seat, t.seats[seat].token, data.get("value"))
        return None, None
    return "Unknown action.", None


def casino_history(t, pid):
    """История стола (последние 50 раундов, новые сверху) и свои цифры. Карты, ставки и итоги видят все за столом
    (как в зале казино); у раунда — можно ли уже проверить его башмак (закрытый — да)."""
    rounds = list(t.history)[::-1]
    closed = profiles.bj_closed_shoes([r.get("shoe_id") for r in rounds]) | set(t.proofs)
    items = []
    for r in rounds:
        item = {"no": r.get("no"), "t": r.get("t"), "shoe": r.get("shoe"), "shoe_id": r.get("shoe_id") or "",
                "proof": (r.get("shoe_id") or "") in closed}
        if "void" in r:
            item["void"] = True
        else:
            item["dealer"] = r["dealer"]
            item["seats"] = [{"seat": st["seat"], "name": st["name"], "me": st["pid"] == pid, "insurance": st["insurance"],
                              "net": st["net"], "hands": [{k: h[k] for k in ("cards", "bet", "paid", "result", "split", "doubled")}
                                                          for h in st["hands"]]} for st in r["seats"]]
        items.append(item)
    return {"type": "casino_history", "items": items, "mine": profiles.bj_my_stats(pid)}


async def casino_ws_handler(request):
    if not CASINO_ON:
        raise web.HTTPNotFound()
    t = CASINO.get(request.query.get("c", ""))
    if t is None:
        raise web.HTTPNotFound()
    ip = admit(request)
    ws = web.WebSocketResponse(heartbeat=25, max_msg_size=4096)
    await ws.prepare(request)
    conn = Conn(ws)
    conn.ip = ip
    conn.casino = t                 # покерный код такую вкладку не видит: table = None, lobby = False
    connections.add(conn)

    async def need_login():
        await asyncio.sleep(LOGIN_WAIT)
        if conn.profile is None:
            await ws.close()
    guard = asyncio.create_task(need_login())
    try:
        async for msg in ws:
            if msg.type != WSMsgType.TEXT:
                continue
            try:
                data = json.loads(msg.data)
            except ValueError:
                continue
            if not isinstance(data, dict):
                continue
            if data.get("type") == "bye":
                conn.bye = True
                continue
            now = time.monotonic()
            if len(conn.msg_times) == MSG_PER_SECOND and now - conn.msg_times[0] < 1.0:
                continue
            conn.msg_times.append(now)
            if conn.profile is None and data.get("type") != "hello":
                continue
            try:
                error, private = casino_handle(conn, data)
            except Exception as exc:
                log_error(f"casino error ({data.get('type')})", exc)
                error, private = "Something went wrong on the server.", None
            if private:
                await send(conn, private)
            if conn.profile is None:
                await ws.close()
                break
            if error:
                await send(conn, {"type": "error", "text": error})
            await casino_after(t)
            if data.get("type") in ("sit", "leave") and conn.profile is not None:
                await push_my_tables({conn.profile["id"]})      # занятые слоты в лобби
    finally:
        guard.cancel()
        connections.discard(conn)
        if conn.profile is not None:
            casino_bye[conn.profile["id"]] = conn.bye
    return ws


async def casino_page(_request):
    if not CASINO_ON:
        raise web.HTTPNotFound()
    return page("casino.html")


async def api_casino_proof(request):
    """Доказательство закрытого башмака (для проверки: verify_hand.py). Открытый башмак — нет (зерно сервера тайное)."""
    if not CASINO_ON:
        raise web.HTTPNotFound()
    if me_from(request) is None:
        raise web.HTTPUnauthorized()
    proof = profiles.bj_shoe_proof(request.match_info["sid"])
    if proof is None:
        raise web.HTTPNotFound()
    return web.json_response(proof, headers={"Cache-Control": "private, no-store"})


def casino_lobby(pid=None):
    """Столы казино для лобби (None — казино выключено): кто сидит, идёт ли раунд и какой, сижу ли я там."""
    if not CASINO_ON:
        return None
    return [{"id": t.code, "name": t.name, "min": t.min_bet, "max": t.max_bet, "seats": len(t.seats),
             "seated": [{"name": s.name, "avatar": s.avatar} for s in t.players()], "playing": t.busy(),
             "round": t.round_no, "here": bool(pid is not None and t.seats_of(pid))}
            for t in CASINO.values()]


# ---------- казино: Diddy Rush (rush.py, деньги — profiles.rush_*; решения Саши 2026-12-02) ----------
# Выключатель "rush": {"enabled": false, "max_win": null}. Работает только вместе с балансом Đ (wallet).
# Игра на одного: обычные запросы, без сокета. Всё решает сервер: браузер присылает только «ставка», «прыжок»,
# «забрать». Незаконченный раунд ждёт игрока (закрыл сайт, перезапуск сервера) — его отдаёт GET /api/rush.
RUSH_CFG = cfg.get("rush") if isinstance(cfg.get("rush"), dict) else {}
RUSH_ON = RUSH_CFG.get("enabled") is True and WALLET_ON
RUSH_PLAYING_SECS = 120          # «играют сейчас» на плитке лобби: кто делал ход за последние 2 минуты


def rush_max_win():
    v = RUSH_CFG.get("max_win")
    return int(v) if isinstance(v, int) and not isinstance(v, bool) and v > 0 else None


def rush_round_view(r):
    """Раунд для браузера. Пока он идёт — без зерна сервера и без полосы машины (их видно только после конца)."""
    if r is None:
        return None
    out = {"ref": r["ref"], "mode": r["mode"], "bet": r["bet"], "step": r["step"], "status": r["status"],
           "payout": r["payout"], "lock": r["lock"], "client_seed": r["client_seed"],
           "cashout": rush.payout(r["bet"], r["mode"], r["step"], rush_max_win()) if r["status"] == "open" else 0}
    if r["status"] != "open":
        out["proof"] = rush.proof(r)
    return out


def rush_lobby():
    """Diddy Rush для лобби (None — выключено): сколько людей играли за последние 2 минуты."""
    if not RUSH_ON:
        return None
    return {"min": rush.MIN_BET, "playing": profiles.rush_playing(time.time() - RUSH_PLAYING_SECS)}


async def rush_page(_request):
    if not RUSH_ON:                                 # игра выключена: в лобби, на вкладку NDP Originals (там плитка «Soon»)
        raise web.HTTPFound("./#originals")
    return page("rush.html")


def rush_me(request):
    """Кто играет (или ответ-ошибка). Выключено — 404, не вошёл — 401."""
    if not RUSH_ON:
        raise web.HTTPNotFound()
    me = me_from(request)
    if me is None:
        raise web.HTTPUnauthorized()
    return me


def rush_state(pid):
    return {"modes": {m: {"lanes": n, "chance": k * 4, "table": rush.table(m)} for m, (k, n) in rush.MODES.items()},
            "rtp": 98, "min": rush.MIN_BET, "max_win": rush_max_win(), "lock": profiles.rush_lock(pid),
            "round": rush_round_view(profiles.rush_open(pid)), "wallet": wallet_view(pid),
            "history": profiles.rush_history(pid), "mine": profiles.rush_my_stats(pid)}


async def api_rush(request):
    """Всё для страницы игры: режимы и множители, отпечаток зерна следующего раунда, мой незаконченный раунд."""
    me = rush_me(request)
    return web.json_response(rush_state(me["id"]), headers={"Cache-Control": "private, no-store"})


async def api_rush_action(request):
    """start {mode, bet, client_seed, lock} · step · cashout. Ответ: раунд, баланс, отпечаток следующего зерна."""
    data = await json_body(request)
    me = rush_me(request)
    pid, action = me["id"], request.match_info["action"]
    key = f"rush:{pid}"
    if too_many(key, limit=3000):                 # прыжков много, но не бесконечно (3000 за 10 минут)
        return err(SLOW_DOWN, 429)
    failed(key)
    try:
        if action == "start":
            r = profiles.rush_start(pid, data.get("mode"), data.get("bet"), data.get("client_seed"), data.get("lock"))
        elif action == "step":
            r = profiles.rush_step(pid, rush_max_win())
        elif action == "cashout":
            r = profiles.rush_cashout(pid, rush_max_win())
        else:
            raise web.HTTPNotFound()
    except profiles.RushError as e:
        return web.json_response({"error": str(e), **rush_state(pid)}, status=409)
    except profiles.WalletShort:
        return web.json_response({"error": "Not enough chips on your balance.", **rush_state(pid)}, status=409)
    wallet_notes.append((pid, {}))                # лобби и другие вкладки — новый баланс
    await send_wallet_notes()
    out = {"round": rush_round_view(r), "wallet": wallet_view(pid), "lock": profiles.rush_lock(pid)}
    if r["status"] != "open":
        out["mine"] = profiles.rush_my_stats(pid)
    return web.json_response(out, headers={"Cache-Control": "private, no-store"})


async def api_rush_proof(request):
    """Доказательство законченного раунда (для проверки: verify_hand.py). Идущий раунд — нет (зерно тайное)."""
    me = rush_me(request)
    proof = profiles.rush_proof("rush:" + request.match_info["no"], me["id"])
    if proof is None:
        raise web.HTTPNotFound()
    return web.json_response(proof, headers={"Cache-Control": "private, no-store"})


# ---------- казино: Le Diddy (слот; slot.py, деньги — profiles.slot_*; решения Саши 2026-12-02) ----------
# Выключатель "slot": {"enabled": false}. Работает только вместе с балансом Đ (wallet). Игра на одного: обычные
# запросы. Спин (и бонус) решается целиком сразу — браузер получает готовый розыгрыш и проигрывает его.
SLOT_CFG = cfg.get("slot") if isinstance(cfg.get("slot"), dict) else {}
SLOT_ON = SLOT_CFG.get("enabled") is True and WALLET_ON
SLOT_PLAYING_SECS = 120
_slot_audit_cache = [0.0, None]


def slot_lobby():
    """Le Diddy для лобби (None — выключен): сколько людей крутили за последние 2 минуты."""
    if not SLOT_ON:
        return None
    return {"min": slot.MIN_BET, "playing": profiles.slot_playing(time.time() - SLOT_PLAYING_SECS)}


def slot_audit_cached():
    """Пересчёт спинов — не чаще раза в минуту (страница хозяина обновляется часто)."""
    if _slot_audit_cache[1] is None or time.time() - _slot_audit_cache[0] > 60:
        _slot_audit_cache[:] = [time.time(), profiles.slot_audit()]
    return _slot_audit_cache[1]


async def slot_page(_request):
    if not SLOT_ON:                                 # игра выключена: в лобби, на вкладку NDP Originals (как у Rush)
        raise web.HTTPFound("./#originals")
    return page("slot.html")


def slot_me(request):
    if not SLOT_ON:
        raise web.HTTPNotFound()
    me = me_from(request)
    if me is None:
        raise web.HTTPUnauthorized()
    return me


def slot_state(pid):
    return {"modes": slot.MODES, "bonuses": slot.BONUSES, "rtp": slot.RTP, "min": slot.MIN_BET, "max_x": slot.MAX_X100 // 100,
            "pay": {s: [slot.pay_x100(s, n) for n in (5, 6, 7, 8, 9, 11, 13)] for s in slot.PAYERS},
            "lock": profiles.slot_lock(pid), "wallet": wallet_view(pid),
            "history": profiles.slot_history(pid), "mine": profiles.slot_my_stats(pid)}


async def api_slot(request):
    """Всё для страницы слота: способы играть и цены, таблица выплат, отпечаток зерна следующего спина, история."""
    me = slot_me(request)
    return web.json_response(slot_state(me["id"]), headers={"Cache-Control": "private, no-store"})


async def api_slot_spin(request):
    """Спин или покупка бонуса: {mode, bet, client_seed, lock}. Ответ — весь розыгрыш, баланс, следующий отпечаток."""
    me = slot_me(request)                           # сначала вход: без него — 401, даже с пустым телом
    data = await json_body(request)
    pid = me["id"]
    key = f"slot:{pid}"
    if too_many(key, limit=3000):
        return err(SLOW_DOWN, 429)
    failed(key)
    try:
        row, res = profiles.slot_spin(pid, data.get("mode"), data.get("bet"), data.get("client_seed"), data.get("lock"))
    except profiles.SlotError as e:
        return web.json_response({"error": str(e), **slot_state(pid)}, status=409)
    except profiles.WalletShort:
        return web.json_response({"error": "Not enough chips on your balance.", **slot_state(pid)}, status=409)
    wallet_notes.append((pid, {}))
    await send_wallet_notes()
    return web.json_response({"spin": res, "proof": slot.proof(row) | {"t": row["t"], "cost": row["cost"], "bonus": row["bonus"]},
                              "wallet": wallet_view(pid), "lock": profiles.slot_lock(pid), "mine": profiles.slot_my_stats(pid)},
                             headers={"Cache-Control": "private, no-store"})


async def api_slot_replay(request):
    """Розыгрыш своего прошлого спина заново (из зёрен) — посмотреть, что было. Чужой — нет."""
    me = slot_me(request)
    key = f"slotreplay:{me['id']}"
    if too_many(key, limit=600):                    # каждый повтор пересчитывает спин: не больше 600 за 10 минут
        return err(SLOW_DOWN, 429)
    failed(key)
    p = profiles.slot_proof("slot:" + request.match_info["no"], me["id"])
    if p is None:
        raise web.HTTPNotFound()
    if p.get("rules") != slot.RULES:
        return err("This spin was played with older rules.", 410)
    res = slot.play(bytes.fromhex(p["server_seed"]), bytes.fromhex(p["client_seed"]), p["ref"], p["mode"])
    return web.json_response({"spin": res, "proof": p}, headers={"Cache-Control": "private, no-store"})


async def api_slot_proof(request):
    """Доказательство своего спина (для проверки: python slot.py proof.json). Чужие по номеру — 404."""
    me = slot_me(request)
    proof = profiles.slot_proof("slot:" + request.match_info["no"], me["id"])
    if proof is None:
        raise web.HTTPNotFound()
    return web.json_response(proof, headers={"Cache-Control": "private, no-store"})


# ---------- турниры (MTT): каждым управляет свой директор (tournament.py) ----------
# Турниров может быть несколько сразу: MTTS = {номер турнира: директор}. Там открытые (регистрация, игра, пауза)
# и недавно закончившиеся (их карточку ещё показывает лобби). Каждый стол турнира знает свой номер (t.tid).
MTTS = {}
MAX_LIVE_MTT = 1                # сколько турниров может быть открыто сразу
MTT_OPEN = ("registration", "running", "paused")
mtt_recorded = set()            # у каких турниров итоги уже записаны в базу


def open_directors():
    """Открытые турниры (регистрация, игра, пауза), по номеру."""
    return [d for _, d in sorted(MTTS.items()) if d.status in MTT_OPEN]


def live_directors():
    """Идущие турниры (игра или пауза): за их столами сидят."""
    return [d for _, d in sorted(MTTS.items()) if d.status in ("running", "paused")]


def featured_mtt():
    """Турнир для старого поля «active» (лобби и пульт, где турнир один): первый открытый, иначе последний закончившийся."""
    opened = open_directors()
    if opened:
        return opened[0]
    return MTTS[max(MTTS)] if MTTS else None


def mtt_online(pid):
    """Открыт ли у игрока сайт (любая вкладка) — место «Rebuy?» без сайта ждёт только 30 секунд."""
    return any(c.profile is not None and c.profile["id"] == pid for c in connections)


def adopt(d):
    """Директор в памяти сервера: знает, кто на сайте."""
    d.online = mtt_online
    MTTS[d.tid] = d
    return d


def director_of(table):
    """Директор турнира, которому принадлежит стол (None — кэш-стол или турнира уже нет в памяти)."""
    if table is None or not table.mtt:
        return None
    return MTTS.get(getattr(table, "tid", None))


def mtt_live():
    return bool(live_directors())


def all_tables(active_only=False):
    """Все столы: кэш + столы турниров. active_only — только столы идущих турниров (не законченных)."""
    extra = [t for _, d in sorted(MTTS.items()) if d.status in ("running", "paused") or not active_only
             for t in d.tables.values()]
    return list(TABLES.values()) + extra


def find_table(code):
    if code in TABLES:
        return TABLES[code]
    for d in MTTS.values():
        if code in d.tables:
            return d.tables[code]
    return None


def mtt_save(state):
    profiles.mtt_save_state(state["tid"], state)


def mtt_load():
    """При запуске сервера: поднять из базы все открытые турниры (идущие встанут на паузу и продолжатся сами
    через минуту). Ошибка одного снимка не мешает поднять остальные."""
    for row in profiles.mtt_active_all():
        try:
            if row["state"]:
                d = tournament.Director.restore(row["state"], time.time(), save=mtt_save)
            else:
                d = tournament.Director(row["id"], row["name"], row["config"], save=mtt_save)
                d.starts_at = row["starts_at"]
        except Exception as exc:
            log_error(f"tournament {row['id']} load", exc)
            continue
        adopt(d)
        print(f"tournament {row['id']} loaded: {d.status}", flush=True)


# ---------- кэш-столы переживают перезапуск сервера (решение Саши 2026-11-27) ----------
# Снимок всех кэш-столов (кто где сидит и с чем, итоги вечера) — в базе: раз в CASH_SAVE_EVERY секунд, если что-то
# поменялось, и при остановке. Во время раздачи «стек + вложенное» не меняется, так что пишем почти только между раздачами.
# После перезапуска все садятся обратно; недоигранная раздача отменяется (фишки вернулись каждому), кто не вернётся
# за RESTORE_GRACE секунд — встаёт, его фишки уходят в итоги вечера.
CASH_SAVE_EVERY = 3
RESTORE_GRACE = 120
RESTORE_MAX_AGE = 3 * 3600      # снимок старше 3 часов (сервер долго лежал): никого не сажаем, фишки — в итоги вечера
_cash_saved = {"key": None, "at": 0.0}
_cash_restored = False


# ---------- каждая раздача — в базу (кэш и турнир): из неё считается статистика игроков ----------
def log_hand(table, hand):
    """Сохранить раздачу целиком (без ключей мест и перемешки) и флажки игроков (handstats.derive)."""
    mtt = bool(table.mtt)
    d = director_of(table)              # турнир этого стола (не «какой-то открытый»: их может быть несколько)
    test = bool(mtt and d is not None and d.cfg.get("test"))
    # вид раздачи: турнир, All-in or Fold (своя статистика игрока — VPIP и т. п. там не имеют смысла) или обычный кэш
    meta = {"t": time.time(), "kind": "mtt" if mtt else "aof" if table.aof else "cash",
            "tid": getattr(table, "tid", None) if mtt else None,
            "test": int(test), "tbl": table.code, "no": hand["no"], "game": table.game, "seats": len(table.seats),
            "dealt": len(hand.get("players") or []), "bomb": int(bool(table.bomb_bb)),
            "boards": 2 if table.double_board else 1, "bb": hand.get("bb") or table.bb}
    rec = {**hand, "bomb": meta["bomb"]}
    table.logged = (hand["no"], profiles.hand_save(meta, rec, handstats.derive(rec), handstats.DV))
    if mtt and not test:
        # Турнир: bad beat'ы идут в Diddy points (как в кэше); раздачи, победы и фишки турнира — нет (решение Саши).
        # Кэш получает Diddy points через hand_done -> record_hand. Пробные турниры и боты не считаются.
        profiles.record_badbeats(hand)


def log_shown(table, hand, seat):
    """Показал карты кнопкой после раздачи — дописать в сохранённую раздачу."""
    logged = getattr(table, "logged", None)
    if logged and logged[0] == hand["no"]:
        profiles.hand_shown(logged[1], {**hand, "bomb": int(bool(table.bomb_bb))}, seat)


def hand_done(hand):
    """Раздача закончилась: в статистику за всё время и сразу снимок кэш-столов (иначе при падении в эти 3 с
    статистика уже записана, а стеки вернулись бы к началу раздачи)."""
    profiles.record_hand(hand)
    try:
        save_cash(force=True)
    except Exception as exc:
        log_error("cash save", exc)


def wallet_pending():
    """Баланс Đ: движения, которые столы накопили в памяти (встал — вернуть; долив AoF — списать)."""
    moves = []
    for t in TABLES.values():
        while t.cashouts:
            pid, amount, reason = t.cashouts.pop(0)
            moves.append((pid, amount, reason, t.code))
        moves.extend(t.wallet_debits)
        t.wallet_debits.clear()
    return moves


def wallet_requeue(moves):
    """Запись не удалась — движения возвращаются в очередь своего стола (запишутся со следующим снимком)."""
    for pid, delta, reason, code in reversed(moves):
        t = TABLES.get(code)
        if t is None:
            continue
        if delta > 0:
            t.cashouts.insert(0, (pid, delta, reason))
        else:
            t.wallet_debits.insert(0, (pid, delta, reason, code))


def wallet_available(pid):
    """Сколько можно потратить: баланс минус доливы, ещё не записанные в базу."""
    w = profiles.wallet_get(pid)
    pending = sum(-d for t in TABLES.values() for (q, d, _r, _c) in t.wallet_debits if q == pid)
    return (w["balance"] if w else 0) - pending


def pay_topup(t, p, amount):
    """Долив AoF: игроку, севшему с баланса, — с баланса (не хватает — нет долива); севшему бесплатно — как раньше."""
    if not p.paid or p.pid is None:
        return True
    if wallet_available(p.pid) < amount:
        return False
    t.wallet_debits.append((p.pid, -amount, "topup", t.code))
    return True


def flush_wallet():
    """Записать накопленные движения баланса прямо сейчас (перед действиями хозяина с балансом и профилями)."""
    try:
        save_cash(force=True)
    except Exception as exc:
        log_error("cash save", exc)


def wallet_fix_short(moves):
    """Страховка: движение из очереди, которое записать нельзя никогда, иначе застряло бы и держало все снимки.
    Кэш-аут на удалённый профиль — убрать (в журнал ошибок). Долив, на который баланса уже нет (хозяин успел
    поменять баланс), — убрать, долитое снять со стека (если раздача не идёт), игрока — в sit out."""
    ok = []
    # сначала то, что приходит на баланс (кэш-ауты), потом списания: встал после долива — долив оплачен из его же стека
    for pid, delta, reason, code in sorted(moves, key=lambda m: m[1] < 0):
        if profiles.by_id(pid) is None:
            log_error("wallet", RuntimeError(f"dropped {reason} {delta} for deleted profile {pid} at table {code}"))
            continue
        if delta < 0:
            w = profiles.wallet_get(pid)
            have = (w["balance"] if w else 0) + sum(d for q, d, _r, _c in ok if q == pid)
            if have + delta < 0:
                t = TABLES.get(code)
                p = next((x for x in t.players() if x.pid == pid), None) if t is not None else None
                amount = -delta
                if p is not None and not (t.running and p.in_hand) and p.stack >= amount:
                    p.stack -= amount              # долив не оплачен — его нет
                    p.bought -= amount
                    t.book(p.name)["bought"] -= amount
                    lost = 0
                else:
                    lost = amount - max(0, have)   # фишки уже в игре: берём сколько есть, остальное — в журнал ошибок
                    if have > 0:
                        ok.append((pid, -have, reason, code))
                if p is not None:
                    p.away = True
                    t.say(f"{p.name} can't top up: not enough balance. Sitting out.")
                log_error("wallet", RuntimeError(f"{reason} {delta} for {pid} at table {code}: balance {have}, not paid {lost}"))
                continue
        ok.append((pid, delta, reason, code))
    return ok


def save_cash(force=False, extra=()):
    """Снимок кэш-столов. Вместе с ним, ОДНОЙ транзакцией, — движения баланса Đ (накопленные столами и extra:
    вход или докупка прямо сейчас). Не записалось — в базе всё по-старому; extra не повторяем (ошибка — вызвавшему)."""
    now = time.time()
    moves = wallet_pending()
    if not moves and not extra and not force and now - _cash_saved["at"] < CASH_SAVE_EVERY:
        return False
    _cash_saved["at"] = now
    states = [t.cash_snapshot() for t in TABLES.values()]
    key = json.dumps(states, sort_keys=True)
    if not moves and not extra and key == _cash_saved["key"]:
        return False
    try:
        try:
            profiles.wallet_commit(list(extra) + moves, states)
        except profiles.WalletShort:
            if extra:
                raise                      # вход / докупка прямо сейчас: не хватило — их отменит тот, кто вызвал
            moves = wallet_fix_short(moves)   # из очереди: невозможное убираем, остальное пишем
            states = [t.cash_snapshot() for t in TABLES.values()]   # стеки поменялись (снят неоплаченный долив)
            key = json.dumps(states, sort_keys=True)
            profiles.wallet_commit(moves, states)
    except Exception:
        wallet_requeue(moves)
        raise
    _cash_saved["key"] = key
    for pid, delta, reason, _code in list(extra) + moves:
        wallet_notes.append((pid, {"back": delta} if reason in ("cashout", "restore") else {}))
    return True


def restore_cash():
    """При запуске: посадить игроков кэш-столов обратно (один раз за жизнь процесса)."""
    global _cash_restored
    if _cash_restored:
        return
    _cash_restored = True
    now = time.time()
    seated = 0
    for st, saved in profiles.cash_load():
        t = TABLES.get(st.get("code"))
        if t is None:
            # Стол убрали из настроек. Фишки, купленные с баланса Đ, — обратно на баланс, снимок удаляем (одной записью).
            back = [(ps["pid"], int(ps.get("stack") or 0), "restore", st.get("code")) for ps in st.get("players") or []
                    if ps.get("paid") and ps.get("pid") is not None and int(ps.get("stack") or 0) > 0]
            if back:
                try:
                    profiles.wallet_commit(back, drop_tables=[st.get("code")])
                    print(f"cash table {st.get('code')!r} is gone: {len(back)} stacks back to balance", flush=True)
                except Exception as exc:
                    log_error(f"cash restore ({st.get('code')})", exc)
            continue
        if t.players():
            continue                        # стол уже занят — пропускаем
        if now - (saved or 0) > RESTORE_MAX_AGE:
            st = {**st, "players": [{**ps, "leaving": True} for ps in st.get("players") or []]}   # вечер давно кончился
        try:
            t.restore_cash(st, now, RESTORE_GRACE)
        except Exception as exc:            # испорченный снимок не должен мешать запуску сайта
            log_error(f"cash restore ({st.get('code')})", exc)
            continue
        seated += len(t.players())
    if seated:
        print(f"cash tables restored: {seated} players", flush=True)


# ---------- баланс Đ: что показать игроку и кому сказать, что баланс изменился ----------
offload_pref = {}               # pid -> включён ли Auto offload (настройка профиля; чтобы не читать базу на каждую рассылку)
wallet_notes = []               # (pid, доп. поля) — разослать во все вкладки игрока {"type": "wallet", ...}


def wallet_view(pid, force=False):
    """Баланс для браузера: сумма, сколько секунд до Collect (решает сервер), сколько и как часто.
    None — баланс выключен (force — показать всё равно: например, вернулись фишки за стол, купленные с баланса)."""
    if pid is None or not (WALLET_ON or force):
        return None
    w = profiles.wallet_get(pid)
    if w is None:
        return None
    return {"balance": w["balance"], "left": profiles.wallet_claim_left(w["last_claim"]),
            "claim": profiles.WALLET["claim"], "period": profiles.WALLET["period"]}


async def send_wallet_notes():
    while wallet_notes:
        pid, extra = wallet_notes.pop(0)
        view = wallet_view(pid, force=bool(extra))
        if view is None:
            continue
        for conn in list(connections):
            if conn.profile is not None and conn.profile["id"] == pid:
                await send(conn, {"type": "wallet", "wallet": view, **extra})


MAX_TABLES = 8                  # за сколькими столами можно сидеть сразу (кэш + турнир), решение Саши (было 4)


def slots(pid):
    """Сколько из MAX_TABLES занято: места за кэш-столами + каждый открытый турнир, где я записан или играю.
    Зритель не считается. Вылетел из турнира — слот свободен (ребай займёт его снова)."""
    cash = sum(1 for t in TABLES.values() for p in t.players() if p.pid == pid)
    cash += sum(1 for t in CASINO.values() if t.seats_of(pid))     # казино: стол — один слот, сколько бы мест ни было
    in_mtt = 0
    for d in open_directors():
        e = d.find(pid=pid)
        in_mtt += int(e is not None and e.status in ("registered", "playing"))
    return cash + in_mtt


TOO_MANY_TABLES = f"You can play at most {MAX_TABLES} tables at once. Leave one first."


def table_of_pid(pid, cash_only=False):
    """За каким столом сидит профиль (или None). Турнир — только пока он идёт."""
    for t in (TABLES.values() if cash_only else all_tables(active_only=True)):
        if any(p.pid == pid for p in t.players()):
            return t
    return None


class Conn:
    """Одна открытая вкладка браузера за столом."""
    def __init__(self, ws):
        self.ws = ws
        self.player = None      # если сидит за столом
        self.last_chat = 0.0    # когда писал в чат (защита от флуда)
        self.owner = False      # хозяин сайта (вошёл своим входом sanya) — только он может обнулять итоги
        self.profile = None     # профиль из лобби (ник, фото)
        self.lobby = False      # это вкладка лобби: только «я ещё на сайте», без игры
        self.table = None       # какой стол открыт в этой вкладке (у лобби — стол, где сидит игрок)
        self.ip = None          # адрес (для лимита сокетов с одного адреса)
        self.my_tables_key = None   # что последний раз отправили в «my_tables» (шлём только при изменении)
        self.msg_times = collections.deque(maxlen=MSG_PER_SECOND)   # когда пришли последние сообщения
        self.changed = True     # последнее сообщение что-то поменяло (away_all без изменений — не рассылаем)
        self.window = False     # стол открыт в своём окне (компьютер): закрыл окно — встал из-за стола
        self.bye = False        # страница сама сказала «ухожу» (закрыли окно или вкладку), а не оборвалась связь
        self.app = None         # версия программы для компьютера (присылает лобби), None — браузер
        self.casino = None      # вкладка стола казино (blackjack.Table): покерный код её не трогает
        self.want = ""          # какой код стола просила вкладка (окно закрытого стола турнира — по нему ищем турнир)


# ---------- журнал ошибок ----------
_last_logged = {}               # какая ошибка когда последний раз попала в журнал


def log_error(where, exc):
    """Ошибка в журнал (journalctl) с файлом и строкой — чтобы было видно, где сломалось.
    Одна и та же ошибка из такта (4 раза в секунду) — не чаще раза в минуту, журнал не забивается."""
    tb = traceback.extract_tb(exc.__traceback__)
    key = (where, type(exc).__name__, f"{tb[-1].filename}:{tb[-1].lineno}" if tb else "")   # по месту в коде, не по тексту
    now = time.time()
    if now - _last_logged.get(key, 0) < 60:
        return
    _last_logged[key] = now
    if len(_last_logged) > 500:
        _last_logged.clear()
    print(f"{where}: {exc!r}\n" + "".join(traceback.format_exception(exc)).rstrip(), flush=True)


# ---------- какие вкладки «держат» место за столом ----------
# Игрок «онлайн», пока хоть одна вкладка держит его место: p.connections — сколько вкладок держат
# (стол + лобби), p.table_conns — из них вкладок со столом. Раньше эти числа меняли руками ±1 в семи местах;
# теперь вкладка только говорит, какое место держит (hold), а числа каждый раз пересчитываются с нуля (recount).
_touched = set()                # места, которые вкладки только что отпустили (их тоже пересчитать)


def held_by(conn):
    """Какие места держит эта вкладка. Вкладка стола — своё место на этом столе.
    Вкладка лобби — ВСЕ места этого профиля (кэш-столы и идущий турнир): пока лобби открыто, игрок «на сайте»."""
    if conn.lobby:
        if conn.profile is None:
            return []
        pid = conn.profile["id"]
        return [p for t in all_tables(active_only=True) for p in t.players() if p.pid == pid and t.seats[p.seat] is p]
    return [conn.player] if conn.player is not None else []


def hold(conn, p):
    """Вкладка conn теперь держит место p (None — ничего не держит). Числа пересчитает recount()."""
    if conn.player is not None and conn.player is not p:
        _touched.add(conn.player)
    conn.player = p
    if p is not None:
        _touched.add(p)


def recount():
    """Пересчитать connections / table_conns у всех людей за столами по открытым вкладкам.
    Число стало 0 — запоминаем, когда (через KICK_AFTER встанет из-за кэш-стола)."""
    total, at_table = {}, {}
    for conn in connections:
        for p in held_by(conn):
            total[id(p)] = total.get(id(p), 0) + 1
            if not conn.lobby:
                at_table[id(p)] = at_table.get(id(p), 0) + 1
    people = {id(p): p for t in all_tables() for p in t.players()}
    people.update((id(p), p) for p in _touched)
    _touched.clear()
    now = time.time()
    for key, p in people.items():
        if p.bot:
            continue                    # бот всегда «за столом»
        n = total.get(key, 0)
        if at_table.get(key, 0) > 0:
            p.window_gone_at = None     # окно стола снова открыто (обновил страницу, пересадка) — остаётся
        if n > 0:
            p.offline_since = None
        elif p.connections > 0:
            p.offline_since = now       # только что закрыл последнюю вкладку
        p.connections = n
        p.table_conns = at_table.get(key, 0)


# ---------- отправка состояния всем за столом ----------
async def send(conn, data):
    try:
        await conn.ws.send_json(data)
    except (ConnectionError, RuntimeError):
        pass


async def broadcast(table=None):
    # каждый получает СВОЙ вид своего стола: свои карты видно, чужие — нет
    for conn in list(connections):
        if conn.lobby or conn.table is None:          # лобби стол не рисует
            continue
        if table is None or conn.table is table:
            data = {**conn.table.view(conn.player), "owner": conn.owner, "table_name": conn.table.name,
                    "vip": getattr(conn.table, "vip", False),
                    # Auto offload: переключатель есть только при балансе Đ и только на кэш-столах (не турнир)
                    "offload_me": offload_pref.get(conn.profile["id"], False) if conn.profile and WALLET_ON and not conn.table.mtt else None}
            d = director_of(conn.table)            # табло своего турнира (уровень, призы, валюта)
            if d is not None:
                data["mtt"] = tournament.table_banner(d, conn.table, conn.profile["id"] if conn.profile else None,
                                                      time.time())
                # вылетевшие, чьё место ждёт ребая: серое место «Rebuy?»; мне — ещё секунды, цена и стек (окно «Rebuy?»)
                now = time.time()
                data["ghosts"] = []
                for seat, g in sorted(conn.table.ghosts.items()):
                    me = bool(conn.profile and conn.profile["id"] == g["pid"])
                    item = {"seat": seat, "name": g["name"], "avatar": g["avatar"], "me": me}
                    if me:
                        item.update(left=round(d.ghost_left(g, now), 1), price=d.cfg.get("buy_in", 0), stack=d.cfg["stack"])
                    data["ghosts"].append(item)
            await send(conn, data)
    # сводка «мои столы» — тем, кто сидит за этим столом (во все их вкладки: лобби и другие столы),
    # и тем, кто только что встал сам по себе (закрыл окно, ушёл с сайта, «Leave» в конце раздачи) — иначе
    # лобби до перезагрузки показывало бы, что он всё ещё за столом
    if table is None:
        for t in all_tables():
            t.gone_pids.clear()
        await push_my_tables()
    else:
        pids = {p.pid for p in table.players() if p.pid is not None} | table.gone_pids
        table.gone_pids.clear()
        await push_my_tables(pids)


def mtt_rank(d, pid):
    """Моё место по фишкам среди оставшихся в турнире d: {"rank": 5, "of": 9} (rank None — я не играю)."""
    alive = sorted(d.alive(), key=lambda e: -(e.player.stack + e.player.total))
    rank = next((i + 1 for i, e in enumerate(alive) if e.pid == pid), None)
    return {"rank": rank, "of": len(alive)}


def my_tables(pid):
    """Мои места сейчас: стол, мой ли ход (и до какого времени), стек, sit out. Плюс запись в турнир, пока он не начался.
    Это для «My tables» в лобби и полосы «твой ход на столе X» на других столах."""
    out = []
    for t in all_tables(active_only=True):
        for p in t.players():
            if p.pid != pid or t.seats[p.seat] is not p:
                continue
            turn = bool(t.running and t.actor == p.seat and not t.runout and t.deadline)
            # открыто ли у игрока окно (вкладка) этого стола — лобби гасит плашку «стол готов — Open»
            window = any(not c.lobby and c.table is t and c.profile and c.profile["id"] == pid for c in connections)
            row = {"code": t.code, "name": t.name, "mtt": t.mtt, "tid": getattr(t, "tid", None) if t.mtt else None,
                   "aof": t.aof, "game": t.game, "sb": t.sb, "bb": t.bb,
                   "my_turn": turn, "deadline": round(t.deadline, 1) if turn else None,
                   "stack": p.stack, "away": p.away, "window": window}
            d = director_of(t)
            if d is not None:                     # турнир: уровень и моё место (вторая строка My tables)
                row.update(mtt_rank(d, pid), level=d.level + 1, paused=d.status == "paused")
            out.append(row)
    for t in CASINO.values():                 # казино: одна строка на стол, сколько бы мест я ни занял
        mine = t.seats_of(pid)
        if mine:
            window = any(c.casino is t and c.profile and c.profile["id"] == pid for c in connections)
            out.append({"code": t.code, "name": t.name, "casino": True, "seats": len(mine), "min": t.min_bet, "max": t.max_bet,
                        "my_turn": False, "deadline": None, "stack": None, "away": False, "window": window})
    for d in open_directors():
        if d.status != "registration":
            continue
        e = d.find(pid=pid)
        if e is not None:
            out.append({"code": None, "name": d.name, "mtt": True, "tid": d.tid, "registered": True, "starts_at": d.starts_at,
                        "my_turn": False, "deadline": None, "stack": d.cfg["stack"], "away": False, "window": False})
    return out


async def push_my_tables(only=None):
    """Разослать «my_tables» во все вкладки этих профилей (only=None — всем), только если сводка изменилась.
    Время хода шлём как «сколько секунд осталось» (left): часы у браузера и сервера могут не совпадать."""
    now = time.time()
    cache = {}
    for conn in list(connections):
        if conn.profile is None:
            continue
        pid = conn.profile["id"]
        if only is not None and pid not in only:
            continue
        if pid not in cache:
            cache[pid] = my_tables(pid)
        key = json.dumps(cache[pid], sort_keys=True)
        if conn.my_tables_key == key:
            continue
        conn.my_tables_key = key
        items = [{**x, "left": max(0.0, round(x["deadline"] - now, 1)) if x["deadline"] else None} for x in cache[pid]]
        await send(conn, {"type": "my_tables", "tables": items})


async def send_fair_notes(table):
    """Шаги честной перемешки — всем за этим столом."""
    while table.fair_notes:
        note = table.fair_notes.pop(0)
        for conn in list(connections):
            if conn.table is table and not conn.lobby and conn.profile is not None:
                await send(conn, note)


# ---------- сообщения от браузера ----------
CHAT_IDS = itertools.count(1)              # номера сообщений чата столов (лобби — номер строки в базе)
QUIET = ("seed_commit", "seed_reveal")      # после них стол не меняется: рассылать его всем незачем


def clean_name(value):
    return " ".join(str(value or "").split())[:16]


def throw(table, p, item, seat):
    """Игрок p кидает предмет в соседа: все за столом увидят полёт. Возвращает ошибку или None."""
    if item not in THROWABLES or type(seat) is not int or not 0 <= seat < len(table.seats):
        return "You can't throw that."
    if table.seats[p.seat] is not p:                # стол его уже высадил, а вкладка ещё открыта
        return "Take a seat first."
    target = table.seats[seat]
    if target is None or target is p:
        return "There is nobody to throw at."
    now = time.time()
    if now - last_throws.get(p.pid, 0) < THROW_PAUSE:
        return "Slow down 🙂"
    last_throws[p.pid] = now
    outbox.append((table, {"type": "throw", "item": item, "from": p.seat, "to": seat}))
    return None


def handle(conn, data):
    """Обрабатывает одно сообщение. Возвращает (ошибка, сообщение_только_этому_игроку).
    После любого сообщения — пересчёт, какие места держат вкладки."""
    try:
        return _handle(conn, data)
    finally:
        recount()


def seat_player(conn, table, buyin):
    """Посадить профиль этой вкладки за кэш-стол. Возвращает (ошибка, игрок). Проверка лимита, баланса и посадка —
    без await между ними (asyncio не перемешает две вкладки: второй клик получит «уже за столом»)."""
    if conn.profile is None:
        return "Pick a nickname in the lobby first.", None
    if table.mtt:
        return "This is a tournament table — register in the lobby (MTT tab).", None
    if any(x.pid == conn.profile["id"] for x in table.players()):
        return "You are already at this table.", None
    if slots(conn.profile["id"]) >= MAX_TABLES:
        return TOO_MANY_TABLES, None
    prof = profiles.by_id(conn.profile["id"])            # свежие данные (ник или фото могли поменяться)
    paid = WALLET_ON                                     # баланс Đ включён: вход — с баланса
    amount = 0
    if paid:
        amount, error = table.check_buyin(buyin)
        if error:
            return error, None
        if wallet_available(prof["id"]) < amount:
            return f"Not enough balance: this buy-in is {amount:,}.", None
    token = secrets.token_urlsafe(16)
    player, error = table.add_player(token, prof["name"], buyin, prof["id"], profiles.avatar_url(prof["avatar"]))
    if error:
        return error, None
    if paid:
        player.paid = True
        player.offload = bool(prof["offload"])            # Auto offload — настройка профиля (на всех столах)
        try:                                             # списание + снимок стола с ним за столом — одной записью
            save_cash(extra=[(prof["id"], -amount, "buyin", table.code)])
        except Exception as exc:
            table.undo_sit(player, amount)
            log_error("wallet buy-in", exc)
            return "Couldn't take the buy-in from your balance. Try again.", None
    return None, player


def _handle(conn, data):
    kind = data.get("type")
    p = conn.player
    table = conn.table

    if kind == "hello":
        conn.profile = profiles.by_secret(str(data.get("profile") or ""))
        if conn.profile is not None:
            offload_pref[conn.profile["id"]] = bool(conn.profile["offload"])   # Auto offload: переключатель на столе
        if conn.profile is None:                # не вошёл (или вход устарел) — браузер отправит в лобби
            return None, {"type": "auth"}
        mine = sum(1 for c in connections if c is not conn and c.profile and c.profile["id"] == conn.profile["id"])
        if mine >= MAX_PER_PROFILE:             # слишком много вкладок одного игрока — эту закрываем
            conn.profile = None
            return None, {"type": "too_many_tabs", "text": "Too many open tabs. Close some and reload this one."}
        conn.lobby = bool(data.get("lobby"))
        app = data.get("app")
        conn.app = app[:12] if isinstance(app, str) and re.fullmatch(r"[0-9.]{1,12}", app[:12]) else None
        conn.window = not conn.lobby and data.get("window") is True
        token = str(data.get("token") or "")
        pid = conn.profile["id"]
        if WALLET_ON:
            wallet_notes.append((pid, {}))      # баланс Đ — в шапку лобби и в окно «Сесть»
        if not conn.lobby and table is None:
            # Окно стола, которого нет (стол турнира закрыли, турнир кончился, старый адрес): не подсовываем чужой Main.
            # Игрок сейчас в турнире — открыть его стол; иначе — экран «стол закрыт».
            m = re.fullmatch(r"m(\d+)-\d+", conn.want or "")
            d = MTTS.get(int(m.group(1))) if m else None
            if d is not None and d.status in ("running", "paused"):
                e = d.find(pid=pid)
                if e is not None and e.status == "playing" and e.table in d.tables:
                    return None, {"type": "elsewhere", "table": e.table}
            return None, {"type": "gone"}
        if not conn.lobby:
            # Вкладка стола: своё место ищем по профилю НА ЭТОМ столе (ключ места — запасной путь).
            # Место за другим столом окно не уводит: за несколькими столами можно сидеть сразу.
            if p is None:
                here = next((x for x in table.players() if x.pid == pid), None)
                if here is None and token:
                    here = next((x for x in table.players()
                                 if x.pid in (None, pid) and secrets.compare_digest(x.token, token)), None)
                if here is not None:
                    hold(conn, here)
                elif table.mtt and director_of(table) is not None and director_of(table).status in ("running", "paused"):
                    # окно стола турнира, а игрок за другим столом этого турнира (пересадка) — открыть его стол
                    d = director_of(table)
                    e = d.find(pid=pid)
                    if e is not None and e.status == "playing" and e.table != table.code and e.table in d.tables:
                        return None, {"type": "elsewhere", "table": e.table}
            return None, {"type": "chat_history", "items": list(table.chat), "me": profiles.public(conn.profile)}
        # Вкладка лобби: держит место (по ключу места или, в турнире, по профилю), чтобы игрок не «ушёл с сайта»
        found = None
        if token and p is None:
            for t in all_tables():
                player = next((x for x in t.players() if secrets.compare_digest(x.token, token)), None)
                if player is not None:
                    found = (t, player)
                    break
        if found is None and p is None:
            # Турнир: место ищем и по профилю — после перезапуска сервера, со второго устройства, после пересадки.
            # Вкладка лобби держит одно место: первый идущий турнир, где игрок играет (остальные держит held_by)
            for d in live_directors():
                e = d.find(pid=pid)
                if e is not None and e.status == "playing" and e.table in d.tables:
                    found = (d.tables[e.table], e.player)
                    break
        if found:
            conn.table = found[0]
            hold(conn, found[1])
        return None, {"type": "presence", "seated": conn.player is not None,
                      "table": conn.table.code if conn.player else None}

    # ---------- общий чат лобби ----------
    if kind == "lobby_chat_history" and conn.lobby:
        return None, {"type": "lobby_chat_history", "items": profiles.lobby_chat_recent(), "owner": conn.owner}
    if kind == "lobby_chat" and conn.lobby:
        now = time.time()
        if now - conn.last_chat < 0.7:
            return "Slow down 🙂", None
        pid = conn.profile["id"]
        recent = [x for x in lobby_chat_times.get(pid, []) if now - x < 60]
        if len(recent) >= LOBBY_CHAT_PER_MINUTE:
            return "Too many messages — wait a minute 🙂", None
        msg = profiles.lobby_chat_add(pid, data.get("text"))
        if msg is None:
            return None, None
        conn.last_chat = now
        lobby_chat_times[pid] = recent + [now]
        lobby_outbox.append({"type": "lobby_chat", "msg": msg})
        return None, None
    if kind == "lobby_chat_delete" and conn.lobby:
        if not conn.owner:
            return "Only the owner can delete messages.", None
        try:
            msg_id = int(data.get("id"))
        except (TypeError, ValueError):
            return None, None
        if profiles.lobby_chat_delete(msg_id):
            lobby_outbox.append({"type": "lobby_chat_deleted", "id": msg_id})
        return None, None

    if kind == "away_all" and conn.profile is not None:
        # «Sit out all» из лобби: отойти (или вернуться) сразу на всех своих столах
        value = bool(data.get("value", True))
        conn.changed = False
        for t in all_tables(active_only=True):
            for q in t.players():
                if q.pid == conn.profile["id"] and t.seats[q.seat] is q and q.away != value:
                    conn.changed = True
                    q.away = value
                    q.timeouts = 0
                    if value and t.running and t.actor == q.seat:
                        t.act(q, "check" if q.bet >= t.current_bet else "fold")
        return None, None

    if kind == "sit_at" and conn.lobby:
        # Окно «Take a seat» в лобби: сесть за кэш-стол с выбранным бай-ином. Те же проверки, что и у окна стола
        # (место, 4 стола, сумма, баланс). Ответ — «seated»: лобби откроет стол, а ты там уже сидишь.
        req = data.get("req") if isinstance(data.get("req"), int) and not isinstance(data.get("req"), bool) else None
        target = TABLES.get(str(data.get("table") or ""))
        if target is None:
            return None, {"type": "sit_failed", "req": req, "text": "No such table."}
        error, _player = seat_player(conn, target, data.get("buyin"))
        if error:
            return None, {"type": "sit_failed", "req": req, "text": error}
        return None, {"type": "seated", "req": req, "table": target.code}

    if kind == "offload":
        # Auto offload: настройка профиля, действует на всех кэш-столах и устройствах, пока сам не выключит.
        # Без баланса Đ функции нет (выигрыш некуда «выводить»).
        if not WALLET_ON:
            return "The balance is off.", None
        pid = conn.profile["id"]
        key = f"offload:{pid}"
        if too_many(key, limit=40):              # 40 переключений за 10 минут хватит любому
            return SLOW_DOWN, None
        failed(key)
        value = data.get("value") is True
        conn.offload_tables = []
        if offload_pref.get(pid) != value:
            conn.offload_tables.append(conn.table)   # свой открытый стол — переключатель в верхней панели       # в базу и рассылка — только если правда поменялось
            profiles.set_offload(pid, value)
            offload_pref[pid] = value
            conn.offload_tables += [t for t in all_tables() if any(q.pid == pid for q in t.players())]
            for t in TABLES.values():
                for q in t.players():
                    if q.pid == pid:
                        q.offload = value
        return None, {"type": "offload", "value": value}

    # Дальше — только команды окна стола. Вкладка лобби (даже если держит место) за столом не пишет в чат,
    # не садится и не ходит; окно несуществующего стола (table None) — тоже ничего не делает.
    if conn.lobby or table is None:
        return None, None

    if kind == "chat":
        text = " ".join(str(data.get("text") or "").split())[:200]
        if not text:
            return None, None
        now = time.time()
        if now - conn.last_chat < 0.7:
            return "Slow down 🙂", None
        conn.last_chat = now
        if p:
            msg = {"name": p.name, "seat": p.seat, "watcher": False, "text": text, "t": now}
        else:                                   # зритель: имя из его профиля
            name = conn.profile["name"] if conn.profile else "Guest"
            msg = {"name": name, "seat": None, "watcher": True, "text": text, "t": now}
        msg["id"] = next(CHAT_IDS)              # номер сообщения: браузер не покажет одно сообщение дважды
        table.chat.append(msg)
        outbox.append((table, {"type": "chat", "msg": msg}))
        return None, None

    if kind == "history_list":
        return None, {"type": "history_list", "items": table.history_list(p)}
    if kind == "history_hand":
        try:
            no = int(data.get("no"))
        except (TypeError, ValueError):
            return "No such hand.", None
        hand = table.history_hand(no, p)
        if hand is None:
            return "That hand is no longer stored.", None
        return None, {"type": "history_hand", "hand": hand}

    if kind == "mtt_leave":
        # вылетел из турнира и нажал Leave: место «Rebuy?» больше не ждёт (ребай потом можно сделать из лобби)
        if conn.profile is not None and table is not None and table.mtt:
            d = director_of(table)
            if d is not None and d.drop_ghost(conn.profile["id"]):
                d.dirty = True                     # стол разошлёт ws-цикл (сообщение не из QUIET)
        return None, None

    if kind == "ledger_reset":
        if not conn.owner:
            return "Only the table owner can reset the results.", None
        who = p.name if p else (conn.profile["name"] if conn.profile else "Owner")
        table.reset_ledger(who)
        return None, None

    if kind == "sit" and table.mtt:
        return "This is a tournament table — register in the lobby (MTT tab).", None
    if kind == "sit":
        if p:
            return "You are already at the table.", None
        error, player = seat_player(conn, table, data.get("buyin"))
        if error:
            return error, None
        hold(conn, player)
        return None, {"type": "token", "token": player.token}

    if conn.lobby:                          # из лобби за столом не играют
        return None, None

    if p is None:
        return "Take a seat first.", None
    if table.seats[p.seat] is not p:
        # Вкладка помнит место, где его уже нет (вылетел, пересажен, убран из пульта) — забываем его
        detach(conn)
        return "Take a seat first.", None

    if kind in QUIET:
        table.seed_message(p, kind, data.get("id"), data.get("value"))
        return None, None
    if kind == "act":
        return table.act(p, str(data.get("action")), data.get("amount", 0)), None
    if kind == "rabbit":                    # Rabbit hunt: любой сидящий, в первые секунды после раздачи до ривера
        return table.rabbit_hunt(p, time.time()), None
    if table.mtt and kind in ("rebuy", "rebuy_skip", "leave"):
        return "In a tournament you can't leave the table or rebuy here — use Sit out.", None
    if kind == "rebuy" and p.paid:                 # сел с баланса Đ — и докупка с баланса
        amount, error = table.check_buyin(data.get("amount"))
        if error:
            return error, None
        if wallet_available(p.pid) < amount:
            return f"Not enough balance: this rebuy is {amount:,}.", None
        error = table.rebuy(p, amount)
        if error:
            return error, None
        try:
            save_cash(extra=[(p.pid, -amount, "rebuy", table.code)])
        except Exception as exc:
            table.undo_rebuy(p, amount)
            log_error("wallet rebuy", exc)
            return "Couldn't take the rebuy from your balance. Try again.", None
        return None, None
    if kind == "rebuy":
        return table.rebuy(p, data.get("amount")), None
    if kind == "rebuy_skip":
        table.skip_rebuy(p)
        return None, None
    if kind == "show":
        card = data.get("card")
        return table.show(p, card if isinstance(card, int) else -1), None
    if kind == "throw":
        return throw(table, p, data.get("item"), data.get("seat")), None
    if kind == "away":
        p.away = bool(data.get("value"))
        p.timeouts = 0
        if p.away and table.running and table.actor == p.seat:
            table.act(p, "check" if p.bet >= table.current_bet else "fold")
        return None, None
    if kind == "leave":
        table.leave(p)
        hold(conn, None)
        return None, {"type": "token", "token": ""}
    return "Unknown command.", None


def admit(request):
    """Общие лимиты сокетов (покер и казино): всего, с одного адреса, без входа. Возвращает адрес."""
    if len(connections) >= MAX_CONNECTIONS:
        raise web.HTTPServiceUnavailable()
    ip = client_ip(request)
    if sum(1 for c in connections if c.ip == ip) >= MAX_PER_IP:
        raise web.HTTPServiceUnavailable()
    if sum(1 for c in connections if c.profile is None) >= MAX_NO_LOGIN:
        raise web.HTTPServiceUnavailable()          # много сокетов без входа — новые не принимаем, пока те не закроются
    return ip


async def ws_handler(request):
    ip = admit(request)

    # heartbeat: каждые 25 секунд проверяем, что связь жива (и Cloudflare её не закрывает)
    ws = web.WebSocketResponse(heartbeat=25, max_msg_size=4096)
    await ws.prepare(request)
    conn = Conn(ws)
    conn.ip = ip
    # Вкладка лобби приходит без кода стола — у неё нет своего стола (держит места через hold, см. held_by).
    # Окно стола с неизвестным кодом — тоже без стола: на hello оно получит «gone» или «elsewhere».
    code = request.query.get("t", "")
    conn.table = find_table(code) if code else None
    conn.want = code[:40]
    # nginx пишет "site:sanya", если открыто с входом сайта (это хозяин); у остальных заголовка нет
    conn.owner = is_owner(request)
    connections.add(conn)

    async def need_login():                 # кто не вошёл за LOGIN_WAIT секунд — отключаем
        await asyncio.sleep(LOGIN_WAIT)
        if conn.profile is None:
            await ws.close()
    guard = asyncio.create_task(need_login())
    try:
        async for msg in ws:
            if msg.type != WSMsgType.TEXT:
                continue
            try:
                data = json.loads(msg.data)
            except ValueError:
                continue
            if not isinstance(data, dict):
                continue
            if data.get("type") == "bye":       # страница закрывается (pagehide) — это не обрыв связи
                conn.bye = True
                continue
            now = time.monotonic()
            if len(conn.msg_times) == MSG_PER_SECOND and now - conn.msg_times[0] < 1.0:
                continue                    # больше MSG_PER_SECOND сообщений за секунду — лишние отбрасываем
            conn.msg_times.append(now)
            if conn.profile is None and data.get("type") != "hello":
                continue                    # без входа — только «hello» с ключом входа
            if conn.table:
                conn.table.last_activity = time.time()
            try:
                error, private = handle(conn, data)
            except Exception as exc:        # ошибка в коде не должна обрывать связь игроку
                log_error(f"error ({data.get('type')})", exc)
                error, private = "Something went wrong on the server.", None
            if private:
                await send(conn, private)
            if conn.profile is None:
                await ws.close()
                break
            while outbox:
                where, note = outbox.pop(0)
                for other in list(connections):
                    if other.table is where and not other.lobby:
                        await send(other, note)
            while lobby_outbox:
                note = lobby_outbox.pop(0)
                for other in list(connections):
                    if other.lobby and other.profile is not None:
                        await send(other, note)
            if error:
                await send(conn, {"type": "error", "text": error})
            await send_wallet_notes()
            if conn.table:
                await send_fair_notes(conn.table)
            if data.get("type") == "offload":
                # Auto offload: только столы этого игрока (значок у места) и свой открытый стол (переключатель)
                for t in {t for t in getattr(conn, "offload_tables", ()) if t is not None}:
                    await broadcast(t)
            elif data.get("type") == "away_all":
                if conn.changed:
                    await broadcast()                   # «Sit out all» меняет все мои столы (без изменений — молчим)
            elif data.get("type") not in QUIET:
                # окно стола — разослать свой стол; лобби — только при входе, если держит место (онлайн-пометка)
                if conn.table is not None and (not conn.lobby or data.get("type") == "hello"):
                    await broadcast(conn.table)
                if data.get("type") == "sit_at" and str(data.get("table") or "") in TABLES:
                    await broadcast(TABLES[str(data.get("table"))])      # сел из лобби — за столом это видно сразу
                if conn.profile is not None:            # сел, встал, перешёл — сводка «мои столы» и самому себе
                    await push_my_tables({conn.profile["id"]})
            if data.get("type") == "hello" and conn.table and conn.table.shuffle and not conn.lobby:
                await send(conn, conn.table.shuffle.note())     # зашёл посреди перемешки — увидит её; секрет за него в этот раз делает сервер
    finally:
        guard.cancel()
        connections.discard(conn)
        if conn.profile is not None:
            casino_bye[conn.profile["id"]] = conn.bye     # для места в казино: сам закрыл или обрыв
        was = conn.player
        # Закрыл сам (страница успела сказать «ухожу») — обычные 12 / 15 с. Обрыв связи (Wi-Fi, сон ноутбука,
        # сервер не дождался ответа) — DROP_GRACE: за это время браузер сам переподключится, и место останется.
        # Вкладка лобби держит все места игрока — срок ставим каждому из них.
        for q in held_by(conn):
            q.window_grace = engine.WINDOW_GRACE if conn.bye else engine.DROP_GRACE
            q.offline_grace = engine.KICK_AFTER if conn.bye else engine.DROP_GRACE
        hold(conn, None)
        recount()                                     # закрыл последнюю вкладку сайта — через 15 секунд встанет
        if was is not None and conn.window and was.table_conns == 0:
            was.window_gone_at = time.time()          # закрыл окно стола (последнюю вкладку стола) — через 12 с встанет
        if conn.table is not None:                    # broadcast(None) — это рассылка всем столам
            await broadcast(conn.table)
    return ws


# ---------- страницы ----------
def page(name):
    # К адресам стилей и скриптов дописываем «версию» (время изменения файла).
    # Поменялся файл — поменялся адрес, и браузер с Cloudflare точно возьмут новый, а не старую копию.
    html = (STATIC / name).read_text(encoding="utf-8")
    def versioned(match):
        file = match.group(1)
        return f'"static/{file}?v={int((STATIC / file).stat().st_mtime)}"'
    html = re.sub(r'"static/([a-z]+\.(?:css|js|webmanifest))"', versioned, html)
    return web.Response(text=html, content_type="text/html", headers={"Cache-Control": "private, no-store"})


async def lobby_page(_request):
    return page("lobby.html")


async def table_page(_request):
    return page("table.html")


# ---------- лобби: профиль, фото, лидеры ----------
def is_owner(request):
    return DEV or request.headers.get("X-Auth-User", "").startswith("site:")


def me_from(request):
    return profiles.by_secret(request.headers.get("X-Profile", ""))


def is_mtt_admin(request):
    """Хозяин или админ турниров (его id в mtt_admins). Пускает только в пульт турниров."""
    if is_owner(request):
        return True
    me = me_from(request) if MTT_ADMINS else None
    return bool(me and me["id"] in MTT_ADMINS)


def admin_who(request):
    """Ник того, кто нажал кнопку пульта (для лога турнира)."""
    me = me_from(request)
    return me["name"] if me else "owner"


def online_list():
    """Кто сейчас на сайте и где: играет за столом, смотрит стол или в лобби.
    Берём открытые вкладки с профилем; один человек — одна строка (самое «активное» место)."""
    people = {}
    rank = {"playing": 0, "away": 1, "watching": 2, "lobby": 3}
    for conn in list(connections):
        if not conn.profile:
            continue
        pid = conn.profile["id"]
        seats = [(t, p) for t in all_tables(active_only=True) for p in t.players() if p.pid == pid]
        if seats:
            seat_table, p = seats[0]
            state = "away" if all(q.away for _, q in seats) else "playing"
            where = seat_table.name if len(seats) == 1 else f"{len(seats)} tables"
        elif not conn.lobby and conn.table is not None:
            state, where = "watching", conn.table.name
        else:
            state, where = "lobby", ""
        old = people.get(pid)
        app = conn.app or (old or {}).get("app")                # программа для компьютера и её версия
        if old is None or rank[state] < rank[old["state"]]:
            people[pid] = {"id": pid, "state": state, "where": where, "app": app}
        elif app:
            old["app"] = app
    out = []
    for item in people.values():
        prof = profiles.public(profiles.by_id(item["id"]))   # свежие ник и фото
        if prof:
            out.append({**item, "name": prof["name"], "avatar": prof["avatar"]})
    return sorted(out, key=lambda x: (rank[x["state"]], x["name"].lower()))


# ---------- обновление сайта с GitHub (кнопка хозяина в лобби) ----------
# Саму проверку и установку делает /usr/local/sbin/poker-updater (root, по таймеру).
# Сервер покера только показывает его отчёт и по кнопке кладёт файл-запрос.
UPDATE_STATUS = profiles.DATA / "update-status.json"
UPDATE_REQUEST = profiles.DATA / "update-request"


def update_status():
    try:
        st = json.loads(UPDATE_STATUS.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {"missing": True}
    st["requested"] = UPDATE_REQUEST.exists()
    return st


async def api_update(request):
    if not is_owner(request):
        return web.json_response({"error": "Only the owner can update the site."}, status=403)
    if request.content_type != "application/json":      # защита от подделанных запросов с чужих сайтов
        raise web.HTTPBadRequest()
    data = await request.json()
    st = update_status()
    avail = st.get("available") or {}
    if avail.get("tests") != "passed" or avail.get("sha") != data.get("sha"):
        return web.json_response({"error": "This version is not tested and ready yet."}, status=409)
    UPDATE_REQUEST.write_text(json.dumps({"sha": avail["sha"], "at": time.time()}), encoding="utf-8")
    return web.json_response({"ok": True, "update": update_status()})


def lobby_data(request):
    me = me_from(request)
    if me is None:                               # не вошёл — только форма входа, без лидеров и списка онлайн
        return {"me": None, "owner": is_owner(request), "need_invite": not is_owner(request)}
    mine = table_of_pid(me["id"]) if me else None
    tables = [{"id": t.code, "name": t.name, "sb": t.sb, "bb": t.bb, "min_buyin": t.min_buyin, "buyins": t.buyins,
               "game": t.game, "bomb": t.bomb_bb * t.bb, "double_board": t.double_board, "aof": t.aof,
               "vip": getattr(t, "vip", False), "seated": [{"name": p.name, "avatar": p.avatar} for p in t.players()], "seats": len(t.seats)}
              for t in TABLES.values()]
    return {
        "me": profiles.public(me),
        "owner": is_owner(request),
        "mtt_admin": is_mtt_admin(request),       # пункт меню «Tournament admin» (пульт турниров)
        "tables": tables,
        "mine": mine.code if mine else None,       # за каким столом сижу
        "mine_name": mine.name if mine else None,  # его название (стол турнира — не из списка кэш-столов)
        "mine_mtt": bool(mine and mine.mtt),
        "my": my_tables(me["id"]),                  # все мои места (до MAX_TABLES): «My tables» в лобби
        "slots": slots(me["id"]),                   # сколько столов занято
        "max_tables": MAX_TABLES,
        "online": online_list(),                     # кто сейчас на сайте
        "update": update_status() if is_owner(request) else None,   # обновления с GitHub — только хозяину
        "leaders": profiles.leaderboard(),          # рейтинг Diddy
        "wallet": wallet_view(me["id"]),            # баланс Đ (None — выключен)
        "casino": casino_lobby(me["id"]),           # столы блэкджека (None — казино выключено)
        "rush": rush_lobby(),                       # Diddy Rush (None — выключен)
        "slot": slot_lobby(),                       # Le Diddy (None — выключен)
        "richest": profiles.wallet_richest() if WALLET_ON else None,   # вкладка Richest
        "since": profiles.diddy_since(),
        "news": profiles.news_list(),
    }


def admin_data():
    return {"invite": profiles.invite_code(), "players": profiles.all_players()}


async def mtt_admin_page(_request):
    """Пульт турниров для админа турниров (и хозяина). Страница — пустая оболочка без данных: ключ профиля
    браузер шлёт только в запросах к API, поэтому права проверяет /api/mtt/admin (остальным — 403 и надпись)."""
    return page("mttadmin.html")


async def admin_page(request):
    """Страница владельца. Остальным — «не найдено»: про неё не нужно даже знать."""
    if not is_owner(request):
        raise web.HTTPNotFound()
    return page("admin.html")


async def api_admin_state(request):
    if not is_owner(request):
        return err("Only the owner can do this.", 403)
    me = me_from(request)
    return web.json_response({"admin": admin_data(), "news": profiles.news_list(50), "update": update_status(),
                              "me": profiles.public(me) if me else None},
                             headers={"Cache-Control": "private, no-store"})


async def api_lobby(request):
    return web.json_response(lobby_data(request), headers={"Cache-Control": "private, no-store"})


# ---------- служебный адрес для обновлялки ----------
# Обновлялка на этом же сервере спрашивает: жив ли сайт и сколько человек сидит за столами
# (чтобы не перезапускать сайт посреди раздачи). Отвечаем только ей: запрос с самого сервера
# напрямую, не через nginx/Cloudflare. Никаких ников и личных данных — только число.
LOCAL_HOSTS = ("127.0.0.1", "::1")


def from_this_server(request):
    if request.remote not in LOCAL_HOSTS:
        return False
    if any(h in request.headers for h in ("CF-Connecting-IP", "X-Real-IP", "X-Forwarded-For")):
        return False                                  # пришло через Cloudflare/прокси — значит, от посетителя
    host = request.host.rsplit(":", 1)[0].strip("[]")
    return host in ("127.0.0.1", "localhost", "::1")


async def api_health(request):
    if not from_this_server(request):
        raise web.HTTPNotFound()
    seated = sum(len(t.players()) for t in all_tables(active_only=True))   # и участники идущего турнира
    # казино: идёт раунд с деньгами — ждать (стол на паузе после сбоя не ждём: его раунд вернёт bj_recover при запуске)
    seated += sum(t.seated() for t in CASINO.values() if t.busy() and not t.paused)
    return web.json_response({"ok": True, "seated": seated}, headers={"Cache-Control": "no-store"})


# ---------- аккаунты: регистрация, вход, выход, пароль ----------
# Защита от подбора паролей: не больше нескольких неудачных попыток за 10 минут —
# с одного адреса и на один ник. Хранится в памяти (после перезапуска — заново).
FAIL_WINDOW = 10 * 60
fails = {}


def client_ip(request):
    """Адрес посетителя для лимитов (вход, регистрация, сокеты).
    Только X-Real-IP — его ставит nginx (настоящий адрес соединения). CF-Connecting-IP не читаем: клиент, зашедший
    прямо на сервер, может прислать его сам. Без nginx (локально, тесты) — адрес соединения.
    IPv6: считаем по сети /64 — у одного компьютера адресов в ней много, иначе лимит легко обойти."""
    raw = (request.headers.get("X-Real-IP") or request.remote or "?").strip()
    try:
        ip = ipaddress.ip_address(raw)
    except ValueError:
        return raw[:64]
    if ip.version == 6:
        if ip.ipv4_mapped:
            return str(ip.ipv4_mapped)
        return str(ipaddress.ip_network(f"{ip}/64", strict=False))
    return str(ip)


def too_many(*keys, limit):
    now = time.time()
    for key in keys:
        fails[key] = [t for t in fails.get(key, []) if now - t < FAIL_WINDOW]
        if len(fails[key]) >= limit:
            return True
    return False


def failed(*keys):
    for key in keys:
        fails.setdefault(key, []).append(time.time())
    if len(fails) > 5000:                    # не копим мусор
        now = time.time()
        for key in [k for k, v in fails.items() if not v or now - v[-1] > FAIL_WINDOW]:
            del fails[key]


async def json_body(request):
    if request.content_type != "application/json":      # защита от подделанных запросов с чужих сайтов
        raise web.HTTPBadRequest()
    try:
        data = await request.json()
    except ValueError:
        raise web.HTTPBadRequest()
    if not isinstance(data, dict):
        raise web.HTTPBadRequest()
    return data


def err(text, status=400):
    return web.json_response({"error": text}, status=status)


SLOW_DOWN = "Too many attempts. Wait 10 minutes and try again."
PERIODS = {"all": None, "30d": 30 * 86400, "7d": 7 * 86400, "today": 86400}


async def api_player_stats(request):
    """Цифры игрока для окна у стола: GET /api/player/<pid>/stats?kind=cash|mtt&period=all|30d|7d|today.
    Только «действие / возможность» по каждой цифре и число раздач. Раздач, карт и заметок здесь нет."""
    me = me_from(request)
    if me is None:
        return err("Log in first.", 401)
    if too_many("stats:" + str(me["id"]), limit=60):            # 60 открытий окна за 10 минут
        return err(SLOW_DOWN, 429)
    failed("stats:" + str(me["id"]))
    try:
        pid = int(request.match_info["pid"])
    except ValueError:
        raise web.HTTPNotFound()
    prof = profiles.by_id(pid)
    if prof is None:
        return err("No such player.", 404)
    kind = request.query.get("kind", "cash")
    period = request.query.get("period", "all")
    if kind not in ("cash", "mtt", "aof") or period not in PERIODS:
        return err("Bad request.")
    since = 0 if PERIODS[period] is None else time.time() - PERIODS[period]
    pub = profiles.public(prof)
    return web.json_response({"id": pid, "name": pub["name"], "avatar": pub["avatar"], "kind": kind, "period": period,
                              "since": profiles.hands_since(), **profiles.player_stats_cached(pid, kind, period, since),
                              # казино: итоги видят все (решение Саши 2026-12-01), за всё время
                              "casino": profiles.bj_my_stats(pid) if CASINO_ON else None,
                              "rush": profiles.rush_my_stats(pid) if RUSH_ON else None,
                              "slot": profiles.slot_my_stats(pid) if SLOT_ON else None},
                             headers={"Cache-Control": "private, no-store"})


async def api_notes(request):
    """Мои заметки об игроках (видит только автор: автор — из ключа входа, а не из запроса)."""
    me = me_from(request)
    if me is None:
        return err("Log in first.", 401)
    if request.method == "GET":
        return web.json_response({"notes": {str(k): v for k, v in profiles.notes_of(me["id"]).items()}},
                                 headers={"Cache-Control": "private, no-store"})
    if too_many("note:" + str(me["id"]), limit=60):             # 60 сохранений за 10 минут
        return err(SLOW_DOWN, 429)
    failed("note:" + str(me["id"]))
    try:
        target = int(request.match_info["pid"])
    except (KeyError, ValueError):
        raise web.HTTPNotFound()
    data = await json_body(request)
    error = profiles.note_set(me["id"], target, data.get("color", ""), data.get("text", ""))
    if error:
        return err(error)
    return web.json_response({"notes": {str(k): v for k, v in profiles.notes_of(me["id"]).items()}})


async def api_register(request):
    data = await json_body(request)
    ip = "reg:" + client_ip(request)
    if too_many(ip, limit=10):
        return err(SLOW_DOWN, 429)
    prof, token, error = await profiles.register(data.get("name"), data.get("password"),
                                                data.get("invite"), is_owner(request))
    if error:
        if "invite" in error:
            failed(ip)                       # угадывание кода приглашения — тоже попытка
        return err(error)
    return web.json_response({"token": token, "me": profiles.public(prof)})


async def api_login(request):
    data = await json_body(request)
    ip, name = "ip:" + client_ip(request), "name:" + profiles.clean_name(data.get("name")).casefold()
    if too_many(ip, limit=20) or too_many(name, limit=8):
        return err(SLOW_DOWN, 429)
    prof, token, error = await profiles.login(data.get("name"), data.get("password"))
    if error:
        failed(ip, name)
        return err(error, 401)
    return web.json_response({"token": token, "me": profiles.public(prof)})


async def api_wallet_claim(request):
    """Collect: бесплатные фишки раз в период. Проверка «прошёл ли час» и запись — в базе одним шагом."""
    await json_body(request)
    me = me_from(request)
    if me is None:
        return err("Log in first.", 401)
    if not WALLET_ON:
        return err("The balance is off.", 404)
    key = f"claim:{me['id']}"
    if too_many(key, limit=30):                   # 30 нажатий за 10 минут хватит любому
        return err(SLOW_DOWN, 429)
    failed(key)
    _bal, error = profiles.wallet_claim(me["id"])
    view = wallet_view(me["id"])
    if error:
        return web.json_response({"error": f"Too early: next free chips in {view['left'] // 60:02d}:{view['left'] % 60:02d}.",
                                  "wallet": view}, status=409)
    wallet_notes.append((me["id"], {}))           # другие вкладки этого игрока (окна столов) — тоже новый баланс
    return web.json_response({"wallet": view})


def wallet_admin_view(pid=None, casino=True):
    """Для хозяина: включён ли баланс, балансы игроков, журнал (последние 100 или одного игрока), сходимость."""
    def held(t, p):                    # как в снимке стола: вложенное в раздачу — пока банк не раздан (settled)
        return p.stack + (p.total if t.running and not t.settled else 0)
    paid = sum(held(t, p) for t in TABLES.values() for p in t.players() if p.paid)
    seated = {p.pid: held(t, p) for t in TABLES.values() for p in t.players() if p.paid and p.pid is not None}
    players = [{**r, "at_tables": seated.get(r["id"], 0)} for r in profiles.wallet_richest(1000)]
    return {"on": WALLET_ON, "start": profiles.WALLET["start"], "claim": profiles.WALLET["claim"],
            "hours": profiles.WALLET["period"] / 3600, "players": players,
            "moves": profiles.wallet_moves(pid, 100, casino), "audit": profiles.wallet_audit(at_tables=paid),
            "casino": CASINO_ON, "bj_audit": bj_audit_cached() if CASINO_ON else None,
            "rush_audit": rush_audit_cached() if RUSH_ON else None,
            "slot_audit": slot_audit_cached() if SLOT_ON else None}


_bj_audit_cache = [0.0, None]
_rush_audit_cache = [0.0, None]


def rush_audit_cached():
    """Сверка Diddy Rush пересчитывает все раунды из зёрен — тоже не чаще раза в минуту."""
    if _rush_audit_cache[1] is None or time.time() - _rush_audit_cache[0] > 60:
        _rush_audit_cache[:] = [time.time(), profiles.rush_audit()]
    return _rush_audit_cache[1]


def bj_audit_cached():
    """Пересчёт всех раундов казино — не чаще раза в минуту (страница хозяина обновляется часто, а раундов много)."""
    if _bj_audit_cache[1] is None or time.time() - _bj_audit_cache[0] > 60:
        _bj_audit_cache[:] = [time.time(), profiles.bj_audit()]
    return _bj_audit_cache[1]


async def api_wallet_admin(request):
    """Инструменты хозяина: выдать (+N), поставить ровно N, сброс всем, журнал. Каждое действие — в журнале (ref = хозяин)."""
    if not is_owner(request):
        return err("Only the owner can do this.", 403)
    if request.method == "GET":
        try:
            pid = int(request.query["pid"]) if request.query.get("pid") else None
        except ValueError:
            return err("No such player.", 404)
        return web.json_response(wallet_admin_view(pid, casino=request.query.get("casino") != "0"),
                                 headers={"Cache-Control": "private, no-store"})
    data = await json_body(request)
    flush_wallet()                     # ожидающие доливы и кэш-ауты — в базу раньше, чем хозяин поменяет баланс (без await)
    action = data.get("action")
    if action not in ("grant", "set", "reset"):
        return err("Unknown action.")
    who = (request.headers.get("X-Auth-User") or "").removeprefix("site:")[:40] or ("dev" if DEV else "owner")
    pid = data.get("pid")
    if action != "reset" and (isinstance(pid, bool) or not isinstance(pid, int)):
        return err("No such player.", 404)
    amount = data.get("amount", 0)
    if isinstance(amount, bool) or not isinstance(amount, int):
        return err("Enter the amount as a number.")
    error = profiles.wallet_owner(action, who, pid, amount)
    if error:
        return err(error)
    if action == "reset":
        for conn in connections:
            if conn.profile is not None:
                wallet_notes.append((conn.profile["id"], {}))
    else:
        wallet_notes.append((pid, {}))
    await send_wallet_notes()
    return web.json_response(wallet_admin_view())


async def api_logout(request):
    await json_body(request)
    profiles.logout(request.headers.get("X-Profile", ""))
    return web.json_response({"ok": True})


async def api_password(request):
    data = await json_body(request)
    me = me_from(request)
    if me is None:
        return err("Log in first.", 401)
    key = f"pw:{me['id']}"
    if too_many(key, limit=8):
        return err(SLOW_DOWN, 429)
    error = await profiles.change_password(me["id"], data.get("old"), data.get("new"),
                                            request.headers.get("X-Profile", ""))
    if error:
        failed(key)
        return err(error)
    return web.json_response({"ok": True})


async def api_profile(request):
    """Сменить ник (вход — ключ в заголовке X-Profile)."""
    data = await json_body(request)
    me = me_from(request)
    if me is None:
        return err("Log in first.", 401)
    if table_of_pid(me["id"]):
        return err("You can change your nickname after you leave the table.", 409)
    error = profiles.rename(me["id"], data.get("name"))
    if error:
        return err(error)
    return web.json_response({"me": profiles.public(profiles.by_id(me["id"]))})


# ---------- инструменты хозяина: код приглашения, сброс пароля, удаление аккаунта ----------
async def api_news(request):
    """Новости в лобби: пишет, закрепляет и удаляет только хозяин."""
    if not is_owner(request):
        return err("Only the owner can do this.", 403)
    data = await json_body(request)
    action = data.get("action")
    if action == "post":
        if profiles.news_add("owner", data.get("text"), pinned=bool(data.get("pin"))) is None:
            return err("Write something first.")
        return web.json_response({"news": profiles.news_list()})
    try:
        news_id = int(data.get("id"))
    except (TypeError, ValueError):
        return err("No such news.", 404)
    ok = (profiles.news_pin(news_id, bool(data.get("pin"))) if action == "pin"
          else profiles.news_delete(news_id) if action == "delete" else None)
    if ok is None:
        return err("Unknown action.")
    if not ok:
        return err("No such news.", 404)
    return web.json_response({"news": profiles.news_list()})


# ---------- API турнира ----------
def mtt_live_views(request, admin=False):
    """Все турниры в памяти (открытые и недавно закончившиеся) для поля «live»: где я играю → идущие →
    регистрация по времени старта → закончившиеся."""
    me = me_from(request)
    pid = me["id"] if me else None
    now = time.time()

    def order(d):
        e = d.find(pid=pid) if pid is not None else None
        rank = 0 if e is not None and e.status == "playing" and d.status in ("running", "paused") else \
            1 if d.status in ("running", "paused") else 2 if d.status == "registration" else 3
        return (rank, d.starts_at or float("inf") if rank == 2 else 0, d.tid)
    return [tournament.public_view(d, now, pid, admin=admin) for d in sorted(MTTS.values(), key=order)]


def mtt_view(request, admin=False, d=None):
    """Вид турнира d (по умолчанию — featured_mtt(): для старого поля «active»)."""
    me = me_from(request)
    d = d or featured_mtt()
    return tournament.public_view(d, time.time(), me["id"] if me else None, admin=admin) if d is not None else None


async def api_mtt(request):
    """Вкладка MTT в лобби: текущий турнир, прошлые, таблица лидеров турниров."""
    me = me_from(request)
    if me is None:
        return err("Log in first.", 401)
    past = []
    for t in profiles.mtt_list(10):
        if t["status"] != "finished" or t["id"] in MTTS:          # турнир в памяти показан сверху, не в прошлых
            continue
        rows = profiles.mtt_results(t["id"])
        mine = next((r for r in rows if r["pid"] == me["id"]), None)
        past.append({"id": t["id"], "name": t["name"], "ended": t["ended"], "started": t["started"], "test": t["test"],
                     "currency": tournament.currency(t["config"]),
                     "players": len(rows), "winner": next((r["name"] for r in rows if r["place"] == 1), None),
                     "places": [{"place": r["place"], "name": r["name"], "points": r["points"], "trophy": r["trophy"],
                                 "prize": r["prize"]} for r in rows],
                     "pool": sum(r["paid"] for r in rows),
                     "me": {"place": mine["place"], "points": mine["points"], "trophy": mine["trophy"],
                            "prize": mine["prize"], "paid": mine["paid"]} if mine else None})
    # live — все турниры в памяти; active — первый из них для старых вкладок (убрать через неделю после включения)
    return web.json_response({"live": mtt_live_views(request), "active": mtt_view(request), "past": past,
                              "leaders": profiles.mtt_leaderboard()},
                             headers={"Cache-Control": "private, no-store"})


async def api_mtt_card(request):
    """Карточка одного турнира: текущего (из памяти) или законченного (из базы). Только для вошедших игроков.
    Черновики и отменённые не показываем. Внутри — только ник, аватар, стек, стол, ребаи, место и приз."""
    me = me_from(request)
    if me is None:
        return err("Log in first.", 401)
    tid = int(request.match_info["tid"])
    headers = {"Cache-Control": "private, no-store"}
    d = MTTS.get(tid)
    if d is not None and d.status != "cancelled":
        return web.json_response(tournament.card_view(d, time.time(), me["id"]), headers=headers)
    row = profiles.mtt_get(tid)
    if row is None or row["status"] != "finished":
        return err("No such tournament.", 404)

    def avatar_of(pid):
        p = profiles.by_id(pid)
        return profiles.avatar_url(p["avatar"]) if p else None
    view = tournament.past_card(row, profiles.mtt_results(tid), me["id"], avatar_of)
    return web.json_response(view, headers=headers)


async def api_mtt_player(request):
    """Запись, отмена записи, ребай. Только для текущего турнира."""
    me = me_from(request)
    if me is None:
        return err("Log in first.", 401)
    await json_body(request)
    try:
        tid = int(request.match_info["tid"])
    except ValueError:
        raise web.HTTPNotFound()
    d = MTTS.get(tid)
    if d is None:
        return err("This tournament is not open.", 404)
    action = request.match_info["action"]
    if too_many("mtt:" + str(me["id"]), limit=30):
        return err(SLOW_DOWN, 429)
    failed("mtt:" + str(me["id"]))            # считаем каждый вызов: не больше 30 за 10 минут
    # запись в турнир занимает один из MAX_TABLES слотов сразу; ребай вылетевшего — снова занимает
    entry = d.find(pid=me["id"])
    takes_slot = (action == "register" and entry is None) or (action == "rebuy" and entry is not None and entry.status == "out")
    if takes_slot and slots(me["id"]) >= MAX_TABLES:
        return err(TOO_MANY_TABLES, 409)
    if action == "register":
        error = d.register(me["id"], me["name"], profiles.avatar_url(me["avatar"]))
    elif action == "unregister":
        error = d.unregister(me["id"])
    elif action == "rebuy":
        error = d.rebuy(pid=me["id"])
    else:
        raise web.HTTPNotFound()
    if error:
        return err(error, 409)
    d.maybe_save(time.time(), force=True)
    await mtt_after_tick(d)
    await push_my_tables({me["id"]})
    return web.json_response({"active": mtt_view(request, d=d), "live": mtt_live_views(request)})


async def api_mtt_admin_get(request):
    if not is_mtt_admin(request):
        return err("Only the owner can do this.", 403)
    rows = profiles.mtt_list(30, drafts=True)
    for r in rows:
        r.pop("state", None)                          # снимок большой и пульту не нужен
        if r["status"] == "finished":
            r["results"] = profiles.mtt_results(r["id"])
    return web.json_response({"live": mtt_live_views(request, admin=True), "active": mtt_view(request, admin=True),
                              "max_live": MAX_LIVE_MTT, "list": rows,
                              "defaults": tournament.default_config(), "templates": tournament.TEMPLATES},
                             headers={"Cache-Control": "private, no-store"})


async def api_mtt_admin(request):
    """Пульт хозяина: создать, изменить черновик, открыть регистрацию, старт, пауза, отмена, убрать игрока…"""
    if not is_mtt_admin(request):
        return err("Only the owner can do this.", 403)
    data = await json_body(request)
    action = data.get("action")
    now = time.time()
    try:
        tid = int(data.get("id")) if data.get("id") is not None else None
    except (TypeError, ValueError):
        return err("No such tournament.", 404)
    starts_at = data.get("starts_at")
    if starts_at is not None and (isinstance(starts_at, bool) or not isinstance(starts_at, (int, float))
                                  or not math.isfinite(starts_at) or not now - 86400 <= starts_at <= now + 366 * 86400):
        return err("Bad start time.")
    if action in ("create", "update"):
        name = " ".join(str(data.get("name") or "").split())[:40]
        if not name:
            return err("Give the tournament a name.")
        cfg, error = tournament.validate_config(data.get("config") or {})
        if error:
            return err(error)
        if action == "create":
            tid = profiles.mtt_create(name, cfg, test=cfg["test"], starts_at=starts_at)
        else:
            row = profiles.mtt_get(tid)
            if row is None or row["status"] != "draft":
                return err("Only a draft can be changed.", 409)
            profiles.mtt_update(tid, name=name, config=cfg, test=int(cfg["test"]), starts_at=starts_at)
        return web.json_response({"id": tid, "list": profiles.mtt_list(30, drafts=True)})
    if action == "rename":
        # Правка идущего, закончившегося или отменённого турнира: только название и валюта (знак у сумм).
        # Деньги, стеки, места и итоги (mtt_results) не трогаем — это история денег.
        row = profiles.mtt_get(tid)
        if row is None or row["status"] in ("draft", "deleted"):
            return err("No such tournament.", 404)
        name = " ".join(str(data.get("name") or "").split())[:40]
        if not name:
            return err("Give the tournament a name.")
        cur = data.get("currency", tournament.currency(row["config"]))
        if not isinstance(cur, str) or cur not in tournament.CURRENCIES:     # список/объект — тоже отказ, не 500
            return err("Unknown currency.")
        d = MTTS.get(tid)
        live = d is not None
        old_name, old_cur = row["name"], tournament.currency(row["config"])
        notes = []
        if name != old_name:
            notes.append(f"renamed {old_name} → {name}")
        if cur != old_cur:
            notes.append(f"currency {tournament.CURRENCIES[old_cur]} → {tournament.CURRENCIES[cur]}")
        if notes:
            profiles.mtt_update(tid, name=name, config={**row["config"], "currency": cur})
            text = f"👤 {admin_who(request)} · " + " · ".join(notes)
            if live:
                d.name = name
                d.cfg["currency"] = cur
                d.now = now
                d.event("admin", text)
                d.dirty = True
                d.maybe_save(now, force=True)
                await mtt_after_tick(d)
            elif row["state"]:
                st = row["state"]
                st["name"], st["config"] = name, {**(st.get("config") or {}), "currency": cur}
                st["events"] = (list(st.get("events") or []) + [{"kind": "admin", "text": text, "t": now}])[-100:]
                profiles.mtt_put_state(tid, st)
        out = {"list": profiles.mtt_list(30, drafts=True)}
        if live:
            out["active"] = mtt_view(request, admin=True, d=d)
            out["live"] = mtt_live_views(request, admin=True)
        return web.json_response(out)
    if action == "delete":
        # Черновик — стираем совсем. Законченный или отменённый — убираем из всех списков (итоги остаются в рейтинге).
        # Идущий (регистрация, игра, пауза) удалить нельзя: сначала Cancel.
        row = profiles.mtt_get(tid)
        if row is None or row["status"] == "deleted":
            return err("No such tournament.", 404)
        live = tid in MTTS and MTTS[tid].status in profiles.MTT_ACTIVE
        if row["status"] in profiles.MTT_ACTIVE or live:
            return err("Cancel the tournament first.", 409)
        if row["status"] == "draft":
            profiles.mtt_delete(tid)
        else:
            profiles.mtt_hide(tid)
            MTTS.pop(tid, None)                # законченный турнир больше не показываем в лобби
        return web.json_response({"list": profiles.mtt_list(30, drafts=True)})
    if action == "open":
        row = profiles.mtt_get(tid)
        if row is None or row["status"] != "draft":
            return err("Only a draft can be opened.", 409)
        if len(open_directors()) >= MAX_LIVE_MTT:
            return err("Another tournament is already open — finish or cancel it first.", 409)
        for old in [k for k, x in MTTS.items() if x.status not in MTT_OPEN]:
            MTTS.pop(old)                      # закончившиеся уступают место в лобби новому
        d = tournament.Director(tid, row["name"], row["config"], save=mtt_save)
        d.starts_at = row["starts_at"]
        d.now = now
        d.event("admin", f"👤 {admin_who(request)} · open registration")
        d.maybe_save(now, force=True)
        adopt(d)
        return web.json_response({"active": mtt_view(request, admin=True, d=d), "live": mtt_live_views(request, admin=True)})
    d = MTTS.get(tid)
    if d is None:
        return err("This tournament is not open.", 404)
    if action == "start":
        error = d.start(now)              # с кэш-столов никого не поднимаем: запись уже заняла слот
    elif action == "pause":
        error = d.pause(now)
    elif action == "next_level":
        error = d.next_level(now)
    elif action == "resume":
        error = d.resume(now)
    elif action == "cancel":
        error = d.cancel(now)
    elif action == "kick":
        error = d.kick(pid=data.get("pid"), name=data.get("name"))
    elif action == "extend_reg":
        level = data.get("level")
        if isinstance(level, bool) or not isinstance(level, int) or not d.level + 1 <= level <= len(d.cfg["levels"]):
            error = "Pick a level from the current one to the last."
        else:
            d.cfg["late_reg_level"] = level
            d.dirty = d.urgent = True
            error = None
    elif action == "add_bots":
        n = data.get("n")
        error = d.add_bots(n) if isinstance(n, int) and not isinstance(n, bool) and 1 <= n <= 20 else "From 1 to 20 bots."
    elif action == "remove_bots":
        error = d.remove_bots()
    elif action == "starts_at":
        d.starts_at = starts_at
        d.dirty = d.urgent = True
        error = None
    else:
        return err("Unknown action.")
    if error:
        return err(error, 409)
    d.now = now
    d.event("admin", f"👤 {admin_who(request)} · {admin_what(action, data, d)}")    # кто что нажал
    d.maybe_save(now, force=True)
    await mtt_after_tick(d)
    return web.json_response({"active": mtt_view(request, admin=True, d=d), "live": mtt_live_views(request, admin=True)})


def admin_what(action, data, d):
    """Короткая запись действия пульта для лога турнира d."""
    if action == "kick":
        e = d.find(pid=data.get("pid"), name=data.get("name"))
        return f"removed {e.name}" if e else "removed a player"
    if action == "extend_reg":
        return f"late reg until level {data.get('level')}"
    if action == "add_bots":
        return f"added {data.get('n')} bots"
    return {"start": "start", "pause": "pause", "next_level": "next level", "resume": "resume", "cancel": "cancel",
            "remove_bots": "removed bots", "starts_at": "start time"}.get(action, action)


async def api_admin(request):
    if not is_owner(request):
        return err("Only the owner can do this.", 403)
    data = await json_body(request)
    action = data.get("action")
    if action == "invite":
        error = profiles.set_invite_code(data.get("code"))
        if error:
            return err(error)
        return web.json_response({"admin": admin_data()})
    try:
        target = profiles.by_id(int(data.get("id")))
    except (TypeError, ValueError):
        target = None
    if target is None:
        return err("No such player.", 404)
    if action == "reset_password":
        temp = await profiles.reset_password(target["id"])
        return web.json_response({"password": temp, "name": target["name"], "admin": admin_data()})
    if action == "delete":
        if table_of_pid(target["id"]):
            return err("This player is seated at a table — wait until they leave.", 409)
        flush_wallet()                       # его кэш-аут (только что встал) — на баланс раньше, чем профиль удалится
        profiles.delete_profile(target["id"])
        for conn in list(connections):       # открытые вкладки этого игрока — закрыть
            if conn.profile and conn.profile["id"] == target["id"]:
                conn.profile = None
                await conn.ws.close()
        return web.json_response({"admin": admin_data()})
    return err("Unknown action.")


async def api_avatar(request):
    me = me_from(request)
    if me is None:
        return web.json_response({"error": "Log in first."}, status=401)
    if request.method == "DELETE":
        profiles.remove_avatar(me["id"])
        url = ""
    else:
        body = await request.read()
        if not body or len(body) > profiles.MAX_UPLOAD:
            return web.json_response({"error": "The photo must be under 4 MB."}, status=400)
        webp = await asyncio.to_thread(profiles.make_avatar, body)   # уменьшение — в отдельном потоке
        if webp is None:
            return web.json_response({"error": "That does not look like an image. Use JPG, PNG, WebP or GIF."}, status=400)
        url = profiles.set_avatar(me["id"], webp)
    for t in all_tables():                       # если сидит за столом — новое фото сразу видно всем
        for p in t.players():
            if p.pid == me["id"]:
                p.avatar = url
    await broadcast()
    return web.json_response({"me": profiles.public(profiles.by_id(me["id"]))})


async def api_reset_stats(request):
    if not is_owner(request):
        return web.json_response({"error": "Only the owner can reset the statistics."}, status=403)
    if request.content_type != "application/json":      # защита от подделанных запросов с чужих сайтов
        raise web.HTTPBadRequest()
    profiles.reset_stats()
    return web.json_response(lobby_data(request))


async def avatar_file(request):
    name = request.match_info["name"]
    if not re.fullmatch(r"\d+-[0-9a-f]{12}\.webp", name):
        raise web.HTTPNotFound()
    path = profiles.AVATARS / name
    if not path.is_file():
        raise web.HTTPNotFound()
    # имя файла меняется при каждой новой загрузке, поэтому браузер может хранить его долго
    return web.FileResponse(path, headers={"Cache-Control": "private, max-age=604800"})


async def static_file(request):
    name = request.match_info["name"]
    path = (STATIC / name).resolve()
    if path.parent != STATIC or not path.is_file() or path.suffix not in (".js", ".css", ".svg", ".webp", ".png", ".woff2", ".webmanifest"):
        raise web.HTTPNotFound()
    headers = {"Cache-Control": "private, no-store"}
    if path.suffix == ".webmanifest":                # «На экран Домой»: описание приложения (иконка, без адресной строки)
        headers["Content-Type"] = "application/manifest+json"
    return web.FileResponse(path, headers=headers)


# ---------- шансы при олл-ине ----------
async def update_equity(table):
    """Олл-ин: считаем шансы игроков для текущей доски. Считаем в отдельном потоке,
    чтобы стол не «замирал», пока идёт подсчёт (до флопа — 100 000 вариантов досок)."""
    need = table.equity_need()
    if need is None or table.equity_key == need:
        return False
    players = [p for p in table.active()]
    hands = [list(p.cards) for p in players]
    board = list(table.board)
    board2 = list(table.board2) if table.double_board else None
    v1, v2 = await asyncio.to_thread(table.calc_equity, hands, board, board2)
    if table.equity_need() != need:          # пока считали, доска уже поменялась
        return False
    table.set_equity({p.seat: value for p, value in zip(players, v1)},
                     {p.seat: value for p, value in zip(players, v2)} if v2 else None)
    return True


async def equity_then_broadcast(table):
    try:
        if await update_equity(table):
            await broadcast(table)
    except Exception as exc:
        print(f"equity error: {exc!r}", flush=True)


# ---------- турнир: после каждого такта директора ----------
def detach(conn):
    """Вкладка больше не «держит» игрока (его нет на этом месте)."""
    hold(conn, None)


def seated_somewhere(p):
    return any(t.seats[p.seat] is p for t in all_tables() if p.seat < len(t.seats))
async def mtt_after_tick(d):
    """Турнир d: пересадки, рассадка на старте, конец турнира — сказать браузерам и записать итоги."""
    moved = list(d.moves)
    d.moves.clear()
    for p, code in moved:
        new = d.tables.get(code)
        if new is None or p.pid is None:
            continue
        for conn in list(connections):
            if not conn.profile or conn.profile["id"] != p.pid:
                continue
            if conn.lobby:
                # вкладка лобби теперь «держит» место в турнире; место в ДРУГОМ турнире она не бросает (его держит held_by)
                other = conn.player is not None and conn.player is not p and conn.table is not None \
                    and conn.table.mtt and getattr(conn.table, "tid", None) != d.tid
                if not other:
                    hold(conn, p)
                    conn.table = new
                await send(conn, {"type": "mtt_seat", "table": code})
            elif conn.table is not new and (conn.player is p or (conn.table is not None and conn.table.mtt
                                                                  and getattr(conn.table, "tid", None) == d.tid)):
                # окно этого места или окно стола ЭТОГО турнира переходит само; кэш-окна и окна других турниров не трогаем
                await send(conn, {"type": "elsewhere", "table": code})
    # Вылетел, убран из пульта или пересажен: старые вкладки больше не держат его прежнее место
    for conn in list(connections):
        p = conn.player
        if p is None or conn.table is None or not conn.table.mtt:
            continue
        if conn.table.seats[p.seat] is not p and not (conn.lobby and seated_somewhere(p)):
            detach(conn)
    recount()
    # Стол закрыли (слияние), а на нём остались зрители или вылетевшие — переводим их за оставшийся стол
    live_tables = list(d.tables.values())
    if live_tables:
        biggest = max(live_tables, key=lambda t: len(t.players()))
        for conn in list(connections):
            if conn.table is not None and conn.table.mtt and not conn.lobby and conn.table not in live_tables \
                    and conn.table.code.startswith(f"m{d.tid}-"):
                conn.table = biggest
                await send(conn, {"type": "elsewhere", "table": biggest.code})
    if d.status in ("finished", "cancelled") and d.tid not in mtt_recorded:
        mtt_recorded.add(d.tid)
        if d.status == "finished":
            profiles.mtt_record_results(d.tid, d.results(), test=d.cfg["test"])
            win = d.alive()[0] if d.alive() else None
            if win is not None and not d.cfg["test"]:
                prize = next((r["prize"] for r in d.results() if r["place"] == 1), 0)
                money = f" and {tournament.usd(prize, tournament.currency(d.cfg))}" if prize else ""
                profiles.news_add("tournament", f"{win.name} won the tournament {d.name}{money}", pid=win.pid)
        d.maybe_save(time.time(), force=True)
    for t in d.tables.values():
        await broadcast(t)
    await push_my_tables()                        # вылет, пересадка, конец турнира — сводки «мои столы»


# ---------- таймер: ходы по времени и следующая раздача (на всех столах) ----------
async def ticker(_app):
    async def loop():
        while True:
            await asyncio.sleep(0.25)
            for d in list(MTTS.values()):
                try:                            # у каждого турнира свой try: ошибка одного не останавливает другие
                    if d.tick(time.time()):
                        await mtt_after_tick(d)
                except Exception as exc:        # ошибка директора не должна останавливать сервер
                    log_error(f"tournament error ({d.tid})", exc)
            for table in all_tables():
                if table.on_hand_log is None:          # столы турнира создаёт директор — подключаем запись раздач
                    table.on_hand_log = log_hand
                    table.on_show_log = log_shown
                try:
                    changed = table.tick()
                    await send_fair_notes(table)
                    if changed:
                        await broadcast(table)
                    # шансы считаем отдельной задачей, чтобы таймер стола не ждал подсчёта
                    if table.equity_need() not in (None, table.equity_key) and (table.equity_task is None or table.equity_task.done()):
                        table.equity_task = asyncio.create_task(equity_then_broadcast(table))
                except Exception as exc:        # ошибка не должна останавливать стол
                    log_error(f"timer error ({table.code})", exc)
            for t in list(CASINO.values()):
                try:                            # у каждого стола казино свой try
                    now = time.time()
                    casino_online(t, now)
                    t.tick(now)
                    await casino_after(t)
                except Exception as exc:
                    log_error(f"casino error ({t.code})", exc)
            try:
                save_cash()
            except Exception as exc:
                log_error("cash save", exc)
            try:
                await send_wallet_notes()
            except Exception as exc:
                log_error("wallet notes", exc)
    task = asyncio.create_task(loop())
    yield
    task.cancel()
    for t in CASINO.values():
        try:
            t.void("restart")               # останавливаемся посреди раунда — отменён, ставки вернулись сразу
        except Exception as exc:
            log_error("casino stop", exc)
    try:
        save_cash(force=True)               # останавливаемся — последний снимок кэш-столов
    except Exception as exc:
        log_error("cash save", exc)


def make_app():
    if not MTTS:
        mtt_load()                     # турнир, который шёл до перезапуска
    restore_cash()                     # кэш-столы, за которыми сидели до перезапуска
    try:                               # битая запись казино не должна мешать покеру запуститься
        profiles.bj_recover()          # казино: раунды, прерванные сбоем, — отменить с возвратом (и при выключенном казино)
        casino_setup()
    except Exception as exc:
        log_error("casino start", exc)
        CASINO.clear()
    app = web.Application(client_max_size=profiles.MAX_UPLOAD + 1024)
    app.add_routes([
        web.get("/", lobby_page),
        web.get("/table", table_page),
        web.get("/admin", admin_page),
        web.get("/mtt-admin", mtt_admin_page),
        web.get("/api/admin/state", api_admin_state),
        web.get("/api/lobby", api_lobby),
        web.get("/api/health", api_health),
        web.post("/api/register", api_register),
        web.post("/api/login", api_login),
        web.post("/api/logout", api_logout),
        web.post("/api/wallet/claim", api_wallet_claim),
        web.get("/api/wallet/admin", api_wallet_admin),
        web.post("/api/wallet/admin", api_wallet_admin),
        web.post("/api/password", api_password),
        web.post("/api/profile", api_profile),
        web.post("/api/admin", api_admin),
        web.post("/api/news", api_news),
        web.get("/api/mtt", api_mtt),
        web.get(r"/api/player/{pid:\d{1,9}}/stats", api_player_stats),
        web.get("/api/notes", api_notes),
        web.post(r"/api/notes/{pid:\d{1,9}}", api_notes),
        web.get("/api/mtt/admin", api_mtt_admin_get),
        web.get(r"/api/mtt/{tid:\d{1,9}}", api_mtt_card),
        web.post("/api/mtt/admin", api_mtt_admin),
        web.post("/api/mtt/{tid}/{action}", api_mtt_player),
        web.post("/api/avatar", api_avatar),
        web.delete("/api/avatar", api_avatar),
        web.post("/api/stats/reset", api_reset_stats),
        web.post("/api/update", api_update),
        web.get("/avatar/{name}", avatar_file),
        web.get("/ws", ws_handler),
        web.get("/ws/casino", casino_ws_handler),
        web.get("/casino", casino_page),
        web.get(r"/api/casino/proof/{sid:[0-9a-f]{32}}", api_casino_proof),
        web.get("/rush", rush_page),
        web.get("/api/rush", api_rush),
        web.post("/api/rush/{action}", api_rush_action),
        web.get(r"/api/rush/proof/{no:\d{1,12}}", api_rush_proof),
        web.get("/slot", slot_page),
        web.get("/api/slot", api_slot),
        web.post("/api/slot/spin", api_slot_spin),
        web.get(r"/api/slot/replay/{no:\d{1,12}}", api_slot_replay),
        web.get(r"/api/slot/proof/{no:\d{1,12}}", api_slot_proof),
        web.get("/static/{name}", static_file),
    ])
    app.cleanup_ctx.append(ticker)
    return app


if __name__ == "__main__":
    web.run_app(make_app(), host=HOST, port=PORT, access_log=None)
