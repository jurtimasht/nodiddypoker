"""Блэкджек: правила и подсчёт. Ни сети, ни базы (как engine.py и tournament.py).

Правила (решения Саши 2026-12-01, план architect_casino-blackjack_2026-12-01):
- 6 колод; блэкджек платит 3:2; крупье стоит на мягких 17 (S17);
- крупье берёт закрытую карту и подглядывает (peek) при тузе или десятке: блэкджек крупье — раунд сразу кончается;
- double на любых двух картах, и после split тоже;
- split до 4 рук; тузы делятся один раз и получают по одной карте; 21 после split — не блэкджек;
- страховка при тузе у крупье: половина ставки, платит 2:1; surrender нет.

Карта — строка из двух знаков, как в покере: "As", "Td", "7h". Масть на счёт не влияет."""

TEN = "TJQK"
MAX_HANDS = 4               # после сплитов у одного места не больше 4 рук


def card_value(card):
    """Очки карты: туз 11 (или 1, это решает hand_value), картинки и десятка — 10."""
    r = card[0]
    if r == "A":
        return 11
    if r in TEN:
        return 10
    return int(r)


def hand_value(cards):
    """(сумма, мягкая ли рука). Мягкая — туз считается за 11 и рука ещё не перебрала."""
    total = sum(card_value(c) for c in cards)
    aces = sum(c[0] == "A" for c in cards)
    while total > 21 and aces:              # туз из 11 становится 1, пока есть перебор
        total -= 10
        aces -= 1
    return total, aces > 0


def is_blackjack(cards, split=False):
    """Блэкджек — туз и десятка первыми двумя картами. После split это просто 21."""
    return not split and len(cards) == 2 and hand_value(cards)[0] == 21


def busted(cards):
    return hand_value(cards)[0] > 21


def dealer_hits(cards):
    """Крупье берёт карту до 17; на любых 17, и мягких тоже, стоит."""
    return hand_value(cards)[0] < 17


def dealer_peeks(up):
    """Подглядывает под закрытую карту, когда открыт туз или десятка."""
    return card_value(up) in (10, 11)


def same_value(a, b):
    """Пара для split: карты с одинаковыми очками (K и Q — тоже пара)."""
    return card_value(a) == card_value(b)


def can_split(cards, split_aces, hands_count):
    """Split: две карты одной цены, всего рук меньше MAX_HANDS, и это не рука из разделённых тузов (их не делят снова)."""
    return len(cards) == 2 and same_value(*cards) and hands_count < MAX_HANDS and not split_aces


def can_double(cards, split_aces):
    """Double на любых двух картах (и после split), кроме разделённых тузов: им дают ровно одну карту."""
    return len(cards) == 2 and not split_aces


def can_hit(cards, split_aces):
    """Брать можно, пока меньше 21. Разделённые тузы получают одну карту и стоят."""
    return hand_value(cards)[0] < 21 and not split_aces


def payout(cards, bet, dealer, split=False):
    """Сколько вернуть игроку за руку (ставка + выигрыш; 0 — проиграл). bet — вся ставка на руке (с double).
    Ставки кратны 100, поэтому 3:2 всегда целое."""
    mine, theirs = is_blackjack(cards, split), is_blackjack(dealer)
    if busted(cards):
        return 0                            # перебор проигрывает всегда, даже если крупье потом переберёт
    if mine and theirs:
        return bet                          # оба блэкджека — ничья
    if mine:
        return bet + bet * 3 // 2           # 3:2
    if theirs:
        return 0
    me, dealer_total = hand_value(cards)[0], hand_value(dealer)[0]
    if dealer_total > 21 or me > dealer_total:
        return 2 * bet
    if me == dealer_total:
        return bet
    return 0


def insurance_payout(insurance, dealer):
    """Страховка платит 2:1, если у крупье блэкджек (возвращается и сама страховка)."""
    return 3 * insurance if insurance and is_blackjack(dealer) else 0


def outcome(cards, bet, dealer, split=False):
    """Слово для истории и экрана: blackjack / win / push / lose / bust."""
    if busted(cards):
        return "bust"
    got = payout(cards, bet, dealer, split)
    if got == 0:
        return "lose"
    if got == bet:
        return "push"
    return "blackjack" if is_blackjack(cards, split) else "win"

