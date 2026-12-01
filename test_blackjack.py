"""Проверки блэкджека: правила, подсчёт рук и выплаты.
Запуск: .venv/bin/python test_blackjack.py   (его же запускает test_engine.py)"""
import json
import random

import blackjack as bj
import fair
import verify_hand


def h(text):
    """'As Kd' -> ['As', 'Kd']"""
    return text.split()


def check_values():
    cases = {
        "As Kd": (21, True), "As 9d": (20, True), "As As": (12, True), "As As 9c": (21, True),
        "As 6d Tc": (17, False), "As 6d": (17, True), "Ts 6d": (16, False), "Ts 6d 9c": (25, False),
        "As As As As": (14, True), "As As As As Ks": (14, False), "5s 5d As": (21, True), "Kh Qh": (20, False),
        "2c 3c 4c 5c 6c": (20, False), "As 5d 5c": (21, True), "As 5d 6c": (12, False),
    }
    for text, want in cases.items():
        assert bj.hand_value(h(text)) == want, (text, bj.hand_value(h(text)), want)
    assert bj.is_blackjack(h("As Kd")) and bj.is_blackjack(h("Td Ac"))
    assert not bj.is_blackjack(h("As Kd"), split=True), "21 после split — не блэкджек"
    assert not bj.is_blackjack(h("As 5d 5c")), "21 из трёх карт — не блэкджек"
    assert bj.busted(h("Ts 6d 9c")) and not bj.busted(h("As As As As Ks"))
    print("блэкджек: подсчёт рук (мягкие и жёсткие): OK")


def check_dealer():
    assert bj.dealer_hits(h("Ts 6d")) and bj.dealer_hits(h("As 5d")) and bj.dealer_hits(h("2s 3d"))
    assert not bj.dealer_hits(h("As 6d")), "мягкие 17 — стоит"
    assert not bj.dealer_hits(h("Ts 7d")) and not bj.dealer_hits(h("As 6d Tc"))
    assert bj.dealer_hits(h("As 5d Tc")), "жёсткие 16 после туза — берёт"
    assert all(bj.dealer_peeks(c) for c in ("As", "Ts", "Js", "Qs", "Ks"))
    assert not any(bj.dealer_peeks(c) for c in ("9s", "2s", "5h"))
    print("блэкджек: крупье стоит на мягких 17, подглядывает при тузе и десятке: OK")


def check_split_double():
    assert bj.can_split(h("8s 8d"), False, 1) and bj.can_split(h("Ks Qd"), False, 1), "K и Q — пара по очкам"
    assert not bj.can_split(h("8s 9d"), False, 1) and not bj.can_split(h("8s 8d 8c"), False, 1)
    assert bj.can_split(h("8s 8d"), False, 3) and not bj.can_split(h("8s 8d"), False, 4), "не больше 4 рук"
    assert bj.can_split(h("As Ad"), False, 1) and not bj.can_split(h("As Ad"), True, 2), "тузы делятся один раз"
    assert bj.can_double(h("5s 6d"), False) and bj.can_double(h("Ts 9d"), False), "double на любых двух"
    assert not bj.can_double(h("5s 2d 4c"), False) and not bj.can_double(h("As 9d"), True)
    assert bj.can_hit(h("Ts 6d"), False) and not bj.can_hit(h("Ts Ad"), False) and not bj.can_hit(h("As 5d"), True)
    print("блэкджек: split до 4 рук, тузы один раз, double на любых двух и после split: OK")


def check_payouts():
    B = 1000
    cases = [
        ("As Kd", "Ts 9d", False, 2500, "blackjack"),          # 3:2
        ("As Kd", "As Qd", False, 1000, "push"),               # оба блэкджека
        ("Ts 9d", "As Qd", False, 0, "lose"),                  # блэкджек крупье
        ("Ts 5d 6c", "As Qd", False, 0, "lose"),               # 21 из трёх против блэкджека
        ("As Kd", "As Qd", True, 0, "lose"),                   # 21 после split против блэкджека крупье
        ("As Kd", "Ts 9d", True, 2000, "win"),                 # 21 после split — просто выигрыш 1:1
        ("Ts 8d", "Ts 7d", False, 2000, "win"),
        ("Ts 7d", "Ts 7d", False, 1000, "push"),
        ("Ts 6d", "Ts 7d", False, 0, "lose"),
        ("Ts 6d", "Ts 6d 8c", False, 2000, "win"),             # крупье перебрал
        ("Ts 6d 9c", "Ts 6d 8c", False, 0, "bust"),            # перебор игрока проигрывает первым
        ("As 6d", "Ts 7d", False, 1000, "push"),               # мягкие 17 против 17 — ничья
    ]
    for me, dealer, split, want, word in cases:
        got = bj.payout(h(me), B, h(dealer), split)
        assert got == want, (me, dealer, split, got, want)
        assert bj.outcome(h(me), B, h(dealer), split) == word, (me, dealer, bj.outcome(h(me), B, h(dealer), split), word)
    assert bj.payout(h("As Kd"), 100, h("Ts 9d")) == 250, "100 × 3:2 — целое"
    assert bj.insurance_payout(500, h("As Kd")) == 1500 and bj.insurance_payout(500, h("As 9d")) == 0
    assert bj.insurance_payout(0, h("As Kd")) == 0
    # каждая ставка кратна 100 — выплаты всегда целые
    for bet in range(100, 100_001, 100):
        assert bj.payout(h("As Kd"), bet, h("9s 9d")) == bet * 5 // 2 and (bet * 5) % 2 == 0
    print("блэкджек: выплаты 3:2, ничьи, перебор, блэкджек крупье, 21 после split, страховка 2:1: OK")


# ================= стол =================
class Bank:
    """Банк в памяти (как база на сервере): минус невозможен, каждое движение — в журнал с ref раунда."""

    def __init__(self, balances):
        self.bal = dict(balances)
        self.moves = []                 # (pid, delta, reason, ref)
        self.rounds = {}                # ref -> open / done / void
        self.results = {}
        self.by_ref = {}                # ref -> сумма движений (чтобы не пересчитывать весь журнал)
        self.done = 0                   # сколько раундов закрыто выплатой

    def available(self, pid):
        return self.bal.get(pid, 0)

    def _apply(self, moves, ref):
        after = {}
        for pid, delta, _ in moves:                     # как в базе: движения одного игрока — по очереди, итог ≥ 0
            after[pid] = after.get(pid, self.bal.get(pid, 0)) + delta
            if after[pid] < 0:
                raise bj.Short(pid)
        for pid, delta, reason in moves:
            self.bal[pid] = self.bal.get(pid, 0) + delta
            self.moves.append((pid, delta, reason, ref))
            self.by_ref[ref] = self.by_ref.get(ref, 0) + delta

    def open_round(self, ref, moves, info):
        assert ref not in self.rounds, "один ref — один раунд"
        assert all(d < 0 and r == "bj_bet" for _, d, r in moves)
        self._apply(moves, ref)
        self.rounds[ref] = "open"

    def charge(self, ref, pid, amount, reason):
        assert self.rounds.get(ref) == "open" and amount > 0 and reason in ("bj_double", "bj_split", "bj_insurance")
        self._apply([(pid, -amount, reason)], ref)

    def close_round(self, ref, moves, result):
        assert self.rounds.get(ref) == "open"
        assert all(d > 0 and r == "bj_win" for _, d, r in moves)
        self._apply(moves, ref)
        self.rounds[ref] = "done"
        self.done += 1

    def void_round(self, ref):
        assert self.rounds.get(ref) == "open"
        back = {}
        for pid, delta, _, r in self.moves:
            if r == ref:
                back[pid] = back.get(pid, 0) - delta
        self._apply([(pid, v, "bj_refund") for pid, v in back.items() if v], ref)
        self.rounds[ref] = "void"

    def shoe_open(self, record):
        self.shoes = getattr(self, "shoes", {}) | {record["id"]: record}

    def shoe_close(self, proof):
        assert proof["id"] in self.shoes and proof["server_seed"] == self.shoes[proof["id"]]["server_seed"]

    def net(self, ref):
        return self.by_ref.get(ref, 0)


FILL = [r + s for r in "23456789TJQKA" for s in "shdc"] * 6


def rigged(t, cards):
    """Положить башмак с известными картами: первая сжигается, дальше — cards по порядку."""
    t.shoe = bj.Shoe(["Xx"] + h(" ".join(cards)) + FILL, 1)


def loud(where, exc):
    """В тестах сбой стола — ошибка теста (иначе стол тихо отменил бы раунд и баг бы спрятался)."""
    raise AssertionError(f"{where}: {exc!r}") from exc


def table(n=1, balance=100_000, cards=None):
    bank = Bank({pid: balance for pid in range(1, n + 1)})
    t = bj.Table("bj1", bank)
    t.on_error = loud
    for pid in range(1, n + 1):
        assert t.sit(pid, f"P{pid}") == (pid - 1, None)
    if cards is not None:
        rigged(t, cards)
    return t, bank


def deal(t, bets, now=0.0):
    """Все ставят — раунд начинается сразу."""
    for pid, amount in bets.items():
        assert t.act(pid, {"type": "bet", "amount": amount}, now) is None
    t.tick(now)


def act(t, pid, kind, now=0.0):
    return t.act(pid, {"type": kind, "n": t.n}, now)


def finish(t, now=100.0):
    """Крупье добирает, итог показан, следующий раунд ставок."""
    for k in range(30):
        if t.phase in ("betting", "idle"):
            return
        t.tick(now + k * 10)
    raise AssertionError(t.phase)


def check_table_basic():
    # один игрок: 19 против 17 у крупье — выигрыш 1:1
    t, bank = table(cards=["Ts", "7d", "9s", "Th"])
    deal(t, {1: 1000})
    v = t.view(1)
    assert t.phase == "turns" and v["dealer"]["cards"] == ["7d", "back"], "закрытая карта крупье не видна"
    assert "Th" not in json.dumps(v), "закрытая карта нигде не проскочила"
    assert v["can"]["stand"] and v["can"]["double"] and not v["can"]["split"]
    assert bank.bal[1] == 99_000, "ставка списана при раздаче"
    assert act(t, 1, "stand") is None
    t.tick(10)
    assert t.phase == "done" and bank.bal[1] == 101_000 and t.history[-1]["seats"][0]["net"] == 1000
    assert t.view(1)["dealer"]["cards"] == ["7d", "Th"]
    # блэкджек 3:2, крупье не добирает (живых рук нет)
    t, bank = table(cards=["As", "9d", "Ks", "7h", "2c"])
    deal(t, {1: 1000})
    assert t.phase == "dealer"
    t.tick(10)
    assert t.phase == "done" and bank.bal[1] == 101_500 and t.dealer == ["9d", "7h"]
    # двое: перебор у первого, второй выигрывает, крупье берёт до 17
    t, bank = table(2, cards=["Ts", "9s", "6d", "6s", "Ts", "Th", "Kc", "2c"])
    deal(t, {1: 500, 2: 300})
    assert t.turn == (0, 0) and act(t, 2, "stand") == "It is not your turn."
    assert act(t, 1, "hit") is None and t.seats[0].hands[0].done, "перебор — рука кончилась"
    assert t.turn == (1, 0) and act(t, 2, "stand") is None
    finish(t)
    assert t.history[-1]["dealer"] == ["6d", "Th", "2c"] and bank.bal == {1: 99_500, 2: 100_300}
    print("стол: ставка списана при раздаче, закрытая карта спрятана, 1:1, 3:2, перебор, крупье до 17: OK")


def check_insurance():
    # туз у крупье: страховка, у крупье блэкджек — страховка 2:1, рука проигрывает: итог 0
    t, bank = table(2, cards=["Ts", "8s", "As", "9s", "8d", "Kh"])
    deal(t, {1: 1000, 2: 1000})
    assert t.phase == "insurance" and t.view(1)["can"]["insurance"]
    assert t.act(1, {"type": "insurance", "value": "yes"}, 0) == "Bad request."
    assert t.act(1, {"type": "insurance", "value": True}, 0) is None and bank.bal[1] == 98_500
    assert t.act(1, {"type": "insurance", "value": True}, 0) == "Insurance is not offered now.", "второй раз не купишь"
    assert t.act(2, {"type": "insurance", "value": False}, 0) is None
    assert t.phase == "done", "все ответили, у крупье блэкджек — раунд кончился сразу"
    assert bank.bal == {1: 100_000, 2: 99_000}
    # туз, блэкджека нет: страховка сгорает, игра идёт; не ответил за 8 с — без страховки
    t, bank = table(2, cards=["Ts", "8s", "As", "9s", "8d", "5h", "3c"])
    deal(t, {1: 1000, 2: 1000})
    assert t.act(1, {"type": "insurance", "value": True}, 0) is None
    t.tick(bj.INSURANCE_TIME + 0.1)
    assert t.phase == "turns" and t.seats[1].insurance == 0
    act(t, 1, "stand", 9)
    act(t, 2, "stand", 9)
    finish(t)
    # крупье A5 добрал 3 = 19: у первого 19 — ничья (страховка 500 сгорела), у второго 16 — проиграл
    assert t.history[-1]["dealer"] == ["As", "5h", "3c"] and bank.bal == {1: 99_500, 2: 99_000}
    # десятка у крупье и блэкджек: страховки нет, раунд кончается сразу; у игрока блэкджек — ничья
    t, bank = table(2, cards=["As", "9s", "Ks", "Ks", "8d", "Ah"])
    deal(t, {1: 1000, 2: 1000})
    assert t.phase == "done" and bank.bal == {1: 100_000, 2: 99_000}
    print("стол: страховка 2:1, peek при тузе и десятке, блэкджек против блэкджека — ничья: OK")


def check_split_double_table():
    # тузы: делятся один раз, по одной карте, дальше ходить нельзя
    t, bank = table(cards=["As", "9d", "Ad", "7h", "Ks", "5c", "Th"])
    deal(t, {1: 1000})
    assert t.view(1)["can"]["split"] and act(t, 1, "split") is None
    s = t.seats[0]
    assert [x.cards for x in s.hands] == [["As", "Ks"], ["Ad", "5c"]] and all(x.done for x in s.hands)
    assert t.phase == "dealer" and bank.bal[1] == 98_000
    finish(t)
    # 21 после split — не блэкджек, 1:1; 16 тоже выигрывает: крупье 9 7 + T = перебор
    assert t.history[-1]["dealer"] == ["9d", "7h", "Th"] and [x["paid"] for x in t.history[-1]["seats"][0]["hands"]] == [2000, 2000]
    assert bank.bal[1] == 102_000, bank.bal
    # восьмёрки: split до 4 рук, double после split, на 5-ю руку — нельзя
    t, bank = table(cards=["8s", "6d", "8d", "Th", "8c", "8h", "3c", "2s", "Ks", "9s", "Ts", "Tc"])
    deal(t, {1: 1000})
    assert act(t, 1, "split") is None            # 8s 8c | 8d 8h
    assert act(t, 1, "split") is None            # 8s 3c | 8c | 8d 8h  -> ещё карта новой руке
    hands = t.seats[0].hands
    assert len(hands) == 3 and hands[0].cards == ["8s", "3c"] and hands[1].cards == ["8c", "2s"]
    assert act(t, 1, "double") is None and hands[0].doubled and hands[0].bet == 2000 and hands[0].cards == ["8s", "3c", "Ks"]
    assert t.turn == (0, 1) and act(t, 1, "stand") is None
    assert t.turn == (0, 2) and hands[2].cards == ["8d", "8h"] and act(t, 1, "split") is None
    assert len(hands) == 4 and not t.view(1)["can"]["split"]
    assert act(t, 1, "split") == "You can't split this hand.", "пятой руки нет"
    while t.phase == "turns":
        assert act(t, 1, "stand") is None
    finish(t)
    assert bank.net("bj1:1") == sum(x.paid for x in hands) - 5000
    print("стол: split тузов один раз по карте, 21 после split = 1:1, до 4 рук, double после split: OK")


def check_money_guards():
    # double без денег — нельзя, стол не меняется; двойной клик — второй отклонён, списано один раз
    t, bank = table(cards=["5s", "9d", "6d", "7h", "Ks", "Th"], balance=1500)
    deal(t, {1: 1000})
    assert not t.view(1)["can"]["double"]
    n = t.n
    assert act(t, 1, "double") == "Not enough balance." and t.n == n and len(t.seats[0].hands[0].cards) == 2
    bank.bal[1] += 500
    assert t.act(1, {"type": "double", "n": n}, 0) is None
    assert t.act(1, {"type": "double", "n": n}, 0) == "It is not your turn.", "двойной клик"
    assert t.act(1, {"type": "hit", "n": n}, 0) == "It is not your turn."
    assert sum(1 for m in bank.moves if m[2] == "bj_double") == 1 and bank.bal[1] == 0
    finish(t)
    # плохие ставки
    t, bank = table()
    for bad in (-100, 0.5, 150, 50, 100_100, 10**12, "100", True, None, float("nan"), [100]):
        assert t.act(1, {"type": "bet", "amount": bad}, 0) is not None, bad
    assert t.phase == "idle" and not bank.moves
    assert t.act(1, {"type": "bet", "amount": 100_000}, 0) is None and t.phase == "betting"
    assert t.act(1, {"type": "bet", "amount": 0}, 0) is None and t.seats[0].bet == 0
    t.tick(bj.BET_TIME + 1)
    assert t.phase == "idle", "никто не поставил — стол ждёт, таймер не крутится"
    assert t.act(9, {"type": "bet", "amount": 100}, 0) == "Take a seat first."
    assert t.act(1, "hit", 0) == "Bad request." and t.act(1, {"type": "fly"}, 0) == "Unknown action."
    # поставил, а к раздаче баланса уже нет (сел за кэш-стол) — раунд без него
    t, bank = table(2, cards=["Ts", "9s", "7d", "8s", "8d", "Th"])
    deal(t, {1: 5000})
    t.act(2, {"type": "bet", "amount": 5000}, 0)
    bank.bal[2] = 100
    t.tick(0)
    assert t.seats[1].hands == [] and bank.bal[2] == 100
    # без баланса сидеть можно, ставить нельзя
    t, bank = table(balance=0)
    assert t.seat_of(1) == 0 and t.act(1, {"type": "bet", "amount": 100}, 0) == "Not enough balance."
    print("стол: double без денег нельзя, двойной клик не списывает дважды, плохие ставки, нехватка к раздаче: OK")


def check_timers_and_seats():
    # ход по таймеру — Stand; ушёл посреди раунда — руки стоят, выплата есть, место свободно после раунда
    t, bank = table(2, cards=["Ts", "9s", "7d", "8s", "8d", "Th"])
    deal(t, {1: 1000, 2: 1000})
    assert t.turn == (0, 0)
    t.tick(bj.TURN_TIME + 0.1)
    assert t.turn == (1, 0) and t.seats[0].hands[0].done
    assert t.leave(2, 16) is None and t.seats[1] is not None and t.seats[1].leaving
    assert t.phase == "dealer"
    finish(t)
    assert t.seats[1] is None and bank.bal == {1: 101_000, 2: 100_000}       # 18 > 17, 17 = 17
    # не ставит много раундов — место не отнимаем (решение Саши); офлайн дольше срока — встаёт
    t, bank = table(2)
    for r in range(5):
        rigged(t, ["Ts", "7d", "9s", "Th"] * 2)
        deal(t, {1: 100}, r * 1000)
        finish(t, r * 1000 + 100)
    assert t.seat_of(2) == 1, "не ставил 5 раундов — сидит"
    t.set_online(2, False, 10_000, grace=90)
    t.tick(10_050)
    assert t.seat_of(2) == 1
    t.set_online(2, True, 10_060)
    t.set_online(2, False, 10_070)
    t.tick(10_100)
    assert t.seat_of(2) == 1, "вернулся — срок сначала"
    t.tick(10_161)
    assert t.seat_of(2) is None
    # офлайн посреди своей руки: доигрывает по таймеру, встаёт после раунда
    t, bank = table(cards=["Ts", "7d", "9s", "Th"])
    deal(t, {1: 1000})
    t.set_online(1, False, 0, grace=15)
    t.tick(15)
    assert t.seats[0].leaving and t.phase == "dealer"
    finish(t)
    assert t.seat_of(1) is None and bank.bal[1] == 101_000
    # сесть: занято, нет такого места, дважды
    t, bank = table(1)
    assert t.sit(2, "P2", seat=0)[1] == "This seat is taken." and t.sit(2, "P2", seat=7)[1] == "No such seat."
    assert t.sit(2, "P2", seat=True)[1] == "No such seat." and t.sit(2, "P2", seat=6) == (6, None)
    print("стол: таймер хода = Stand, ушёл посреди раунда — доиграл и встал, за пропуск ставок не выкидывает, офлайн: OK")


def check_no_limit():
    """Без верхнего предела ставки (Саша: «dont limit the bets»): предел — только баланс. Минимум 100 и шаг 100 остаются
    (3:2 и страховка целые). Double / split / страховка на огромной ставке — тоже только баланс. Стол с max — как раньше."""
    t, bank = table(cards=["5s", "9d", "6d", "7h", "Ks", "Th"], balance=50_000_000)
    assert t.max_bet is None and t.view(1)["max"] is None
    assert t.act(1, {"type": "bet", "amount": 50_000_100}, 0) == "Not enough balance."
    assert t.act(1, {"type": "bet", "amount": 20_000_050}, 0) == "The bet must be a multiple of 100."
    assert t.act(1, {"type": "bet", "amount": 50}, 0) == "The bet starts at 100."
    assert t.act(1, {"type": "bet", "amount": bj.BET_CAP + 100}, 0) == "The bet starts at 100.", "предохранитель"
    deal(t, {1: 20_000_000})
    assert bank.bal[1] == 30_000_000 and t.view(1)["can"]["double"]
    assert act(t, 1, "double") is None and t.seats[0].hands[0].bet == 40_000_000 and bank.bal[1] == 10_000_000
    finish(t)
    assert bank.bal[1] == 50_000_000 + 40_000_000, bank.bal          # 11 + K = 21 против 17 у крупье: 1:1
    t, bank = table(balance=10_000_000)
    t.max_bet = 100_000                                              # стол с пределом из настройки
    assert t.act(1, {"type": "bet", "amount": 100_100}, 0) == "Bet 100 … 100,000."
    assert t.act(1, {"type": "bet", "amount": 100_000}, 0) is None
    print("стол: без верхнего предела — только баланс, double на огромной ставке, минимум и шаг 100, стол с max: OK")


def check_batch_bets():
    """Все мои ставки одним сообщением (Саша: разложить фишки по кругам и ОДИН раз нажать Place bet): всё или ничего."""
    t, bank = table(2, balance=10_000)
    t.sit(1, "P1", seat=2)
    t.sit(1, "P1", seat=4)
    bets = lambda b, who=1: t.act(who, {"type": "bets", "bets": b}, 0)
    assert bets({"0": 3000, "2": 3000, "4": 3000}) is None, "ключи-строки из JSON"
    assert [t.seats[i].bet for i in (0, 2, 4)] == [3000, 3000, 3000] and t.phase == "betting"
    before = [t.seats[i].bet for i in (0, 2, 4)]
    assert bets({0: 5000, 2: 5000}) == "Not enough balance.", "5k + 5k + 3k (место 4) > 10k"
    assert [t.seats[i].bet for i in (0, 2, 4)] == before, "ни одна ставка не поменялась"
    assert bets({0: 5000, 2: 150}) == "The bet must be a multiple of 100." and [t.seats[i].bet for i in (0, 2, 4)] == before
    assert bets({0: 1000, 1: 1000}) == "Choose your seat.", "место 1 — чужое" and t.seats[1].bet == 0
    for bad in (None, [], {}, "x", {"a": 100}, {"0": True}, {"0": 1.5}, {0: 100, 2: -100}, {str(i): 100 for i in range(9)}):
        assert bets(bad) is not None, bad
    assert [t.seats[i].bet for i in (0, 2, 4)] == before
    assert bets({0: 4000, 2: 0, 4: 6000}) is None and [t.seats[i].bet for i in (0, 2, 4)] == [4000, 0, 6000]
    # раздача: списано ровно 10 000 одной записью раунда, баланс 0
    rigged(t, ["Ts", "7d", "9s", "Th", "8s", "7c", "9d"] * 3)
    assert bets({}, 2) == "Bad request." and t.act(2, {"type": "bet", "amount": 100}, 0) is None
    t.tick(bj.BET_TIME + 1)                           # место 2 без ставки — раздача по таймеру ставок
    assert t.phase in ("turns", "dealer", "insurance", "done") and bank.bal[1] == 0, (t.phase, bank.bal)
    assert sum(1 for m in bank.moves if m[0] == 1 and m[2] == "bj_bet") == 2
    print("стол: все ставки одним сообщением — всё или ничего, баланс на сумму, чужое место и мусор — отказ: OK")


def check_multi_seat():
    """Один игрок — до MAX_SEATS мест: у каждого места своя ставка, рука, страховка и ход; все ставки — из одного
    баланса (в минус нельзя); пропуск ставки на одном месте его не отнимает."""
    t, bank = table(2, balance=250_000)
    assert t.sit(1, "P1", seat=2) == (2, None) and t.sit(1, "P1", seat=4) == (4, None)
    assert t.sit(1, "P1")[1] == f"You can take at most {bj.MAX_SEATS} seats."
    assert t.seats_of(1) == [0, 2, 4] and t.view(1)["mine"] == [0, 2, 4] and not t.view(1)["can"]["sit"]
    assert t.act(1, {"type": "bet", "amount": 100}, 0) == "Choose your seat.", "мест несколько — какое?"
    assert t.act(1, {"type": "bet", "amount": 100, "seat": 1}, 0) == "Choose your seat.", "чужое место"
    assert t.act(1, {"type": "bet", "amount": 100_000, "seat": 0}, 0) is None
    assert t.act(1, {"type": "bet", "amount": 100_000, "seat": 2}, 0) is None
    assert t.act(1, {"type": "bet", "amount": 100_000, "seat": 4}, 0) == "Not enough balance.", "250k на три ставки по 100k"
    assert t.act(1, {"type": "bet", "amount": 50_000, "seat": 4}, 0) is None
    # раздача: P1 на 0, P2 на 1, P1 на 2 и 4. Туз у крупье — страховка на каждом месте отдельно
    rigged(t, ["Ts", "9s", "8s", "7s", "As",      # первые карты: места 0, 1, 2, 4, крупье
               "8d", "Td", "8h", "4d", "5c",      # вторые карты; закрытая у крупье 5
               "Kc", "Qc", "3h", "Jc", "2c", "9h", "9d"])
    deal(t, {2: 1000})
    assert t.phase == "insurance" and bank.bal[1] == 0, "списаны все три ставки P1 одной записью"
    assert t.view(1)["can"]["insurance"] == [], "денег на страховку нет"
    assert t.act(1, {"type": "insurance", "value": False, "seat": 0}, 0) is None
    assert t.act(1, {"type": "insurance", "value": False}, 0) == "Choose your seat."
    for seat in (2, 4):
        assert t.act(1, {"type": "insurance", "value": False, "seat": seat}, 0) is None
    assert t.act(2, {"type": "insurance", "value": False}, 0) is None
    assert t.phase == "turns" and t.turn == (0, 0)
    assert act(t, 2, "hit") == "It is not your turn."
    assert act(t, 1, "stand") is None and t.turn == (1, 0)
    assert act(t, 1, "stand") == "It is not your turn.", "место 1 — не моё"
    assert act(t, 2, "stand") is None and t.turn == (2, 0)
    assert t.view(1)["can"]["stand"] and not t.view(1)["can"]["double"], "баланс 0 — double нельзя"
    bank.bal[1] += 100_000
    assert act(t, 1, "split") is None and len(t.seats[2].hands) == 2       # 8 8 на месте 2
    assert bank.bal[1] == 0
    assert act(t, 1, "double") == "Not enough balance."
    while t.turn and t.turn[0] == 2:
        assert act(t, 1, "stand") is None
    assert t.turn == (4, 0)
    t.tick(bj.TURN_TIME + 1)                        # место 4 — по таймеру Stand
    finish(t)
    res = t.history[-1]
    assert [st["seat"] for st in res["seats"]] == [0, 1, 2, 4] and bank.net("bj1:1") == sum(st["net"] for st in res["seats"])
    assert all(v >= 0 for v in bank.bal.values())
    # пропуск ставки на одном месте место не отнимает; встать с одного места; со всех
    rigged(t, ["Ts", "7d", "9s", "Th"] * 3)
    bank.bal[1] += 1000
    assert t.act(1, {"type": "bet", "amount": 100, "seat": 2}, 200) is None
    t.tick(200 + bj.BET_TIME + 1)
    finish(t, 300)
    assert t.seats_of(1) == [0, 2, 4]
    assert t.leave(1, 400, seat=1) == "You are not at this seat." and t.leave(1, 400, seat=2) is None
    assert t.seats_of(1) == [0, 4] and t.leave(1, 400) is None and t.seats_of(1) == []
    # обмен секретами башмака: один секрет от игрока, сколько бы мест он ни занял
    t, bank = table(1)
    t.sit(1, "P1", seat=3)
    t.act(1, {"type": "bet", "amount": 100, "seat": 0}, 0)
    t.act(1, {"type": "bet", "amount": 100, "seat": 3}, 0)
    t.tick(0)
    assert t.phase == "shuffle" and list(t.shuffle.people) == [0]
    print(f"стол: один игрок — до {bj.MAX_SEATS} мест, у каждого своя ставка, страховка и ход, общий баланс без минуса: OK")


def check_faults():
    """Сбой посреди раунда (база упала, кончились карты, ошибка в коде): раунд отменён с возвратом, стол работает
    дальше; не удалась даже отмена — стол на паузе, ничего не делает и не падает каждый такт."""
    errors = []
    t, bank = table(2, cards=["Ts", "9s", "7d", "8s", "8d", "Th"])
    t.on_error = lambda where, exc: errors.append((where, type(exc).__name__))
    deal(t, {1: 1000, 2: 1000})
    real = bank.close_round

    def broken(*a):
        raise RuntimeError("database is locked")
    bank.close_round = broken
    act(t, 1, "stand")
    act(t, 2, "stand")
    for k in range(5):
        t.tick(10 + k)
    assert bank.rounds["bj1:1"] == "void" and bank.bal == {1: 100_000, 2: 100_000}, "сбой выплаты — ставки вернулись"
    assert t.phase == "betting" and not t.paused and errors == [("blackjack bj1 tick", "RuntimeError")]
    bank.close_round = real
    rigged(t, ["Ts", "7d", "9s", "Th"])
    deal(t, {1: 100}, 100)
    finish(t, 200)
    assert bank.rounds["bj1:2"] == "done", "после сбоя стол играет дальше"
    # кончились карты на hit — раунд отменён, деньги вернулись
    t, bank = table(cards=[])
    t.shoe = bj.Shoe(["Xx", "Ts", "6d", "6s", "Th"], 1)
    deal(t, {1: 1000})
    assert t.phase == "turns"
    assert act(t, 1, "hit") == "Something went wrong — the round was cancelled and bets returned."
    assert bank.rounds["bj1:1"] == "void" and bank.bal[1] == 100_000 and t.shoe is None
    # ошибка в коде посреди хода (здесь — у банка на double) — то же самое
    t, bank = table(cards=["5s", "9d", "6d", "7h", "Ks", "Th"])
    errors.clear()
    t.on_error = lambda where, exc: errors.append(where)
    deal(t, {1: 1000})
    bank.charge = lambda *a: (_ for _ in ()).throw(KeyError("boom"))
    assert act(t, 1, "double").startswith("Something went wrong") and bank.rounds["bj1:1"] == "void" and errors == ["blackjack bj1 act"]
    # не удалась и отмена — стол на паузе: тики ничего не делают, действия — понятный отказ
    t, bank = table(cards=["Ts", "9s", "7d", "8s", "8d", "Th"])
    errors.clear()
    t.on_error = lambda where, exc: errors.append(where)
    deal(t, {1: 1000})
    bank.close_round = broken
    bank.void_round = broken
    act(t, 1, "stand")
    for k in range(20):
        t.tick(10 + k)
    assert t.paused and t.phase == "paused" and errors == ["blackjack bj1 tick", "blackjack bj1 void"], errors
    assert t.act(1, {"type": "bet", "amount": 100}, 50) == "The table is stopped. Try again later."
    assert bank.rounds["bj1:1"] == "open" and bank.bal[1] == 99_000, "деньги — у раунда open: вернёт bj_recover при запуске"
    # номер места — только int (1.0 == 1 в Python)
    t, bank = table(2)
    t.sit(1, "P1", seat=4)
    for bad in (1.0, 0.0, 4.0, "4", True, None, -1, 99, [4]):
        assert t.act(1, {"type": "bet", "amount": 100, "seat": bad}, 0) == "Choose your seat.", bad
    for bad in (1.0, 0.0, 4.0, "4", True, -1, 99):
        assert t.leave(1, 0, seat=bad) == "You are not at this seat.", bad
    assert t.seats_of(1) == [0, 4]
    print("стол: сбой выплаты / хода / нехватка карт — раунд отменён с возвратом, стол играет дальше; "
          "не удалась отмена — пауза; место — только целое число: OK")


def check_void():
    """Сбой посреди раунда: всё, что списано с этим ref, вернулось ровно один раз."""
    t, bank = table(2, cards=["8s", "6d", "As", "8c", "Th", "5h", "3c", "2s", "Ks"])
    deal(t, {1: 1000, 2: 2000})
    t.act(1, {"type": "insurance", "value": True}, 0)
    t.act(2, {"type": "insurance", "value": False}, 0)
    assert act(t, 1, "split") is None and act(t, 1, "double") is None
    assert bank.bal[1] == 100_000 - 1000 - 500 - 1000 - 1000
    t.void("test")
    assert bank.bal == {1: 100_000, 2: 100_000} and bank.rounds["bj1:1"] == "void" and bank.net("bj1:1") == 0
    assert t.history[-1]["void"] == "test" and t.shoe is None
    t.void("again")
    assert bank.bal == {1: 100_000, 2: 100_000}, "второй раз ничего не возвращает"
    print("стол: сбой посреди раунда — ставки, double, split, страховка вернулись один раз: OK")


def check_shuffle():
    """Первый раунд: обмен секретами башмака; кто не раскрыл обещанный — перемешка заново без него."""
    t, bank = table(2)
    t.rand = lambda n, c=[0]: (c.__setitem__(0, c[0] + 1), bytes([c[0] % 256]) * n)[1]
    deal(t, {1: 1000, 2: 1000})
    assert t.phase == "shuffle" and t.shuffle.phase == "commit"
    note = t.shuffle.note()
    seed = fair.H("ndp/phrase", "x", b"1" * 32)
    tok = t.seats[0].token
    assert t.shuffle.commit(0, tok, fair.seed_hash(bytes.fromhex(note["id"]), bytes.fromhex(note["root"]), 0, seed).hex())
    t.tick(fair.COMMIT_TIME + 0.1)                 # второй (онлайн) молчал — секрет за него делает сервер
    assert t.shuffle.phase == "reveal"
    t.tick(fair.COMMIT_TIME + fair.REVEAL_TIME + 0.2)   # первый не раскрыл — заново, без него
    assert t.phase == "shuffle" and t.aborted and t.shuffle.waiting == {1}
    t.tick(10)
    t.tick(20)
    assert t.phase in ("turns", "insurance", "dealer", "done") and t.shoe.no == 1 and t.shoe.aborted
    assert bank.bal[1] < 100_000
    print("стол: башмак после обмена секретами, отказ раскрыть — перемешка заново: OK")


# ---------- фазз: тысячи раундов с ботами, деньги сходятся ----------
def ref_total(cards):
    """Подсчёт руки, написанный заново (не blackjack.hand_value): туз = 1, плюс 10, если влезает."""
    pts = {"A": 1, "T": 10, "J": 10, "Q": 10, "K": 10}
    total = sum(pts.get(c[0]) or int(c[0]) for c in cards)
    if any(c[0] == "A" for c in cards) and total + 10 <= 21:
        total += 10
    return total


def ref_paid(hand, dealer):
    me, dl = ref_total(hand["cards"]), ref_total(dealer)
    me_bj = len(hand["cards"]) == 2 and me == 21 and not hand["split"]
    dl_bj = len(dealer) == 2 and dl == 21
    bet = hand["bet"]
    if me > 21:
        return 0
    if me_bj:
        return bet if dl_bj else bet * 5 // 2
    if dl_bj:
        return 0
    if dl > 21 or me > dl:
        return 2 * bet
    return bet if me == dl else 0


def check_round(t, bank, res, shoes):
    """Один сыгранный раунд, пересчитанный заново: выплаты, ход крупье, карты из башмака."""
    dealer = res["dealer"]
    live = any(ref_total(hd["cards"]) <= 21 and not (len(hd["cards"]) == 2 and ref_total(hd["cards"]) == 21 and not hd["split"])
               for st in res["seats"] for hd in st["hands"])
    dl_bj = len(dealer) == 2 and ref_total(dealer) == 21
    if len(dealer) > 2:
        assert live and not dl_bj and all(ref_total(dealer[:k]) < 17 for k in range(2, len(dealer))), dealer
    if live and not dl_bj:
        assert ref_total(dealer) >= 17, dealer
    total = 0
    for st in res["seats"]:
        paid = sum(ref_paid(hd, dealer) for hd in st["hands"])
        assert [ref_paid(hd, dealer) for hd in st["hands"]] == [hd["paid"] for hd in st["hands"]], (st, dealer)
        if st["insurance"]:
            assert dealer[0][0] == "A"
            paid += 3 * st["insurance"] if dl_bj else 0
        charged = sum(hd["bet"] for hd in st["hands"]) + st["insurance"]
        assert st["charged"] == charged and st["paid"] == paid and st["net"] == paid - charged, st
        assert all(len(hd["cards"]) >= 2 for hd in st["hands"]) and len(st["hands"]) <= bj.MAX_HANDS
        total += paid - charged
    assert bank.net(res["ref"]) == total, (bank.net(res["ref"]), total)
    cards = shoes[res["shoe_id"]]
    pos = [p for p, _ in res["cards"]]
    assert pos == list(range(pos[0], pos[0] + len(pos))), "карты подряд из башмака"
    assert all(cards[p] == c for p, c in res["cards"])
    return total


def check_fuzz(rounds=20_000, seed=7):
    """Боты играют rounds раундов: случайные ставки, ходы, мусор, таймауты, нехватка денег, вход/выход, офлайн, сбои.
    После каждого раунда деньги пересчитаны заново; ни одного баланса меньше 0; итог = начальные + результат раундов."""
    rnd = random.Random(seed)
    counter = [0]

    def rand(n):
        counter[0] += 1
        return fair.H("fuzz", seed, counter[0])[:n]
    pids = list(range(1, 11))
    start = {pid: rnd.choice([0, 300, 5_000, 100_000, 1_000_000]) for pid in pids}
    bank = Bank(start)
    t = bj.Table("bj1", bank, rand=rand)
    t.on_error = loud
    shoes, seen, voided, checked_proofs = {}, set(), 0, 0
    now, net_sum, collected = 0.0, 0, 0
    multi_seen, multi_rounds = False, 0
    junk = [{"type": "bet", "amount": -100}, {"type": "bet", "amount": 150}, {"type": "hit", "n": -1}, {"type": "split", "n": "x"},
            {"type": "insurance", "value": 1}, {"type": "stand"}, {"type": "double", "n": True}, {"type": "zz"}, {"type": "bet", "amount": 10**15}]
    steps = 0
    while bank.done < rounds:
        steps += 1
        assert steps < rounds * 400, "стол встал"
        now += rnd.choice([0.05, 0.3, 1.0, 3.0]) if rnd.random() < 0.9 else rnd.choice([8.0, 16.0])
        # садятся и встают
        if rnd.random() < 0.02:
            pid = rnd.choice(pids)
            mine = t.seats_of(pid)
            if not mine or (len(mine) < bj.MAX_SEATS and rnd.random() < 0.6):     # ещё одно место
                t.sit(pid, f"B{pid}", seat=rnd.choice([None, rnd.randrange(7)]))
            else:
                t.leave(pid, now, seat=rnd.choice([None] + mine))
            multi_seen |= len(t.seats_of(pid)) > 1
        if rnd.random() < 0.01:
            pid = rnd.choice(pids)
            t.set_online(pid, rnd.random() < 0.5, now, grace=rnd.choice([15, 90]))
        if rnd.random() < 0.003:
            bank.bal[rnd.choice(pids)] += 50_000          # Collect
            collected += 50_000
        seated = [(i, s.pid) for i, s in enumerate(t.seats) if s is not None]      # каждое место — отдельно
        for seat, pid in seated:
            r = rnd.random()
            if r < 0.03:
                t.act(pid, rnd.choice(junk), now)
            elif t.phase in ("idle", "betting", "done") and r < 0.5:
                amount = rnd.choice([100, 200, 1000, 5000, 25_000, 100_000, rnd.randrange(1, 1001) * 100,
                                     500_000, 1_000_000, (bank.bal.get(pid, 0) // 100) * 100])     # и «Max» — весь баланс
                if rnd.random() < 0.3:                       # пачкой на все мои места (как Place bet в браузере)
                    t.act(pid, {"type": "bets", "bets": {str(j): rnd.choice([0, 100, 1000, amount]) for j in t.seats_of(pid)}}, now)
                else:
                    t.act(pid, {"type": "bet", "amount": amount, "seat": seat}, now)
            elif t.phase == "insurance" and r < 0.6:
                t.act(pid, {"type": "insurance", "value": rnd.random() < 0.3, "seat": seat}, now)
            elif t.phase == "turns" and t.turn and t.seats[t.turn[0]] and t.seats[t.turn[0]].pid == pid and r < 0.8:
                kind = rnd.choice(["hit", "stand", "double", "split", "hit", "stand"])
                n = t.n if rnd.random() < 0.95 else t.n - 1
                t.act(pid, {"type": kind, "n": n}, now)
        if t.phase == "shuffle" and t.shuffle is not None:
            # браузеры: кто-то присылает секрет, кто-то нет
            s = t.shuffle
            note = s.note()
            for seat in list(s.waiting):
                if s.phase == "commit" and seat not in s.hashes and rnd.random() < 0.5:
                    seed_b = rand(32)
                    s.commit(seat, s.people[seat]["token"], fair.seed_hash(bytes.fromhex(note["id"]), s.root, seat, seed_b).hex())
                    s.fuzz = getattr(s, "fuzz", {}) | {seat: seed_b}
                elif s.phase == "reveal" and seat in getattr(s, "fuzz", {}) and rnd.random() < 0.97:
                    s.reveal(seat, s.people[seat]["token"], s.fuzz[seat].hex())
        if t.busy() and rnd.random() < 0.0005:
            t.void("crash")
            voided += 1
        t.tick(now)
        if t.shoe is not None and t.shoe.shuffle is not None:
            shoes.setdefault(t.shoe.shuffle.id.hex(), t.shoe.cards)
        for res in t.history:
            if res["ref"] in seen:
                continue
            seen.add(res["ref"])
            if "void" in res:
                assert bank.rounds[res["ref"]] == "void" and bank.net(res["ref"]) == 0
                continue
            net_sum += check_round(t, bank, res, shoes)
            pids_in = [st["pid"] for st in res["seats"]]
            multi_rounds += len(pids_in) != len(set(pids_in))         # раунд, где у кого-то несколько рук-мест
        assert all(v >= 0 for v in bank.bal.values())
        if t.proofs and checked_proofs < 3 and len(t.proofs) > checked_proofs:
            proof = list(t.proofs.values())[checked_proofs]
            res = verify_hand.verify(proof)
            assert not any(ok is False for _, ok, _ in res), res
            checked_proofs += 1
    open_now = bank.net(t.ref) if t.ref else 0          # раунд, который ещё идёт: ставки списаны, выплат нет
    assert sum(bank.bal.values()) == sum(start.values()) + collected + net_sum + open_now
    assert all(st != "open" for ref, st in bank.rounds.items() if ref != t.ref)
    assert multi_seen and multi_rounds > rounds // 20, (multi_seen, multi_rounds)
    kinds = {r for _, _, r, _ in bank.moves}
    assert {"bj_bet", "bj_win", "bj_double", "bj_split", "bj_insurance", "bj_refund"} <= kinds, kinds
    print(f"фазз: {rounds} раундов ботами ({voided} сбоев, {t.shoe_no} башмаков, {multi_rounds} — с несколькими местами "
          f"у одного игрока), деньги сходятся, баланс ≥ 0, "
          f"доказательства башмаков сходятся: OK")


def main():
    anim, bj.CARD_ANIM = bj.CARD_ANIM, 0          # точные тесты таймеров — без запаса на анимацию раздачи
    try:
        run_all()
    finally:
        bj.CARD_ANIM = anim
    check_anim_grace()
    print("блэкджек ok")


def check_anim_grace():
    """Запас на анимацию: таймер хода и страховки стартует после того, как карты «долетели» (0.3 с на карту)."""
    t, bank = table(2, cards=["Ts", "9s", "7d", "8s", "8d", "Th", "2c"])
    deal(t, {1: 1000, 2: 1000}, 100)
    assert t.phase == "turns" and abs(t.deadline - (100 + 6 * bj.CARD_ANIM + bj.TURN_TIME)) < 1e-6, t.deadline
    assert act(t, 1, "hit", 105) is None
    t2, _ = table(2, cards=["Ts", "9s", "As", "8s", "8d", "Th"])
    deal(t2, {1: 1000, 2: 1000}, 200)
    assert t2.phase == "insurance" and abs(t2.deadline - (200 + 6 * bj.CARD_ANIM + bj.INSURANCE_TIME)) < 1e-6
    print("стол: таймеры хода и страховки — после полёта карт (сервер ничего не ждёт, только сдвигает срок): OK")


def run_all():
    check_values()
    check_dealer()
    check_split_double()
    check_payouts()
    check_table_basic()
    check_insurance()
    check_split_double_table()
    check_money_guards()
    check_timers_and_seats()
    check_no_limit()
    check_batch_bets()
    check_multi_seat()
    check_faults()
    check_void()
    check_shuffle()
    check_fuzz()


if __name__ == "__main__":
    main()
