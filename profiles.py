"""Аккаунты игроков, фото и статистика за всё время.

Хранится на диске (в отличие от стола), поэтому переживает перезапуск:
  /opt/poker/data/poker.db      база SQLite: аккаунты, входы, статистика
  /opt/poker/data/avatars/      фото профилей (уже уменьшенные, формат WebP)
(для тестов папку можно поменять: POKER_DATA=путь)

Аккаунт = ник + пароль. Зарегистрироваться можно только с кодом приглашения
(его задаёт хозяин в лобби). Пароль хранится только как «отпечаток» scrypt — прочитать его нельзя.
После входа браузер получает ключ входа (хранится в localStorage). В базе лежит только
sha256 этого ключа. С каждого устройства — свой ключ; не заходил 30 дней — ключ перестаёт работать.
"""
import asyncio
import hashlib
import hmac
import io
import json
import os
import re
import secrets
import sqlite3
import time
import unicodedata
import zlib
from pathlib import Path

from PIL import Image, ImageOps

import blackjack
import rush
import slot
from engine import BADBEAT_EQUITY

DATA = Path(os.environ.get("POKER_DATA") or Path(__file__).resolve().parent / "data")
AVATARS = DATA / "avatars"
DB_PATH = DATA / "poker.db"
AVATAR_SIZE = 160                       # фото уменьшаются до 160×160
MAX_UPLOAD = 4 * 1024 * 1024            # до 4 МБ
NAME_RE = re.compile(r"^[A-Za-z0-9А-Яа-яЁё _.\-]{2,16}$")   # только латиница и кириллица: широкие, «математические», греческие двойники не пройдут
PASSWORD_MIN, PASSWORD_MAX = 6, 200
SESSION_DAYS = 30                       # сколько дней помнить вход без захода на сайт
Image.MAX_IMAGE_PIXELS = 40_000_000     # защита от «картинок-бомб»

SCHEMA = """
CREATE TABLE IF NOT EXISTS profiles (
    id       INTEGER PRIMARY KEY,
    name     TEXT NOT NULL,
    name_key TEXT NOT NULL UNIQUE,      -- ник маленькими буквами: «Вася» и «вася» — один и тот же ник
    password TEXT NOT NULL,              -- отпечаток пароля (scrypt), сам пароль не хранится
    avatar   TEXT NOT NULL DEFAULT '',
    created  REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS sessions (
    token    TEXT PRIMARY KEY,           -- sha256 от ключа входа (сам ключ — только в браузере)
    pid      INTEGER NOT NULL REFERENCES profiles(id),
    created  REAL NOT NULL,
    used     REAL NOT NULL               -- когда последний раз заходил с этим ключом
);
CREATE TABLE IF NOT EXISTS stats (
    pid      INTEGER PRIMARY KEY REFERENCES profiles(id),
    hands    INTEGER NOT NULL DEFAULT 0, -- сыграно раздач
    wins     INTEGER NOT NULL DEFAULT 0, -- выиграно банков
    profit   INTEGER NOT NULL DEFAULT 0, -- итог в фишках за всё время
    best_pot INTEGER NOT NULL DEFAULT 0, -- самый большой выигранный банк
    last     REAL NOT NULL DEFAULT 0,    -- когда последний раз играл
    diddy    INTEGER NOT NULL DEFAULT 0, -- Diddy factor в сотых: очки за bad beat'ы, которые устроил этот игрок
    badbeats INTEGER NOT NULL DEFAULT 0, -- сколько bad beat'ов устроил
    sickest  INTEGER NOT NULL DEFAULT 0  -- самый большой фаворит, которого переехал (его шансы в %)
);
CREATE TABLE IF NOT EXISTS settings (key TEXT PRIMARY KEY, value TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS news (
    id       INTEGER PRIMARY KEY,
    t        REAL NOT NULL,
    kind     TEXT NOT NULL,              -- owner (пишет хозяин) / leader (новый №1) / player (новый игрок)
    pid      INTEGER,                    -- о ком событие (для удаления вместе с аккаунтом)
    text     TEXT NOT NULL,
    pinned   INTEGER NOT NULL DEFAULT 0  -- закреплённая сверху (только одна)
);
CREATE TABLE IF NOT EXISTS tournaments (
    id       INTEGER PRIMARY KEY,
    name     TEXT NOT NULL,
    status   TEXT NOT NULL,              -- draft / registration / running / paused / finished / cancelled
    test     INTEGER NOT NULL DEFAULT 0, -- пробный (можно ботов): без очков и кубков
    config   TEXT NOT NULL,              -- JSON: игра, стек, уровни, мест, поздняя рег., ребаи, очки
    state    TEXT,                       -- JSON-снимок директора турнира (tournament.py), чтобы пережить перезапуск
    created  REAL NOT NULL,
    starts_at REAL,
    started  REAL,
    ended    REAL,
    saved    REAL
);
CREATE TABLE IF NOT EXISTS mtt_results (
    tid      INTEGER NOT NULL,
    pid      INTEGER,                    -- NULL у ботов и удалённых аккаунтов
    name     TEXT NOT NULL,
    place    INTEGER NOT NULL,
    points   INTEGER NOT NULL DEFAULT 0,
    trophy   INTEGER NOT NULL DEFAULT 0,
    rebuys   INTEGER NOT NULL DEFAULT 0,
    test     INTEGER NOT NULL DEFAULT 0,
    prize    INTEGER NOT NULL DEFAULT 0, -- выигрыш в центах (за место + баунти в PKO)
    paid     INTEGER NOT NULL DEFAULT 0, -- заплатил за вход и ребаи, в центах
    bounty   INTEGER NOT NULL DEFAULT 0  -- PKO: из выигрыша — баунти за выбитых, в центах
);
CREATE TABLE IF NOT EXISTS lobby_chat (
    id       INTEGER PRIMARY KEY,
    t        REAL NOT NULL,              -- когда написано
    pid      INTEGER,                    -- кто написал (ник и фото берём свежие из profiles)
    text     TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS hands (                -- каждая раздача целиком (кэш и турнир) — для статистики игроков
    id       INTEGER PRIMARY KEY,
    t        REAL NOT NULL,              -- когда закончилась
    kind     TEXT NOT NULL,              -- cash / mtt / aof (All-in or Fold)
    tid      INTEGER,                    -- турнир (MTT), иначе NULL
    test     INTEGER NOT NULL DEFAULT 0, -- пробный турнир (в статистику не идёт)
    tbl      TEXT NOT NULL,              -- код стола
    no       INTEGER NOT NULL,           -- номер раздачи на столе
    game     TEXT NOT NULL,              -- nlhe / plo4 / plo5
    seats    INTEGER NOT NULL,           -- мест за столом (2 — heads-up)
    dealt    INTEGER NOT NULL,           -- сколько получили карты
    bomb     INTEGER NOT NULL DEFAULT 0,
    boards   INTEGER NOT NULL DEFAULT 1,
    bb       INTEGER NOT NULL,
    v        INTEGER NOT NULL,           -- версия формата записи
    raw      BLOB NOT NULL               -- zlib(JSON записи раздачи) БЕЗ ключей мест (token) и перемешки (fair)
);
CREATE TABLE IF NOT EXISTS hand_players (         -- флажки игрока в раздаче (handstats.derive); боты сюда не пишутся
    hand_id  INTEGER NOT NULL REFERENCES hands(id),
    pid      INTEGER NOT NULL,
    t REAL NOT NULL, kind TEXT NOT NULL, test INTEGER NOT NULL, game TEXT NOT NULL, bomb INTEGER NOT NULL,
    pos TEXT NOT NULL, net INTEGER NOT NULL,
    pf_opp INTEGER NOT NULL, vpip INTEGER NOT NULL, pfr INTEGER NOT NULL, tb_opp INTEGER NOT NULL, tb INTEGER NOT NULL,
    f3b_opp INTEGER NOT NULL, f3b INTEGER NOT NULL, st_opp INTEGER NOT NULL, st INTEGER NOT NULL,
    saw_flop INTEGER NOT NULL, cb_opp INTEGER NOT NULL, cb INTEGER NOT NULL, fcb_opp INTEGER NOT NULL, fcb INTEGER NOT NULL,
    cr_opp INTEGER NOT NULL, cr INTEGER NOT NULL, wtsd INTEGER NOT NULL, wsd INTEGER NOT NULL, sd_shown INTEGER NOT NULL,
    dv       INTEGER NOT NULL,           -- версия правил подсчёта флажков
    PRIMARY KEY (hand_id, pid)
);
CREATE INDEX IF NOT EXISTS hp_pid ON hand_players(pid, kind, t);
CREATE TABLE IF NOT EXISTS player_notes (         -- личные заметки об игроках: видит только автор
    author   INTEGER NOT NULL,
    target   INTEGER NOT NULL,
    color    TEXT NOT NULL DEFAULT '',   -- из короткого списка NOTE_COLORS ('' — без цвета)
    text     TEXT NOT NULL DEFAULT '',   -- до NOTE_MAX знаков
    updated  REAL NOT NULL,
    PRIMARY KEY (author, target)
);
CREATE TABLE IF NOT EXISTS cash_tables (          -- снимок кэш-столов: кто сидит и с чем, итоги вечера (переживает перезапуск)
    code     TEXT PRIMARY KEY,
    state    TEXT NOT NULL,              -- JSON (Table.cash_snapshot)
    saved    REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS wallet (               -- баланс игровых фишек Đ: сколько у игрока сейчас (не за столом)
    pid        INTEGER PRIMARY KEY,
    balance    INTEGER NOT NULL CHECK (balance >= 0),   -- в минус уйти нельзя: база сама не даст
    last_claim REAL NOT NULL DEFAULT 0          -- когда последний раз забрал бесплатные фишки (Collect)
);
CREATE TABLE IF NOT EXISTS chip_moves (           -- журнал баланса, как выписка в банке: откуда взялась каждая фишка
    id            INTEGER PRIMARY KEY,
    pid           INTEGER NOT NULL,
    t             REAL NOT NULL,
    delta         INTEGER NOT NULL,        -- + пришло на баланс, − ушло (за стол)
    reason        TEXT NOT NULL,           -- WALLET_REASONS
    ref           TEXT NOT NULL DEFAULT '',   -- стол или кто из хозяев
    balance_after INTEGER NOT NULL
);
CREATE INDEX IF NOT EXISTS chip_moves_pid ON chip_moves (pid, id);
CREATE INDEX IF NOT EXISTS chip_moves_ref ON chip_moves (ref);
CREATE TABLE IF NOT EXISTS bj_shoes (             -- башмаки блэкджека: зерно сервера под замком, пока башмак не закрыт
    id          TEXT PRIMARY KEY,          -- id перемешки (hex)
    tbl         TEXT NOT NULL,
    no          INTEGER NOT NULL,
    record      TEXT NOT NULL,             -- JSON: lock, server_seed, секреты игроков (blackjack.Shoe.record)
    status      TEXT NOT NULL CHECK (status IN ('open', 'closed')),
    opened      REAL NOT NULL,
    closed      REAL,
    proof       TEXT                       -- JSON доказательства, когда закрыт (его можно отдать всем)
);
CREATE TABLE IF NOT EXISTS bj_rounds (            -- раунды блэкджека: open — ставки списаны, выплат ещё нет
    ref         TEXT PRIMARY KEY,          -- "bj1:17": им же подписаны движения в chip_moves
    tbl         TEXT NOT NULL,
    no          INTEGER NOT NULL,
    shoe_id     TEXT NOT NULL DEFAULT '',
    t           REAL NOT NULL,
    status      TEXT NOT NULL CHECK (status IN ('open', 'done', 'void')),
    result      TEXT                       -- JSON итога (карты, руки, выплаты) — для истории и сверки
);
CREATE TABLE IF NOT EXISTS bj_bets (              -- кто сколько поставил и получил в раунде (для своих цифр)
    ref         TEXT NOT NULL,
    pid         INTEGER NOT NULL,
    seat        INTEGER NOT NULL,
    bet         INTEGER NOT NULL,          -- начальная ставка
    extra       INTEGER NOT NULL,          -- доплаты: double, split, страховка
    payout      INTEGER NOT NULL,          -- сколько вернулось на баланс
    net         INTEGER NOT NULL,          -- payout − bet − extra
    t           REAL NOT NULL,
    PRIMARY KEY (ref, seat)                -- один игрок может играть несколько мест (решение Саши 2026-12-01)
);
CREATE INDEX IF NOT EXISTS bj_bets_pid ON bj_bets (pid, t);
CREATE TABLE IF NOT EXISTS rush_next (            -- Diddy Rush: зерно сервера для следующего раунда (игрок видит только отпечаток)
    pid         INTEGER PRIMARY KEY,
    server_seed TEXT NOT NULL              -- hex
);
CREATE TABLE IF NOT EXISTS rush_rounds (          -- Diddy Rush: open — ставка списана, игрок ещё на дороге; won / lost — конец
    id          INTEGER PRIMARY KEY,
    ref         TEXT NOT NULL UNIQUE,      -- "rush:17": им же подписаны движения в chip_moves
    pid         INTEGER NOT NULL,
    mode        TEXT NOT NULL,
    bet         INTEGER NOT NULL,
    server_seed TEXT NOT NULL,             -- hex; пока раунд open — никому не показываем
    lock        TEXT NOT NULL,             -- hex отпечатка зерна: игрок видел его до ставки
    client_seed TEXT NOT NULL,             -- hex секрета браузера
    crash       INTEGER NOT NULL,          -- на какой полосе собьёт (полос + 1 — нигде); выводится из зёрен
    step        INTEGER NOT NULL DEFAULT 0,   -- сколько полос перебежал (у lost — полоса, где сбили)
    status      TEXT NOT NULL CHECK (status IN ('open', 'won', 'lost')),
    payout      INTEGER NOT NULL DEFAULT 0,
    t           REAL NOT NULL,
    t_end       REAL
);
CREATE INDEX IF NOT EXISTS rush_rounds_pid ON rush_rounds (pid, id);
CREATE UNIQUE INDEX IF NOT EXISTS rush_one_open ON rush_rounds (pid) WHERE status = 'open';   -- один открытый раунд на игрока
CREATE TABLE IF NOT EXISTS slot_next (            -- Le Diddy: зерно сервера для следующего спина (игрок видит только отпечаток)
    pid         INTEGER PRIMARY KEY,
    server_seed TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS slot_spins (           -- Le Diddy: каждый спин или купленный бонус (весь розыгрыш — из зёрен)
    id          INTEGER PRIMARY KEY,
    ref         TEXT NOT NULL UNIQUE,      -- "slot:17": им же подписаны движения в chip_moves
    pid         INTEGER NOT NULL,
    mode        TEXT NOT NULL,             -- spin / hunt / spot / after / white
    bet         INTEGER NOT NULL,
    cost        INTEGER NOT NULL,          -- сколько списали (ставка × цена режима)
    server_seed TEXT NOT NULL,
    lock        TEXT NOT NULL,
    client_seed TEXT NOT NULL,
    x100        INTEGER NOT NULL,          -- выигрыш в сотых ставки (до 10 000 ставок)
    payout      INTEGER NOT NULL,
    bonus       TEXT NOT NULL DEFAULT '',  -- какой бонус был (after / white / main) или пусто
    rules       INTEGER NOT NULL,          -- версия правил slot.RULES (пересчитать можно только той же версией)
    t           REAL NOT NULL
);
CREATE INDEX IF NOT EXISTS slot_spins_pid ON slot_spins (pid, id);
"""

AVATARS.mkdir(parents=True, exist_ok=True)   # у разработчика папки data ещё нет — создаём


def open_db():
    con = sqlite3.connect(DB_PATH)
    cols = [r[1] for r in con.execute("PRAGMA table_info(profiles)")]
    if cols and "password" not in cols:
        # База старой версии (профили без паролей). Откладываем её в сторону и начинаем новую.
        con.close()
        old = DB_PATH.with_name(f"poker.db.old-{int(time.time())}")
        DB_PATH.rename(old)
        print(f"old database (profiles without passwords) moved to {old}", flush=True)
        con = sqlite3.connect(DB_PATH)
    con.row_factory = sqlite3.Row
    con.executescript(SCHEMA)
    # База прошлой версии: в итогах турниров ещё нет денег — добавляем столбцы (старые строки — с нулями)
    cols = [r[1] for r in con.execute("PRAGMA table_info(mtt_results)")]
    for col in ("prize", "paid", "bounty"):
        if col not in cols:
            con.execute(f"ALTER TABLE mtt_results ADD COLUMN {col} INTEGER NOT NULL DEFAULT 0")
    # Auto offload: настройка игрока (держать стек на уровне бай-ина, лишнее — на баланс), по умолчанию выключено
    cols = {r["name"] for r in con.execute("PRAGMA table_info(profiles)")}
    if "offload" not in cols:
        con.execute("ALTER TABLE profiles ADD COLUMN offload INTEGER NOT NULL DEFAULT 0")
    # База старше Diddy factor: дописываем новые столбцы (старые числа остаются)
    cols = {r["name"] for r in con.execute("PRAGMA table_info(stats)")}
    for col in ("diddy", "badbeats", "sickest"):
        if col not in cols:
            con.execute(f"ALTER TABLE stats ADD COLUMN {col} INTEGER NOT NULL DEFAULT 0")
    # bj_bets первой версии: ключ (ref, pid) — два места одного игрока не поместились бы. Переделать на (ref, seat)
    pk = [r["name"] for r in sorted(con.execute("PRAGMA table_info(bj_bets)"), key=lambda r: r["pk"]) if r["pk"]]
    if pk == ["ref", "pid"]:
        con.executescript("""ALTER TABLE bj_bets RENAME TO bj_bets_old;
            CREATE TABLE bj_bets (ref TEXT NOT NULL, pid INTEGER NOT NULL, seat INTEGER NOT NULL, bet INTEGER NOT NULL,
                extra INTEGER NOT NULL, payout INTEGER NOT NULL, net INTEGER NOT NULL, t REAL NOT NULL, PRIMARY KEY (ref, seat));
            INSERT INTO bj_bets SELECT ref, pid, seat, bet, extra, payout, net, t FROM bj_bets_old;
            DROP TABLE bj_bets_old;
            CREATE INDEX IF NOT EXISTS bj_bets_pid ON bj_bets (pid, t);""")
    con.execute("INSERT OR IGNORE INTO settings VALUES ('stats_since', ?)", (str(time.time()),))
    con.execute("INSERT OR IGNORE INTO settings VALUES ('diddy_since', ?)", (str(time.time()),))   # раньше bad beat'ы не записывались
    con.commit()
    return con


db = open_db()


def digest(secret):
    return hashlib.sha256(secret.encode()).hexdigest()


def clean_name(value):
    return " ".join(str(value or "").split())


def public(row):
    if row is None:
        return None
    return {"id": row["id"], "name": row["name"], "avatar": avatar_url(row["avatar"])}


def avatar_url(file):
    return f"avatar/{file}" if file else ""


def by_id(pid):
    return db.execute("SELECT * FROM profiles WHERE id = ?", (pid,)).fetchone()


def by_name(name):
    return db.execute("SELECT * FROM profiles WHERE name_key = ?", (clean_name(name).casefold(),)).fetchone()


# ---------- ник «на вид»: смесь алфавитов, похожие буквы, занятые служебные слова (решение Саши 2026-11-27) ----------
# Кириллица, которая выглядит как латиница: «Аnn» (русская А) иначе выглядит так же, как «Ann»
LOOKALIKE = str.maketrans("аеорсухкмтнвіјѕԁӏАЕОРСУХКМТНВІЈЅ", "aeopcyxkmthbijsdlaeopcyxkmthbijs")
DIGIT_LOOK = str.maketrans("013457", "oleast")           # «Adm1n», «0wner»
RESERVED = ("owner", "admin", "moderator")              # сам ник, а также с ним в начале или в конце: «Admin2», «TheOwner»
RESERVED_ANYWHERE = ("nodiddy",)                        # название сайта — нигде в нике


def name_skeleton(name):
    """Как ник выглядит: похожие буквы → латиница, без регистра, пробелов и знаков."""
    s = unicodedata.normalize("NFKC", clean_name(name)).translate(LOOKALIKE).casefold()
    return "".join(ch for ch in s if ch.isalnum()).translate(DIGIT_LOOK)


def name_problem(name, pid=None, owner=False):
    """Новый ник (регистрация или смена): буквы одного алфавита, не служебное слово (хозяину сайта — можно),
    не похож на чужой ник. Старые ники не трогаем — проверка только при регистрации и смене."""
    scripts = {unicodedata.name(ch, "?").split()[0] for ch in name if ch.isalpha()}
    if len(scripts) > 1:
        return "Nickname: use letters from one alphabet (not a mix of Latin and Cyrillic)."
    sk = name_skeleton(name)
    if not owner and (any(sk == w or sk.startswith(w) or sk.endswith(w) for w in RESERVED) or any(w in sk for w in RESERVED_ANYWHERE)):
        return "That nickname is reserved. Pick another one."
    for row in db.execute("SELECT id, name FROM profiles").fetchall():
        if row["id"] != pid and name_skeleton(row["name"]) == sk and row["name"].casefold() != name.casefold():
            return f"Too similar to the nickname {row['name']}. Pick another one."
    return None


# ---------- пароли ----------
def hash_password(password):
    salt = secrets.token_bytes(16)
    h = hashlib.scrypt(password.encode(), salt=salt, n=2**14, r=8, p=1, dklen=32)
    return f"scrypt$16384$8$1${salt.hex()}${h.hex()}"


def password_ok(password, stored):
    try:
        _, n, r, p, salt, h = stored.split("$")
        got = hashlib.scrypt(password.encode(), salt=bytes.fromhex(salt), n=int(n), r=int(r), p=int(p), dklen=32)
        return hmac.compare_digest(got.hex(), h)
    except (ValueError, TypeError):
        return False


DUMMY_HASH = hash_password(secrets.token_hex(8))   # чтобы «нет такого ника» отвечал так же долго, как «не тот пароль»


def check_new_password(password):
    if not isinstance(password, str) or len(password) < PASSWORD_MIN:
        return f"Password: at least {PASSWORD_MIN} characters."
    if len(password) > PASSWORD_MAX:
        return f"Password: at most {PASSWORD_MAX} characters."
    return None


# ---------- входы (ключ на каждое устройство) ----------
def new_session(pid):
    token = secrets.token_urlsafe(24)
    now = time.time()
    db.execute("INSERT INTO sessions VALUES (?, ?, ?, ?)", (digest(token), pid, now, now))
    db.commit()
    return token


def by_secret(token):
    """Профиль по ключу входа (или None, если ключа нет или он устарел)."""
    if not token or len(token) > 100:
        return None
    key = digest(token)
    row = db.execute("SELECT pid, used FROM sessions WHERE token = ?", (key,)).fetchone()
    if row is None:
        return None
    now = time.time()
    if now - row["used"] > SESSION_DAYS * 86400:
        db.execute("DELETE FROM sessions WHERE token = ?", (key,))
        db.commit()
        return None
    if now - row["used"] > 3600:                     # отмечаем «заходил» не чаще раза в час
        db.execute("UPDATE sessions SET used = ? WHERE token = ?", (now, key))
        db.commit()
    return by_id(row["pid"])


def logout(token):
    if token:
        db.execute("DELETE FROM sessions WHERE token = ?", (digest(token),))
        db.commit()


def logout_everywhere(pid, keep=None):
    db.execute("DELETE FROM sessions WHERE pid = ? AND token != ?", (pid, digest(keep) if keep else ""))
    db.commit()


# ---------- код приглашения ----------
def invite_code():
    row = db.execute("SELECT value FROM settings WHERE key = 'invite'").fetchone()
    return row[0] if row else ""


def set_invite_code(code):
    code = " ".join(str(code or "").split())
    if not 4 <= len(code) <= 40:
        return "Invite code: 4–40 characters."
    db.execute("INSERT OR REPLACE INTO settings VALUES ('invite', ?)", (code,))
    db.commit()
    return None


def invite_ok(code):
    real = invite_code()
    given = " ".join(str(code or "").split())
    return bool(real) and hmac.compare_digest(given.casefold().encode(), real.casefold().encode())


# ---------- аккаунт ----------
# Проверка пароля медленная (так и задумано — против подбора), поэтому она идёт в отдельном потоке,
# а с базой работаем только в основном — функции ниже асинхронные (await profiles.login(...)).
async def slow_hash(password):
    return await asyncio.to_thread(hash_password, password)


async def slow_check(password, stored):
    return await asyncio.to_thread(password_ok, password, stored)


def next_pid():
    """Номер нового игрока — больше всех, что когда-либо были. SQLite сам дал бы номер удалённого последним игрока
    (MAX(id) + 1), и тогда его старые строки журнала баланса (chip_moves; в казино — bj_bets) достались бы новому:
    журнал нового «не сходился» бы с балансом. Удалённые номера не используются снова.
    (AUTOINCREMENT не взяли: таблицу profiles на живой базе пришлось бы пересобирать, а счёт он начал бы с нынешнего
    MAX(id) — номер игрока, удалённого раньше, всё равно мог бы повториться. Журналы помнят все номера.)"""
    tables = [r[0] for r in db.execute("SELECT name FROM sqlite_master WHERE type = 'table' AND name IN ('chip_moves', 'bj_bets')")]
    parts = ["SELECT MAX(id) AS m FROM profiles"] + [f"SELECT MAX(pid) FROM {t}" for t in sorted(tables)]
    row = db.execute(f"SELECT MAX(m) FROM ({' UNION ALL '.join(parts)})").fetchone()
    return (row[0] or 0) + 1


async def register(name, password, invite, owner=False):
    """Новый аккаунт. Возвращает (профиль, ключ входа, ошибка). Хозяину код приглашения не нужен."""
    if not owner and not invite_ok(invite):
        return None, None, "Wrong invite code. Ask the owner for it."
    name = clean_name(name)
    if not NAME_RE.match(name):
        return None, None, "Nickname: 2–16 characters — letters, digits, space, dot, dash, underscore."
    if by_name(name):
        return None, None, "That nickname is taken."
    error = name_problem(name, owner=owner) or check_new_password(password)
    if error:
        return None, None, error
    if by_name(name):
        return None, None, "That nickname is taken."
    hashed = await slow_hash(password)
    try:
        cur = db.execute("INSERT INTO profiles (id, name, name_key, password, created) VALUES (?, ?, ?, ?, ?)",
                         (next_pid(), name, name.casefold(), hashed, time.time()))
    except sqlite3.IntegrityError:
        return None, None, "That nickname is taken."
    db.execute("INSERT INTO stats (pid) VALUES (?)", (cur.lastrowid,))
    db.commit()
    news_add("player", f"{name} joined NoDiddyPoker", pid=cur.lastrowid)
    return by_id(cur.lastrowid), new_session(cur.lastrowid), None


async def login(name, password):
    """Вход по нику и паролю. Возвращает (профиль, ключ входа, ошибка)."""
    me = by_name(name)
    ok = await slow_check(str(password or ""), me["password"] if me else DUMMY_HASH)
    if not me or not ok:
        return None, None, "Wrong nickname or password."
    return me, new_session(me["id"]), None


async def change_password(pid, old, new, keep_token):
    me = by_id(pid)
    if not await slow_check(str(old or ""), me["password"]):
        return "Your current password is wrong."
    error = check_new_password(new)
    if error:
        return error
    hashed = await slow_hash(new)
    db.execute("UPDATE profiles SET password = ? WHERE id = ?", (hashed, pid))
    db.commit()
    logout_everywhere(pid, keep=keep_token)          # на других устройствах — войти заново
    return None


async def reset_password(pid):
    """Хозяин сбрасывает пароль игроку: новый временный пароль, все входы закрыты."""
    temp = "-".join(secrets.token_hex(2) for _ in range(3))      # например 3f9a-0c1d-77be
    hashed = await slow_hash(temp)
    db.execute("UPDATE profiles SET password = ? WHERE id = ?", (hashed, pid))
    db.commit()
    logout_everywhere(pid)
    return temp


def rename(pid, name):
    name = clean_name(name)
    if not NAME_RE.match(name):
        return "Nickname: 2–16 characters — letters, digits, space, dot, dash, underscore."
    me = by_id(pid)
    if me is None or me["name"].casefold() != name.casefold():      # свой же ник другими буквами регистра — можно
        problem = name_problem(name, pid)
        if problem:
            return problem
    taken = by_name(name)
    if taken and taken["id"] != pid:
        return "That nickname is taken."
    db.execute("UPDATE profiles SET name = ?, name_key = ? WHERE id = ?", (name, name.casefold(), pid))
    db.commit()
    return None


def set_offload(pid, value):
    db.execute("UPDATE profiles SET offload = ? WHERE id = ?", (int(bool(value)), pid))
    db.commit()


def delete_profile(pid):
    me = by_id(pid)
    if me is None:
        return
    db.execute("DELETE FROM sessions WHERE pid = ?", (pid,))
    db.execute("DELETE FROM stats WHERE pid = ?", (pid,))
    w = _wallet_row(pid)
    if w is not None:                      # баланс уходит вместе с профилем; строки журнала остаются (для сходимости)
        if w["balance"]:
            _move(pid, -w["balance"], "owner_reset", "deleted", time.time())
        db.execute("DELETE FROM wallet WHERE pid = ?", (pid,))
    db.execute("DELETE FROM rush_next WHERE pid = ?", (pid,))       # Diddy Rush: неначатое зерно (сыгранные раунды остаются)
    db.execute("DELETE FROM slot_next WHERE pid = ?", (pid,))       # Le Diddy: то же
    db.execute("DELETE FROM lobby_chat WHERE pid = ?", (pid,))      # его сообщения в чате лобби — тоже
    db.execute("DELETE FROM news WHERE pid = ?", (pid,))            # и автособытия о нём
    db.execute("DELETE FROM hand_players WHERE pid = ?", (pid,))    # его флажки статистики (раздачи остаются, как места в турнирах)
    db.execute("DELETE FROM player_notes WHERE author = ? OR target = ?", (pid, pid))   # его заметки и заметки о нём
    # места в прошлых турнирах остаются (чтобы не «сдвигать» других), но без ника и связи с аккаунтом
    db.execute("UPDATE mtt_results SET pid = NULL, name = 'Deleted player' WHERE pid = ?", (pid,))
    db.execute("DELETE FROM profiles WHERE id = ?", (pid,))
    db.commit()
    if me["avatar"]:
        (AVATARS / me["avatar"]).unlink(missing_ok=True)


def all_players():
    """Для хозяина: все аккаунты (ник, когда создан, когда последний раз заходил)."""
    rows = db.execute("""SELECT p.id, p.name, p.avatar, p.created, MAX(s.used) AS seen
                         FROM profiles p LEFT JOIN sessions s ON s.pid = p.id
                         GROUP BY p.id ORDER BY p.name_key""").fetchall()
    return [{"id": r["id"], "name": r["name"], "avatar": avatar_url(r["avatar"]),
             "created": r["created"], "seen": r["seen"] or 0} for r in rows]


def make_avatar(data):
    """Любая картинка -> квадрат 160×160 WebP. Возвращает байты или None, если это не картинка.
    Перекодирование заодно убирает всё лишнее из файла (метаданные, скрытые вставки)."""
    try:
        with Image.open(io.BytesIO(data)) as img:
            img = ImageOps.exif_transpose(img)        # фото с телефона — правильно повернуть
            img = ImageOps.fit(img.convert("RGB"), (AVATAR_SIZE, AVATAR_SIZE), Image.LANCZOS)
            out = io.BytesIO()
            img.save(out, "WEBP", quality=85)
            return out.getvalue()
    except Exception:
        return None


def set_avatar(pid, webp_bytes):
    old = by_id(pid)["avatar"]
    file = f"{pid}-{secrets.token_hex(6)}.webp"      # новое имя — браузер не покажет старое фото из памяти
    (AVATARS / file).write_bytes(webp_bytes)
    db.execute("UPDATE profiles SET avatar = ? WHERE id = ?", (file, pid))
    db.commit()
    if old:
        (AVATARS / old).unlink(missing_ok=True)
    return avatar_url(file)


def remove_avatar(pid):
    old = by_id(pid)["avatar"]
    db.execute("UPDATE profiles SET avatar = '' WHERE id = ?", (pid,))
    db.commit()
    if old:
        (AVATARS / old).unlink(missing_ok=True)


# ---------- Diddy factor ----------
# Очки получает тот, кто переехал фаворита олл-ина (69%+). Чем больше был фаворит, тем больше очков:
# 69% — 1.0, 79% — 2.0, 89% — 3.0, 99% — 4.0. Победителей несколько — очки делятся по долям банка.
DIDDY_ORDER = "s.diddy DESC, s.badbeats DESC, s.sickest DESC, p.id"


def diddy_points(equity_pct, share=1):
    """Очки за один bad beat — в сотых, чтобы хранить целые числа (100 = 1.0)."""
    return round((100 + 10 * (equity_pct - BADBEAT_EQUITY * 100)) * share)


def diddy_factor(points):
    """Сотые -> число для экрана с одним знаком: 155 -> 1.6."""
    return (points + 5) // 10 / 10


# На сайте один рейтинг — Diddy (решение Саши). Итог в фишках копится в базе, но не показывается.
def profit_leader():
    return db.execute("""SELECT p.id, p.name, s.profit FROM profiles p JOIN stats s ON s.pid = p.id
                         WHERE s.hands > 0 ORDER BY s.profit DESC, s.hands DESC LIMIT 1""").fetchone()


def diddy_leader():
    return db.execute(f"""SELECT p.id, p.name, s.diddy FROM profiles p JOIN stats s ON s.pid = p.id
                          WHERE s.diddy > 0 ORDER BY {DIDDY_ORDER} LIMIT 1""").fetchone()


current_leader = diddy_leader             # имя из ветки друга (лидер Diddy)


def record_hand(hand):
    """После каждой раздачи кэша: +1 раздача всем участникам, итог, победы, самый большой банк, Diddy points."""
    now = time.time()
    for pl in hand["players"]:
        pid = pl.get("pid")
        if not pid:
            continue
        net = pl["end"] - pl["stack"]
        won = pl["seat"] in hand["winners"]
        db.execute("""UPDATE stats SET hands = hands + 1, wins = wins + ?, profit = profit + ?,
                      best_pot = MAX(best_pot, ?), last = ? WHERE pid = ?""",
                   (1 if won else 0, net, hand["pot"] if won else 0, now, pid))
    db.commit()
    record_badbeats(hand)


def record_badbeats(hand):
    """Diddy points за bad beat'ы этой раздачи (кэш и турнир; решение Саши 2026-11-27). Только столбцы Diddy:
    раздачи, победы и фишки турнира в кэш-статистику не идут (другие фишки). Боты (без pid) — мимо."""
    if not hand.get("badbeats"):
        return
    before_d = diddy_leader()
    pids = {pl["seat"]: pl.get("pid") for pl in hand["players"]}
    for beat in hand.get("badbeats", []):
        for seat, share in beat["by"].items():
            if pids.get(seat):
                db.execute("""UPDATE stats SET diddy = diddy + ?, badbeats = badbeats + 1, sickest = MAX(sickest, ?)
                              WHERE pid = ?""", (diddy_points(beat["equity"], share), beat["equity"], pids[seat]))
    db.commit()
    # Новость «новый №1» в рейтинге Diddy — только когда лидер сменился (без спама)
    after_d = diddy_leader()
    if after_d and (before_d is None or before_d["id"] != after_d["id"]):
        news_add("leader", f"{after_d['name']} is the new #1 on the Diddy leaderboard ({diddy_factor(after_d['diddy']):.1f} Diddy points)",
                 pid=after_d["id"])


def leaderboard(order="diddy"):
    """Рейтинг Diddy (по умолчанию). order="profit" — по итогу в фишках (на сайте не показывается)."""
    by = DIDDY_ORDER if order == "diddy" else "s.profit DESC, s.hands DESC"
    rows = db.execute(f"""SELECT p.id, p.name, p.avatar, s.hands, s.wins, s.profit, s.best_pot, s.last,
                                 s.diddy, s.badbeats, s.sickest
                          FROM profiles p JOIN stats s ON s.pid = p.id
                          WHERE s.hands > 0 OR s.diddy > 0 ORDER BY {by}""").fetchall()   # и те, у кого Diddy points только из турниров
    return [{"id": r["id"], "name": r["name"], "avatar": avatar_url(r["avatar"]), "hands": r["hands"],
             "wins": r["wins"], "profit": r["profit"], "best_pot": r["best_pot"], "last": r["last"],
             "diddy": diddy_factor(r["diddy"]), "badbeats": r["badbeats"], "sickest": r["sickest"]}
            for r in rows]


def stats_since():
    return float(db.execute("SELECT value FROM settings WHERE key = 'stats_since'").fetchone()[0])


def diddy_since():
    """С какого дня считается Diddy factor (позже, чем остальная статистика)."""
    return float(db.execute("SELECT value FROM settings WHERE key = 'diddy_since'").fetchone()[0])


def reset_stats():
    """Вся статистика — с нуля. Счётчики обнуляем, а цифры из раздач и лидеры турниров считаются с новой даты stats_since:
    сами раздачи, итоги турниров и балансы Đ остаются в базе."""
    db.execute("""UPDATE stats SET hands = 0, wins = 0, profit = 0, best_pot = 0, last = 0,
                  diddy = 0, badbeats = 0, sickest = 0""")
    db.execute("UPDATE settings SET value = ? WHERE key IN ('stats_since', 'diddy_since')", (str(time.time()),))
    db.commit()
    _stats_cache.clear()


# ---------- общий чат лобби ----------
# Хранится в базе (после перезапуска сайта переписка не пропадает), только последние LOBBY_CHAT_KEEP сообщений.
LOBBY_CHAT_KEEP = 200
LOBBY_CHAT_MAX = 200                    # символов в одном сообщении


def _chat_item(row):
    return {"id": row["id"], "t": row["t"], "pid": row["pid"], "name": row["name"],
            "avatar": avatar_url(row["avatar"]) if row["avatar"] else "", "text": row["text"]}


def lobby_chat_recent(limit=LOBBY_CHAT_KEEP):
    rows = db.execute("""SELECT c.id, c.t, c.pid, c.text, p.name, p.avatar FROM lobby_chat c
                         JOIN profiles p ON p.id = c.pid ORDER BY c.id DESC LIMIT ?""", (limit,)).fetchall()
    return [_chat_item(r) for r in reversed(rows)]


def lobby_chat_add(pid, text):
    """Новое сообщение. Возвращает его (для рассылки) или None, если текст пустой."""
    text = " ".join(str(text or "").split())[:LOBBY_CHAT_MAX]
    if not text or by_id(pid) is None:
        return None
    cur = db.execute("INSERT INTO lobby_chat (t, pid, text) VALUES (?, ?, ?)", (time.time(), pid, text))
    db.execute("DELETE FROM lobby_chat WHERE id <= ?", (cur.lastrowid - LOBBY_CHAT_KEEP,))
    db.commit()
    row = db.execute("""SELECT c.id, c.t, c.pid, c.text, p.name, p.avatar FROM lobby_chat c
                        JOIN profiles p ON p.id = c.pid WHERE c.id = ?""", (cur.lastrowid,)).fetchone()
    return _chat_item(row)


def lobby_chat_delete(msg_id):
    cur = db.execute("DELETE FROM lobby_chat WHERE id = ?", (msg_id,))
    db.commit()
    return cur.rowcount > 0


# ---------- новости в лобби ----------
# Пишет хозяин (одну запись можно закрепить сверху) + автоматические события: новый игрок, новый №1.
NEWS_MAX = 300                          # символов в одной записи
NEWS_KEEP = 50                          # сколько хранить (закреплённая не удаляется)
NEWS_SHOW = 20                          # сколько показывать в лобби


def news_add(kind, text, pid=None, pinned=False):
    text = " ".join(str(text or "").split())[:NEWS_MAX]
    if not text:
        return None
    if pinned:
        db.execute("UPDATE news SET pinned = 0")
    cur = db.execute("INSERT INTO news (t, kind, pid, text, pinned) VALUES (?, ?, ?, ?, ?)",
                     (time.time(), kind, pid, text, 1 if pinned else 0))
    db.execute("""DELETE FROM news WHERE pinned = 0 AND id NOT IN
                  (SELECT id FROM news WHERE pinned = 0 ORDER BY id DESC LIMIT ?)""", (NEWS_KEEP,))
    db.commit()
    return cur.lastrowid


def news_list(limit=NEWS_SHOW):
    """Сначала закреплённая, потом самые новые."""
    rows = db.execute("SELECT id, t, kind, text, pinned FROM news ORDER BY pinned DESC, id DESC LIMIT ?",
                      (limit,)).fetchall()
    return [{"id": r["id"], "t": r["t"], "kind": r["kind"], "text": r["text"], "pinned": bool(r["pinned"])} for r in rows]


def news_pin(news_id, pinned):
    if db.execute("SELECT 1 FROM news WHERE id = ?", (news_id,)).fetchone() is None:
        return False
    db.execute("UPDATE news SET pinned = 0")
    if pinned:
        db.execute("UPDATE news SET pinned = 1 WHERE id = ?", (news_id,))
    db.commit()
    return True


def news_delete(news_id):
    cur = db.execute("DELETE FROM news WHERE id = ?", (news_id,))
    db.commit()
    return cur.rowcount > 0


# ---------- турниры (MTT) ----------
# Сам турнир живёт в памяти у директора (tournament.py); здесь — его настройки, снимок и итоги.
MTT_ACTIVE = ("registration", "running", "paused")


def _mtt_row(r):
    if r is None:
        return None
    d = dict(r)
    d["config"] = json.loads(d["config"])
    d["state"] = json.loads(d["state"]) if d["state"] else None
    d["test"] = bool(d["test"])
    return d


def mtt_create(name, config, test=False, status="draft", starts_at=None):
    cur = db.execute("INSERT INTO tournaments (name, status, test, config, created, starts_at) VALUES (?, ?, ?, ?, ?, ?)",
                     (name, status, int(bool(test)), json.dumps(config), time.time(), starts_at))
    db.commit()
    return cur.lastrowid


def mtt_get(tid):
    return _mtt_row(db.execute("SELECT * FROM tournaments WHERE id = ?", (tid,)).fetchone())


def mtt_list(limit=20, drafts=False):
    where = "WHERE status != 'deleted'" if drafts else "WHERE status NOT IN ('draft', 'deleted')"
    rows = db.execute(f"SELECT * FROM tournaments {where} ORDER BY id DESC LIMIT ?", (limit,)).fetchall()
    return [_mtt_row(r) for r in rows]


def mtt_active():
    """Самый новый открытый турнир (регистрация, игра или пауза). Все открытые — mtt_active_all()."""
    rows = mtt_active_all()
    return rows[-1] if rows else None


def mtt_active_all():
    """Все открытые турниры (регистрация, игра или пауза), по номеру: их может быть несколько сразу."""
    marks = ",".join("?" * len(MTT_ACTIVE))
    return [_mtt_row(r) for r in db.execute(f"SELECT * FROM tournaments WHERE status IN ({marks}) ORDER BY id",
                                            MTT_ACTIVE).fetchall()]


def mtt_update(tid, **fields):
    allowed = {"name", "status", "test", "config", "starts_at", "started", "ended"}
    sets, values = [], []
    for key, value in fields.items():
        assert key in allowed, key
        sets.append(f"{key} = ?")
        values.append(json.dumps(value) if key == "config" else value)
    db.execute(f"UPDATE tournaments SET {', '.join(sets)} WHERE id = ?", (*values, tid))
    db.commit()


def mtt_put_state(tid, state):
    """Поправить только снимок (правка названия и валюты у законченного турнира): статус и время не трогаем."""
    db.execute("UPDATE tournaments SET state = ? WHERE id = ?", (json.dumps(state), tid))
    db.commit()


def mtt_save_state(tid, state):
    """Снимок директора (вызывается часто, раз в несколько секунд) — одна запись."""
    db.execute("UPDATE tournaments SET state = ?, status = ?, started = ?, ended = ?, saved = ? WHERE id = ?",
               (json.dumps(state), state["status"], state.get("started"), state.get("ended"), time.time(), tid))
    db.commit()


# ---------- раздачи целиком (статистика игроков, шаг 2 плана архитектора) ----------
HAND_V = 1                              # версия формата записи раздачи в hands.raw
HP_FLAGS = ("pf_opp", "vpip", "pfr", "tb_opp", "tb", "f3b_opp", "f3b", "st_opp", "st", "saw_flop", "cb_opp", "cb",
            "fcb_opp", "fcb", "cr_opp", "cr", "wtsd", "wsd", "sd_shown")


def hand_raw(hand):
    """Запись раздачи для базы: без секретов. Не пишем НИКОГДА: token (ключ места игрока), fair (перемешка) и hole —
    карты всех игроков. Остаются только карты, которые видели все: shown (вскрытие, олл-ин, кнопка «показать»;
    неоткрытая карта там — "back"). Решение Саши 2026-11-27: «no need to save them».

    ПРАВИЛО: никакой API (статистика, «последние вскрытия», повтор) не отдаёт и не хранит карты, которые игрок
    не показал всем. Сброшенные и непоказанные карты в базе не существуют — так и должно остаться."""
    clean = {k: v for k, v in hand.items() if k not in ("fair", "hole")}
    clean["players"] = [{k: v for k, v in pl.items() if k != "token"} for pl in hand.get("players") or []]
    return zlib.compress(json.dumps(clean, separators=(",", ":")).encode(), 6)


def hand_save(meta, hand, flags, dv):
    """Раздача + флажки игроков — одной транзакцией. meta: t, kind, tid, test, tbl, no, game, seats, dealt, bomb,
    boards, bb. flags: {место: {флажок: 0/1}}. Строки игроков — только для людей (pid есть). Возвращает id раздачи."""
    try:
        cur = db.execute("INSERT INTO hands (t, kind, tid, test, tbl, no, game, seats, dealt, bomb, boards, bb, v, raw) "
                         "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                         (meta["t"], meta["kind"], meta["tid"], meta["test"], meta["tbl"], meta["no"], meta["game"],
                          meta["seats"], meta["dealt"], meta["bomb"], meta["boards"], meta["bb"], HAND_V, hand_raw(hand)))
        hid = cur.lastrowid
        net = {int(k): v for k, v in (hand.get("net") or {}).items()}
        rows = []
        for pl in hand.get("players") or []:
            if pl.get("pid") is None:                   # бот (или игрок без аккаунта) — только в raw
                continue
            fl = flags.get(pl["seat"], {})
            rows.append((hid, pl["pid"], meta["t"], meta["kind"], meta["test"], meta["game"], meta["bomb"],
                         pl.get("pos", ""), int(net.get(pl["seat"], 0)), *(int(fl.get(k, 0)) for k in HP_FLAGS), dv))
        db.executemany(f"INSERT OR REPLACE INTO hand_players (hand_id, pid, t, kind, test, game, bomb, pos, net, "
                       f"{', '.join(HP_FLAGS)}, dv) VALUES ({', '.join('?' * (10 + len(HP_FLAGS)))})", rows)
        db.commit()
        return hid
    except Exception:
        db.rollback()
        raise


def hand_shown(hid, hand, seat):
    """Игрок показал карты кнопкой уже после раздачи: обновить запись и отметку «карты видели все».
    Пишем, только если его открытые карты правда поменялись (повторный клик по той же карте — без записи)."""
    pid = next((pl.get("pid") for pl in hand.get("players") or [] if pl["seat"] == seat), None)
    old = hand_load(hid)
    if old is None:
        return False
    new = (hand.get("shown") or {}).get(seat)
    if (old.get("shown") or {}).get(str(seat)) == new:
        return False
    try:
        db.execute("UPDATE hands SET raw = ? WHERE id = ?", (hand_raw(hand), hid))
        if pid is not None:
            db.execute("UPDATE hand_players SET sd_shown = 1 WHERE hand_id = ? AND pid = ?", (hid, pid))
        db.commit()
        return True
    except Exception:
        db.rollback()
        raise


# ---------- статистика игрока для окна у стола (шаг 5 плана архитектора) ----------
# Только числа: «действие / возможность» по флажкам hand_players. Ни раздач, ни карт наружу не отдаём.
STAT_KEYS = {"vpip": ("vpip", "pf_opp"), "pfr": ("pfr", "pf_opp"), "tb": ("tb", "tb_opp"), "f3b": ("f3b", "f3b_opp"),
             "cb": ("cb", "cb_opp"), "fcb": ("fcb", "fcb_opp"), "st": ("st", "st_opp"), "cr": ("cr", "cr_opp"),
             "wtsd": ("wtsd", "saw_flop"), "wsd": ("wsd", "wtsd")}


_stats_cache = {}                       # (pid, kind, period) -> (когда посчитано, ответ); 45 с — окно открывают часто


def player_stats_cached(pid, kind, period, since_t):
    """То же, что player_stats, но одинаковый запрос в течение 45 с берётся из памяти."""
    now = time.time()
    key = (pid, kind, period)
    hit = _stats_cache.get(key)
    if hit and now - hit[0] < 45:
        return hit[1]
    if len(_stats_cache) > 2000:
        _stats_cache.clear()
    res = player_stats(pid, kind, since_t)
    _stats_cache[key] = (now, res)
    return res


def player_stats(pid, kind, since_t=0):
    """Цифры игрока: kind — cash или mtt (у стола — того же вида, что стол). Пробные турниры и бомб-поты не считаются
    (бомб-пот задирает WTSD, а префлоп-цифр у него нет). Возвращает {hands, stats: {ключ: [действие, возможность]}}."""
    cols = sorted({c for pair in STAT_KEYS.values() for c in pair})
    row = db.execute(f"SELECT COUNT(*) AS n, {', '.join(f'SUM({c}) AS {c}' for c in cols)} FROM hand_players "
                     "WHERE pid = ? AND kind = ? AND test = 0 AND bomb = 0 AND t >= ?",
                     (pid, kind, max(since_t, stats_since()))).fetchone()
    return {"hands": row["n"], "stats": {k: [row[a] or 0, row[b] or 0] for k, (a, b) in STAT_KEYS.items()}}


def hands_since():
    """С какого времени копятся раздачи (окно пишет «с <дата>»); None — пока ни одной."""
    row = db.execute("SELECT t FROM hands ORDER BY id LIMIT 1").fetchone()      # первая по номеру — без обхода всей таблицы
    return max(row[0], stats_since()) if row else None


# ---------- личные заметки об игроках (шаг 6): только автору ----------
NOTE_MAX = 250
NOTE_COLORS = ("", "#e0283a", "#ffb02e", "#3ee08a", "#2f8bff", "#c64bff")


def notes_of(author):
    """Все мои заметки: {pid: {color, text}} — чтобы покрасить места за столом."""
    return {r["target"]: {"color": r["color"], "text": r["text"]}
            for r in db.execute("SELECT target, color, text FROM player_notes WHERE author = ?", (author,))}


def note_set(author, target, color, text):
    """Сохранить (или удалить, если пусто) заметку автора о другом игроке. Возвращает ошибку или None."""
    if not isinstance(text, str) or not isinstance(color, str):
        return "Bad note."
    text = text.strip()
    if len(text) > NOTE_MAX:
        return f"A note can be at most {NOTE_MAX} characters."
    if color not in NOTE_COLORS:
        return "Bad color."
    if target == author or by_id(target) is None:
        return "No such player."
    if not text and not color:
        db.execute("DELETE FROM player_notes WHERE author = ? AND target = ?", (author, target))
    else:
        db.execute("INSERT INTO player_notes (author, target, color, text, updated) VALUES (?, ?, ?, ?, ?) "
                   "ON CONFLICT(author, target) DO UPDATE SET color = excluded.color, text = excluded.text, updated = excluded.updated",
                   (author, target, color, text, time.time()))
    db.commit()
    return None


def hand_load(hid):
    """Запись раздачи из базы (для проверок и пересчёта флажков)."""
    row = db.execute("SELECT raw FROM hands WHERE id = ?", (hid,)).fetchone()
    return json.loads(zlib.decompress(row["raw"])) if row else None


def cash_save(states):
    """Снимок всех кэш-столов — одной транзакцией: после сбоя в базе либо старый снимок целиком, либо новый."""
    now = time.time()
    try:
        db.executemany("INSERT INTO cash_tables (code, state, saved) VALUES (?, ?, ?) "
                       "ON CONFLICT(code) DO UPDATE SET state = excluded.state, saved = excluded.saved",
                       [(st["code"], json.dumps(st), now) for st in states])
        db.commit()
    except Exception:
        db.rollback()
        raise


def cash_load():
    """Снимки кэш-столов из базы (после перезапуска сервера): [(снимок, когда сохранён)]."""
    return [(json.loads(r["state"]), r["saved"]) for r in db.execute("SELECT state, saved FROM cash_tables")]


def mtt_delete(tid):
    db.execute("DELETE FROM tournaments WHERE id = ? AND status = 'draft'", (tid,))
    db.commit()


def mtt_hide(tid):
    """Удалить законченный или отменённый турнир из списков (кнопка Delete в админке).
    Итоги (mtt_results) остаются: на них стоит рейтинг MTT и деньги игроков — их не пересчитываем."""
    cur = db.execute("UPDATE tournaments SET status = 'deleted' WHERE id = ? AND status IN ('finished', 'cancelled')", (tid,))
    db.commit()
    return cur.rowcount > 0


def mtt_record_results(tid, results, test=False):
    db.execute("DELETE FROM mtt_results WHERE tid = ?", (tid,))
    for r in results:
        if r["place"] is None:
            continue
        db.execute("""INSERT INTO mtt_results (tid, pid, name, place, points, trophy, rebuys, test, prize, paid, bounty)
                      VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                   (tid, r["pid"], r["name"], r["place"], r["points"], r["trophy"], r["rebuys"], int(bool(test)),
                    r.get("prize", 0), r.get("paid", 0), r.get("bounty", 0)))
    db.commit()


def mtt_results(tid):
    rows = db.execute("SELECT * FROM mtt_results WHERE tid = ? ORDER BY place, name", (tid,)).fetchall()
    return [dict(r) for r in rows]


def mtt_leaderboard():
    """Таблица лидеров турниров в долларах: выиграно, итог (выигрыш − входы), кубки. Пробные не считаются."""
    rows = db.execute("""SELECT r.pid, p.name, p.avatar, SUM(r.points) AS points, SUM(r.trophy) AS trophies,
                                COUNT(*) AS played, MIN(r.place) AS best, SUM(r.prize) AS won, SUM(r.prize - r.paid) AS profit
                         FROM mtt_results r JOIN profiles p ON p.id = r.pid
                         LEFT JOIN tournaments t ON t.id = r.tid
                         WHERE r.test = 0 AND r.pid IS NOT NULL AND COALESCE(t.ended, t.created, ?) >= ?
                         GROUP BY r.pid ORDER BY profit DESC, won DESC, trophies DESC, best ASC""",
                      (time.time(), stats_since())).fetchall()
    return [{"id": r["pid"], "name": r["name"], "avatar": avatar_url(r["avatar"]), "points": r["points"],
             "trophies": r["trophies"], "played": r["played"], "best": r["best"], "won": r["won"], "profit": r["profit"]}
            for r in rows]


# ---------- баланс игровых фишек Đ (решения Саши 2026-11-28) ----------
# Фишки лежат либо на балансе (wallet), либо за кэш-столом (снимок cash_tables). Каждое движение — строка журнала
# chip_moves. Переход «баланс ↔ стол» пишется одной транзакцией вместе со снимком стола (wallet_commit): после
# падения сервера в базе либо всё старое, либо всё новое — фишки не пропадают и не двоятся. Турниры — отдельно.
# Настройки (старт, сколько и как часто забирать) задаёт server.py из config.json: wallet_setup().
WALLET_REASONS = ("start", "claim", "buyin", "rebuy", "topup", "cashout", "offload", "restore", "owner_grant", "owner_set", "owner_reset",
                  "rescale",         # rescale — разовая смена масштаба балансов (rescale_balances.py)
                  # казино (блэкджек): ставка, доплаты за double / split / страховку, выплата, возврат отменённого раунда
                  "bj_bet", "bj_double", "bj_split", "bj_insurance", "bj_win", "bj_refund",
                  # казино: Diddy Rush — ставка и выигрыш (раунды не отменяются: незаконченный ждёт игрока)
                  "rush_bet", "rush_win",
                  # казино: Le Diddy (слот) — цена спина или бонуса и выигрыш
                  "slot_bet", "slot_win")
CASINO_REASONS = tuple(r for r in WALLET_REASONS if r.startswith(("bj_", "rush_", "slot_")))
WALLET = {"start": 100_000, "claim": 50_000, "period": 3600}     # по умолчанию; на сервере — из config.json


class WalletShort(Exception):
    """Не хватает баланса (или такого игрока нет): движение не записано, вся транзакция отменена."""

    def __init__(self, text="", pid=None):
        super().__init__(text)
        self.pid = pid


def wallet_setup(start=None, claim=None, hours=None):
    if start is not None:
        WALLET["start"] = max(0, int(start))
    if claim is not None:
        WALLET["claim"] = max(0, int(claim))
    if hours is not None:
        WALLET["period"] = max(60, int(float(hours) * 3600))


def _wallet_row(pid):
    return db.execute("SELECT balance, last_claim FROM wallet WHERE pid = ?", (pid,)).fetchone()


def _wallet_open(pid, now):
    """Новому игроку — стартовые фишки (строка журнала «start»). Без commit: его делает тот, кто вызвал."""
    if _wallet_row(pid) is not None or by_id(pid) is None:
        return
    db.execute("INSERT INTO wallet (pid, balance, last_claim) VALUES (?, ?, 0)", (pid, WALLET["start"]))
    db.execute("INSERT INTO chip_moves (pid, t, delta, reason, ref, balance_after) VALUES (?, ?, ?, 'start', '', ?)",
               (pid, now, WALLET["start"], WALLET["start"]))


def _move(pid, delta, reason, ref, now):
    """Одно движение без commit. Минус невозможен дважды: условие в UPDATE и CHECK в базе."""
    if reason not in WALLET_REASONS:
        raise ValueError(f"unknown wallet reason: {reason}")
    delta = int(delta)
    _wallet_open(pid, now)
    cur = db.execute("UPDATE wallet SET balance = balance + ? WHERE pid = ? AND balance + ? >= 0", (delta, pid, delta))
    if cur.rowcount != 1:
        raise WalletShort(f"wallet {pid}: not enough for {delta}", pid)
    bal = _wallet_row(pid)["balance"]
    db.execute("INSERT INTO chip_moves (pid, t, delta, reason, ref, balance_after) VALUES (?, ?, ?, ?, ?, ?)",
               (pid, now, delta, reason, str(ref or ""), bal))
    return bal


def wallet_get(pid):
    """Баланс игрока {"balance", "last_claim"} (первый раз — со стартовыми фишками)."""
    if _wallet_row(pid) is None:
        _wallet_open(pid, time.time())
        db.commit()
    row = _wallet_row(pid)
    return {"balance": row["balance"], "last_claim": row["last_claim"]} if row else None


def claim_window(now):
    """Начало текущего окна Collect: окна идут по часам на часах, одинаково для всех (19:00–20:00, 20:00–21:00 …,
    по серверному времени UTC; решение Саши 2026-11-29). При периоде в N часов — каждые N часов от полуночи UTC."""
    period = WALLET["period"]
    return now - (now % period)


def wallet_claim_left(last_claim, now=None):
    """Сколько секунд ещё ждать бесплатные фишки (0 — можно забрать): до начала следующего окна."""
    now = time.time() if now is None else now
    start = claim_window(now)
    if last_claim < start:
        return 0
    return max(1, int(start + WALLET["period"] - now + 0.999))


def wallet_claim(pid, now=None):
    """Collect: +WALLET["claim"] один раз в каждом часовом окне (по часам UTC). Проверка и запись — один UPDATE
    («забирал ли уже в этом окне»), поэтому две вкладки или двойной клик не дадут двух сборов. Пропущенные часы
    не копятся. Возвращает (баланс, ошибка)."""
    now = time.time() if now is None else now
    try:
        _wallet_open(pid, now)
        cur = db.execute("UPDATE wallet SET balance = balance + ?, last_claim = ? WHERE pid = ? AND last_claim < ?",
                         (WALLET["claim"], now, pid, claim_window(now)))
        if cur.rowcount != 1:
            db.commit()                     # стартовая строка (если только что создана) остаётся
            row = _wallet_row(pid)
            return (row["balance"] if row else 0), "too early"
        bal = _wallet_row(pid)["balance"]
        db.execute("INSERT INTO chip_moves (pid, t, delta, reason, ref, balance_after) VALUES (?, ?, ?, 'claim', '', ?)",
                   (pid, now, WALLET["claim"], bal))
        db.commit()
        return bal, None
    except Exception:
        db.rollback()
        raise


def wallet_commit(moves, states=None, drop_tables=()):
    """Движения баланса + снимок кэш-столов (и удаление снимков убранных столов) — ОДНОЙ транзакцией.
    moves: [(pid, delta, reason, ref)]. Если хоть одно движение невозможно (минус) — не записано ничего (WalletShort).
    Возвращает {pid: баланс после}."""
    now = time.time()
    after = {}
    try:
        for pid, delta, reason, ref in moves:
            after[pid] = _move(pid, delta, reason, ref, now)
        if states:
            db.executemany("INSERT INTO cash_tables (code, state, saved) VALUES (?, ?, ?) "
                           "ON CONFLICT(code) DO UPDATE SET state = excluded.state, saved = excluded.saved",
                           [(st["code"], json.dumps(st), now) for st in states])
        for code in drop_tables:
            db.execute("DELETE FROM cash_tables WHERE code = ?", (code,))
        db.commit()
    except Exception:
        db.rollback()
        raise
    return after


def wallet_moves(pid=None, limit=100, casino=True):
    """Журнал (для хозяина): последние движения, всех или одного игрока. casino=False — без строк казино (bj_*):
    иначе последние 100 строк быстро становятся одним блэкджеком."""
    q = """SELECT m.id, m.pid, p.name, m.t, m.delta, m.reason, m.ref, m.balance_after
           FROM chip_moves m LEFT JOIN profiles p ON p.id = m.pid"""
    where, args = [], []
    if pid is not None:
        where.append("m.pid = ?")
        args.append(pid)
    if not casino:
        where.append(f"m.reason NOT IN ({','.join('?' * len(CASINO_REASONS))})")
        args += CASINO_REASONS
    if where:
        q += " WHERE " + " AND ".join(where)
    rows = db.execute(q + " ORDER BY m.id DESC LIMIT ?", (*args, int(limit))).fetchall()
    return [dict(r) for r in rows]


def wallet_richest(limit=50):
    """Вкладка Richest: у кого больше всего фишек на балансе."""
    # кто ещё не открывал лобби с балансом — со стартовой суммой (её он получит при первом заходе)
    rows = db.execute("""SELECT p.id, p.name, p.avatar, COALESCE(w.balance, ?) AS balance FROM profiles p
                         LEFT JOIN wallet w ON w.pid = p.id
                         ORDER BY balance DESC, p.name_key LIMIT ?""", (WALLET["start"], int(limit))).fetchall()
    return [{"id": r["id"], "name": r["name"], "avatar": avatar_url(r["avatar"]), "balance": r["balance"]} for r in rows]


def wallet_owner(action, who, pid=None, amount=0):
    """Инструменты хозяина: grant (+N игроку), set (поставить ровно N), reset (всем — стартовая сумма).
    Каждое действие — строки журнала с ref = кто из хозяев. Возвращает ошибку или None."""
    now = time.time()
    try:
        amount = int(amount)
    except (TypeError, ValueError, OverflowError):
        return "Enter the amount as a number."
    if not 0 <= amount <= 10**12:
        return "Amount: 0 … 1,000,000,000,000."
    try:
        if action == "reset":
            for (p,) in db.execute("SELECT id FROM profiles").fetchall():
                _wallet_open(p, now)
                bal = _wallet_row(p)["balance"]
                if bal != WALLET["start"]:
                    _move(p, WALLET["start"] - bal, "owner_reset", who, now)
            db.execute("UPDATE wallet SET last_claim = 0")
        else:
            if pid is None or by_id(pid) is None:
                return "No such player."
            _wallet_open(pid, now)
            if action == "grant":
                if amount <= 0:
                    return "Amount must be more than 0."
                _move(pid, amount, "owner_grant", who, now)
            elif action == "set":
                bal = _wallet_row(pid)["balance"]
                if amount != bal:
                    _move(pid, amount - bal, "owner_set", who, now)
            else:
                return "Unknown action."
        db.commit()
    except Exception:
        db.rollback()
        raise
    return None


def wallet_audit(at_tables=0):
    """Проверка сходимости. journal: сумма журнала по каждому игроку = его баланс. issued: всё выданное
    (start, claim, хозяин) = балансы + фишки игроков с баланса за столами (at_tables, считает server.py) − итог казино.
    casino — чистый результат блэкджека для игроков (казино — «банк»: фишки в нём появляются и исчезают по правилам;
    честность самих раундов проверяет bj_audit). Ничего не чинит — только говорит, сходится ли."""
    bad = db.execute("""SELECT w.pid, w.balance, COALESCE(SUM(m.delta), 0) AS j FROM wallet w
                        LEFT JOIN chip_moves m ON m.pid = w.pid GROUP BY w.pid HAVING j != w.balance""").fetchall()
    balances = db.execute("SELECT COALESCE(SUM(balance), 0) FROM wallet").fetchone()[0]
    issued = db.execute("""SELECT COALESCE(SUM(delta), 0) FROM chip_moves
                           WHERE reason IN ('start', 'claim', 'owner_grant', 'owner_set', 'owner_reset', 'rescale')""").fetchone()[0]
    casino = db.execute(f"""SELECT COALESCE(SUM(delta), 0) FROM chip_moves
                            WHERE reason IN ({','.join('?' * len(CASINO_REASONS))})""", CASINO_REASONS).fetchone()[0]
    return {"journal_ok": not bad, "bad_pids": [r["pid"] for r in bad], "balances": balances,
            "at_tables": at_tables, "issued": issued, "casino": casino, "drift": balances + at_tables - issued - casino}


# ---------- казино: блэкджек (план architect_casino-blackjack_2026-12-01) ----------
# Каждое движение денег казино пишется СРАЗУ, своей транзакцией, ДО того как стол поменяется (стол зовёт BjBank).
# Раунд в базе: open (ставки списаны) → done (выплаты записаны той же транзакцией) или void (всё списанное вернули).
# Сервер упал посреди раунда — при запуске bj_recover() отменяет все open-раунды с возвратом (решение Саши).
def _bj_round_open(ref):
    row = db.execute("SELECT status FROM bj_rounds WHERE ref = ?", (ref,)).fetchone()
    return row is not None and row["status"] == "open"


def _bj_tx(work):
    """Одна транзакция: всё или ничего. Не хватило фишек — blackjack.Short(pid), в базе ничего не поменялось."""
    try:
        out = work()
        db.commit()
        return out
    except WalletShort as e:
        db.rollback()
        raise blackjack.Short(e.pid) from None
    except Exception:
        db.rollback()
        raise


def bj_last(table):
    """Последний номер раунда и башмака стола: после перезапуска счёт продолжается (ref не повторяется)."""
    r = db.execute("SELECT COALESCE(MAX(no), 0) FROM bj_rounds WHERE tbl = ?", (table,)).fetchone()[0]
    s = db.execute("SELECT COALESCE(MAX(no), 0) FROM bj_shoes WHERE tbl = ?", (table,)).fetchone()[0]
    return r, s


def bj_open_round(ref, moves, info):
    """Ставки раунда одной транзакцией + строка раунда со статусом open. moves: [(pid, −ставка, "bj_bet")]."""
    now = time.time()

    def work():
        db.execute("INSERT INTO bj_rounds (ref, tbl, no, shoe_id, t, status) VALUES (?, ?, ?, ?, ?, 'open')",
                   (ref, info["table"], int(info["round"]), info.get("shoe_id") or "", now))
        for pid, delta, reason in moves:
            if reason != "bj_bet" or delta >= 0:
                raise ValueError(f"bad casino bet move: {reason} {delta}")
            _move(pid, delta, reason, ref, now)
    _bj_tx(work)


def bj_charge(ref, pid, amount, reason):
    """Доплата посреди раунда (double, split, страховка). Только пока раунд open."""
    if reason not in ("bj_double", "bj_split", "bj_insurance") or not isinstance(amount, int) or amount <= 0:
        raise ValueError(f"bad casino charge: {reason} {amount}")
    now = time.time()

    def work():
        if not _bj_round_open(ref):
            raise ValueError(f"round {ref} is not open")
        _move(pid, -int(amount), reason, ref, now)
    _bj_tx(work)


def bj_close_round(ref, moves, result):
    """Выплаты + строки bj_bets + итог раунда + status done — одной транзакцией. Дважды закрыть нельзя.
    Профиль удалили посреди раунда — его выплату пропускаем (пишем в журнал сервера), остальные платим."""
    now = time.time()

    def work():
        cur = db.execute("UPDATE bj_rounds SET status = 'done', result = ? WHERE ref = ? AND status = 'open'",
                         (json.dumps(result), ref))
        if cur.rowcount != 1:
            raise ValueError(f"round {ref} is not open")
        for pid, delta, reason in moves:
            if reason != "bj_win" or delta <= 0:
                raise ValueError(f"bad casino payout: {reason} {delta}")
            if by_id(pid) is None:
                print(f"bj {ref}: player {pid} is gone, payout {delta} skipped", flush=True)
                continue
            _move(pid, delta, reason, ref, now)
        db.executemany("INSERT INTO bj_bets (ref, pid, seat, bet, extra, payout, net, t) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                       [(ref, st["pid"], st["seat"], st["bet"], st["charged"] - st["bet"], st["paid"], st["net"], now)
                        for st in result["seats"]])
    _bj_tx(work)


def bj_void_round(ref):
    """Раунд отменён: каждому вернуть всё, что списано с этим ref (bj_refund), status void. Повтор ничего не делает."""
    now = time.time()

    def work():
        cur = db.execute("UPDATE bj_rounds SET status = 'void' WHERE ref = ? AND status = 'open'", (ref,))
        if cur.rowcount != 1:
            return 0
        rows = db.execute(f"""SELECT pid, SUM(delta) AS d FROM chip_moves WHERE ref = ?
                                AND reason IN ({','.join('?' * len(CASINO_REASONS))}) GROUP BY pid""",
                          (ref, *CASINO_REASONS)).fetchall()       # только движения казино (ref покера сюда не попадёт)
        n = 0
        for r in rows:
            if r["d"] < 0 and by_id(r["pid"]) is not None:
                _move(r["pid"], -r["d"], "bj_refund", ref, now)
                n += 1
        return n
    return _bj_tx(work)


def bj_shoe_open(record):
    """Башмак начат: замок, зерно сервера и секреты — в базу (зерно никому не показываем, пока башмак открыт)."""
    db.execute("INSERT INTO bj_shoes (id, tbl, no, record, status, opened) VALUES (?, ?, ?, ?, 'open', ?)",
               (record["id"], record["table"], int(record["no"]), json.dumps(record), time.time()))
    db.commit()


def bj_shoe_close(proof):
    db.execute("UPDATE bj_shoes SET status = 'closed', closed = ?, proof = ? WHERE id = ? AND status = 'open'",
               (time.time(), json.dumps(proof), proof["id"]))
    db.commit()


def bj_shoe_proof(shoe_id):
    """Доказательство закрытого башмака (или None: такого нет или он ещё идёт — зерно сервера не отдаём)."""
    row = db.execute("SELECT proof FROM bj_shoes WHERE id = ? AND status = 'closed'", (shoe_id,)).fetchone()
    return json.loads(row["proof"]) if row and row["proof"] else None


def bj_recover():
    """Запуск сервера: раунды open (сервер упал посреди) — отменить с возвратом; башмаки open — закрыть, собрав
    доказательство из записи башмака и карт сыгранных раундов. Возвращает (сколько раундов, сколько башмаков)."""
    refs = [r["ref"] for r in db.execute("SELECT ref FROM bj_rounds WHERE status = 'open' ORDER BY t").fetchall()]
    for ref in refs:
        bj_void_round(ref)
    shoes = db.execute("SELECT id, record FROM bj_shoes WHERE status = 'open'").fetchall()
    for row in shoes:
        rec = json.loads(row["record"])
        dealt = {}
        for r in db.execute("SELECT result FROM bj_rounds WHERE shoe_id = ? AND status = 'done'", (row["id"],)).fetchall():
            for pos, card in json.loads(r["result"]).get("cards", []):
                dealt[pos] = card
        proof = {"v": 1, "kind": "bj-shoe", "id": rec["id"], "table": rec["table"], "shoe": rec["no"], "lock": rec["lock"],
                 "server_seed": rec["server_seed"], "seeds": rec["seeds"], "fp": rec["fp"],
                 "dealt": [[p, c] for p, c in sorted(dealt.items())], "aborted": rec.get("aborted", []), "recovered": True}
        bj_shoe_close(proof)
    return len(refs), len(shoes)


def bj_audit():
    """Сверка казино: в каждом закрытом раунде движения игрока с этим ref = его выплаты − списания, пересчитанные
    заново из записанных карт (blackjack.payout); в отменённом — ровно 0. Удалённых игроков пропускаем (их выплату
    не платили, строки журнала остались). Ничего не чинит."""
    sums = {}
    for r in db.execute(f"""SELECT ref, pid, SUM(delta) AS d FROM chip_moves
                            WHERE reason IN ({','.join('?' * len(CASINO_REASONS))}) GROUP BY ref, pid""", CASINO_REASONS):
        sums[(r["ref"], r["pid"])] = r["d"]
    bad, n = [], 0
    for r in db.execute("SELECT ref, status, result FROM bj_rounds WHERE status != 'open'").fetchall():
        n += 1
        want = {}
        if r["status"] == "done":
            res = json.loads(r["result"])
            for st in res["seats"]:
                paid = sum(blackjack.payout(h["cards"], h["bet"], res["dealer"], h["split"]) for h in st["hands"])
                paid += blackjack.insurance_payout(st["insurance"], res["dealer"])
                want[st["pid"]] = want.get(st["pid"], 0) + paid - sum(h["bet"] for h in st["hands"]) - st["insurance"]   # места одного игрока — вместе
        pids = set(want) | {pid for ref, pid in sums if ref == r["ref"]}
        if any(by_id(pid) is not None and sums.get((r["ref"], pid), 0) != want.get(pid, 0) for pid in pids):
            bad.append(r["ref"])
    open_ = [r["ref"] for r in db.execute("SELECT ref FROM bj_rounds WHERE status = 'open'").fetchall()]
    return {"rounds": n, "bad": bad, "open": open_}


def bj_recent(table, limit=50):
    """Последние раунды стола (для истории после перезапуска): итоги сыгранных и отметки отменённых, старые первыми."""
    rows = db.execute("SELECT ref, no, t, status, shoe_id, result FROM bj_rounds WHERE tbl = ? AND status != 'open' "
                      "ORDER BY no DESC LIMIT ?", (table, int(limit))).fetchall()
    out = []
    for r in reversed(rows):
        if r["status"] == "done" and r["result"]:
            out.append(json.loads(r["result"]))
        else:
            out.append({"ref": r["ref"], "no": r["no"], "t": r["t"], "void": "cancelled", "shoe_id": r["shoe_id"]})
    return out


def bj_closed_shoes(ids):
    """Какие из этих башмаков уже закрыты (их доказательство можно скачать)."""
    ids = [i for i in set(ids) if i]
    if not ids:
        return set()
    rows = db.execute(f"SELECT id FROM bj_shoes WHERE status = 'closed' AND id IN ({','.join('?' * len(ids))})", ids).fetchall()
    return {r["id"] for r in rows}


def bj_my_stats(pid):
    """Свои цифры казино: раундов, поставлено, итог."""
    r = db.execute("""SELECT COUNT(*) AS rounds, COALESCE(SUM(bet + extra), 0) AS wagered, COALESCE(SUM(net), 0) AS net
                      FROM bj_bets WHERE pid = ?""", (pid,)).fetchone()
    return {"rounds": r["rounds"], "wagered": r["wagered"], "net": r["net"]}


class BjBank:
    """Банк для blackjack.Table: каждое движение — сразу в базу (см. «Стол» в blackjack.py)."""

    def available(self, pid):
        w = wallet_get(pid)
        return w["balance"] if w else 0

    def open_round(self, ref, moves, info):
        bj_open_round(ref, moves, info)

    def charge(self, ref, pid, amount, reason):
        bj_charge(ref, pid, amount, reason)

    def close_round(self, ref, moves, result):
        bj_close_round(ref, moves, result)

    def void_round(self, ref):
        bj_void_round(ref)

    def shoe_open(self, record):
        bj_shoe_open(record)

    def shoe_close(self, proof):
        bj_shoe_close(proof)


# ---------- казино: Diddy Rush (rush.py; решения Саши 2026-12-02) ----------
# Раунд: rush_start — ставка списана и раунд open одной транзакцией; rush_step — следующая полоса; rush_cashout —
# выигрыш на баланс и status won одной транзакцией; машина — status lost. Незаконченный раунд НЕ отменяется: игрок
# закрыл сайт или сервер перезапустили — Дидди ждёт на той же полосе (решение Саши: «wait to come back»).
class RushError(Exception):
    """Ход нельзя сделать (нет раунда, уже есть раунд, зерно сменилось…): текст — для игрока."""


def rush_lock(pid):
    """Отпечаток зерна следующего раунда игрока (зерно создаём, если его ещё нет)."""
    row = db.execute("SELECT server_seed FROM rush_next WHERE pid = ?", (pid,)).fetchone()
    if row is None:
        seed = rush.new_seed()
        db.execute("INSERT INTO rush_next (pid, server_seed) VALUES (?, ?)", (pid, seed.hex()))
        db.commit()
    else:
        seed = bytes.fromhex(row["server_seed"])
    return rush.lock_of(seed).hex()


def _rush_row(where, args):
    row = db.execute(f"SELECT * FROM rush_rounds WHERE {where}", args).fetchone()
    return dict(row) if row else None


def rush_open(pid):
    return _rush_row("pid = ? AND status = 'open'", (pid,))


def rush_start(pid, mode, bet, client_seed, lock):
    """Новый раунд. lock — отпечаток, который видел браузер: если зерно уже другое, ставки не будет.
    Не хватило фишек — WalletShort, в базе ничего не поменялось."""
    if mode not in rush.MODES:
        raise RushError("Unknown mode.")
    if not isinstance(bet, int) or isinstance(bet, bool) or bet < rush.MIN_BET:
        raise RushError(f"The smallest bet is {rush.MIN_BET}.")
    if bet > rush.BET_CAP:                          # иначе 10^30 падал в базе (OverflowError → 500)
        raise RushError("That bet is too big.")
    if not isinstance(client_seed, str) or not rush.SEED_RE.fullmatch(client_seed):
        raise RushError("Bad client seed.")
    if not isinstance(lock, str):
        raise RushError("The server seed changed. Try again.")
    now = time.time()
    try:
        if rush_open(pid) is not None:
            raise RushError("Finish your current run first.")
        row = db.execute("SELECT server_seed FROM rush_next WHERE pid = ?", (pid,)).fetchone()
        if row is None or rush.lock_of(bytes.fromhex(row["server_seed"])).hex() != lock:
            raise RushError("The server seed changed. Try again.")
        seed = bytes.fromhex(row["server_seed"])
        no = db.execute("SELECT COALESCE(MAX(id), 0) + 1 FROM rush_rounds").fetchone()[0]
        ref = f"rush:{no}"
        crash = rush.crash_lane(seed, bytes.fromhex(client_seed), ref, mode)
        _move(pid, -bet, "rush_bet", ref, now)
        db.execute("""INSERT INTO rush_rounds (id, ref, pid, mode, bet, server_seed, lock, client_seed, crash, status, t)
                      VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 'open', ?)""",
                   (no, ref, pid, mode, bet, seed.hex(), lock, client_seed, crash, now))
        db.execute("UPDATE rush_next SET server_seed = ? WHERE pid = ?", (rush.new_seed().hex(), pid))   # следующее зерно
        db.commit()
    except Exception:
        db.rollback()
        raise
    return rush_open(pid)


def _rush_finish(r, status, step, win, now):
    """Конец раунда одной транзакцией: выигрыш (если есть) на баланс и новый статус. Дважды закончить нельзя."""
    try:
        cur = db.execute("UPDATE rush_rounds SET status = ?, step = ?, payout = ?, t_end = ? WHERE id = ? AND status = 'open'",
                         (status, step, win, now, r["id"]))
        if cur.rowcount != 1:
            raise RushError("This run is already over.")
        if win > 0:
            _move(r["pid"], win, "rush_win", r["ref"], now)
        db.commit()
    except Exception:
        db.rollback()
        raise
    return _rush_row("id = ?", (r["id"],))


def rush_step(pid, max_win=None):
    """Прыжок на следующую полосу. Машина — раунд проигран. Последняя полоса — выигрыш забирается сам."""
    r = rush_open(pid)
    if r is None:
        raise RushError("Place a bet first.")
    step, now = r["step"] + 1, time.time()
    if step >= r["crash"]:
        return _rush_finish(r, "lost", step, 0, now)
    if step >= rush.lanes(r["mode"]):
        return _rush_finish(r, "won", step, rush.payout(r["bet"], r["mode"], step, max_win), now)
    cur = db.execute("UPDATE rush_rounds SET step = ? WHERE id = ? AND status = 'open' AND step = ?", (step, r["id"], r["step"]))
    db.commit()
    if cur.rowcount != 1:
        raise RushError("This run is already over.")
    return _rush_row("id = ?", (r["id"],))


def rush_cashout(pid, max_win=None):
    r = rush_open(pid)
    if r is None:
        raise RushError("Place a bet first.")
    if r["step"] < 1:
        raise RushError("Cross at least one lane first.")
    return _rush_finish(r, "won", r["step"], rush.payout(r["bet"], r["mode"], r["step"], max_win), time.time())


def rush_history(pid, limit=20):
    """Свои законченные раунды, новые первыми (с открытым зерном — их можно проверить)."""
    rows = db.execute("SELECT * FROM rush_rounds WHERE pid = ? AND status != 'open' ORDER BY id DESC LIMIT ?",
                      (pid, int(limit))).fetchall()
    return [rush.proof(dict(r)) | {"t": r["t_end"]} for r in rows]


def rush_proof(ref, pid=None):
    """Доказательство законченного раунда (или None: такого нет или он ещё идёт — зерно не отдаём).
    pid — только свой раунд (чужие по номеру не открываются)."""
    if pid is not None:
        r = _rush_row("ref = ? AND pid = ? AND status != 'open'", (ref, pid))
    else:
        r = _rush_row("ref = ? AND status != 'open'", (ref,))
    return rush.proof(r) if r else None


def rush_my_stats(pid):
    """Свои цифры Diddy Rush: раундов, поставлено, итог, лучший выигрыш."""
    r = db.execute("""SELECT COUNT(*) AS rounds, COALESCE(SUM(bet), 0) AS wagered, COALESCE(SUM(payout - bet), 0) AS net,
                      COALESCE(MAX(payout), 0) AS best FROM rush_rounds WHERE pid = ? AND status != 'open'""", (pid,)).fetchone()
    return {"rounds": r["rounds"], "wagered": r["wagered"], "net": r["net"], "best": r["best"]}


def rush_playing(since):
    """Сколько разных игроков что-то делали в Diddy Rush после since (для плитки в лобби)."""
    return db.execute("SELECT COUNT(DISTINCT pid) FROM rush_rounds WHERE COALESCE(t_end, t) >= ?", (since,)).fetchone()[0]


def rush_audit():
    """Сверка Diddy Rush: у каждого раунда движения с его ref = выплата − ставка (у open — ровно −ставка),
    а полоса машины и выплата пересчитываются из зёрен заново (rush.check). Удалённых игроков пропускаем."""
    sums = {r["ref"]: r["d"] for r in db.execute("""SELECT ref, SUM(delta) AS d FROM chip_moves
                                                     WHERE reason IN ('rush_bet', 'rush_win') GROUP BY ref""")}
    bad, n = [], 0
    for r in db.execute("SELECT * FROM rush_rounds").fetchall():
        r = dict(r)
        n += 1
        if by_id(r["pid"]) is None:
            continue
        wrong = sums.get(r["ref"], 0) != r["payout"] - r["bet"]
        if r["status"] != "open":
            wrong = wrong or bool(rush.check(rush.proof(r)))
        elif r["payout"] or r["step"] >= r["crash"]:
            wrong = True
        if wrong:
            bad.append(r["ref"])
    return {"rounds": n, "bad": bad}


# ---------- казино: Le Diddy (слот; slot.py; решения Саши 2026-12-02) ----------
# Спин (или купленный бонус) решается целиком сразу: списание, запись спина и выигрыш — одной транзакцией.
# Незаконченного состояния нет: браузер только проигрывает готовый результат (его можно пересчитать из зёрен).
# В базе — зёрна и итог, а не весь розыгрыш: его даёт slot.play() из зёрен (rules — версия правил slot.RULES).
class SlotError(Exception):
    """Спин нельзя сделать: текст — для игрока."""


def slot_lock(pid):
    """Отпечаток зерна следующего спина игрока (как rush_lock)."""
    row = db.execute("SELECT server_seed FROM slot_next WHERE pid = ?", (pid,)).fetchone()
    if row is None:
        seed = slot.new_seed()
        db.execute("INSERT INTO slot_next (pid, server_seed) VALUES (?, ?)", (pid, seed.hex()))
        db.commit()
    else:
        seed = bytes.fromhex(row["server_seed"])
    return slot.lock_of(seed).hex()


def _slot_row(where, args):
    row = db.execute(f"SELECT * FROM slot_spins WHERE {where}", args).fetchone()
    return dict(row) if row else None


def slot_spin(pid, mode, bet, client_seed, lock):
    """Спин: (строка спина, полный результат slot.play). Не хватило фишек — WalletShort, ничего не записано."""
    if mode not in slot.MODES:
        raise SlotError("Unknown mode.")
    if not isinstance(bet, int) or isinstance(bet, bool) or bet < slot.MIN_BET:
        raise SlotError(f"The smallest bet is {slot.MIN_BET}.")
    if bet > slot.BET_CAP:                          # иначе 10^30 падал в базе (OverflowError → 500)
        raise SlotError("That bet is too big.")
    if not isinstance(client_seed, str) or not slot.SEED_RE.fullmatch(client_seed):
        raise SlotError("Bad client seed.")
    row = db.execute("SELECT server_seed FROM slot_next WHERE pid = ?", (pid,)).fetchone()
    if row is None or not isinstance(lock, str) or slot.lock_of(bytes.fromhex(row["server_seed"])).hex() != lock:
        raise SlotError("The server seed changed. Try again.")
    seed, now = bytes.fromhex(row["server_seed"]), time.time()
    cost = slot.cost(bet, mode)
    try:
        no = db.execute("SELECT COALESCE(MAX(id), 0) + 1 FROM slot_spins").fetchone()[0]
        ref = f"slot:{no}"
        res = slot.play(seed, bytes.fromhex(client_seed), ref, mode)
        pay = slot.payout(bet, res["x100"])
        _move(pid, -cost, "slot_bet", ref, now)
        db.execute("""INSERT INTO slot_spins (id, ref, pid, mode, bet, cost, server_seed, lock, client_seed, x100, payout,
                      bonus, rules, t) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                   (no, ref, pid, mode, bet, cost, seed.hex(), lock, client_seed, res["x100"], pay,
                    res["bonus"]["kind"] if res["bonus"] else "", slot.RULES, now))
        if pay:
            _move(pid, pay, "slot_win", ref, now)
        db.execute("UPDATE slot_next SET server_seed = ? WHERE pid = ?", (slot.new_seed().hex(), pid))
        db.commit()
    except Exception:
        db.rollback()
        raise
    return _slot_row("id = ?", (no,)), res


def slot_history(pid, limit=20):
    """Свои последние спины, новые первыми (с зёрнами — каждый можно пересчитать)."""
    rows = db.execute("SELECT * FROM slot_spins WHERE pid = ? ORDER BY id DESC LIMIT ?", (pid, int(limit))).fetchall()
    return [slot.proof(dict(r)) | {"t": r["t"], "cost": r["cost"], "bonus": r["bonus"]} for r in rows]


def slot_proof(ref, pid=None):
    """Доказательство спина. pid — только свой (чужие по номеру не открываются)."""
    r = _slot_row("ref = ? AND pid = ?", (ref, pid)) if pid is not None else _slot_row("ref = ?", (ref,))
    return slot.proof(r) if r else None


def slot_my_stats(pid):
    """Свои цифры Le Diddy: спинов, потрачено, итог, лучший выигрыш."""
    r = db.execute("""SELECT COUNT(*) AS rounds, COALESCE(SUM(cost), 0) AS wagered, COALESCE(SUM(payout - cost), 0) AS net,
                      COALESCE(MAX(payout), 0) AS best FROM slot_spins WHERE pid = ?""", (pid,)).fetchone()
    return {"rounds": r["rounds"], "wagered": r["wagered"], "net": r["net"], "best": r["best"]}


def slot_playing(since):
    """Сколько разных игроков крутили Le Diddy после since (для плитки в лобби)."""
    return db.execute("SELECT COUNT(DISTINCT pid) FROM slot_spins WHERE t >= ?", (since,)).fetchone()[0]


def slot_audit(recompute=500):
    """Сверка Le Diddy: у каждого спина движения с его ref = выплата − цена; последние recompute спинов (той же версии
    правил) пересчитываются из зёрен заново (slot.check). Удалённых игроков пропускаем."""
    sums = {r["ref"]: r["d"] for r in db.execute("""SELECT ref, SUM(delta) AS d FROM chip_moves
                                                     WHERE reason IN ('slot_bet', 'slot_win') GROUP BY ref""")}
    bad, n = [], 0
    for r in db.execute("SELECT ref, pid, cost, payout FROM slot_spins").fetchall():
        n += 1
        if by_id(r["pid"]) is not None and sums.get(r["ref"], 0) != r["payout"] - r["cost"]:
            bad.append(r["ref"])
    for r in db.execute("SELECT * FROM slot_spins WHERE rules = ? ORDER BY id DESC LIMIT ?", (slot.RULES, int(recompute))).fetchall():
        if r["ref"] not in bad and slot.check(slot.proof(dict(r))):
            bad.append(r["ref"])
    return {"rounds": n, "bad": bad}
