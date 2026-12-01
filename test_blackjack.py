"""Проверки блэкджека: правила, подсчёт рук и выплаты.
Запуск: .venv/bin/python test_blackjack.py   (его же запускает test_engine.py)"""
import blackjack as bj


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


def main():
    check_values()
    check_dealer()
    check_split_double()
    check_payouts()
    print("блэкджек ok")


if __name__ == "__main__":
    main()
