"""Diddy Rush — игра «перебеги дорогу»: Дидди прыгает с полосы на полосу, множитель растёт, забрать выигрыш можно
в любой момент. Собьёт машина — ставка проиграна.

Здесь только математика и честность: ни денег, ни сети. Деньги — profiles.py (rush_*), сеть — server.py (/api/rush/*).

Правила (решения Саши 2026-12-02):
- возврат игроку (RTP) 98%: на какой бы полосе ни забрать, в среднем возвращается 98% ставки;
- четыре режима: шанс машины на каждой полосе одинаковый, k из 25 (4%, 12%, 20%, 40%), и своё число полос;
- множитель после полосы i: 0,98 / (1 − k/25)^i, вниз до сотых. Выплата = ставка × множитель, вниз до целой фишки.

Честность (provably fair), как в покере и блэкджеке:
1. Сервер заранее придумывает зерно и показывает только его отпечаток (lock = H(зерно)).
2. Браузер присылает свой секрет (client_seed) вместе со ставкой — уже ПОСЛЕ того, как увидел lock.
3. Из двух секретов получается поток чисел; для полосы i: машина, если число 0..24 меньше k.
   Первая такая полоса — где собьёт (crash). Её знает сервер с начала раунда, но поменять её он не может.
4. После раунда зерно открывается: любой может пересчитать полосу сам (static/rush.js, verify_hand.py)."""
import secrets
from fractions import Fraction

import fair

RTP = Fraction(98, 100)
OUT_OF = 25                       # шанс машины на полосе — k из 25
# режим -> (k, полос). Порядок — как в меню выбора
MODES = {
    "easy": (1, 24),              # 4%
    "medium": (3, 22),            # 12%
    "hard": (5, 20),              # 20%
    "diddy": (10, 15),            # 40% — экстрим
}
MIN_BET = 100                     # как у блэкджека (столы казино: «от 100», верхнего предела нет)
BET_CAP = 10 ** 12                # предохранитель от нелепых чисел (как у блэкджека); настоящий предел — баланс
SEED_RE = fair.HEX32              # секреты — 64 hex-символа


def lanes(mode):
    return MODES[mode][1]


def multiplier_x100(mode, step):
    """Множитель после step перебежавших полос, в сотых (102 = 1.02×). step = 0 — ещё не пошёл: 0."""
    k, n = MODES[mode]
    if not 1 <= step <= n:
        return 0
    exact = RTP * Fraction(OUT_OF, OUT_OF - k) ** step
    return int(exact * 100)                       # int() у положительной дроби — вниз


def payout(bet, mode, step, max_win=None):
    """Сколько вернётся на баланс, если забрать после step полос. max_win — потолок выигрыша (None — без него)."""
    win = bet * multiplier_x100(mode, step) // 100
    return min(win, max_win) if max_win else win


def table(mode):
    """Все множители режима (для браузера): [1.02, 1.06, …] в сотых."""
    return [multiplier_x100(mode, i) for i in range(1, lanes(mode) + 1)]


def new_seed():
    return secrets.token_bytes(32)


def lock_of(server_seed):
    """Отпечаток зерна сервера: его видно до ставки."""
    return fair.H("ndp/rush-lock", server_seed)


def crash_lane(server_seed, client_seed, ref, mode):
    """На какой полосе собьёт (1..полос), или полос + 1 — если машины не будет ни на одной."""
    k, n = MODES[mode]
    stream = fair.words(fair.H("ndp/rush", server_seed, client_seed, ref, mode))
    for lane in range(1, n + 1):
        if fair.below(stream, OUT_OF) < k:
            return lane
    return n + 1


def proof(r):
    """Доказательство законченного раунда (то, что можно отдать всем и проверить)."""
    return {"v": 1, "kind": "rush", "ref": r["ref"], "mode": r["mode"], "bet": r["bet"],
            "lock": r["lock"], "server_seed": r["server_seed"], "client_seed": r["client_seed"],
            "crash": r["crash"], "step": r["step"], "status": r["status"], "payout": r["payout"]}


def check(p):
    """Пересчитать доказательство: lock от зерна, полоса машины и выплата. Возвращает список ошибок (пустой — всё честно)."""
    bad = []
    seed = bytes.fromhex(p["server_seed"])
    if lock_of(seed).hex() != p["lock"]:
        bad.append("lock does not match the server seed")
    crash = crash_lane(seed, bytes.fromhex(p["client_seed"]), p["ref"], p["mode"])
    if crash != p["crash"]:
        bad.append(f"crash lane is {crash}, not {p['crash']}")
    if p["status"] == "lost" and (p["step"] != crash or p["payout"] != 0):
        bad.append("a lost round must end on the crash lane with no payout")
    if p["status"] == "won" and not (1 <= p["step"] < crash and 0 < p["payout"] <= payout(p["bet"], p["mode"], p["step"])):
        bad.append("a won round must cash out before the crash lane at the table multiplier")
    return bad
