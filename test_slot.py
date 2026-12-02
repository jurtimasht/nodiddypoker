"""Проверки Le Diddy без денег и сети: группы, каскады, золотые клетки, прожектор, бонусы, потолок, честность, RTP.
Деньги и сервер — в test_accounts.py (slot_store, slot_server).
Запуск: .venv/bin/python test_slot.py   (его же запускает test_engine.py)"""
import copy
import os
import statistics

import slot

T, J, Q, K, A = slot.LOWS
W, B, S = slot.WILD, slot.BAG, slot.SPOT


def at(col, row):
    return col * slot.ROWS + row


def grid_of(cells, fill=None):
    """Поле, где почти всё разное (без выигрышей), и cells = {клетка: символ} поверх."""
    filler = fill or [T, J, Q, K, A, "chain", "mic", "oil", "cash", "shades"]
    g = [filler[(c * 3 + r * 7) % len(filler)] for c in range(slot.COLS) for r in range(slot.ROWS)]
    assert not slot.clusters(g), "у заготовки не должно быть выигрышей"
    for i, s in cells.items():
        g[i] = s
    return g


class Script(slot.Rng):
    """Случайность по сценарию: pick и below берут ответы из списков по очереди (для точных проверок)."""

    def __init__(self, picks, belows=()):
        self.picks, self.belows = list(picks), list(belows)

    def pick(self, items):
        what = self.picks.pop(0)
        assert what in [w for w, _ in items], (what, items)
        return what

    def below(self, n):
        x = self.belows.pop(0)
        assert 0 <= x < n
        return x


def check_clusters():
    g = grid_of({at(0, 0): "shades", at(0, 1): "shades", at(1, 1): "shades", at(2, 1): "shades"})
    assert not [c for c in slot.clusters(g) if c[0] == "shades"], "4 — не группа"
    g[at(2, 2)] = "shades"
    assert slot.clusters(g) == [("shades", [at(0, 0), at(0, 1), at(1, 1), at(2, 1), at(2, 2)])]
    # wild соединяет две тройки: группа из 7
    no_a = [T, J, Q, K, "chain", "mic", "oil", "cash", "shades"]
    g = grid_of({at(0, 4): A, at(1, 4): A, at(2, 4): A, at(3, 4): W, at(4, 4): A, at(5, 4): A, at(5, 3): A}, fill=no_a)
    assert slot.clusters(g) == [(A, sorted([at(0, 4), at(1, 4), at(2, 4), at(3, 4), at(4, 4), at(5, 4), at(5, 3)]))]
    # один wild — в двух группах разных символов
    g = grid_of({at(2, 2): W, at(1, 2): K, at(0, 2): K, at(2, 1): K, at(2, 0): K,
                 at(3, 2): Q, at(4, 2): Q, at(2, 3): Q, at(2, 4): Q}, fill=[T, J, A, "chain", "mic", "oil", "cash", "shades"])
    got = dict((s, c) for s, c in slot.clusters(g))
    assert at(2, 2) in got[K] and at(2, 2) in got[Q] and len(got[K]) == 5 and len(got[Q]) == 5, got
    # выплаты по размеру: 5, 6, 7, 8, 9–10, 11–12, 13+
    assert [slot.bucket(n) for n in (5, 6, 7, 8, 9, 10, 11, 12, 13, 30)] == [0, 1, 2, 3, 4, 4, 5, 5, 6, 6]
    assert slot.pay_x100("shades", 13) == int(slot.PAY["shades"][6] * slot.TUNE["pay"])
    print("Le Diddy: группы (wild в двух сразу), размеры выплат: OK")


def check_tumble_and_reveal():
    """Каскад: выигрыш исчезает, сверху падают новые; клетки выигрыша золотые; прожектор открывает их."""
    cells = {at(0, 0): "oil", at(0, 1): "oil", at(0, 2): "oil", at(1, 2): "oil", at(2, 2): "oil", at(3, 0): S}
    start = grid_of(cells, fill=[T, J, Q, K, A, "chain", "mic", "cash", "shades"])
    # после выигрыша: столбец 0 получает 3 новых, столбцы 1 и 2 — по одному (без нового выигрыша)
    refill = [J, Q, K, A, T]
    # прожектор открывает 5 клеток: бронза, шампанское ×3, сейф (второй круг), серебро, бронза;
    # второй круг (4 клетки без сейфа): 4 × бронза
    reveal = ["bronze", "pop", 3, "safe", "silver", "bronze"] + ["bronze"] * 4
    tune = copy.deepcopy(slot.TUNE)
    tune["chip"]["base"] = 1.0
    rng = Script(start + refill + reveal, belows=[1, 0, 0] + [0] * 4)
    g = slot.Game(rng, "spin", tune)
    rec, gold, used = g.spin("base", set())
    win = slot.pay_x100("oil", 5, tune)
    assert rec["tumbles"][0]["wins"] == [["oil", sorted(cells.keys() - {at(3, 0)}), win]]
    col0 = rec["tumbles"][0]["grid"][0:5]
    assert col0 == [J, Q, K, start[at(0, 3)], start[at(0, 4)]], col0
    assert rec["tumbles"][0]["grid"][at(1, 0)] == A and rec["tumbles"][0]["grid"][at(1, 1)] == start[at(1, 0)]
    assert rec["gold"] == sorted(cells.keys() - {at(3, 0)}) and used
    r1, r2 = rec["reveal"]
    # круг 1: бронза [1] + серебро [0] + бронза [0], × шампанское 3; круг 2: 4 × бронза [0]
    b0, b1, s0 = slot.CHIPS["bronze"][0], slot.CHIPS["bronze"][1], slot.CHIPS["silver"][0]
    kinds = [r1["items"][p][0] for p in rec["gold"]]
    assert kinds == ["bronze", "pop", "safe", "silver", "bronze"], kinds
    assert r1["x100"] == (b1 + s0 + b0) * 3 and r1["mult"] == 3
    assert r2["x100"] == 4 * b0 and len(r2["items"]) == 4, "второй круг — все клетки, кроме сейфа"
    assert rec["x100"] == win + r1["x100"] + r2["x100"] == g.x100
    assert not rng.picks and not rng.belows, "сценарий использован целиком"
    print("Le Diddy: каскад (падение, новые сверху), золотые клетки, прожектор, шампанское, сейф: OK")


def check_bonuses():
    """After Party: золото ждёт прожектора, после — сброс. White Party: золото только копится. Main Stage: прожектор
    на каждом спине с золотом. Пакетики: 3 / 4 / 5 → нужный бонус; в бонусе пакетиков нет."""
    seen = {"after": 0, "white": 0, "main": 0}
    for i in range(400):
        for kind in ("after", "white", "main"):
            g = slot.Game(slot.Rng(os.urandom(32)), "spin")
            res = g.bonus(kind)
            assert len(res["spins"]) == slot.BONUSES[kind] or g.capped
            prev = set()
            for sp in res["spins"]:
                gold = set(sp["gold"])
                assert prev <= gold, (kind, "золото не пропадает до прожектора")
                assert sp["bags"] == 0 and slot.BAG not in sp["grid"]
                if kind == "main" and gold:
                    assert sp["reveal"], "Main Stage: прожектор на каждом спине"
                if sp["reveal"]:
                    seen[kind] += 1
                prev = set() if kind == "after" and sp["reveal"] else gold
            assert res["x100"] == sum(s["x100"] for s in res["spins"])
    assert all(seen.values()), seen
    hits = {}
    for i in range(3000):
        r = slot.play(os.urandom(32), b"c", f"b:{i}", "hunt")
        if r["bonus"]:
            n = r["base"]["bags"]
            want = "main" if n >= 5 else "white" if n == 4 else "after"
            assert r["bonus"]["kind"] == want
            hits[want] = hits.get(want, 0) + 1
        else:
            assert r["base"]["bags"] < 3
    assert hits.get("after"), hits
    for mode in ("after", "white"):
        r = slot.play(os.urandom(32), b"c", "buy", mode)
        assert r["base"] is None and r["bonus"]["kind"] == mode
    # Spotlight-спины: прожектор на каждом спине, где есть золото
    for i in range(300):
        r = slot.play(os.urandom(32), b"c", f"s:{i}", "spot")
        assert not r["base"]["gold"] or r["base"]["reveal"]
    print(f"Le Diddy: бонусы (золото After / White / Main, пакетики 3/4/5, покупка, Spotlight) {hits}: OK")


def check_cap():
    tune = copy.deepcopy(slot.TUNE)
    tune["chip"] = {k: 10_000.0 for k in tune["chip"]}
    for i in range(200):
        r = slot.play(os.urandom(32), b"c", f"cap:{i}", "spot", tune)
        if r["capped"]:
            assert r["x100"] == slot.MAX_X100 and slot.payout(777, r["x100"]) == 777 * 10_000
            break
    else:
        raise AssertionError("потолок не сработал")
    assert slot.payout(150, 133) == 199 and slot.payout(100, 10 ** 9) == 1_000_000
    print("Le Diddy: потолок 10 000 ставок, выплата вниз до фишки: OK")


def check_fair():
    s, c = os.urandom(32), os.urandom(32)
    a = slot.play(s, c, "slot:1", "spin")
    assert a == slot.play(s, c, "slot:1", "spin"), "те же секреты — тот же спин"
    differ = sum(slot.play(s, os.urandom(32), "slot:1", "spin")["base"]["grid"] != a["base"]["grid"] for _ in range(20))
    assert differ >= 19, "другой секрет браузера — другое поле"
    r = {"ref": "slot:7", "mode": "white", "bet": 300, "lock": slot.lock_of(s).hex(), "server_seed": s.hex(),
         "client_seed": c.hex()}
    res = slot.play(s, c, r["ref"], r["mode"])
    p = slot.proof({**r, "x100": res["x100"], "payout": slot.payout(300, res["x100"])})
    assert slot.check(p) == []
    for bad in ({**p, "server_seed": os.urandom(32).hex()}, {**p, "x100": p["x100"] + 1}, {**p, "payout": p["payout"] + 1},
                {**p, "client_seed": os.urandom(32).hex()}):
        assert slot.check(bad), bad
    print("Le Diddy: тот же спин из тех же секретов, доказательство, подделки ловятся: OK")


def check_rtp(n=40_000):
    """Грубая проверка: обычный спин возвращает около 98% (точно — slot_tune.py check, миллионы спинов)."""
    xs = [slot.play(os.urandom(32), b"rtp", f"r:{i}", "spin")["x100"] / 100 for i in range(n)]
    m, se = statistics.fmean(xs), statistics.pstdev(xs) / n ** 0.5
    assert abs(m - 0.98) < max(0.12, 4 * se), (m, se)
    print(f"Le Diddy: обычный спин возвращает {m * 100:.1f}% ± {2 * se * 100:.1f}% (цель 98%): OK")


def main():
    check_clusters()
    check_tumble_and_reveal()
    check_bonuses()
    check_cap()
    check_fair()
    check_rtp()
    print("le diddy ok")


if __name__ == "__main__":
    main()
