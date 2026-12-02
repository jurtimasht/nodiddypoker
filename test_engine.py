"""Проверки правил покера. Запуск: /opt/poker/.venv/bin/python test_engine.py"""
import json
import random
import shutil
import sys
import tempfile
import time

import engine

# Тестам нужна временная папка (база для test_accounts). Диск почти полон — честно падаем сразу, а не посреди прогона
_free = shutil.disk_usage(tempfile.gettempdir()).free
if _free < 100 * 2 ** 20:
    sys.exit(f"STOP: only {_free // 2 ** 20} MB free in {tempfile.gettempdir()} — tests need space for temporary databases.")

REAL_DECK = engine.new_deck
engine.TIMEBANK_PRE = engine.TIMEBANK_POST = 0   # тайм-чипы проверяем отдельно
engine.STREET_PAUSE = 0     # в большинстве проверок улицы выходят сразу; паузу проверяем отдельно
from engine import Table, best_hand, eval5, hand_name


def strength(text):
    return eval5(text.split())


def check_hands():
    order = [
        "As Kd 9c 7h 3s",   # старшая карта
        "2s 2d 9c 7h 3s",   # пара
        "2s 2d 9c 9h 3s",   # две пары
        "2s 2d 2c 9h 3s",   # сет
        "As 2d 3c 4h 5s",   # стрит-колесо
        "6s 2d 3c 4h 5s",   # стрит до 6
        "Ts Jd Qc Kh As",   # стрит до туза
        "2s 7s 9s Js Ks",   # флеш
        "2s 2d 2c 9h 9s",   # фулл-хаус
        "2s 2d 2c 2h 9s",   # каре
        "As 2s 3s 4s 5s",   # стрит-флеш (колесо)
        "Ts Js Qs Ks As",   # роял
    ]
    values = [strength(h) for h in order]
    assert values == sorted(values) and len(set(values)) == len(values), values
    assert strength("Ks Kd 5c 4h 3s") > strength("Qs Qd Ac Kh Js")            # пара K > пара Q
    assert strength("Ks Kd Ac 4h 3s") > strength("Ks Kh Qc Jh Ts")            # кикер
    assert strength("Ks Kd 5c 5h 3s") > strength("Qs Qd Jc Jh As")            # старшая пара решает
    assert strength("As Ad 2c 2h 3s") == strength("Ah Ac 2d 2s 3h")           # делёжка
    assert hand_name(best_hand("Ts Js Qs Ks As 2d 3c".split())) == "Royal flush"
    assert hand_name(best_hand("Ah Kh 2s 2d 2c 9h 9s".split())) == "Full house"
    assert hand_name(best_hand("Ah 2h 3s 4d 5c 9h Js".split())) == "Straight"
    print("комбинации: OK")


def table_with(n, stacks=None, game="nlhe", bomb_bb=0, double_board=False):
    t = Table("test", small_blind=5, big_blind=10, min_buyin=10, max_buyin=100_000, game=game, bomb_bb=bomb_bb,
              double_board=double_board)
    for i in range(n):
        p, err = t.add_player(f"tok{i}", f"P{i}", 1000)
        assert not err
        p.connections = 1
        p.table_conns = 1
        if stacks:
            p.stack = stacks[i]
    return t


def fixed_deck(cards):
    """Колода, из которой карты выходят в указанном порядке."""
    deck = cards.split()
    engine.new_deck = lambda: list(reversed(deck))


def finish_runout(t):
    """Олл-ин: улицы выходят по таймеру. В тестах не ждём — «перематываем» время."""
    steps = []
    while t.running and t.runout:
        t.next_street_at = 0
        assert t.tick()
        steps.append(len(t.board))
    return steps


def total_chips(t):
    return sum(p.stack for p in t.players()) + t.pot()


def check_heads_up():
    t = table_with(2)
    fixed_deck("As 2c Ad 3c  9h  Ks Qs Js  8h  Th  7h  4d")  # P0: AA, P1: 23; борд K Q J T 4 -> у P0 стрит до туза
    assert t.start_hand()
    p0, p1 = t.seats[0], t.seats[1]
    # Один на один: дилер (P0) ставит малый блайнд и ходит первым до флопа
    assert t.dealer == 0 and p0.bet == 5 and p1.bet == 10 and t.actor == 0
    assert t.act(p1, "call") == "It is not your turn."
    assert t.act(p0, "call") is None
    assert t.actor == 1 and t.options(p1)["check"]                # большой блайнд может чек
    assert t.act(p1, "check") is None
    assert t.street == "flop" and len(t.board) == 3 and t.actor == 1   # после флопа первым ходит не-дилер
    assert t.act(p1, "raise", 5) is not None                       # меньше большого блайнда нельзя
    assert t.act(p1, "raise", 20) is None and t.current_bet == 20
    assert t.act(p0, "raise", 30) is not None                      # мин. рейз до 40
    assert t.act(p0, "raise", 40) is None
    assert t.act(p1, "call") is None and t.street == "turn"
    assert t.act(p1, "check") is None and t.act(p0, "check") is None and t.street == "river"
    assert t.act(p1, "check") is None and t.act(p0, "check") is None
    assert not t.running and t.result
    assert p0.stack == 1050 and p1.stack == 950, (p0.stack, p1.stack, t.result)
    print("один на один:", t.result["text"])


def check_blind_seats():
    """Состояние стола говорит, кто на SB и BB (значки у карт): heads-up, 7 мест, пустое место между блайндами, бомб-пот."""
    engine.new_deck = REAL_DECK             # прошлые проверки подменяют колоду
    def table(n, seats=7, bomb=0, empty=()):
        t = Table("b", small_blind=5, big_blind=10, min_buyin=10, max_buyin=100_000, seats=seats, bomb_bb=bomb)
        for i in range(n):
            p, err = t.add_player(f"tok{i}", f"P{i}", 1000)
            assert not err
            p.connections = 1
        for i in empty:
            t.leave(t.seats[i])
        return t
    def finish(t):
        while t.running:
            assert t.act(t.seats[t.actor], "fold") is None
    # heads-up: дилер сам на SB
    t = table(2, seats=2)
    assert t.view(None)["blinds"] is None, "до первой раздачи значков нет"
    for _ in range(3):
        assert t.start_hand()
        b = t.view(None)["blinds"]
        assert b == {"sb": t.dealer, "bb": 1 - t.dealer}, b
        assert t.seats[b["sb"]].bet == 5 and t.seats[b["bb"]].bet == 10
        finish(t)
        assert t.view(None)["blinds"] == b, "после раздачи значки стоят до следующей"
    # 7 мест, все сидят: SB и BB — следующие за дилером, ставки совпадают
    t = table(7)
    for _ in range(8):
        assert t.start_hand()
        b = t.view(t.seats[0])["blinds"]
        assert b["sb"] == (t.dealer + 1) % 7 and b["bb"] == (t.dealer + 2) % 7, (t.dealer, b)
        assert t.seats[b["sb"]].bet == 5 and t.seats[b["bb"]].bet == 10
        finish(t)
    # пустое место между блайндами: SB на 2, место 3 пустое, BB на 4
    t = table(7, empty=(3,))
    t.dealer = 0
    assert t.start_hand() and t.dealer == 1
    assert t.view(None)["blinds"] == {"sb": 2, "bb": 4}
    finish(t)
    # игрок с BB ушёл, на его место сел другой — значок к новичку не переезжает
    t.leave(t.seats[4])
    p, err = t.add_player("tokN", "New", 1000)
    assert not err and p.seat in (3, 4)
    p.connections = 1
    assert t.view(None)["blinds"] == {"sb": 2}
    # бомб-пот: блайндов нет — и значков нет
    t = table(4, bomb=5)
    assert t.start_hand() and t.view(None)["blinds"] is None
    print("значки SB/BB: heads-up, 7 мест, пустое место между блайндами, бомб-пот — OK")


def check_heads_up_table():
    """Стол heads-up (2 места): третий не сядет; дилер = малый блайнд; кнопка переходит по кругу."""
    t = Table("hu", small_blind=5, big_blind=10, min_buyin=10, max_buyin=100_000, seats=2)
    assert len(t.seats) == 2
    for i in range(2):
        p, err = t.add_player(f"tok{i}", f"P{i}", 1000)
        assert not err
        p.connections = p.table_conns = 1
    p, err = t.add_player("tok2", "P2", 1000)
    assert p is None and "2 seats" in err, err
    total = sum(p.stack for p in t.players())
    dealers = []
    for _ in range(6):
        assert t.start_hand()
        d = t.seats[t.dealer]
        other = t.seats[1 - t.dealer]
        assert d.bet == 5 and other.bet == 10 and t.actor == d.seat, "дилер ставит малый блайнд и ходит первым"
        dealers.append(t.dealer)
        assert t.act(d, "fold") is None and not t.running
        assert sum(p.stack for p in t.players()) == total
    assert dealers == [0, 1, 0, 1, 0, 1], dealers
    assert len(Table("x", seats=9).seats) == 7 and len(Table("y", seats=1).seats) == 2   # больше 7 / меньше 2 нельзя
    print("стол heads-up: 2 места, дилер = малый блайнд")


def play_out(t, choose):
    """Доиграть раздачу: choose(p, options) -> (действие, сумма). Паузы и олл-ин «перематываем»."""
    steps = 0
    while t.running:
        steps += 1
        assert steps < 200, "раздача не заканчивается"
        if t.street_end_at is not None:
            t.street_end_at = 0
            t.tick()
        elif t.runout:
            finish_runout(t)
        else:
            p = t.seats[t.actor]
            a, amount = choose(p, t.options(p))
            assert t.act(p, a, amount) is None, a


def passive(p, o):
    return ("check", 0) if o["check"] else ("call", 0)


def check_ante_basic():
    t = table_with(4)
    t.ante = 3
    assert t.start_hand()
    assert all(p.ante == 3 and p.total >= 3 for p in t.players())
    assert t.current_bet == 10 and t.pot() == 4 * 3 + 5 + 10
    bb = t.seats[(t.dealer + 2) % 4]
    play_out(t, lambda p, o: ("check", 0) if o["check"] else ("fold", 0))
    assert bb.stack == 1000 - 3 - 10 + (4 * 3 + 5 + 10), bb.stack
    assert total_chips(t) == 4000
    h = t.history[-1]
    assert h["ante"] == 3 and sum(pl["end"] - pl["stack"] for pl in h["players"]) == 0
    print("анте: все платят, банк забирает BB, история сходится")


def check_ante_short():
    # P0 — дилер, у него 2 фишки при анте 3: олл-ин на анте, претендует только на основной банк 2×4
    t = table_with(4, stacks=[2, 1000, 1000, 1000])
    t.ante = 3
    fixed_deck("As 2c 2d 2h  Ad 3c 3d 3h  9s  Kd Qc Jh  8s  7s  6c  4c")
    assert t.start_hand()
    p0 = t.seats[0]
    assert p0.all_in and p0.total == 2 and p0.bet == 0
    play_out(t, passive)
    assert p0.stack == 8, p0.stack                  # основной банк: по 2 с каждого
    assert [p.stack for p in t.players()[1:]] == [998, 998, 998], [p.stack for p in t.players()]
    assert total_chips(t) == 3002
    print("анте: короткий стек олл-ин на анте получает только основной банк")


def check_ante_allin_everyone():
    t = table_with(3, stacks=[3, 2, 3])
    t.ante = 3
    assert t.start_hand()
    assert all(p.all_in for p in t.players())
    play_out(t, passive)
    assert not t.running and total_chips(t) == 8
    print("анте: все в олл-ине уже на анте — карты открываются, раздача заканчивается")


def check_ante_refund():
    t = table_with(3)
    t.ante = 3
    assert t.start_hand()
    p0, p1, p2 = t.seats[:3]
    assert t.actor == 0
    assert t.act(p0, "allin") is None
    assert t.act(p1, "fold") is None and t.act(p2, "fold") is None
    t.tick() if t.running else None
    assert not t.running
    assert p0.stack == 1000 - 3 - 10 + (3 * 3 + 5 + 10 + 10), p0.stack   # вернулась только неуравненная ставка
    assert p1.stack == 1000 - 3 - 5 and p2.stack == 1000 - 3 - 10
    print("анте: возвращается только неуравненная ставка, анте остаётся в банке")


def check_ante_heads_up():
    t = table_with(2)
    t.ante = 2
    assert t.start_hand()
    p0, p1 = t.seats[:2]
    assert t.dealer == 0 and p0.bet == 5 and p1.bet == 10 and t.actor == 0, "кнопка = SB и ходит первой"
    assert p0.total == 7 and p1.total == 12
    play_out(t, passive)
    assert total_chips(t) == 2000
    print("анте один на один: порядок ходов как без анте")


def check_double_board_tiny_split():
    """Две доски, банк 3 фишки: вторая половина (1 фишка) делится на троих — двоим не достаётся ничего.
    Тогда их нет ни в выигрышах (+сумма), ни в победителях (без ауры). Раньше тут был выигрыш 0."""
    t = table_with(3, stacks=[1, 1, 1], double_board=True)
    # карты: P0 As Ad, P1 2c 3d, P2 4h 5d; доска 1: Kc 7s 8c 9d Jc (у P0 пара тузов); доска 2: роял-флеш червей у всех
    fixed_deck("As 2c 4h  Ad 3d 5d  6s  Kc 7s 8c  Th Jh Qh  6c  9d  Kh  6d  Jc  Ah")
    assert t.start_hand()
    play_out(t, passive)
    won = t.result["won"]
    assert all(v > 0 for v in won.values()), won
    assert set(t.result["winners"]) == set(won), (t.result["winners"], won)
    assert sum(won.values()) == 3 and won.get(0) == 2, won       # P0: вся первая половина; вторая — одному из троих
    view = t.view(t.seats[0])
    assert [s["won"] for s in view["seats"] if s].count(0) == 1   # у одного выигрыша нет (и ауры нет)
    assert total_chips(t) == 3
    print("две доски, крошечный банк: нулевых выигрышей и «победителей без фишек» нет")


def check_uncontested_side_pot():
    """Побочный банк, за который никто не борется, но в нём фишки сбросившего (B): это выигрыш C, а не «свои назад».
    A олл-ин 300, B повысил до 600, C до 1000, B сбросил. Итог раздачи (net) = изменение стека у каждого."""
    t = table_with(3, stacks=[300, 5000, 5000])
    fixed_deck("As Kc 2d  Ad Kh 3d  9s  Qs Js Ts  8c  4h  7c  2c")   # у A тузы — основной банк его
    assert t.start_hand()
    a, b, c = t.seats[:3]
    start = {p.seat: p.stack + p.total for p in (a, b, c)}
    assert t.dealer == 0 and t.actor == 0
    assert t.act(a, "allin") is None
    assert t.act(b, "raise", 600) is None
    assert t.act(c, "raise", 1000) is None
    assert t.act(b, "fold") is None
    while t.running:
        if t.runout or t.street_end_at is not None:
            t.next_street_at = t.street_end_at = 0
            t.tick()
        else:
            assert t.act(t.seats[t.actor], "check") is None
    net = t.result["net"]
    for p in (a, b, c):
        assert net[p.seat] == p.stack - start[p.seat], (p.name, net, p.stack, start)
    assert sum(net.values()) == 0
    assert net[b.seat] == -600 and net[a.seat] == 600 and net[c.seat] == 0, net
    assert any("no one else left" in x for x in t.result["text"]), t.result["text"]
    assert not any("gets back" in x for x in t.result["text"]), t.result["text"]
    print("побочный банк без борьбы с фишками сбросившего: итог раздачи верный: OK")


def check_cash_restore():
    """Кэш-стол переживает перезапуск: снимок посреди раздачи → новый стол → у всех стек + вложенное в раздачу,
    итоги вечера те же; уходивший посреди раздачи — сразу в итоги. Фишки не появляются и не пропадают."""
    import json
    engine.new_deck = REAL_DECK
    t = table_with(4, stacks=[1000, 500, 2000, 750])
    for i, p in enumerate(t.players()):
        p.pid = 100 + i
    assert t.start_hand()
    for _ in range(3):                                  # пара ходов: ставки на столе
        p = t.seats[t.actor]
        o = t.options(p)
        assert t.act(p, "raise", o["min_to"]) is None if o["raise"] else t.act(p, "call") is None
    leaver = next(p for p in t.players() if p.in_hand and not p.folded and t.actor != p.seat)
    t.leave(leaver)                                     # нажал Leave посреди раздачи
    before = sum(p.stack for p in t.players()) + t.pot()
    out_before = sum(v["out"] for v in t.ledger.values())
    snap = json.loads(json.dumps(t.cash_snapshot()))    # как в базе
    t2 = Table("test", small_blind=5, big_blind=10, min_buyin=10, max_buyin=100_000)
    t2.restore_cash(snap, 1000.0, 120)
    after = sum(p.stack for p in t2.players())
    out_after = sum(v["out"] for v in t2.ledger.values())
    assert after + out_after == before + out_before, (after, out_after, before, out_before)
    assert leaver.name not in [p.name for p in t2.players()], "уходивший не садится обратно"
    assert all(p.offline_since == 1000.0 and p.offline_grace == 120 for p in t2.players())
    assert {p.name: p.bought for p in t2.players()} == {p.name: p.bought for p in t.players() if p is not leaver}
    # не вернулся за grace — встаёт, фишки в итоги вечера
    for p in t2.players():
        p.connections = 0
        p.offline_since = time.time() - 121
    while t2.players():
        assert t2.tick()
    assert sum(v["out"] for v in t2.ledger.values()) == before + out_before
    print("кэш-стол после перезапуска: те же места и фишки, раздача отменена, итоги вечера целы: OK")


def check_broke_stands_up():
    """Кэш: 0 фишек и не докупился 2 минуты — встаёт; в турнире так не делаем."""
    t = table_with(3, stacks=[0, 1000, 1000])
    p = t.seats[0]
    t.tick()
    assert p.broke_since is not None and t.seats[0] is p
    p.broke_since -= engine.BROKE_AFTER + 1
    t.tick()
    assert t.seats[0] is None and t.book(p.name)["out"] == 0
    m = Table("m1-1", small_blind=5, big_blind=10, min_buyin=0, max_buyin=10 ** 9, mtt=True)
    q, _ = m.add_player("t", "Q", 0)
    q.stack = 0
    q.broke_since = None
    m.tick()
    assert q.broke_since is None and m.seats[q.seat] is q
    print("кэш: 0 фишек 2 минуты — встаёт: OK")


def _play(t, script):
    """Сыграть раздачу по сценарию: список (кто, ход, сумма) или 'x' — проверить (check) всем до конца."""
    for item in script:
        while t.running and (t.runout or t.street_end_at is not None):
            t.next_street_at = t.street_end_at = 0
            t.tick()
        if not t.running:
            return
        if item == "x":
            while t.running:
                if t.runout or t.street_end_at is not None:
                    t.next_street_at = t.street_end_at = 0
                    t.tick()
                    continue
                p = t.seats[t.actor]
                o = t.options(p)
                assert t.act(p, "check" if o["check"] else "call") is None
            return
        name, action, amount = item
        p = t.seats[t.actor]
        assert p.name == name, (p.name, name, action)
        err = t.act(p, action, amount)
        assert err is None, (name, action, amount, err)
    while t.running and (t.runout or t.street_end_at is not None):     # олл-ин: доиграть улицы
        t.next_street_at = t.street_end_at = 0
        t.tick()


def check_stats_fields():
    """Статистика игроков: у каждого хода машинный тип; олл-ин колл ≠ олл-ин рейз; «вернул своё» — не победа
    на вскрытии; флажки derive() на сыгранных раздачах."""
    import json
    from handstats import derive
    known = {"ante", "sb", "bb", "bomb", "fold", "check", "call", "bet", "raise"}
    # олл-ин коллом и олл-ин повышением
    t = table_with(3, stacks=[1000, 300, 1000])
    fixed_deck("As Kc 2d  Ad Kh 3d  9s  Qs Js Ts  8c  4h  7c  2c")
    assert t.start_hand()
    _play(t, [("P0", "raise", 100), ("P1", "allin", 0), ("P2", "fold", 0), ("P0", "allin", 0)])
    h = json.loads(json.dumps(t.history[-1]))          # как из базы (ключи мест — строки)
    acts = [e for e in h["events"] if e["k"] == "act"]
    assert all(e["a"] in known for e in acts), acts
    p1 = [e for e in acts if e["seat"] == 1 and e["a"] not in ("sb", "bb")][0]
    assert p1["a"] == "raise" and p1["allin"] == 1, p1           # олл-ин 300 поверх 100 — повышение
    last = [e for e in acts if e["seat"] == 0][-1]
    assert last["a"] == "call" and last["allin"] == 0, last      # P0 «олл-ин» против олл-ина 300 — это колл
    # побочный банк без борьбы: «gets back» — не победа на вскрытии
    t = table_with(3, stacks=[300, 5000, 5000])
    fixed_deck("As Kc 2d  Ad Kh 3d  9s  Qs Js Ts  8c  4h  7c  2c")
    assert t.start_hand()
    _play(t, [("P0", "allin", 0), ("P1", "raise", 600), ("P2", "raise", 1000), ("P1", "fold", 0), "x"])
    h = t.history[-1]
    assert h["contested"] == [0] and 2 in h["winners"] and 2 not in h["contested"], (h["winners"], h["contested"])
    f = derive(h)
    assert f[0]["wsd"] == 1 and f[2]["wtsd"] == 1 and f[2]["wsd"] == 0
    # open (P0 на баттоне — steal) → 3-bet (P1) → fold (P0); P2 (BB) сбросил
    t = table_with(3)
    assert t.start_hand()
    _play(t, [("P0", "raise", 30), ("P1", "raise", 90), ("P2", "fold", 0), ("P0", "fold", 0)])
    f = derive(t.history[-1])
    assert f[0]["st_opp"] == 1 and f[0]["st"] == 1 and f[0]["pfr"] == 1 and f[0]["vpip"] == 1
    assert f[1]["tb_opp"] == 1 and f[1]["tb"] == 1 and f[1]["pfr"] == 1
    assert f[2]["tb_opp"] == 0 and f[2]["pf_opp"] == 1 and f[2]["vpip"] == 0      # перед ним уже 3-bet
    assert f[0]["f3b_opp"] == 1 and f[0]["f3b"] == 1
    assert not any(f[s]["saw_flop"] for s in f)
    # walk: все сбросили до BB — у BB нет возможности VPIP
    t = table_with(3)
    assert t.start_hand()
    _play(t, [("P0", "fold", 0), ("P1", "fold", 0)])
    f = derive(t.history[-1])
    assert f[2]["pf_opp"] == 0 and f[1]["pf_opp"] == 1
    # c-bet и fold на c-bet; чек-рейз
    t = table_with(3)
    fixed_deck("As Kc 2d  Ad Kh 3d  9s  Qs Js Ts  8c  4h  7c  2c")
    assert t.start_hand()
    _play(t, [("P0", "raise", 30), ("P1", "call", 0), ("P2", "call", 0),
              ("P1", "check", 0), ("P2", "check", 0), ("P0", "raise", 40), ("P1", "raise", 120), ("P2", "fold", 0),
              ("P0", "fold", 0)])
    f = derive(t.history[-1])
    assert all(f[s]["saw_flop"] for s in (0, 1, 2))
    assert f[0]["cb_opp"] == 1 and f[0]["cb"] == 1
    assert f[1]["fcb_opp"] == 1 and f[1]["fcb"] == 0 and f[1]["cr_opp"] == 1 and f[1]["cr"] == 1
    assert f[2]["cr_opp"] == 1 and f[2]["cr"] == 0
    assert f[1]["vpip"] == 1 and f[2]["vpip"] == 1 and f[1]["pfr"] == 0
    # бомб-пот: до флопа торговли нет — префлоп-цифр нет, флоп видели все
    engine.new_deck = REAL_DECK
    t = table_with(3, game="plo5", bomb_bb=5)
    assert t.start_hand()
    _play(t, ["x"])
    h = {**t.history[-1], "bomb": 1}
    f = derive(h)
    assert all(f[s]["pf_opp"] == 0 and f[s]["vpip"] == 0 and f[s]["saw_flop"] == 1 for s in f)
    assert all(f[s]["wtsd"] == 1 for s in f) and sum(f[s]["wsd"] for s in f) >= 1
    print("статистика: машинные поля ходов, спорный банк, флажки VPIP/PFR/3-bet/steal/C-bet/чек-рейз/WTSD: OK")


def check_junk_amounts():
    """Мусорные суммы ставки и докупки (Infinity, NaN, текст) — понятная ошибка, а не исключение."""
    t = table_with(2)
    assert t.start_hand()
    p = t.seats[t.actor]
    for junk in (float("inf"), float("-inf"), float("nan"), "abc", None, [1]):
        assert t.act(p, "raise", junk) in ("Invalid amount.",), junk
        assert t.check_buyin(junk)[1], junk
    print("мусорные суммы (Infinity, NaN, текст) — ошибка, а не исключение: OK")


def tjs_src(static):
    import os
    return open(os.path.join(static, "table.js")).read()


def check_frontend():
    """Браузерная часть: JS без синтаксических ошибок (node --check) и нет классов без родителя, объявленных
    сразу в двух CSS одной страницы (так строки столов в лобби растянулись на весь экран из-за .tinfo)."""
    import os, re, shutil, subprocess
    here = os.path.dirname(os.path.abspath(__file__))
    static = os.path.join(here, "static")
    if shutil.which("node"):
        for f in sorted(os.listdir(static)):
            if f.endswith(".js"):
                r = subprocess.run(["node", "--check", os.path.join(static, f)], capture_output=True, text=True)
                assert r.returncode == 0, f"{f}: {r.stderr.strip()[:300]}"
        # пульт: строка игрока — у идущего турнира без PKO фишки, а не «registered» (была такая ошибка)
        src = open(os.path.join(static, "adminmtt.js")).read()
        fn = re.search(r"function playerRight\(p, a\) \{.*?\n\}\n", src, re.S).group(0)
        js = ("const fmt = (n) => String(n); const ordinal = (n) => n + 'th'; const usd = (c) => '€' + c / 100;\n" + fn +
              "const t = (p, a) => playerRight(p, a).map((x) => x[2]).join('');\n"
              "const a = { bb: 200, pko: false, currency: 'EUR' }, k = { ...a, pko: true };\n"
              "console.log(JSON.stringify([t({ status: 'playing', chips: 4000 }, a), t({ status: 'registered' }, a),"
              " t({ status: 'out', place: 5, bust_level: 2 }, a), t({ status: 'playing', chips: 4000, bounty: 500 }, k)]));")
        r = subprocess.run(["node", "-e", js], capture_output=True, text=True)
        assert r.returncode == 0, r.stderr[:300]
        assert json.loads(r.stdout) == ["4000 (20 BB)", "registered", "5th · out at level 2", "4000 (20 BB) · 🎯 €5"], r.stdout
    else:
        print("  (node нет — синтаксис JS не проверен)")
    # чат без повторов: связь у страницы одна (старая отключается), сообщение с тем же id не добавляется
    ljs = open(os.path.join(static, "lobby.js")).read()
    assert "if (ws) { ws.onopen = ws.onmessage = ws.onclose = null;" in tjs_src(static), "стол: старая связь не отключается"
    assert "chatItems.some((m) => m.id === msg.id)" in tjs_src(static), "стол: нет защиты от повторов"
    assert "if (lobbyWs !== ws) return;" in ljs and "chat.items.some((m) => m.id === msg.msg.id)" in ljs, "лобби: повторы чата"
    # статистика — только по клику на ник (клик по своим картам — показать карту)
    assert 'e.target.closest(".plate .name")' in tjs_src(static)
    # значок хода над местом: классы только с приставкой ab- (класс «bet» совпадал с .bet — плашкой фишек ставки,
    # и значок BET был огромным); у всех видов хода свой цвет
    tjs = open(os.path.join(static, "table.js")).read()
    tcss = re.sub(r"/\*.*?\*/", "", open(os.path.join(static, "table.css")).read(), flags=re.S)
    assert '"actbadge ab-" + act.toLowerCase()' in tjs, "значок хода — с приставкой ab-"
    assert not re.search(r"\.actbadge\.(fold|check|call|raise|bet|allin)\b", tcss), "старые классы значка без ab-"
    for kind in ("fold", "check", "call", "raise", "bet", "allin"):
        assert f".actbadge.ab-{kind}" in tcss, kind

    def top_classes(path):
        css = re.sub(r"/\*.*?\*/", "", open(os.path.join(static, path)).read(), flags=re.S)
        out = set()
        for sel in re.findall(r"([^{}@;]+)\{", css):
            for part in sel.split(","):
                part = part.strip()
                m = re.match(r"^\.([\w-]+)", part)          # класс без родителя: .name …
                if m:
                    out.add(m.group(1))
        return out
    pages = {"lobby": ["lobby.css", "mttinfo.css"]}
    allowed = {"uname", "lname"}                             # ссылки «Details» в лобби — правило нарочно общее
    for page, files in pages.items():
        a, b = (top_classes(f) for f in files)
        clash = (a & b) - allowed
        assert not clash, f"{page}: классы без родителя в {files[0]} и {files[1]}: {sorted(clash)}"
    print("браузерная часть: JS без синтаксических ошибок, общих классов в CSS нет: OK")


def check_net_side_pot():
    """Забрал побочный банк, но за раздачу в минусе: won > 0, net < 0 — золота и «+» на экране не будет."""
    engine.new_deck = REAL_DECK
    t = table_with(3, stacks=[1000, 1200, 1200])
    fixed_deck("As Kc 2d  Ad Kh 3d  9s  Qs Js Ts  8c  4h  7c  2c")
    assert t.start_hand()
    p0, p1, p2 = t.seats[:3]
    assert t.dealer == 0 and t.actor == 0
    assert t.act(p0, "allin") is None                    # P0 (тузы): олл-ин 1000
    assert t.act(p1, "call") is None and t.act(p2, "call") is None
    assert t.street == "flop"
    assert t.act(p1, "raise", 100) is None and t.act(p2, "call") is None     # побочный банк 200
    while t.running:
        if t.runout or t.street_end_at is not None:
            t.next_street_at = t.street_end_at = 0
            t.tick()
        else:
            assert t.act(t.seats[t.actor], "check") is None
    won, net = t.result["won"], t.result["net"]
    assert won == {0: 3000, 1: 200}, won
    assert net == {0: 2000, 1: -900, 2: -1100}, net
    seats = t.view(p1)["seats"]
    assert seats[1]["won"] == 200 and seats[1]["net"] == -900 and seats[0]["net"] == 2000
    assert sum(net.values()) == 0, "фишки не появились и не пропали"
    # без вскрытия: все сбросили — у забравшего банк итог в плюсе на чужие ставки
    t = table_with(3, stacks=[1000, 1000, 1000])
    engine.new_deck = REAL_DECK
    assert t.start_hand()
    while t.running:
        assert t.act(t.seats[t.actor], "fold") is None
    net = t.result["net"]
    assert sum(net.values()) == 0 and max(net.values()) > 0
    # олл-ин один на один: поставил всё (1000) и выиграл столько же — забрал 2000, прибыль (net, «+сумма») 1000
    t = table_with(2, stacks=[1000, 1000])
    fixed_deck("As Kc  Ad Kh  9s  Qs Js 2d  8c  4h  7c  3c")
    assert t.start_hand()
    assert t.act(t.seats[t.actor], "allin") is None and t.act(t.seats[t.actor], "call") is None
    finish_runout(t)
    assert t.result["won"] == {0: 2000} and t.result["net"] == {0: 1000, 1: -1000}, t.result
    assert t.view(None)["seats"][0]["won"] == 2000 and t.view(None)["seats"][0]["net"] == 1000
    engine.new_deck = REAL_DECK             # следующие проверки ждут обычную колоду
    print("итог раздачи (net): побочный банк в минусе — не победа, сумма итогов = 0")


def check_side_pots():
    # P0 короткий (100) — олл-ин, P1 и P2 играют дальше: основной банк и побочный
    t = table_with(3, stacks=[100, 1000, 1000])
    # раздача по кругу начиная с места после... карты: по одной каждому игроку в порядке мест, два круга
    fixed_deck("As Kc 2d  Ad Kh 3d  9s  Qs Js Ts  8c  4h  7c  2c")
    assert t.start_hand()
    p0, p1, p2 = t.seats[:3]
    # дилер = P0, SB = P1, BB = P2, первым ходит P0
    assert t.dealer == 0 and t.actor == 0
    assert t.act(p0, "allin") is None and p0.all_in and t.current_bet == 100
    assert t.act(p1, "raise", 300) is None
    assert t.act(p2, "call") is None
    assert t.street == "flop"
    assert t.act(p1, "raise", 200) is None                         # ставка на флопе
    assert t.act(p2, "fold") is None
    assert t.running and t.runout and len(t.board) == 3            # олл-ин: ждём паузу, тёрн ещё не вышел
    v = t.view(p2)
    assert v["seats"][0]["cards"] == p0.cards and v["seats"][1]["cards"] == p1.cards   # карты открыты всем
    assert v["seats"][2]["cards"] == p2.cards                       # свои видно, хоть и сбросил
    assert finish_runout(t) == [4, 5, 5]                            # тёрн, ривер, пауза с итогом — и вскрытие
    assert not t.running
    # P1 и P2 вложили по 300, P0 — 100. Основной банк 300 (у P0 AA vs P1 KK — P0 выигрывает),
    # побочный 400 (300-100 от P1, 200 от P2) + невостребованная ставка 200 на флопе -> P1
    assert p0.stack == 300, (p0.stack, t.result)
    assert p1.stack == 1000 - 300 - 200 + 400 + 200, (p1.stack, t.result)
    assert p2.stack == 700
    assert total_chips(t) == 2100
    print("побочные банки:", t.result["text"])


def check_incomplete_raise():
    # Неполный олл-ин не даёт право повторно повышать тем, кто уже ходил
    t = table_with(3, stacks=[1000, 1000, 125])
    assert t.start_hand()
    p0, p1, p2 = t.seats[:3]   # дилер P0, SB P1, BB P2(125)
    assert t.act(p0, "raise", 100) is None
    assert t.act(p1, "call") is None
    assert t.act(p2, "allin") is None and t.current_bet == 125    # +25 — меньше минимального рейза 90
    opts = t.options(p0)
    assert opts and not opts["raise"] and opts["call"] == 25, opts
    assert t.act(p0, "raise", 300) is not None
    assert t.act(p0, "call") is None and t.act(p1, "call") is None
    assert t.street == "flop"
    print("неполный рейз: OK")


def check_everyone_allin_runs_out():
    t = table_with(2, stacks=[50, 50])
    assert t.start_hand()
    p0, p1 = t.seats[:2]
    assert t.act(p0, "allin") is None and t.act(p1, "call") is None
    assert t.running and t.runout and t.board == []                 # префлоп-олл-ин: сначала только открытые карты
    assert not t.tick()                                             # пауза ещё не прошла — ничего не выходит
    steps = []
    while t.runout:
        t.next_street_at = 0
        t.tick()
        steps.append(len(t.board))
        if t.runout and len(t.board) == 5:                         # ривер вышел: итоговые шансы 100% / 0% (или ничья)
            assert sorted(t.equity.values()) in ([0.0, 1.0], [0.5, 0.5]), t.equity
    assert steps == [3, 4, 5, 5]                                    # флоп целиком, тёрн, ривер, пауза с итогом
    assert not t.running and len(t.board) == 5 and total_chips(t) == 100
    print("олл-ин до конца:", t.result["text"])


def check_timeout_and_away():
    t = table_with(2)
    t.auto = True
    assert t.start_hand()
    actor = t.seats[t.actor]
    t.deadline = 0
    assert t.tick() and actor.folded and actor.timeouts == 1 and not t.running
    t.next_hand_at = 0
    assert t.tick() and t.running
    other = t.seats[t.actor]
    assert other is not actor and t.act(other, "fold") is None    # дилер сменился, ходит второй
    t.next_hand_at = 0
    assert t.tick() and t.seats[t.actor] is actor                 # снова ход первого
    t.deadline = 0
    t.tick()
    assert actor.timeouts == 2 and actor.away, "после двух пропусков подряд игрок «отходит»"
    t.next_hand_at = 0
    assert not t.start_hand()                                     # одного игрока мало для раздачи
    print("таймер: OK")


def check_buyin():
    t = Table("test")                                   # 50/100, минимум 10 000
    assert t.add_player("a", "A", 9_999)[1] == "Minimum 10,000 chips."
    assert t.add_player("a", "A", "много")[1]
    assert t.add_player("a", "A", 2_000_000)[1]
    a, err = t.add_player("a", "A", 25_000)
    b, _ = t.add_player("b", "B", 10_000)
    assert not err and a.stack == 25_000 and a.bought == 25_000
    a.connections = b.connections = 1
    assert t.rebuy(a, 10_000) == "You can only rebuy when you are out of chips."
    assert t.tick() and t.next_hand_at and not t.running       # раздача начнётся через 5 секунд
    t.next_hand_at = 0
    assert t.tick() and t.running and t.bb == 100
    while t.running:                                    # B идёт олл-ин, A уравнивает
        if t.runout:
            finish_runout(t)
            break
        p = t.seats[t.actor]
        t.act(p, "allin" if p is b else "call")
    loser = b if b.stack == 0 else (a if a.stack == 0 else None)
    if loser:
        assert t.rebuy(loser, 5_000)
        assert t.rebuy(loser, 12_000) is None and loser.stack == 12_000
        assert loser.bought == (25_000 if loser is a else 10_000) + 12_000
    print("вход и докупка: OK")


def check_cover_allin():
    # Соперник в олл-ине на меньшую сумму, больше отвечать некому — повышать бессмысленно: только колл или фолд
    t = table_with(2, stacks=[500, 3000])
    assert t.start_hand()
    p0, p1 = t.seats[:2]
    assert t.act(p0, "allin") is None
    o = t.options(p1)
    assert o and not o["raise"] and o["call"] == 490, o
    assert t.act(p1, "raise", 2000) == "You cannot raise now: only call or fold."
    assert t.act(p1, "allin") is None and p1.stack == 2500     # «олл-ин» = просто колл 490
    # Но если есть третий игрок с фишками — повышать можно
    t = table_with(3, stacks=[500, 3000, 3000])
    assert t.start_hand()
    p0, p1, p2 = t.seats[:3]
    assert t.act(p0, "allin") is None
    assert t.options(p1)["raise"]
    print("олл-ин соперника покрыт: OK")


def check_refund():
    # P0 200 BB, P1 100 BB, оба олл-ин: в банк по 100 BB, лишние 100 BB P0 возвращаются сразу, до флопа
    t = table_with(2, stacks=[2000, 1000])
    assert t.start_hand()
    p0, p1 = t.seats[:2]
    assert t.act(p0, "allin") is None and t.act(p1, "call") is None
    assert t.refund == {"seat": 0, "amount": 1000, "id": t.refund_seq}, t.refund
    assert p0.stack == 1000 and not p0.all_in and t.pot() == 2000 and t.board == []
    assert t.runout
    finish_runout(t)
    assert p0.stack + p1.stack == 3000
    assert not any("gets back" in line for line in t.result["text"]), t.result      # возвращать в конце уже нечего
    # Ставка, которую никто не уравнял (все сбросили), — победитель забирает всё, отдельного возврата нет
    t = table_with(3, stacks=[1000, 1000, 1000])
    assert t.start_hand()
    a, b, c = t.seats[:3]
    assert t.act(a, "raise", 300) is None and t.act(b, "fold") is None and t.act(c, "fold") is None
    assert a.stack == 1015 and t.refund is None
    print("возврат лишних фишек: OK")


def check_ledger():
    t = Table("test", small_blind=5, big_blind=10, min_buyin=100, max_buyin=100_000)
    a, _ = t.add_player("a", "Аня", 1000)
    b, _ = t.add_player("b", "Боря", 500)
    a.connections = b.connections = 1
    b.stack = 0
    assert t.rebuy(b, 700) is None
    a.stack = 1300                               # будто выиграла у Бори 300
    b.stack = 400
    rows = {r["name"]: r for r in t.ledger_view()}
    assert rows["Аня"]["profit"] == 300 and rows["Боря"]["profit"] == -800, rows
    t.leave(b)                                   # Боря ушёл с 400 — его итог остаётся
    rows = {r["name"]: r for r in t.ledger_view()}
    assert rows["Боря"] == {"name": "Боря", "bought": 1200, "out": 400, "now": None, "profit": -800}, rows["Боря"]
    c, _ = t.add_player("c", "боря", 100)        # вернулся (то же имя) — считается дальше
    rows = {r["name"].lower(): r for r in t.ledger_view()}
    assert rows["боря"]["bought"] == 1300 and rows["боря"]["profit"] == -800
    t.reset_ledger("Аня")
    rows = {r["name"]: r for r in t.ledger_view()}
    assert all(r["profit"] == 0 for r in rows.values()) and len(rows) == 2
    print("итоги вечера: OK")


def check_history():
    t = table_with(3)
    assert t.start_hand()
    a, b, c = t.seats[:3]                    # дилер a, SB b, BB c; первым ходит a
    assert t.act(a, "fold") is None and t.act(b, "call") is None and t.act(c, "check") is None
    while t.running:                         # дальше все чекают до вскрытия
        p = t.seats[t.actor]
        assert t.act(p, "check") is None
    h = t.history_hand(1, a)                 # смотрит сбросивший a
    seats = {pl["name"]: pl for pl in h["players"]}
    assert [pl["pos"] for pl in h["players"]] == ["BTN", "SB", "BB"]
    assert seats["P0"]["cards"] == a.cards and seats["P0"]["me"]          # свои карты видно
    assert seats["P1"]["cards"] == b.cards and seats["P1"]["shown"]       # показанные на вскрытии — видно
    assert "token" not in seats["P1"]
    kinds = [e["k"] for e in h["events"]]
    assert kinds[:2] == ["act", "act"] and kinds.count("board") == 3 and kinds[-1] == "result"
    assert h["events"][0]["text"] == "Blind §5§" and h["pot"] == 20
    assert sum(pl["end"] - pl["stack"] for pl in h["players"]) == 0
    # Сбросившего никто, кроме него самого, не видит
    h2 = t.history_hand(1, b)
    assert {pl["name"]: pl for pl in h2["players"]}["P0"]["cards"] == ["back", "back"]
    lst = t.history_list(a)
    assert lst[0]["no"] == 1 and lst[0]["my"] == 0 and lst[0]["pot"] == 20
    print("история раздач: OK")


def check_kick_and_lobby():
    import time as _t
    t = table_with(3)
    a, b, c = t.seats[:3]
    for p in (a, b, c):
        p.table_conns = 1
    # c закрыл сайт: сразу не выгоняем (может просто обновить страницу), через 15 секунд — встаёт
    c.connections = c.table_conns = 0
    c.offline_since = _t.time()
    assert not t.tick() or t.seats[2] is not None
    t.auto = False
    c.offline_since = _t.time() - 16
    assert t.tick() and t.seats[2] is None
    assert {r["name"]: r for r in t.ledger_view()}["P2"]["out"] == 1000
    # b ушёл в лобби: остаётся за столом, получает карты и полное время; не походил — пропускает раздачи
    b.table_conns = 0
    assert t.view(a)["seats"][1]["lobby"]
    assert t.start_hand() and b.in_hand
    while t.actor != b.seat:
        t.act(t.seats[t.actor], "call")
    assert t.deadline - _t.time() > t.turn_seconds - 1         # полное время на ход, а не 5 секунд
    t.deadline = 0
    assert t.tick() and b.away and b.folded is False or b.away
    print("выход с сайта и лобби: OK")


def check_time_chips():
    import time as _t
    engine.TIMEBANK_PRE, engine.TIMEBANK_POST = 10, 60
    t = table_with(2)
    assert t.start_hand()
    p0, p1 = t.seats[:2]
    # префлоп: время вышло — включился запас 10 с; не походил — запас сгорел, авто-фолд
    t.deadline = 0
    assert t.tick() and t.timebank == "pre" and t.turn_total == 10 and not p0.folded
    t.deadline = 0
    assert t.tick() and p0.folded and p0.bank_pre == 0 and not t.running
    t.next_hand_at = 0
    assert t.tick() and t.running and p0.bank_pre == 10 and p0.bank_post == 60     # новая раздача — запас снова полный
    while t.street == "preflop":
        if t.street_end_at is not None:
            t.street_end_at = 0; t.tick(); continue
        p = t.seats[t.actor]
        t.act(p, "check" if t.options(p)["check"] else "call")
    # флоп: запас 60 с, потратил 10 с и походил — на тёрне осталось 50
    actor = t.seats[t.actor]
    t.deadline = 0
    assert t.tick() and t.timebank == "post" and t.turn_total == 60
    t.bank_start = _t.time() - 10
    assert t.act(actor, "check") is None and 49 <= actor.bank_post <= 50.1, actor.bank_post
    other = t.seats[t.actor]
    assert t.act(other, "check") is None
    while t.street_end_at is not None or t.street == "flop":
        t.street_end_at = 0; t.tick()
    assert t.street == "turn"
    while t.seats[t.actor] is not actor:
        t.act(t.seats[t.actor], "check")
    t.deadline = 0
    assert t.tick() and t.timebank == "post" and 49 <= t.turn_total <= 50.1, t.turn_total    # на тёрне — оставшиеся ~50 с
    assert t.view(actor)["timebank"]["secs"] == 50
    engine.TIMEBANK_PRE = engine.TIMEBANK_POST = 0
    print("запас времени по улицам: OK")


def check_badbeat():
    import time as _t
    t = table_with(2, stacks=[3000, 1000])     # у P0 останутся фишки после проигрыша — будет следующая раздача
    ended = []
    t.on_hand_end = ended.append
    # P0: AA, P1: 7-2; доска 7 2 K 9 3 — у 7-2 две пары
    fixed_deck("As 7c Ad 2h  5c  7d 2s Kc  8h  9h  4c  3d")
    assert t.start_hand()
    p0, p1 = t.seats[:2]
    assert t.act(p0, "allin") is None and t.act(p1, "call") is None and t.runout
    t.set_equity(dict(zip((0, 1), engine.equity([p0.cards, p1.cards], []))))   # как делает сервер до флопа
    assert t.allin_equity[0] > 0.8
    while len(t.board) < 5:
        t.next_street_at = 0
        t.tick()
    assert t.badbeat and t.badbeat["seat"] == 0 and t.badbeat["equity"] >= 80, t.badbeat
    assert t.next_street_at - _t.time() <= 1.01                  # после ривера — пауза 1 с
    t.next_street_at = 0
    assert t.tick() and not t.running
    assert 5.5 < t.next_hand_at - _t.time() <= 6.01              # тряска + картинка ~5 с — и сразу следующая раздача
    assert t.view(p0)["badbeat"]["name"] == "P0"
    # Кто переехал: P1 целиком. Статистика это получает, браузер (история раздач) — нет
    pct = t.badbeat["equity"]
    assert ended[-1]["badbeats"] == [{"seat": 0, "equity": pct, "by": {1: 1.0}}], ended[-1]["badbeats"]
    assert "badbeats" not in t.history_hand(ended[-1]["no"], p0)
    t.next_hand_at = 0
    assert t.tick() and t.running and t.badbeat is None and t.allin_equity is None
    # До флопа меньше 69%, но на тёрне 69%+ — и проиграл на ривере: тоже bad beat
    t = table_with(2, stacks=[3000, 1000])
    t.start_hand()
    p0, p1 = t.seats[:2]
    t.act(p0, "allin"); t.act(p1, "call")
    t.set_equity({0: 0.55, 1: 0.45})                  # до флопа 55% — мало
    t.board = ["Kd", "Qd", "2c"]; t.set_equity({0: 0.60, 1: 0.40})
    t.board = ["Kd", "Qd", "2c", "3h"]; t.set_equity({0: 0.69, 1: 0.31})   # на тёрне ровно 69%
    assert t.allin_equity[0] == 0.69
    t.board = ["Kd", "Qd", "2c", "3h", "4s"]; t.set_equity({0: 0.0, 1: 1.0})
    assert t.allin_equity[0] == 0.69                  # ривер в «лучшие шансы» не идёт
    assert t.find_badbeats() and t.hist["badbeats"] == [{"seat": 0, "equity": 69, "by": {1: 1.0}}]

    def beats(best, river, river2=None):
        """Лучшие шансы за олл-ин и итог ривера -> что записалось в раздачу."""
        t = table_with(len(best))
        assert t.start_hand()
        t.allin_equity = dict(enumerate(best))
        t.board = ["2c", "3d", "8h", "Ts", "Jc"]
        t.set_equity(dict(enumerate(river)), dict(enumerate(river2)) if river2 else None)
        found = t.find_badbeats()
        assert found == bool(t.hist["badbeats"]) == bool(t.badbeat)
        return t, t.hist["badbeats"]
    assert beats([0.68, 0.32], [0, 1])[1] == []                              # 68% — ещё не bad beat
    assert beats([0.95, 0.05], [1, 0])[1] == []                              # фаворит выиграл
    assert beats([0.95, 0.05], [0.5, 0.5])[1] == []                          # поделили — не проиграл
    assert beats([0.8, 0.1, 0.1], [0, .5, .5])[1] == [{"seat": 0, "equity": 80, "by": {1: .5, 2: .5}}]       # переехали двое
    assert beats([0.9, 0.05, 0.05], [0, 1, 0], [0, 0, 1])[1] == [{"seat": 0, "equity": 90, "by": {1: .5, 2: .5}}]   # две доски
    t, got = beats([0.75, 0.85, 0.2], [0, 0, 1])                             # фаворит менялся: переехали двоих
    assert got == [{"seat": 0, "equity": 75, "by": {2: 1}}, {"seat": 1, "equity": 85, "by": {2: 1}}]
    assert t.badbeat["seat"] == 0 and t.badbeat_seq == 1                     # картинка — одна
    engine.new_deck = REAL_DECK
    print("bad beat: OK")


def check_rebuy_wait():
    import time as _t
    # P1 проигрывает всё; за столом ещё двое — следующая раздача ждёт его докупку до 10 с
    t = table_with(3, stacks=[3000, 1000, 3000])
    fixed_deck("7c As 4d 2h Ad 5d  5c  7d 2s Kc  8h  9h  4c  3d")   # у P1 тузы, но у P0 две пары
    assert t.start_hand()
    p0, p1, p2 = t.seats[:3]
    while t.running:
        a = t.seats[t.actor]
        o = t.options(a)
        move = "allin" if a is p0 else ("call" if o["call"] else "check") if a is p1 else "fold"
        assert t.act(a, move) is None, (a.name, move)
        while t.running and t.actor is None:
            t.next_street_at = 0; t.street_end_at = None if t.street_end_at is None else 0
            t.tick()
    assert p1.stack == 0 and p1.rebuy_until and abs(p1.rebuy_until - t.next_hand_at - 10) < .01
    assert t.view(p1)["seats"][1]["rebuying"] is None and t.view(p1)["seats"][1]["rebuy_in"] > 3
    now = _t.time()
    p1.rebuy_from -= 100; p1.rebuy_until = now + 10; t.next_hand_at = 0
    assert t.tick() and t.rebuy_sig == (1,)                  # отсчёт начался — экраны обновились
    assert not t.tick() and not t.running                    # ждём
    assert 9 < t.view(p2)["seats"][1]["rebuying"] <= 10
    assert t.rebuy(p1, 10000) is None and p1.rebuy_until is None
    t.tick()                                                 # отсчёт кончился
    assert t.tick() and t.running and t.seats[1].in_hand     # докупился — раздача сразу, и он в ней
    # Время вышло — раздача без него; «просто смотреть» — тоже сразу
    t2 = table_with(3, stacks=[3000, 0, 3000])
    q = t2.seats[1]; now = _t.time()
    q.rebuy_from, q.rebuy_until = now - 1, now + 10
    t2.next_hand_at = 0
    t2.tick(); assert not t2.tick() and not t2.running
    t2.skip_rebuy(q)
    t2.tick(); assert t2.tick() and t2.running and not q.in_hand
    q.rebuy_from, q.rebuy_until = now - 11, now - 1           # истёк — не ждём
    assert t2.rebuy_wait(q, _t.time()) is None
    print("10 секунд на докупку: OK")


def check_show_cards():
    t = table_with(3, stacks=[3000, 3000, 3000])
    assert t.start_hand()
    first = t.seats[t.actor]
    assert t.show(first, 1) is None and first.show_cards == {1}     # во время раздачи — пометка на одну карту
    assert t.view(first)["you"]["show_pending"] == [1]
    assert t.show(first, 0) is None and t.show(first, 0) is None    # вторую отметил и снял
    assert t.show(first, 5) and first.show_cards == {1}
    other = next(p for p in t.players() if p is not first)
    assert t.view(other)["seats"][first.seat]["cards"] == ["back", "back"]   # пока не видно
    t.act(first, "fold")
    while t.running:
        a = t.seats[t.actor]; t.act(a, "fold")
    winner = next(p for p in t.players() if p.stack > 3000)
    assert t.view(other)["seats"][first.seat]["cards"] == ["back", first.cards[1]]   # видна только вторая карта
    assert t.history[-1]["shown"][first.seat] == ["back", first.cards[1]]
    h = t.history_hand(t.history[-1]["no"], other)
    assert next(pl for pl in h["players"] if pl["seat"] == first.seat)["cards"] == ["back", first.cards[1]]
    assert t.view(first)["you"]["shown"] == [1]
    # после раздачи — сразу, по одной
    assert t.show(winner, 0) is None
    assert t.view(other)["seats"][winner.seat]["cards"] == [winner.cards[0], "back"]
    assert t.show(winner, 1) is None
    assert t.view(other)["seats"][winner.seat]["cards"] == winner.cards
    assert t.history[-1]["shown"][winner.seat] == winner.cards
    assert t.view(winner)["you"]["shown"] == [0, 1]
    assert t.view(other)["seats"][first.seat]["hand"] == ""          # одна карта / сбросил — без комбинации
    print("показ карт по клику (по одной): OK")


def check_show_privacy():
    """Победа без вскрытия: соперникам (и зрителям, и в истории) свои карты не уходят, пока сам не покажешь.
    Глазок — только на показанных кнопкой; карты, открытые на вскрытии, — отдельно (showdown)."""
    engine.new_deck = REAL_DECK
    for game, n in (("nlhe", 2), ("plo4", 4), ("plo5", 5)):
        # 1) все сбросили — победитель ничего не показывал
        t = table_with(3, stacks=[3000, 3000, 3000], game=game)
        assert t.start_hand()
        while t.running:
            assert t.act(t.seats[t.actor], "fold") is None
        w = next(p for p in t.players() if t.result["won"].get(p.seat))
        others = [p for p in t.players() if p is not w]
        for viewer in others + [None]:
            assert t.view(viewer)["seats"][w.seat]["cards"] == ["back"] * n, (game, viewer)
            h = t.history_hand(t.history[-1]["no"], viewer)
            assert all(c == "back" for c in next(pl for pl in h["players"] if pl["seat"] == w.seat)["cards"]), game
        you = t.view(w)["you"]
        assert you["shown"] == [] and not you["showdown"] and t.view(w)["seats"][w.seat]["cards"] == w.cards
        # 2) показал одну карту — видна ровно она, глазок только на ней
        assert t.show(w, n - 1) is None
        for viewer in others + [None]:
            cards = t.view(viewer)["seats"][w.seat]["cards"]
            assert cards == ["back"] * (n - 1) + [w.cards[-1]], (game, cards)
        assert t.view(w)["you"]["shown"] == [n - 1]
        # 3) показал все
        for k in range(n):
            t.show(w, k)
        assert t.view(others[0])["seats"][w.seat]["cards"] == w.cards and t.view(w)["you"]["shown"] == list(range(n))
        # 4) настоящее вскрытие: карты открыты всем, но это не «показал кнопкой» — глазков нет
        t = table_with(2, stacks=[3000, 3000], game=game)
        assert t.start_hand()
        while t.running:
            p = t.seats[t.actor] if t.actor is not None else None
            if p is None:
                t.street_end_at = t.next_street_at = 0; t.tick(); continue
            assert t.act(p, "check" if t.options(p)["check"] else "call") is None
        a, b = t.seats[0], t.seats[1]
        for me, other in ((a, b), (b, a)):
            you = t.view(me)["you"]
            assert you["showdown"] and you["shown"] == [], (game, you)
            assert t.view(other)["seats"][me.seat]["cards"] == me.cards
    print("показ карт: без вскрытия карты не уходят соперникам; глазок только на показанных; вскрытие — отдельно (NLHE, PLO4, PLO5)")


def check_omaha():
    import itertools
    from engine import best_omaha, eval5, equity_omaha
    # 4 червы на доске и одна черва на руке — в Омахе флеша НЕТ (нужно ровно 2 свои карты)
    assert hand_name(best_omaha("Qh 9s 9d 3c".split(), "Ah Kh 8h 4h 2c".split())) == "Pair"
    assert hand_name(best_omaha("Jh Th 4s 5s".split(), "Ah Kh Qh 2c 3d".split())) == "Royal flush"
    # три туза на доске + пара на руке = фулл-хаус; каре на доске не считается
    assert hand_name(best_omaha("Ks Kd 2s 3s".split(), "As Ad Ac Ah 7c".split())) == "Full house"
    assert hand_name(best_omaha("2s 3s 5d 9c".split(), "As Ad Ac Ah 7c".split())) == "Three of a kind"
    # сверка с полным перебором на случайных раздачах
    rnd = random.Random(7)
    deck = [r + s_ for r in "23456789TJQKA" for s_ in "shdc"]
    for _ in range(1500):
        cards = rnd.sample(deck, 10)
        hole, board = cards[:rnd.choice([4, 5])], cards[5:10]
        ref = max(eval5(list(h) + list(b)) for h in itertools.combinations(hole, 2) for b in itertools.combinations(board, 3))
        assert best_omaha(hole, board) == ref
    # шансы: на ривере точно 1/0, на тёрне сумма = 1
    e = equity_omaha(["As Ad Kc Qc".split(), "7h 8h 9s Ts".split()], "Ah Ac 2d 3s 4c".split())
    assert e == [1.0, 0.0]
    e = equity_omaha(["As Ad Kc Qc".split(), "7h 8h 9s Ts".split()], "6h 2c 3d Jh".split())
    assert abs(sum(e) - 1) < 1e-9

    # пот-лимит: до флопа максимум 3,5 BB (10 + 15 + 10 = 35 при блайндах 5/10)
    t = table_with(3, game="plo4")
    assert t.start_hand()
    assert all(len(p.cards) == 4 for p in t.players())
    p = t.seats[t.actor]
    o = t.options(p)
    assert o["max_to"] == 35 and o["all_in_to"] == 1000 and o["pot_limit"], o
    assert t.act(p, "raise", 40) == "Pot limit: maximum 35."
    assert t.act(p, "allin") is None and p.bet == 35        # «олл-ин» в пот-лимите = пот-рейз
    q = t.seats[t.actor]
    assert t.options(q)["max_to"] == 35 + (5 + 10 + 35) + (35 - q.bet), t.options(q)
    v = t.view(t.players()[1])
    assert v["game"] == "plo4" and v["pot_limit"] and v["hole_count"] == 4
    assert all(len(sv["cards"]) == 4 for sv in v["seats"] if sv and sv["in_hand"])

    # бомб-пот PLO5: блайндов нет, каждый ставит 5 BB, сразу флоп, первым ходит левее дилера
    t = table_with(3, game="plo5", bomb_bb=5)
    assert t.start_hand()
    assert t.street == "flop" and len(t.board) == 3 and t.pot() == 150
    assert all(len(p.cards) == 5 and p.total == 50 for p in t.players())
    assert t.actor == t.next_seat(t.dealer, lambda p: p.in_hand) and t.current_bet == 0
    # короткий стек меньше 5 BB идёт в олл-ин бомбой
    t = table_with(3, stacks=[30, 1000, 1000], game="plo5", bomb_bb=5)
    assert t.start_hand()
    assert t.seats[0].all_in and t.pot() == 130
    print("Омаха (PLO4/PLO5), пот-лимит, бомб-пот: OK")


def check_double_board():
    """Две доски: каждый банк — пополам, половина лучшей руке на каждой доске (в т. ч. побочные банки)."""
    def deal(order):
        fixed_deck(" ".join(order))
    # 2 игрока по 5 карт, бомб-пот по 50 (5 BB при BB=10): банк 100, плюс оба олл-ин
    # P0 выигрывает доску 1 (флеш червей), P1 — доску 2 (флеш пик). Колода: P0 5 карт, P1 5 карт по кругу.
    p0 = "Ah Kh 2c 3d 4c".split(); p1 = "As Ks 5c 6d 7c".split()
    hole = [c for pair in zip(p0, p1) for c in pair]
    boards = ["9c", "Qh", "Jh", "8h", "Qs", "Js", "8s",   # сжечь, флоп 1, флоп 2
              "2s", "Td", "Th",                           # сжечь, тёрн 1, тёрн 2
              "3s", "2h", "Ts"]                           # сжечь, ривер 1, ривер 2
    deal(hole + boards)
    t = table_with(2, stacks=[1001, 1000], game="plo5", bomb_bb=5, double_board=True)
    assert t.start_hand()
    assert len(t.board) == 3 and len(t.board2) == 3 and t.board == ["Qh", "Jh", "8h"] and t.board2 == ["Qs", "Js", "8s"]
    while t.running:
        if t.actor is not None:
            a = t.seats[t.actor]
            t.act(a, "allin" if t.options(a)["raise"] else "call")
        else:
            t.next_street_at = 0; t.street_end_at = None if t.street_end_at is None else 0
            t.tick()
    a, b = t.seats[0], t.seats[1]
    # Оба поставили по 1000 (у P0 1 фишка вернулась). Банк 2000: по 1000 на доску
    assert a.stack + b.stack == 2001 and a.stack == 1001 and b.stack == 1000, (a.stack, b.stack, t.result)
    assert len([x for x in t.result["text"] if "Board" in x]) == 2
    assert "/" in t.result["hands"][0]
    # Нечётный банк: 101 → 51 первой доске, 50 второй; фишки не теряются
    deal(hole + boards)
    t = table_with(2, stacks=[51, 50], game="plo5", bomb_bb=5, double_board=True)
    t.start_hand()
    while t.running:
        if t.actor is not None:
            p = t.seats[t.actor]; t.act(p, "allin" if t.options(p)["raise"] else "call")
        else:
            t.next_street_at = 0; t.street_end_at = None if t.street_end_at is None else 0
            t.tick()
    assert t.seats[0].stack + t.seats[1].stack == 101
    # Шансы на двух досках: на ривере 100/0 на каждой; на тёрне — сумма по каждой доске = 1
    v1, v2 = t.calc_equity([p0, p1], ["Qh", "Jh", "8h", "Td"], ["Qs", "Js", "8s", "Th"])
    assert abs(sum(v1) - 1) < 1e-9 and abs(sum(v2) - 1) < 1e-9 and v1[0] > .9 and v2[1] > .9
    print("две доски: делёж пополам, нечётная фишка, шансы по доскам: OK")


def check_street_pause():
    engine.STREET_PAUSE = 1
    try:
        t = table_with(2)
        assert t.start_hand()
        p0, p1 = t.seats[:2]
        assert t.act(p0, "call") is None and t.act(p1, "check") is None
        # Торговля закончилась: улица ещё префлоп, последний ход виден, ходить никому нельзя
        assert t.street == "preflop" and t.actor is None and p1.last == "Check" and t.street_end_at
        assert t.act(p0, "check") == "It is not your turn."
        assert not t.tick()                         # секунда ещё не прошла
        t.street_end_at = 0
        assert t.tick() and t.street == "flop" and len(t.board) == 3 and t.actor is not None and p1.last == ""
        # Олл-ин: сначала пауза, потом карты открываются и улицы идут по одной
        t2 = table_with(2)
        assert t2.start_hand()
        a, b = t2.seats[:2]
        assert t2.act(a, "allin") is None and t2.act(b, "call") is None
        assert not t2.runout and t2.street_end_at
        t2.street_end_at = 0
        assert t2.tick() and t2.runout and t2.board == []
        assert finish_runout(t2) == [3, 4, 5, 5] and not t2.running
    finally:
        engine.STREET_PAUSE = 0
    print("пауза перед улицей: OK")


def check_four_tables():
    """Мультитейблинг: один игрок (один профиль) сразу за 4 столами, раздачи идут вперемешку.
    На каждом столе фишки и итоги (ledger) сходятся сами по себе — столы друг другу не мешают."""
    rnd = random.Random(44)
    tables = []
    for k in range(4):
        t = Table(f"m{k}", small_blind=5, big_blind=10, min_buyin=100, max_buyin=100_000, game=["nlhe", "plo4", "nlhe", "plo5"][k])
        for i, (name, pid) in enumerate([("Ann", 1), ("Bob", 2 + k * 10), ("Cid", 3 + k * 10)]):
            p, err = t.add_player(f"t{k}{i}", name, 1000 + 100 * i, pid)
            assert not err, err
            p.connections = p.table_conns = 1
        tables.append(t)
    before = [total_chips(t) for t in tables]
    hands = [0] * 4
    for _ in range(4000):
        k = rnd.randrange(4)
        t = tables[k]
        if not t.running:
            if hands[k] >= 25 or not t.start_hand():
                continue
            hands[k] += 1
        if t.street_end_at is not None:
            t.street_end_at = 0
            t.tick()
            continue
        if t.runout:
            finish_runout(t)
            continue
        p = t.seats[t.actor]
        o = t.options(p)
        a = rnd.choice(["fold", "check" if o["check"] else "call", "call" if not o["check"] else "check"] + (["raise"] if o["raise"] else []))
        assert t.act(p, a, rnd.randint(o["min_to"], o["max_to"]) if a == "raise" else 0) is None
        assert total_chips(t) == before[k], "фишки потерялись"
    for k, t in enumerate(tables):
        assert total_chips(t) == before[k]
        rows = t.ledger_view()
        assert sum(r["profit"] for r in rows) == 0, ("итоги стола не сходятся", k, rows)
        assert next(p for p in t.players() if p.pid == 1).name == "Ann"
    print("один игрок за 4 столами:", hands, "раздач — фишки и итоги каждого стола сходятся")


def check_window_close():
    """Закрыл окно стола: через WINDOW_GRACE секунд кэш-стол — встал (в раздаче — карты сброшены, ушёл после раздачи),
    турнир — sit out. Вернулся раньше (window_gone_at сброшен) — остаётся. Фишки не теряются."""
    for in_hand in (False, True):
        t = Table("w", small_blind=5, big_blind=10, min_buyin=100, max_buyin=100_000)
        ps = []
        for i, name in enumerate(["Ann", "Bob", "Cid"]):
            p, err = t.add_player(f"w{i}", name, 1000, i + 1)
            assert not err, err
            p.connections = p.table_conns = 1
            ps.append(p)
        if in_hand:
            assert t.start_hand()
        before = total_chips(t)
        ann = ps[0]
        ann.table_conns = 0                                   # окно закрыто, лобби открыто (connections = 1)
        ann.window_gone_at = time.time() - engine.WINDOW_GRACE + 3
        t.tick()
        assert t.seats[ann.seat] is ann, "до конца ожидания сидит"
        ann.window_gone_at = time.time() - engine.WINDOW_GRACE - 1
        assert t.tick()
        if in_hand:
            assert ann.folded and ann.leaving and t.seats[ann.seat] is ann, "в раздаче: сброс, уйдёт после раздачи"
            for _ in range(50):
                if not t.running:
                    break
                if t.street_end_at is not None:
                    t.street_end_at = 0
                    t.tick()
                    continue
                if t.runout:
                    finish_runout(t)
                    continue
                q = t.seats[t.actor]
                t.act(q, "check" if t.options(q)["check"] else "call")
            assert not t.running
        assert t.seats[ann.seat] is None, "закрыл окно — встал из-за стола"
        assert total_chips(t) + t.book("Ann")["out"] == before, "фишки ушли в итоги, не потерялись"
        bob = ps[1]                                           # Bob обновил страницу: окно вернулось раньше срока
        bob.window_gone_at = None
        assert not t.tick() or t.seats[bob.seat] is bob
        assert t.seats[bob.seat] is bob
    # турнир: из-за стола не встаёт, а пропускает раздачи
    t = Table("wm", small_blind=5, big_blind=10, min_buyin=100, max_buyin=100_000, mtt=True)
    p, _ = t.add_player("m0", "Ann", 1000, 1)
    p.connections, p.table_conns = 1, 0
    p.window_gone_at = time.time() - engine.WINDOW_GRACE - 1
    assert t.tick() and p.away and t.seats[p.seat] is p and p.window_gone_at is None
    print("закрыл окно стола: кэш — встал (в раздаче после сброса), турнир — sit out, вернулся вовремя — сидит: OK")


def fuzz(games=3000, game="nlhe", bomb_bb=0, double_board=False, ante=0):
    """Тысячи случайных раздач со случайными ходами: фишки не теряются, ничего не ломается."""
    rnd = random.Random(1)
    for g in range(games):
        n = rnd.randint(2, 7)
        t = table_with(n, stacks=[rnd.choice([10, 37, 100, 250, 1000, 5000]) for _ in range(n)], game=game, bomb_bb=bomb_bb,
                       double_board=double_board)
        t.ante = ante and rnd.choice([1, ante, ante * 3])
        before = total_chips(t)
        for hand in range(rnd.randint(1, 6)):
            if not t.start_hand():
                break
            steps = 0
            while t.running:
                steps += 1
                assert steps < 200, "раздача не заканчивается"
                if t.street_end_at is not None:      # пауза перед улицей — «перематываем»
                    assert t.actor is None
                    t.street_end_at = 0
                    assert t.tick()
                    continue
                if t.runout:
                    assert t.actor is None
                    t.view(t.players()[0])
                    finish_runout(t)
                    continue
                p = t.seats[t.actor]
                o = t.options(p)
                choices = ["fold", "allin"] + (["check"] if o["check"] else ["call"])
                if o["raise"]:
                    choices += ["raise"] * 3
                a = rnd.choice(choices)
                amount = rnd.randint(o["min_to"], o["max_to"]) if a == "raise" else 0
                err = t.act(p, a, amount)
                assert err is None, (a, amount, o, err)
                if t.pot_limit and a == "raise":
                    assert amount <= o["max_to"] <= o["all_in_to"]
                if t.running and rnd.random() < 0.02:
                    other = rnd.choice(t.players())
                    t.fold_out_of_turn(other) if other.in_hand and not other.folded else None
                assert total_chips(t) == before, "фишки потерялись"
                assert all(p.stack >= 0 for p in t.players())
                if t.running:                                # банки в середине + ставки = весь банк
                    assert sum(t.pots_on_table()) + sum(p.bet for p in t.players()) == t.pot()
            if t.result and t.history:                       # выигрыши — не больше банка, у каждого > 0
                won = t.result.get("won", {})
                assert all(v > 0 for v in won.values()) and sum(won.values()) <= t.history[-1]["pot"], (won, t.history[-1]["pot"])
            t.view(t.players()[0])
            if t.history:
                assert all(e.get("a") in ("ante", "sb", "bb", "bomb", "fold", "check", "call", "bet", "raise")
                           for e in t.history[-1]["events"] if e["k"] == "act"), "ход без машинного типа"
                h = t.history_hand(t.history[-1]["no"], t.players()[0])
                assert sum(pl["end"] - pl["stack"] for pl in h["players"]) == 0, "фишки в истории не сходятся"
                t.history_list(t.players()[0])
        assert total_chips(t) == before
    print(f"случайные игры ({game}{', bomb ' + str(bomb_bb) + 'BB' if bomb_bb else ''}{', 2 доски' if double_board else ''}{', анте' if ante else ''}): {games} столов OK")


# ---------- All-in or Fold (AoF) ----------
def aof_table(n, stacks=None):
    """5-max AoF: блайнды 500/1000, стек 10 BB = 10 000."""
    t = Table("aof", small_blind=500, big_blind=1000, min_buyin=10_000, max_buyin=1_000_000, turn_seconds=10,
              seats=5, aof=True, aof_stack=10_000)
    for i in range(n):
        p, err = t.add_player(f"tok{i}", f"P{i}", 10_000)
        assert not err, err
        p.connections = p.table_conns = 1
        if stacks:
            p.stack = stacks[i]
            p.bought = t.book(p.name)["bought"] = stacks[i]
    return t


def books_balance(t):
    """Фишки не появляются и не исчезают: всё, что игроки взяли (вход + доливы), = за столом + унесли."""
    bought = sum(e["bought"] for e in t.ledger.values())
    out = sum(e["out"] for e in t.ledger.values())
    return bought == total_chips(t) + out


def check_aof_config():
    for kw in ({"game": "plo4"}, {"bomb_bb": 5}, {"double_board": True}, {"mtt": True}):
        try:
            Table("x", 500, 1000, 10_000, seats=5, aof=True, aof_stack=10_000, **kw)
        except ValueError:
            pass
        else:
            raise AssertionError(f"AoF с {kw} должен отказать")
    try:
        Table("x", 500, 1000, 10_000, seats=5, aof=True, aof_stack=1500)
    except ValueError:
        pass
    else:
        raise AssertionError("стек меньше 2 BB — отказ")
    t = aof_table(2)
    assert t.buyins == [10_000] and t.check_buyin(15_000)[1] and t.check_buyin(10_000) == (10_000, None)
    plain = table_with(2)                                   # обычный стол — без изменений
    assert not plain.aof and plain.start_hand()
    o = plain.options(plain.seats[plain.actor])
    assert o["aof"] is False and plain.act(plain.seats[plain.actor], "call") is None
    print("AoF: настройка (только холдем, без бомб-пота/двух досок/турнира), вход только 10 BB; обычные столы как раньше: OK")


def check_aof_actions():
    t = aof_table(5)
    before = total_chips(t)
    assert t.start_hand()
    p = t.seats[t.actor]                                    # UTG: перед ним только блайнд
    o = t.options(p)
    assert o["aof"] is True and not o["check"]
    for action, amount in (("call", 0), ("raise", 3000), ("raise", 10_000), ("bet", 2000), ("check", 0), ("dance", 0)):
        assert t.act(p, action, amount), (action, amount)  # всё, кроме Fold и All-in, сервер отклоняет
        assert t.seats[t.actor] is p and p.stack == 10_000
    assert t.act(p, "allin") is None and p.all_in and p.bet == 10_000
    q = t.seats[t.actor]                                    # перед ним олл-ин на весь его стек: Call = All-in — можно
    assert t.act(q, "call") is None and q.all_in
    while t.running and t.actor is not None:
        assert t.act(t.seats[t.actor], "fold") is None
    assert t.runout and t.actor is None                    # после префлопа ходить некому — карты открываются сами
    finish_runout(t)
    assert not t.running and total_chips(t) == before and books_balance(t)
    print("AoF: Call/Raise/Bet/суммы/Check при долге — отказ; Fold, All-in, Call-олл-ином — да; дальше докрутка: OK")


def check_aof_fold_to_bb():
    t = aof_table(5)
    before = total_chips(t)
    assert t.start_hand()
    bb = t.blind_players[1]
    while t.running:
        assert t.act(t.seats[t.actor], "fold") is None
    assert bb.stack == 10_000 + 500 and total_chips(t) == before and t.result["winners"] == [bb.seat]
    print("AoF: все сбросили до BB — он забирает блайнды: OK")


def check_aof_sb_shove_bb_covers():
    t = aof_table(2, stacks=[10_000, 25_000])               # у P1 выигрыш сверху стека — остаётся
    before = total_chips(t)
    assert t.start_hand()
    sb, bb = t.blind_players
    assert t.act(sb, "allin") is None and sb.all_in
    o = t.options(bb)
    assert o["call"] == t.avail(bb) < bb.stack and not o["check"]
    assert t.act(bb, "allin") is None                       # All-in = уравнять (в банк не больше 10 BB): лишнее не уходит
    assert bb.stack == 25_000 - sb.total and bb.total == 10_000 and bb.all_in and t.runout
    finish_runout(t)
    assert not t.running and total_chips(t) == before and books_balance(t)
    assert sorted(p.stack for p in t.players()) in ([0, 35_000], [10_000, 25_000], [15_000, 20_000]), [p.stack for p in t.players()]   # BB выиграл / делёж / SB выиграл
    print("AoF: SB олл-ин, у BB больше — All-in = колл на 10 BB, остальное остаётся у него: OK")


def check_aof_bb_check_short_sb():
    """Долить нечем (на балансе мало): игрок с коротким стеком не играет короткими — отходит (sit out) с сообщением,
    раздача идёт без него. Пополнил баланс и вернулся — долив и игра."""
    t = aof_table(3, stacks=[10_000, 10_000, 300])
    short = t.seats[2]
    pay = {"ok": False}
    t.pay_topup = lambda p, amount: p is not short or pay["ok"]
    before = total_chips(t)
    assert t.start_hand()
    assert short.away and not short.in_hand and short.stack == 300
    assert any("can't top up" in str(line) for line in t.log)
    while t.running:
        if t.runout:
            finish_runout(t)
            continue
        assert t.act(t.seats[t.actor], "fold") is None
    assert total_chips(t) == before and books_balance(t)
    pay["ok"] = True
    short.away = False
    assert t.start_hand() and short.in_hand and short.stack + short.total == t.aof_stack
    print("AoF: долить нечем — sit out без долива; баланс пополнен — долив и игра: OK")


def check_aof_side_pots():
    t = aof_table(4, stacks=[10_000, 25_000, 40_000, 10_000])
    before = total_chips(t)
    assert t.start_hand()
    while t.running and t.actor is not None:
        assert t.act(t.seats[t.actor], "allin") is None
    assert t.runout
    finish_runout(t)
    assert not t.running and total_chips(t) == before and books_balance(t)
    assert t.result["won"] and sum(t.result["won"].values()) <= 85_000
    biggest = t.seats[2]
    assert biggest.stack >= 15_000                          # больше второго стека никто не забирает: 15 000 сверху вернулось
    assert t.pot() == 0 and all(p.stack >= s0 - 10_000 for p, s0 in zip(t.seats[:4], [10_000, 25_000, 40_000, 10_000]))
    print("AoF: 4 олл-ина разными стеками — каждый рискует не больше 10 BB, фишки сходятся:", t.result["text"])


def check_aof_topup():
    t = aof_table(3, stacks=[0, 24_000, 6_000])             # проиграл всё / выиграл сверху / короткий
    a, b, c = t.seats[:3]
    assert books_balance(t) and not any(p.rebuy_until for p in t.players())
    assert t.start_hand()
    assert a.stack + a.total == 10_000 and b.stack + b.total == 24_000 and c.stack + c.total == 10_000
    assert a.bought == 10_000 and c.bought == 10_000          # долив записан как докупка: 0 + 10 000, 6 000 + 4 000
    assert t.topup == {"id": 1, "seats": {a.seat: 10_000, c.seat: 4_000}}       # браузеру: «↻ Rebuy +N» над местом
    assert t.view(a)["topup"] == t.topup
    assert t.ledger["p0"]["bought"] == 10_000 and t.ledger["p2"]["bought"] == 10_000 and books_balance(t)
    stacks = [p.stack for p in t.players()]
    t.auto_topup()                                          # посреди раздачи — ничего не меняется
    assert [p.stack for p in t.players()] == stacks
    while t.running:
        if t.actor is None:
            finish_runout(t)
            break
        assert t.act(t.seats[t.actor], "fold") is None
    assert books_balance(t)
    # отошёл / уходит / не на сайте — без долива
    for p, setup in ((a, lambda p: setattr(p, "away", True)), (b, lambda p: setattr(p, "leaving", True)),
                     (c, lambda p: setattr(p, "connections", 0))):
        setup(p)
    was = [p.stack for p in t.players()]
    t.auto_topup()
    assert [p.stack for p in t.players()] == was and books_balance(t)
    print("AoF: долив до 10 BB только между раздачами, выигранное сверху остаётся, долив = докупка в итогах, отошедшим — нет: OK")


def check_aof_bust_and_restart():
    """Двое за столом, один проиграл всё: нет окна докупки, следующая раздача начинается сама с доливом."""
    fixed_deck("As 2c Ad 3c  9h  Ks Qs Js  8h  Th  7h  4d")   # P0: AA, P1: 23 — P1 проигрывает всё
    t = aof_table(2)
    assert t.start_hand()
    sb, bb = t.blind_players
    assert t.act(sb, "allin") is None and t.act(bb, "allin") is None
    finish_runout(t)
    loser = next(p for p in t.players() if p.stack == 0)
    assert loser.rebuy_until is None                        # окна докупки в AoF нет
    t.next_hand_at = 0
    assert t.tick() and t.running and loser.stack + loser.total == 10_000 and books_balance(t)
    print("AoF: проиграл всё — без окна докупки, следующая раздача сама доливает: OK")


def check_aof_timeout():
    t = aof_table(3)
    assert t.start_hand()
    p = t.seats[t.actor]
    assert p.bank_pre == 0 and p.bank_post == 0
    t.deadline = 0
    assert t.tick()
    assert p.folded and t.timebank is None                  # без тайм-банка: сразу авто-Fold
    print("AoF: 10 с на ход без тайм-банка, время вышло — Fold: OK")


def check_aof_cap():
    """AoF «Max 10 BB each» (Саша 2026-11-30): стек может быть больше 10 BB, но за раздачу каждый кладёт в банк
    не больше 10 BB (блайнды входят). 30 BB против 30 BB: в банке 20 BB, проигравший остаётся с 20 BB."""
    deck_was = engine.new_deck
    for seed in range(6):
        fixed_deck(["As Kc Ad Kd  2h  7s 8s 9c  3d  Jh  4c  5c",          # у одного AA, у другого KK
                    "Kc As Kd Ad  2h  7s 8s 9c  3d  Jh  4c  5c"][seed % 2])
        t = aof_table(2, stacks=[30_000, 30_000])
        before = total_chips(t)
        assert t.start_hand()
        sb, bb = t.blind_players
        o = t.options(sb)
        assert o["all_in_to"] == 10_000 and o["call"] == 500
        assert t.act(sb, "allin") is None and sb.all_in and sb.stack == 20_000 and sb.total == 10_000
        assert t.options(bb)["call"] == 9_000
        assert t.act(bb, "allin") is None and bb.all_in and bb.stack == 20_000
        assert t.pot() == 20_000 and t.runout
        finish_runout(t)
        assert not t.running and total_chips(t) == before and books_balance(t)
        win, lose = (sb, bb) if "As" in sb.cards else (bb, sb)
        assert (win.stack, lose.stack) == (40_000, 20_000), (win.stack, lose.stack)
    engine.new_deck = deck_was
    # 3 игрока, все с запасом: банк 30 BB, у каждого не меньше стек − 10 BB
    t = aof_table(3, stacks=[12_000, 45_000, 30_000])
    before = total_chips(t)
    assert t.start_hand()
    while t.running and t.actor is not None:
        assert t.act(t.seats[t.actor], "allin") is None
    assert t.pot() == 30_000 and all(p.total == 10_000 for p in t.players())
    finish_runout(t)
    assert total_chips(t) == before and books_balance(t)
    assert t.seats[0].stack >= 2_000 and t.seats[1].stack >= 35_000 and t.seats[2].stack >= 20_000
    # короткие стеки (долив отключён — проверяем побочные банки движка): 3 000 / 6 000 / 30 000 / 30 000
    t = aof_table(4, stacks=[3_000, 6_000, 30_000, 30_000])
    t.topup_due = lambda p: False
    before = total_chips(t)
    assert t.start_hand()
    while t.running and t.actor is not None:
        assert t.act(t.seats[t.actor], "allin") is None
    assert [p.total for p in t.seats[:4]] == [3_000, 6_000, 10_000, 10_000] and t.pot() == 29_000
    finish_runout(t)
    assert total_chips(t) == before and books_balance(t)
    assert t.seats[2].stack >= 20_000 and t.seats[3].stack >= 20_000, "больше 10 BB никто не теряет"
    assert t.seats[0].stack <= 12_000 and t.seats[1].stack <= 6_000 + 3_000 + 6_000 * 2, "короткий выигрывает не больше своего банка"
    print("AoF «Max 10 BB each»: 30 BB против 30 BB — в банке 20 BB, проигравший с 20 BB; 3–4 игрока и побочные банки: OK")


def fuzz_aof(hands=2000):
    """Случайная игра AoF: случайные Fold / All-in / Check / Call / запрещённые ходы, уходы и возвраты. Сумма
    «взяли (вход + доливы) − унесли» всегда равна фишкам за столом."""
    rnd = random.Random(7)
    played = 0
    t = None
    while played < hands:
        if t is None or rnd.random() < 0.02:
            n = rnd.randint(2, 5)                         # стеки и больше 10 BB (выигранное сверху)
            t = aof_table(n, stacks=[rnd.choice([10_000, rnd.randint(1, 60_000)]) for _ in range(n)])
        start = None
        if not t.running:
            for p in t.players():
                if rnd.random() < 0.05:
                    p.away = not p.away
            if not t.start_hand():
                for p in t.players():
                    p.away = False
                continue
            played += 1
            start = {id(p): p.stack + p.total for p in t.players() if p.in_hand}   # после долива
        steps = 0
        while t.running:
            steps += 1
            assert steps < 60, "раздача не заканчивается"
            if t.runout:
                assert t.actor is None
                finish_runout(t)
                continue
            if t.street_end_at is not None:
                t.street_end_at = 0
                assert t.tick()
                continue
            assert t.street == "preflop", "в AoF после префлопа ходов нет"
            p = t.seats[t.actor]
            o = t.options(p)
            bad = rnd.choice([("raise", rnd.randint(1, 30_000)), ("bet", 5000), ("call", 0) if o["call"] < t.avail(p) else ("dance", 0)])
            assert t.act(p, *bad) is not None
            a = rnd.choice(["fold", "allin", "allin"] + (["check"] if o["check"] else []) + (["call"] if o["call"] >= t.avail(p) else []))
            assert t.act(p, a) is None, (a, o)
            assert books_balance(t), "фишки появились или пропали"
            assert all(q.total <= t.aof_stack for q in t.players()), "в банк больше 10 BB за раздачу"
        assert books_balance(t) and all(p.stack >= 0 for p in t.players())
        if start:                                         # за раздачу никто не проиграл больше 10 BB (доливы — до раздачи)
            for p in t.players():
                if id(p) in start:
                    assert start[id(p)] - p.stack <= t.aof_stack, (start[id(p)], p.stack)
        if rnd.random() < 0.03 and len(t.players()) > 2:
            t.leave(rnd.choice(t.players()))
            assert books_balance(t)
    print(f"AoF случайные раздачи: {hands} — взяли = за столом + унесли: OK")


def snapshot_at_hand_end():
    """Снимок кэш-стола, сделанный в конце раздачи (on_hand_end -> сохранение), не считает банк дважды:
    банк уже в стеке победителя, вложенное в раздачу больше не прибавляется."""
    t = aof_table(3)
    seen = []
    t.on_hand_end = lambda h: seen.append(sum(ps["stack"] for ps in t.cash_snapshot()["players"]))
    total = sum(p.stack for p in t.players())
    assert t.start_hand()
    mid = sum(ps["stack"] for ps in t.cash_snapshot()["players"])
    assert mid == total, "посреди раздачи: стек + вложенное"
    while t.running:
        p = t.seats[t.actor]
        assert t.act(p, "fold") is None
    assert seen == [total], (seen, total)
    assert sum(ps["stack"] for ps in t.cash_snapshot()["players"]) == total
    print("снимок стола в конце раздачи: банк не считается дважды: OK")


def rabbit_hunt():
    """Rabbit hunt: раздача кончилась до ривера — «кролик» это ровно те карты, что пришли бы при игре (та же колода,
    со сжигаемыми). До нажатия их нет ни в одном виде стола и ни в одной истории; нажать может только сидящий,
    один раз, в первые RABBIT_SECS секунд; новая раздача кролика убирает. После ривера и олл-ина кролика нет."""
    rnd = random.Random(5)
    def play(t, fold_at):
        """Все коллируют/чекают; на улице fold_at — все, кроме одного, сбрасывают (None — до вскрытия)."""
        while t.running:
            if t.street_end_at is not None:
                t.street_end_at = 0
                t.tick()
                continue
            p = t.seats[t.actor]
            o = t.options(p)
            if t.street == fold_at and len(t.active()) > 1:
                assert t.act(p, "fold") is None
            else:
                assert t.act(p, "check" if o["check"] else "call") is None
    for game, kw, n in (("nlhe", {}, 3), ("nlhe", {}, 2), ("plo5", {"bomb_bb": 5, "double_board": True}, 4)):
        for fold_at in ("preflop", "flop", "turn"):
            if kw.get("bomb_bb") and fold_at == "preflop":
                continue                                   # бомб-пот начинается сразу с флопа
            deck = REAL_DECK()
            rnd.shuffle(deck)
            engine.new_deck = lambda: list(deck)
            full = table_with(n, game=game, **kw)          # та же колода, сыграли до ривера
            assert full.start_hand()
            play(full, None)
            assert len(full.board) == 5 and full.rabbit is None, "дошли до ривера — кролика нет"
            t = table_with(n, game=game, **kw)
            assert t.start_hand()
            play(t, fold_at)
            assert len(t.board) < 5 and t.rabbit
            r = t.rabbit
            assert t.board + r["board"] == full.board, (fold_at, t.board, r["board"], full.board)
            if kw.get("double_board"):
                assert t.board2 + r["board2"] == full.board2
            secret = set(r["board"] + r["board2"])
            viewers = list(t.players()) + [None]
            for v in viewers:                              # до нажатия карт кролика не видит никто
                blob = json.dumps(t.view(v)) + json.dumps(t.history_hand(t.hand_no, v)) + json.dumps(t.history_list(v))
                assert not any(f'"{c}"' in blob for c in secret), (fold_at, v and v.name)
                if v is not None:
                    assert t.view(v)["rabbit"] == {"left": t.view(v)["rabbit"]["left"]} and t.view(v)["rabbit"]["left"] > 0
            assert t.view(None)["rabbit"] is None, "зритель кнопку не видит"
            ghost = engine.Player("x", "Ghost", 0, 100)
            assert t.rabbit_hunt(ghost, time.time()), "не сидит за столом — нельзя"
            hunter = t.players()[-1]
            r["until"] = time.time() - 0.1
            assert t.rabbit_hunt(hunter, time.time()) and not r["by"], "время вышло — нельзя"
            r["until"] = time.time() + 3
            assert t.rabbit_hunt(hunter, time.time()) is None and r["by"] == hunter.name
            other = t.players()[0]
            assert t.rabbit_hunt(other, time.time()) is None and r["by"] == hunter.name, "второе нажатие ничего не меняет"
            for v in viewers:
                rv = t.view(v)["rabbit"]
                assert rv["by"] == hunter.name and rv["board"] == r["board"], "открытого кролика видят все"
            h = t.history_hand(t.hand_no, None)
            assert h["rabbit"]["board"] == r["board"] and h["events"][-1]["k"] == "rabbit"
            t.next_hand_at = 0
            assert t.start_hand() and t.rabbit is None and t.view(None)["rabbit"] is None
    # олл-ин с открытием доски до конца — кролика нет
    engine.new_deck = REAL_DECK
    t = table_with(2)
    assert t.start_hand()
    assert t.act(t.seats[t.actor], "allin") is None and t.act(t.seats[t.actor], "call") is None
    finish_runout(t)
    assert len(t.board) == 5 and t.rabbit is None
    print("Rabbit hunt: те же карты, что пришли бы; до нажатия не видны; один раз, только сидящим, 4 с: OK")


def auto_offload():
    """Auto offload: после раздачи всё сверх бай-ина (AoF — сверх стека) — в очередь на баланс; без баланса и в турнире
    не работает; фишки сходятся (за столом + ушло = было)."""
    t = table_with(3)
    a, b, c = t.players()
    for p in (a, b):
        p.paid, p.pid, p.offload = True, 10 + p.seat, True
    c.paid, c.pid, c.offload = False, 99, True                   # сел бесплатно (баланс выключен) — offload не работает
    a.offload_level = b.offload_level = c.offload_level = 1000
    b.stack -= 400
    a.stack += 400                                              # у A 1400 (из них 400 «лишние»)
    total = sum(p.stack for p in t.players())
    assert t.start_hand()
    while t.running:
        p = t.seats[t.actor]
        assert t.act(p, "fold") is None
    after = sum(p.stack for p in t.players())
    out = sum(x[1] for x in t.cashouts if x[2] == "offload")
    assert after + out == total, "фишки не появились и не пропали"
    assert all(p.stack <= 1000 for p in (a, b)) and c.offload and not any(x[0] == 99 for x in t.cashouts)
    assert t.offloaded and all(t.view(p)["you"].get("offloaded", {}).get("amount") == t.offloaded["seats"].get(p.seat)
                               for p in t.players() if p.seat in t.offloaded["seats"])
    others = [p for p in t.players() if p.seat not in t.offloaded["seats"]]
    assert all("offloaded" not in t.view(p)["you"] for p in others), "сколько ушло — видит только сам"
    assert t.view(None)["seats"][a.seat]["offload"] and not t.view(None)["seats"][c.seat]["offload"], "значок видят все"
    # докупка: уровень — сумма докупки
    b.stack = 0
    assert t.rebuy(b, 1500) is None and b.offload_level == 1500
    # AoF: держит ровно стек AoF
    f = aof_table(2, stacks=[10_000, 30_000])
    x, y = f.players()
    y.paid, y.pid, y.offload = True, 7, True
    f.auto_offload()
    assert y.stack == 10_000 and f.cashouts == [(7, 20_000, "offload")]
    # турнир — никогда
    m = Table("m1-1", 5, 10, min_buyin=10, max_buyin=10**6, mtt=True)
    q, _ = m.add_player("tq", "Q", 5000)
    q.paid, q.pid, q.offload, q.offload_level = True, 5, True, 100
    m.auto_offload()
    assert q.stack == 5000 and not m.cashouts
    print("Auto offload: сверх бай-ина — на баланс, сумму видит только сам, значок — все, AoF и докупка, не в турнире: OK")


if __name__ == "__main__":
    check_hands()
    check_heads_up()
    check_heads_up_table()
    check_blind_seats()
    check_double_board_tiny_split()
    check_ante_basic()
    check_ante_short()
    check_ante_allin_everyone()
    check_ante_refund()
    check_ante_heads_up()
    check_side_pots()
    check_net_side_pot()
    check_uncontested_side_pot()
    check_incomplete_raise()
    check_everyone_allin_runs_out()
    check_timeout_and_away()
    check_buyin()
    check_cover_allin()
    check_refund()
    check_ledger()
    check_history()
    check_kick_and_lobby()
    check_time_chips()
    check_badbeat()
    check_street_pause()
    check_omaha()
    check_double_board()
    check_rebuy_wait()
    check_show_cards()
    check_show_privacy()
    check_four_tables()
    check_window_close()
    check_aof_config()
    check_aof_actions()
    check_aof_fold_to_bb()
    check_aof_sb_shove_bb_covers()
    check_aof_bb_check_short_sb()
    check_aof_side_pots()
    check_aof_cap()
    check_aof_topup()
    check_aof_bust_and_restart()
    check_aof_timeout()
    engine.new_deck = REAL_DECK
    fuzz_aof()
    snapshot_at_hand_end()
    rabbit_hunt()
    auto_offload()
    fuzz()
    fuzz(500, game="plo4")
    fuzz(500, game="plo5", bomb_bb=5)
    fuzz(500, game="plo5", bomb_bb=5, double_board=True)
    fuzz(1000, ante=4)                           # анте и маленькие стеки
    fuzz(300, game="plo4", ante=4)
    engine.STREET_PAUSE = 1
    fuzz(1000)                                   # то же самое, но с паузой перед каждой улицей
    check_stats_fields()
    check_cash_restore()
    check_broke_stands_up()
    check_junk_amounts()
    check_frontend()
    import test_fair                             # честная перемешка: секреты игроков и доказательства
    test_fair.main()
    import test_blackjack                        # казино: блэкджек (правила, стол, деньги)
    test_blackjack.main()
    import test_rush                             # казино: Diddy Rush (множители, полоса машины, доказательство)
    test_rush.main()
    import test_slot                             # казино: Le Diddy (группы, каскады, бонусы, честность, RTP)
    test_slot.main()
    import test_mtt                              # турниры: турниры ботов от начала до конца
    test_mtt.main()
    import test_accounts                         # аккаунты: вход, пароли, код приглашения
    test_accounts.main()
    print("ВСЁ ХОРОШО")
