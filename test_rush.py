"""Проверки Diddy Rush без денег и сети: множители (RTP 98%), полоса машины из секретов, доказательство.
Деньги и сервер — в test_accounts.py (rush_store, rush_server): там своя временная база.
Запуск: .venv/bin/python test_rush.py   (его же запускает test_engine.py)"""
import os
import random
from fractions import Fraction

import rush
import verify_hand


def check_multipliers():
    """На любой полосе любого режима: шанс дожить × точный множитель = ровно 98%; таблица — вниз до сотых."""
    for mode, (k, n) in rush.MODES.items():
        survive = Fraction(rush.OUT_OF - k, rush.OUT_OF)
        prev = 0
        for i in range(1, n + 1):
            exact = rush.RTP / survive ** i
            assert survive ** i * exact == Fraction(98, 100)
            m = rush.multiplier_x100(mode, i)
            assert m == int(exact * 100) and m / 100 <= exact < (m + 1) / 100, (mode, i, m)
            assert m > prev, "множитель растёт с каждой полосой"
            assert m == verify_hand.rush_multiplier_x100(mode, i), "проверка в verify_hand.py считает так же"
            prev = m
        assert rush.multiplier_x100(mode, 0) == 0 and rush.multiplier_x100(mode, n + 1) == 0
        assert rush.table(mode)[-1] == prev
    # таблица из плана (Саша оставил её как есть): первая и последняя полоса
    want = {"easy": (102, 261), "medium": (111, 1631), "hard": (122, 8500), "diddy": (163, 208428)}
    for mode, (first, last) in want.items():
        t = rush.table(mode)
        assert (t[0], t[-1]) == (first, last), (mode, t[0], t[-1])
    assert rush.payout(1000, "medium", 1) == 1110 and rush.payout(150, "easy", 1) == 153   # 150 × 1.02 = 153
    assert rush.payout(101, "easy", 1) == 103                                              # 103.02 → 103, вниз
    assert rush.payout(10 ** 9, "diddy", 15, max_win=5_000_000) == 5_000_000, "потолок выигрыша"
    print("Diddy Rush: множители, 98% на каждой полосе, вниз до сотых, потолок: OK")


def check_crash_lane():
    """Полоса машины: одинаковые секреты — одинаковый ответ; другой секрет браузера, ref или режим — другой поток;
    независимая проверка (verify_hand.py) считает так же; частоты — как обещано (k из 25 на полосе)."""
    rnd = random.Random(7)
    for _ in range(300):
        s, c = rnd.randbytes(32), rnd.randbytes(32)
        ref, mode = f"rush:{rnd.randrange(1, 10 ** 6)}", rnd.choice(list(rush.MODES))
        lane = rush.crash_lane(s, c, ref, mode)
        assert 1 <= lane <= rush.lanes(mode) + 1
        assert lane == rush.crash_lane(s, c, ref, mode) == verify_hand.rush_car_lane(s, c, ref, mode)
    # частоты: шанс дожить до полосы i ≈ (1 − k/25)^i
    for mode in rush.MODES:
        k, n = rush.MODES[mode]
        runs = 6000
        lanes = [rush.crash_lane(rnd.randbytes(32), rnd.randbytes(32), f"rush:{i}", mode) for i in range(runs)]
        for i in (1, 2, 3):
            got = sum(x > i for x in lanes) / runs
            want = (1 - k / 25) ** i
            assert abs(got - want) < 0.03, (mode, i, got, want)
        # отдача, если всегда забирать после 2 полос: около 98% (случайность — до ±4%)
        bet = 1000
        back = sum(rush.payout(bet, mode, 2) for x in lanes if x > 2) / (bet * runs)
        assert abs(back - 0.98) < 0.04, (mode, back)
    print("Diddy Rush: полоса машины из секретов, проверка verify_hand.py, частоты и отдача ~98%: OK")


def check_proof():
    """Доказательство: честное проходит rush.check и verify_hand.py; подделки (зерно, полоса, выплата) — нет."""
    seed, client = os.urandom(32), os.urandom(32)
    ref, mode = "rush:42", "hard"
    crash = rush.crash_lane(seed, client, ref, mode)
    while crash < 3:                                    # нужен раунд, где можно перебежать 2 полосы
        seed = os.urandom(32)
        crash = rush.crash_lane(seed, client, ref, mode)
    won = {"ref": ref, "mode": mode, "bet": 500, "lock": rush.lock_of(seed).hex(), "server_seed": seed.hex(),
           "client_seed": client.hex(), "crash": crash, "step": 2, "status": "won", "payout": rush.payout(500, mode, 2)}
    p = rush.proof(won)
    assert rush.check(p) == [] and all(ok for _n, ok, _i in verify_hand.verify(p)), verify_hand.verify(p)
    lost = rush.proof({**won, "step": crash, "status": "lost", "payout": 0})
    if crash <= rush.lanes(mode):
        assert rush.check(lost) == [] and all(ok for _n, ok, _i in verify_hand.verify(lost))
    fakes = [{**p, "server_seed": os.urandom(32).hex()}, {**p, "crash": crash + 1}, {**p, "payout": p["payout"] + 1},
             {**p, "step": crash}, {**lost, "step": max(1, crash - 1)}]
    for f in fakes:
        assert rush.check(f), f
        assert not all(ok for _n, ok, _i in verify_hand.verify(f)), f
    print("Diddy Rush: доказательство раунда, подделки ловятся (rush.check и verify_hand.py): OK")


def main():
    check_multipliers()
    check_crash_lane()
    check_proof()
    print("diddy rush ok")


if __name__ == "__main__":
    main()
