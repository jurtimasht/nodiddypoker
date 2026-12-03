"""Le Diddy — слот NDP Originals: поле 6×5, выигрывают группы (кластеры) из 5+ одинаковых символов, выигравшие
символы исчезают, сверху падают новые (каскад). Механика — как у Le Bandit (решения Саши 2026-12-02), символы, картинки,
названия и числа — свои.

Здесь только правила и случайность: ни денег, ни сети. Деньги — profiles.py (slot_*), сеть — server.py (/api/slot/*).

Как идёт спин:
1. Поле заполняется символами (у каждого свой вес). Группа — 5+ одинаковых, соседи по горизонтали и вертикали;
   портрет Дидди (wild) подходит к любой группе. Платит по размеру группы: 5, 6, 7, 8, 9–10, 11–12, 13+.
2. Каждая клетка, где был выигрыш, становится золотой. Выигравшие символы исчезают, остальные падают, сверху новые —
   и так, пока есть выигрыш.
3. Если в конце на поле есть прожектор (spotlight), каждая золотая клетка открывает: фишку Đ (бронза / серебро /
   золото, свою сумму), шампанское (умножает все фишки) или сейф (забирает фишки, и клетки открываются ещё раз).
4. 3 / 4 / 5+ пакетиков (scatter) — бесплатные спины: After Party (8, золото ждёт прожектора), White Party (12,
   золото остаётся и после прожектора), Main Stage (12, прожектор на каждом спине).
5. Выигрыш спина (и бонуса целиком) — не больше 10 000 ставок.

Все числа — в сотых долях ставки (x100): 150 = 1.5 ставки. Выплата = ставка × x100 // 100 (вниз до фишки).
Честность — как у Diddy Rush: зерно сервера заперто отпечатком до ставки, вместе с секретом браузера даёт весь спин."""
import secrets
import sys

import fair

COLS, ROWS = 6, 5
CELLS = COLS * ROWS
LOWS = ["t", "j", "q", "k", "a"]                                  # 10 J Q K A
HIGHS = ["chain", "mic", "oil", "cash", "shades"]               # золотая цепь → … → очки (самый дорогой)
PAYERS = LOWS + HIGHS
WILD, BAG, SPOT = "wild", "bag", "spot"                          # портрет Дидди, пакетик (scatter), прожектор
SYMS = PAYERS + [WILD, BAG, SPOT]
MIN_CLUSTER = 5
MAX_X100 = 1_000_000                                             # 10 000 ставок
MIN_BET = 100                                                    # как у блэкджека и Diddy Rush, без верхнего предела
BET_CAP = 10**12                                                  # предохранитель: больше — «слишком большая ставка» (как rush.BET_CAP)
RTP = 98
RULES = 1                  # версия правил и чисел: поменяли TUNE / веса / выплаты — RULES + 1 (старые спины считались по старой)
SEED_RE = fair.HEX32       # секреты — 64 hex-символа

# Выплата группы (в сотых ставки) по размеру: 5, 6, 7, 8, 9–10, 11–12, 13+ — до общего множителя TUNE["pay"]
PAY = {
    "t": [20, 30, 40, 60, 100, 300, 1000], "j": [20, 30, 40, 60, 100, 300, 1000],
    "q": [25, 35, 50, 75, 125, 400, 1200], "k": [30, 40, 60, 90, 150, 500, 1500],
    "a": [40, 50, 70, 100, 200, 600, 2000],
    "chain": [50, 70, 100, 140, 300, 1000, 3000], "mic": [60, 80, 120, 160, 400, 1200, 4000],
    "oil": [80, 100, 150, 200, 500, 1500, 5000], "cash": [100, 120, 180, 250, 600, 2000, 6000],
    "shades": [150, 200, 300, 400, 1000, 3000, 10000],
}
# Вес символа на поле (из суммы весов). В бесплатных спинах пакетиков нет, а прожектор — чаще (TUNE["free_spot"]).
WEIGHTS = {"t": 2300, "j": 2100, "q": 1900, "k": 1700, "a": 1500,
           "chain": 900, "mic": 800, "oil": 700, "cash": 600, "shades": 500,
           WILD: 500, BAG: 140, SPOT: 17}

# Что открывает золотая клетка: вес; фишки — суммы в сотых ставки (до множителя chip режима)
REVEAL = [("bronze", 880), ("silver", 60), ("gold", 3), ("pop", 40), ("safe", 17)]
CHIPS = {"bronze": [20, 30, 50, 80, 100, 200], "silver": [300, 500, 800, 1000, 1500],
         "gold": [2500, 5000, 10000, 25000, 50000]}
POPS = [(2, 50), (3, 30), (5, 15), (10, 5)]                      # шампанское: ×N и его вес
MAX_ROUNDS = 10                                                  # сейфы: сколько раз клетки открываются подряд

# Способы играть: цена в ставках (решение Саши: как в меню Le Bandit)
MODES = {"spin": 1, "hunt": 3, "spot": 50, "after": 100, "white": 250}
BONUSES = {"after": 8, "white": 12, "main": 12}                  # сколько бесплатных спинов
# Подобрано симуляцией (slot_tune.py, потом поправлено по большой проверке slot_tune.py big): 98% для каждого способа играть
TUNE = {"pay": 2.307, "chip": {"base": 1.2963, "spot": 9.846, "after": 2.671, "white": 0.8611, "main": 0.8611},
        "hunt_bag": 257, "free_spot": 400}

NEIGH = [[n for n in ((c - 1) * ROWS + r if c else -1, (c + 1) * ROWS + r if c < COLS - 1 else -1,
                      i - 1 if r else -1, i + 1 if r < ROWS - 1 else -1) if n >= 0]
         for i in range(CELLS) for c, r in [divmod(i, ROWS)]]     # клетка i = столбец × 5 + строка (0 — верх)


def bucket(size):
    return 6 if size >= 13 else 5 if size >= 11 else 4 if size >= 9 else size - 5


def pay_x100(sym, size, tune=None):
    t = tune or TUNE
    return int(PAY[sym][bucket(size)] * t["pay"])


class Rng:
    """Поток случайных чисел из двух секретов (как в покере и Diddy Rush): всё в спине берётся отсюда по очереди."""

    def __init__(self, combined):
        self.stream = fair.words(combined)

    def below(self, n):
        return fair.below(self.stream, n)

    def pick(self, items):
        """items: [(что, вес)] → что (с вероятностью вес / сумма)."""
        x = self.below(sum(w for _, w in items))
        for what, w in items:
            if x < w:
                return what
            x -= w
        raise AssertionError("unreachable")


def combined(server_seed, client_seed, ref, mode):
    return fair.H("ndp/slot", server_seed, client_seed, ref, mode)


def clusters(grid):
    """Все выигрышные группы: [(символ, [клетки])]. Wild входит в группу любого символа (и в несколько сразу)."""
    out = []
    for sym in PAYERS:
        if sym not in grid:
            continue
        seen = set()
        for start in range(CELLS):
            if grid[start] != sym or start in seen:
                continue
            group, todo, used_wild = [], [start], set()
            seen.add(start)
            while todo:
                i = todo.pop()
                group.append(i)
                for n in NEIGH[i]:
                    if n in seen or n in used_wild:
                        continue
                    if grid[n] == sym:
                        seen.add(n)
                        todo.append(n)
                    elif grid[n] == WILD:
                        used_wild.add(n)
                        todo.append(n)
            if len(group) >= MIN_CLUSTER:
                out.append((sym, sorted(group)))
    return out


class Game:
    """Один розыгрыш: обычный спин (с бонусом, если выпал) или купленный бонус. Собирает шаги для анимации."""

    def __init__(self, rng, mode, tune=None):
        self.rng, self.mode, self.tune = rng, mode, tune or TUNE
        self.x100 = 0                    # всего выиграно (в сотых ставки), не больше MAX_X100
        self.parts = {"sym": 0, "chip": 0}   # для slot_tune.py: выигрыш символов и фишек отдельно (до потолка)
        self.capped = False

    def add(self, x, part):
        self.parts[part] += x
        if not self.capped:
            self.x100 = min(MAX_X100, self.x100 + x)
            self.capped = self.x100 >= MAX_X100

    def weights(self, free):
        w = dict(WEIGHTS)
        if free:
            w[BAG] = 0
            w[SPOT] = self.tune["free_spot"]
        elif self.mode == "hunt":
            w[BAG] = self.tune["hunt_bag"]
        return [(s, w[s]) for s in SYMS if w[s]]

    def spin(self, chip_key, gold, free=False, force_spot=False):
        """Один спин. gold — золотые клетки, которые уже горят (бонус). Возвращает запись спина."""
        rng, items = self.rng, self.weights(free)
        grid = [rng.pick(items) for _ in range(CELLS)]
        rec = {"grid": list(grid), "tumbles": [], "x100": 0}
        gold = set(gold)
        while not self.capped:
            found = clusters(grid)
            if not found:
                break
            wins, gone = [], set()
            for sym, cells in found:
                x = pay_x100(sym, len(cells), self.tune)
                wins.append([sym, cells, x])
                gone.update(cells)
                self.add(x, "sym")
                rec["x100"] += x
            gold |= gone
            for c in range(COLS):                                   # каскад: остальные падают, сверху новые
                keep = [grid[c * ROWS + r] for r in range(ROWS) if c * ROWS + r not in gone]
                grid[c * ROWS:(c + 1) * ROWS] = [rng.pick(items) for _ in range(ROWS - len(keep))] + keep
            rec["tumbles"].append({"wins": wins, "grid": list(grid)})
        rec["bags"] = grid.count(BAG)
        spot = grid.index(SPOT) if SPOT in grid else None
        if spot is None and force_spot and gold and not self.capped:
            spot = rng.below(CELLS)                                 # прожектор гарантирован: ставим его сами
            grid[spot] = SPOT
            rec["forced"] = spot
        rec["gold"] = sorted(gold)
        rec["reveal"] = []
        if spot is not None and gold and not self.capped:
            rec["reveal"] = self.reveal(sorted(gold), chip_key)
            rec["x100"] += sum(r["x100"] for r in rec["reveal"])
        rec["final"] = list(grid)
        return rec, gold, bool(rec["reveal"])

    def reveal(self, gold, chip_key):
        """Прожектор: золотые клетки открываются. Сейф — ещё один круг для остальных клеток (до MAX_ROUNDS)."""
        rng, scale = self.rng, self.tune["chip"][chip_key]
        rounds, safes, left = [], set(), 1
        while left and len(rounds) < MAX_ROUNDS and not self.capped:
            left -= 1
            items, chips, mult = {}, 0, 0
            for pos in gold:
                if pos in safes:
                    continue
                kind = rng.pick(REVEAL)
                if kind == "pop":
                    m = rng.pick([(m, w) for m, w in POPS])
                    items[pos] = ["pop", m]
                    mult += m
                elif kind == "safe":
                    items[pos] = ["safe", 0]
                    safes.add(pos)
                    left += 1
                else:
                    vals = CHIPS[kind]
                    v = max(1, int(vals[rng.below(len(vals))] * scale))
                    items[pos] = [kind, v]
                    chips += v
            x = chips * (mult or 1)
            self.add(x, "chip")
            rounds.append({"items": items, "x100": x, "mult": mult or 1})
        return rounds

    def bonus(self, kind):
        """Бесплатные спины. After Party: золото ждёт прожектора; White Party и Main Stage: золото остаётся всегда."""
        spins, gold = [], set()
        for _ in range(BONUSES[kind]):
            if self.capped:
                break
            rec, gold, used = self.spin(kind, gold, free=True, force_spot=kind == "main")
            if kind == "after" and used:
                gold = set()
            spins.append(rec)
        return {"kind": kind, "spins": spins, "x100": sum(s["x100"] for s in spins)}

    def play(self):
        out = {"mode": self.mode, "base": None, "bonus": None}
        if self.mode in ("after", "white"):
            out["bonus"] = self.bonus(self.mode)
        else:
            chip = "spot" if self.mode == "spot" else "base"
            rec, _gold, _used = self.spin(chip, set(), force_spot=self.mode == "spot")
            out["base"] = rec
            bags = rec["bags"]
            if bags >= 3 and not self.capped:
                out["bonus"] = self.bonus("main" if bags >= 5 else "white" if bags == 4 else "after")
        out["x100"] = self.x100
        out["capped"] = self.capped
        return out


def play(server_seed, client_seed, ref, mode, tune=None):
    """Весь розыгрыш из двух секретов. Тот же ответ на тех же секретах — всегда."""
    if mode not in MODES:
        raise ValueError(mode)
    return Game(Rng(combined(server_seed, client_seed, ref, mode)), mode, tune).play()


def cost(bet, mode):
    return bet * MODES[mode]


def payout(bet, x100):
    return bet * min(x100, MAX_X100) // 100


def new_seed():
    return secrets.token_bytes(32)


def lock_of(server_seed):
    return fair.H("ndp/slot-lock", server_seed)


def proof(r):
    """Доказательство спина: всё, чтобы пересчитать его заново (python slot.py proof.json)."""
    return {"v": 1, "kind": "slot", "rules": r.get("rules", RULES), "ref": r["ref"], "mode": r["mode"], "bet": r["bet"], "lock": r["lock"],
            "server_seed": r["server_seed"], "client_seed": r["client_seed"], "x100": r["x100"], "payout": r["payout"]}


def check(p):
    """Пересчитать доказательство по правилам этого файла: отпечаток, выигрыш, выплата. Пустой список — честно."""
    bad = []
    if p.get("rules", RULES) != RULES:
        return [f"this spin used rules v{p.get('rules')}, this file has v{RULES}: check it with that version of slot.py"]
    seed = bytes.fromhex(p["server_seed"])
    if lock_of(seed).hex() != p["lock"]:
        bad.append("the server seed does not fit the fingerprint")
    res = play(seed, bytes.fromhex(p["client_seed"]), p["ref"], p["mode"])
    if res["x100"] != p["x100"]:
        bad.append(f"the seeds give {res['x100'] / 100}x, the server said {p['x100'] / 100}x")
    if payout(p["bet"], res["x100"]) != p["payout"]:
        bad.append("the payout does not match")
    return bad


if __name__ == "__main__":            # python slot.py proof.json — проверить свой спин
    import json
    with open(sys.argv[1], encoding="utf-8") as f:
        errors = check(json.load(f))
    print("\n".join(errors) if errors else "OK: the spin matches its seeds and the rules")
    sys.exit(1 if errors else 0)
