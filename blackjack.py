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


# ================= стол =================
# Стол двигает раунд по фазам, но деньги сам не трогает: перед каждым списанием он просит «банк» (bank) записать
# движение, и только если запись удалась, меняет стол. Банк на сервере — база (profiles.py), в тестах — словарь.
# Банк умеет:
#   available(pid) -> сколько фишек на балансе;
#   open_round(ref, moves, info)   — ставки раунда одной транзакцией (moves: [(pid, −сумма, "bj_bet")]);
#   charge(ref, pid, amount, reason) — доплата за double / split / страховку;
#   close_round(ref, moves, result) — выплаты раунда (+суммы, "bj_win") одной транзакцией, раунд закрыт;
#   void_round(ref)                 — раунд отменён: вернуть всё, что списано с этим ref;
#   shoe_open(record) / shoe_close(proof) — башмак начат (замок и зерно сервера — в базу, под замком) / закрыт.
# Не хватает фишек — банк бросает Short(pid): ничего не записано.
import collections
import secrets
import time

import fair

SEATS = 7
BET_CAP = 10 ** 12      # предохранитель от нелепых чисел; настоящий предел — баланс игрока (Саша: «dont limit the bets»)
CARD_ANIM = 0.3         # столько секунд браузер показывает полёт одной карты: таймеры хода стартуют после раздачи
MAX_SEATS = 3           # сколько мест может занять один игрок (решение Саши: можно больше одного; 3 — чтобы раунд не тянулся)
BET_TIME = 15           # секунд на ставки после конца раунда (решение Саши); поставили все — раздаём сразу
TURN_TIME = 15          # секунд на решение; вышло — Stand
INSURANCE_TIME = 8      # секунд на страховку (всем сразу); нет ответа — без страховки
RESULT_TIME = 4         # сколько показываем итог раунда
DEALER_STEP = 0.8       # пауза между картами крупье (чтобы было видно, как он берёт)
CUT = 0.75              # пластиковая карта: дошли до 75 % башмака — доигрываем раунд, потом новый башмак
OFFLINE_GRACE = 90      # ушёл с сайта (нет ни одной вкладки) дольше этого — встаёт (после раунда); сервер может дать своё
HISTORY = 50            # сколько последних раундов помнит стол
SHOES_KEEP = 10         # сколько доказательств закрытых башмаков держим


class Short(Exception):
    """Не хватает фишек на балансе: движение не записано."""

    def __init__(self, pid):
        super().__init__(f"not enough chips: {pid}")
        self.pid = pid


class ShoeEmpty(Exception):
    """Башмак кончился посреди раунда (почти невозможно: после пластиковой карты остаётся 78 карт)."""


class Shoe:
    """Башмак: карты по порядку, первая сжигается. dealt — что ушло: (место в башмаке, карта)."""

    def __init__(self, cards, no, shuffle=None):
        self.cards, self.no, self.shuffle = list(cards), no, shuffle
        self.pos = 1
        self.cut = int(len(self.cards) * CUT)
        self.dealt = [(0, self.cards[0])]          # сожжённая карта
        self.aborted = []                          # перемешки, отменённые до этого башмака (кто-то не раскрыл секрет)

    def draw(self):
        if self.pos >= len(self.cards):
            raise ShoeEmpty()
        card = self.cards[self.pos]
        self.dealt.append((self.pos, card))
        self.pos += 1
        return card

    @property
    def done(self):
        return self.pos >= self.cut

    def info(self):
        s = self.shuffle
        return {"no": self.no, "left": len(self.cards) - self.pos, "cut": len(self.cards) - self.cut,
                "id": s.id.hex() if s else "", "lock": s.root.hex() if s else "", "fp": s.fingerprint() if s else ""}

    def record(self, table):
        """Что записать в базу при начале башмака: из этого после сбоя можно собрать доказательство."""
        s = self.shuffle
        return {"id": s.id.hex(), "table": table, "no": self.no, "lock": s.root.hex(), "server_seed": s.server_seed.hex(),
                "fp": s.fingerprint(), "aborted": self.aborted,
                "seeds": [{"seat": x, "name": s.people[x]["name"], "by": s.by[x], "hash": s.hashes[x].hex(),
                           "seed": s.seeds[x].hex()} for x in sorted(s.people)]}

    def proof(self):
        """Доказательство закрытого башмака (server_seed открыт)."""
        if not self.shuffle:
            return None
        return self.shuffle.proof(self.dealt) | {"aborted": self.aborted}


class Hand:
    def __init__(self, bet, cards=None, split=False, split_aces=False):
        self.bet, self.cards = bet, list(cards or [])
        self.split, self.split_aces = split, split_aces
        self.doubled = False
        self.done = False
        self.result = None              # blackjack / win / push / lose / bust — после раунда
        self.paid = 0

    def value(self):
        return hand_value(self.cards)

    def view(self):
        total, soft = self.value()
        return {"cards": list(self.cards), "bet": self.bet, "value": total, "soft": soft and total < 21,
                "done": self.done, "split": self.split, "doubled": self.doubled,
                "blackjack": is_blackjack(self.cards, self.split), "result": self.result, "paid": self.paid}


class Seat:
    def __init__(self, pid, name, avatar=None):
        self.pid, self.name, self.avatar = pid, name, avatar
        self.token = secrets.token_hex(16)     # для обмена секретами башмака (как место в покере)
        self.bet = 0                    # ставка на следующий раунд (пока только намерение, баланс не тронут)
        self.last_bet = 0               # для «Repeat bet»
        self.hands = []                 # руки в этом раунде (пусто — не играет)
        self.insurance = None           # None — не спрашивали / не ответил; 0 — отказался; N — купил
        self.charged = 0                # сколько списано в этом раунде (ставки, double, split, страховка)
        self.stake = 0                  # начальная ставка этого раунда
        self.online = True
        self.offline_since = None
        self.grace = OFFLINE_GRACE
        self.leaving = False            # встанет после раунда

    @property
    def playing(self):
        return bool(self.hands)


class Table:
    """Общий стол блэкджека. Фазы: idle → betting → (shuffle) → insurance? → turns → dealer → done → betting …"""

    def __init__(self, code, bank, name="Blackjack", min_bet=100, max_bet=None, step=100, seats=SEATS,
                 rand=secrets.token_bytes):
        self.code, self.bank, self.name = code, bank, name
        self.min_bet, self.step = min_bet, step
        self.max_bet = max_bet or None          # None — без верхнего предела (только баланс)
        self.seats = [None] * seats
        self.rand = rand
        self.phase = "idle"
        self.deadline = None
        self.round_no = 0
        self.ref = None                 # "bj1:17" — им подписаны все движения денег раунда
        self.dealer = []                # карты крупье; вторая закрыта, пока hole_shown = False
        self.hole_shown = False
        self.turn = None                # (место, номер руки), чей ход
        self.n = 0                      # номер хода: двойной клик и старая вкладка присылают старый номер
        self.shoe = None
        self.shoe_no = 0
        self.shuffle = None             # перемешка, которая идёт сейчас (обмен секретами)
        self.aborted = []               # отменённые перемешки для следующего башмака
        self.round_cards = []           # (место в башмаке, карта) этого раунда
        self.history = collections.deque(maxlen=HISTORY)
        self.proofs = collections.OrderedDict()    # id башмака -> доказательство (только закрытые)
        self.version = 0                # меняется при каждом изменении — сервер по нему понимает, что пора разослать
        self.anim_until = 0.0           # до какого времени браузеры показывают полёт карт: таймеры начинаются после
        self.paused = False             # сбой, который не удалось даже отменить: стол стоит до перезапуска
        self.on_error = None            # сервер: куда писать сбои (log_error)

    # ---------- места ----------
    def seat_of(self, pid):
        """Первое место игрока (или None)."""
        mine = self.seats_of(pid)
        return mine[0] if mine else None

    def seats_of(self, pid):
        """Все места игрока: один человек может играть до MAX_SEATS рук сразу, каждое место — своя ставка и ход."""
        return [i for i, s in enumerate(self.seats) if s is not None and s.pid == pid]

    def players(self):
        return [s for s in self.seats if s is not None]

    def sit(self, pid, name, seat=None, avatar=None):
        """Сесть (ещё на одно место — тоже). Посреди раунда можно: играешь со следующего. Возвращает (место, ошибка)."""
        if len(self.seats_of(pid)) >= MAX_SEATS:
            return None, f"You can take at most {MAX_SEATS} seats."
        if seat is None:
            seat = next((i for i, s in enumerate(self.seats) if s is None), None)
            if seat is None:
                return None, "The table is full."
        if not isinstance(seat, int) or isinstance(seat, bool) or not 0 <= seat < len(self.seats):
            return None, "No such seat."
        if self.seats[seat] is not None:
            return None, "This seat is taken."
        self.seats[seat] = Seat(pid, name, avatar)
        self.version += 1
        return seat, None

    def leave(self, pid, now, seat=None):
        """Встать с места seat (None — со всех своих). Если идёт его рука — встанет после раунда (руки — Stand,
        деньги на столе доиграют)."""
        mine = self.seats_of(pid)
        if seat is not None:
            if not isinstance(seat, int) or isinstance(seat, bool) or seat not in mine:
                return "You are not at this seat."
            mine = [seat]
        if not mine:
            return "You are not at this table."
        for i in mine:
            s = self.seats[i]
            s.bet = 0
            if s.playing:
                self._leaving(i, now)
            else:
                self.seats[i] = None
        self.version += 1
        return None

    def set_online(self, pid, online, now, grace=None):
        """Сервер говорит, есть ли у игрока хоть одна вкладка сайта. Нет дольше grace секунд — встаёт (со всех мест)."""
        for i in self.seats_of(pid):
            s = self.seats[i]
            if online:
                s.online, s.offline_since = True, None
            elif s.online:
                s.online, s.offline_since = False, now
            if grace is not None:
                s.grace = grace

    # ---------- действия игрока ----------
    def act(self, pid, msg, now):
        """Действие из браузера: {"type": bet|insurance|hit|stand|double|split, ...}. Возвращает текст ошибки или None.
        Деньги: сначала банк записывает списание, потом меняется стол. Не хватило — ничего не поменялось."""
        if not isinstance(msg, dict):
            return "Bad request."
        if self.paused:
            return "The table is stopped. Try again later."
        try:
            return self._act(pid, msg, now)
        except Exception as exc:            # noqa: BLE001 — Short ловится внутри; остальное — отмена раунда с возвратом
            self._fault("act", exc, now)
            return "Something went wrong — the round was cancelled and bets returned."

    def _act(self, pid, msg, now):
        kind = msg.get("type")
        mine = self.seats_of(pid)
        if not mine:
            return "Take a seat first."
        if kind == "bets":                                  # все мои ставки одним сообщением: {"bets": {место: сумма}}
            return self._bets(pid, msg.get("bets"), now)
        if kind in ("hit", "stand", "double", "split"):
            # ход — за то место, чья сейчас очередь (если оно моё)
            if self.phase != "turns" or not self.turn or self.turn[0] not in mine:
                return "It is not your turn."
            return self._move(self.turn[0], kind, msg.get("n"), now)
        # ставка и страховка — на конкретное место; одно место — можно не указывать
        seat = msg.get("seat", mine[0] if len(mine) == 1 else None)
        if not isinstance(seat, int) or isinstance(seat, bool) or seat not in mine:     # 1.0 == 1 в Python — только int
            return "Choose your seat."
        s = self.seats[seat]
        if kind == "bet":
            return self._bet(s, msg.get("amount"), now)
        if kind == "insurance":
            return self._insurance(s, msg.get("value"), now)
        return "Unknown action."

    def _bet_problem(self, s, amount):
        """Можно ли поставить amount на место s (без проверки баланса). Ошибка или None."""
        if self.phase not in ("idle", "betting", "done"):
            return "Wait for the next round."
        if s.leaving:
            return "You are leaving this table."
        if not isinstance(amount, int) or isinstance(amount, bool):
            return "Enter the bet as a whole number."
        if amount == 0:
            return None                                 # 0 — убрать ставку с места
        if amount < self.min_bet or amount > (self.max_bet or BET_CAP):
            return f"Bet {self.min_bet:,} … {self.max_bet:,}." if self.max_bet else f"The bet starts at {self.min_bet:,}."
        if amount % self.step:
            return f"The bet must be a multiple of {self.step}."
        return None

    def _bet(self, s, amount, now):
        return self._bets(s.pid, {self.seats.index(s): amount}, now)

    def _bets(self, pid, wanted, now):
        """Ставки сразу на несколько моих мест (Саша: разложить фишки по кругам и нажать Place bet ОДИН раз).
        Всё или ничего: одна ошибка или не хватает баланса на все ставки вместе — не меняется ни одна.
        Деньги ещё не списываются (это при раздаче, одной записью раунда), но сумма всех моих ставок ≤ баланса."""
        mine = self.seats_of(pid)
        if not isinstance(wanted, dict) or not wanted or len(wanted) > len(self.seats):
            return "Bad request."
        clean = {}
        for key, amount in wanted.items():
            try:
                seat = int(key) if isinstance(key, str) and key.isdigit() else key
            except ValueError:
                return "Choose your seat."
            if not isinstance(seat, int) or isinstance(seat, bool) or seat not in mine:
                return "Choose your seat."
            error = self._bet_problem(self.seats[seat], amount)
            if error:
                return error
            clean[seat] = amount
        total = sum(clean.get(i, self.seats[i].bet) for i in mine)
        if total and self.bank.available(pid) < total:
            return "Not enough balance."
        for seat, amount in clean.items():
            self.seats[seat].bet = amount
        if self.phase == "idle" and any(clean.values()):
            self.phase, self.deadline = "betting", now + BET_TIME
        self.version += 1
        return None

    def _insurance(self, s, value, now):
        if self.phase != "insurance" or not s.playing or s.insurance is not None:
            return "Insurance is not offered now."
        if not isinstance(value, bool):
            return "Bad request."
        if value:
            cost = s.hands[0].bet // 2
            try:
                self.bank.charge(self.ref, s.pid, cost, "bj_insurance")
            except Short:
                return "Not enough balance."
            s.insurance, s.charged = cost, s.charged + cost
        else:
            s.insurance = 0
        self.version += 1
        if all(x.insurance is not None for x in self.players() if x.playing):
            self._after_insurance(now)
        return None

    def _move(self, i, kind, n, now):
        if self.phase != "turns" or not self.turn or self.turn[0] != i:
            return "It is not your turn."
        if n != self.n or isinstance(n, bool):
            return "It is not your turn."        # старый номер хода: двойной клик или вторая вкладка
        s = self.seats[i]
        h = s.hands[self.turn[1]]
        if kind == "stand":
            h.done = True
        elif kind == "hit":
            if not can_hit(h.cards, h.split_aces):
                return "You can't take a card."
            h.cards.append(self._draw())
        elif kind == "double":
            if not can_double(h.cards, h.split_aces):
                return "You can double only on two cards."
            try:
                self.bank.charge(self.ref, s.pid, h.bet, "bj_double")
            except Short:
                return "Not enough balance."
            s.charged += h.bet
            h.bet *= 2
            h.doubled = True
            h.cards.append(self._draw())
            h.done = True
        elif kind == "split":
            if not can_split(h.cards, h.split_aces, len(s.hands)):
                return "You can't split this hand."
            try:
                self.bank.charge(self.ref, s.pid, h.bet, "bj_split")
            except Short:
                return "Not enough balance."
            s.charged += h.bet
            aces = h.cards[0][0] == "A"
            other = Hand(h.bet, [h.cards.pop()], split=True, split_aces=aces)
            h.split, h.split_aces = True, aces
            s.hands.insert(self.turn[1] + 1, other)
            h.cards.append(self._draw())
            other.cards.append(self._draw())
        self.n += 1
        self.version += 1
        new = {"hit": 1, "double": 1, "split": 2}.get(kind, 0)
        if new:
            self.anim_until = max(self.anim_until, now) + CARD_ANIM * new      # новая карта долетит — потом таймер
        self._advance(now)
        return None

    # ---------- ход раунда ----------
    def _draw(self):
        card = self.shoe.draw()
        self.round_cards.append((self.shoe.pos - 1, card))
        return card

    def tick(self, now):
        """Таймеры. Сервер зовёт 4 раза в секунду. Сбой внутри раунда — раунд отменён, ставки вернули."""
        if self.paused:
            return
        try:
            self._tick(now)
        except Exception as exc:            # noqa: BLE001 — любой сбой: раунд отменить, а не висеть каждый такт
            self._fault("tick", exc, now)

    def _fault(self, where, exc, now):
        """Сбой посреди раунда (база, нехватка карт, ошибка в коде): раунд отменён с возвратом (решение Саши), в журнал.
        Если не удалась и отмена — стол на паузу: больше ничего не делает (деньги вернёт bj_recover при перезапуске)."""
        if not isinstance(exc, ShoeEmpty) and self.on_error:
            self.on_error(f"blackjack {self.code} {where}", exc)
        try:
            self.void("shoe" if isinstance(exc, ShoeEmpty) else "error", now)
        except Exception as exc2:           # noqa: BLE001
            if self.on_error:
                self.on_error(f"blackjack {self.code} void", exc2)
            self.paused = True
            self.phase, self.deadline, self.turn = "paused", None, None
            self.version += 1

    def _tick(self, now):
        self._drop_offline(now)
        late = self.deadline is not None and now >= self.deadline
        if self.phase == "betting":
            seated = [s for s in self.players() if not s.leaving]
            if late or (seated and all(s.bet for s in seated)):
                if not any(s.bet for s in seated):
                    self._idle()
                elif self.shoe is None or self.shoe.done:
                    self._start_shuffle(now)
                else:
                    self._deal(now)
        elif self.phase == "shuffle":
            phase = self.shuffle.step(now)
            if phase == "ready":
                self.shoe_no += 1
                self.shoe = Shoe(self.shuffle.cards(), self.shoe_no, self.shuffle)
                self.shoe.aborted, self.aborted = self.aborted, []
                self.shuffle = None
                self.bank.shoe_open(self.shoe.record(self.code))
                self._deal(now)
            elif phase == "aborted":
                silent = self.shuffle.silent()
                self.aborted.append({"reason": "seed not revealed: " + ", ".join(self.shuffle.people[x]["name"] for x in silent)})
                self._start_shuffle(now, excluded={self.shuffle.people[x]["token"] for x in silent})
            if phase:
                self.version += 1
        elif self.phase == "insurance" and late:
            for s in self.players():
                if s.playing and s.insurance is None:
                    s.insurance = 0
            self._after_insurance(now)
        elif self.phase == "turns" and late:
            i, k = self.turn
            self.seats[i].hands[k].done = True             # время вышло — Stand
            self.n += 1
            self.version += 1
            self._advance(now)
        elif self.phase == "dealer" and late:
            if self._dealer_draws() and dealer_hits(self.dealer):
                self.dealer.append(self._draw())
                self.deadline = now + DEALER_STEP
                self.version += 1
            else:
                self._settle(now)
        elif self.phase == "done" and late:
            self._after_round(now)

    def _idle(self):
        self.phase, self.deadline = "idle", None
        self.version += 1

    def _drop_offline(self, now):
        for i, s in enumerate(self.seats):
            if s is not None and not s.online and s.offline_since is not None and now - s.offline_since >= s.grace:
                if s.playing:
                    if not s.leaving:
                        s.bet = 0
                        self._leaving(i, now)
                        self.version += 1
                else:
                    self.seats[i] = None
                    self.version += 1

    def _leaving(self, i, now):
        """Встаёт посреди раунда: страховки нет, руки — Stand (если сейчас его ход — сразу дальше)."""
        s = self.seats[i]
        s.leaving = True
        if self.phase == "insurance" and s.insurance is None:
            s.insurance = 0
            if all(x.insurance is not None for x in self.players() if x.playing):
                self._after_insurance(now)
        elif self.phase == "turns" and self.turn and self.turn[0] == i:
            self._advance(now)

    def _start_shuffle(self, now, excluded=()):
        """Новый башмак: обмен секретами с теми, кто сидит (кто офлайн — за него секрет делает сервер)."""
        # секрет — один от игрока (с первого его места), сколько бы мест он ни занял
        people, seen = {}, set()
        for i, s in enumerate(self.seats):
            if s is not None and s.pid not in seen:
                seen.add(s.pid)
                people[i] = {"token": s.token, "name": s.name, "online": s.online}
        self.shuffle = fair.ShoeShuffle(self.code, self.shoe_no + 1, people, now, rand=self.rand, excluded=excluded)
        self.phase, self.deadline = "shuffle", None
        self.version += 1

    def _deal(self, now):
        """Конец ставок: списать все ставки ОДНОЙ записью в банке, потом раздать."""
        bettors = [s for s in self.players() if s.bet and not s.leaving]
        total = {}
        for s in bettors[:]:                            # все места одного игрока — из одного баланса
            if self.bank.available(s.pid) < total.get(s.pid, 0) + s.bet:     # успел потратить (кэш-стол) — без этой ставки
                s.bet = 0
                bettors.remove(s)
            else:
                total[s.pid] = total.get(s.pid, 0) + s.bet
        self.round_no += 1
        self.ref = f"{self.code}:{self.round_no}"
        while bettors:
            moves = [(s.pid, -s.bet, "bj_bet") for s in bettors]
            try:
                self.bank.open_round(self.ref, moves, {"table": self.code, "round": self.round_no, "shoe": self.shoe.no,
                                                       "shoe_id": self.shoe.info()["id"]})
                break
            except Short as e:
                for s in bettors:
                    if s.pid == e.pid:
                        s.bet = 0
                bettors = [s for s in bettors if s.bet]
        if not bettors:
            self.round_no -= 1
            self.ref = None
            self._idle()
            return
        self.round_cards = []
        self.dealer, self.hole_shown, self.turn = [], False, None
        for s in bettors:
            s.hands = [Hand(s.bet)]
            s.stake = s.bet
            s.charged, s.insurance = s.bet, None
            s.last_bet, s.bet = s.bet, 0
        for _ in range(2):                              # по карте каждому по кругу, потом крупье; и ещё раз
            for s in self.seats:
                if s is not None and s.playing:
                    s.hands[0].cards.append(self._draw())
            self.dealer.append(self._draw())
        for s in bettors:
            if is_blackjack(s.hands[0].cards):
                s.hands[0].done = True
        self.version += 1
        self.anim_until = now + CARD_ANIM * len(self.round_cards)     # раздача по кругу, карта за картой
        if self.dealer[0][0] == "A":
            self.phase, self.deadline = "insurance", self.anim_until + INSURANCE_TIME
            for s in bettors:
                if s.leaving or not s.online:
                    s.insurance = 0
            if all(s.insurance is not None for s in bettors):
                self._after_insurance(now)
        else:
            self._after_insurance(now)

    def _after_insurance(self, now):
        """Крупье подглядывает (туз или десятка). Блэкджек — раунд кончился сразу; нет — ходят игроки."""
        if dealer_peeks(self.dealer[0]) and is_blackjack(self.dealer):
            self.hole_shown = True
            self._settle(now)
            return
        self.turn = None
        self._advance(now)

    def _advance(self, now):
        """Следующая рука, которой нужно решение (места по порядку, руки после split по порядку)."""
        for i, s in enumerate(self.seats):
            if s is None or not s.playing:
                continue
            for k, h in enumerate(s.hands):
                if h.done:
                    continue
                if s.leaving or not can_hit(h.cards, h.split_aces):
                    h.done = True                       # 21, разделённые тузы или ушёл — Stand сам
                    continue
                self.phase, self.turn, self.deadline = "turns", (i, k), max(now, self.anim_until) + TURN_TIME
                self.version += 1
                return
        self.phase, self.turn = "dealer", None
        self.hole_shown = True
        self.deadline = max(now, self.anim_until) + DEALER_STEP
        self.version += 1

    def _dealer_draws(self):
        """Крупье добирает, только если есть живая рука: не перебор и не блэкджек (его платят сразу)."""
        return any(not busted(h.cards) and not is_blackjack(h.cards, h.split)
                   for s in self.players() if s.playing for h in s.hands)

    def _settle(self, now):
        """Выплаты одной записью в банке, итог в историю."""
        self.hole_shown = True
        moves, seats = [], []
        for i, s in enumerate(self.seats):
            if s is None or not s.playing:
                continue
            got = 0
            for h in s.hands:
                h.paid = payout(h.cards, h.bet, self.dealer, h.split)
                h.result = outcome(h.cards, h.bet, self.dealer, h.split)
                got += h.paid
            ins = insurance_payout(s.insurance or 0, self.dealer)
            got += ins
            if got:
                moves.append((s.pid, got, "bj_win"))
            seats.append({"seat": i, "pid": s.pid, "name": s.name, "bet": s.stake,
                          "insurance": s.insurance or 0, "insurance_paid": ins, "charged": s.charged, "paid": got,
                          "net": got - s.charged,
                          "hands": [{"cards": list(h.cards), "bet": h.bet, "split": h.split, "doubled": h.doubled,
                                     "paid": h.paid, "result": h.result} for h in s.hands]})
        result = {"ref": self.ref, "no": self.round_no, "t": time.time(), "shoe": self.shoe.no,
                  "shoe_id": self.shoe.info()["id"], "dealer": list(self.dealer), "seats": seats,
                  "cards": [list(x) for x in self.round_cards]}
        self.bank.close_round(self.ref, moves, result)
        self.history.append(result)
        self.ref = None                 # раунд закрыт: отменять больше нечего
        self.phase, self.deadline, self.turn = "done", max(now, self.anim_until) + RESULT_TIME, None
        self.version += 1

    def _after_round(self, now):
        """Итог показали: убрать руки, отпустить ушедших, закрыть башмак за пластиковой картой, ставки на следующий."""
        for i, s in enumerate(self.seats):
            if s is None:
                continue
            s.hands, s.insurance, s.charged = [], None, 0
            if s.leaving:
                self.seats[i] = None
        self.dealer, self.hole_shown, self.ref = [], False, None
        if self.shoe is not None and self.shoe.done:
            self._close_shoe()
        if any(not s.leaving for s in self.players()):
            self.phase, self.deadline = "betting", now + BET_TIME
        else:
            self._idle()
        self.version += 1

    def _close_shoe(self):
        proof = self.shoe.proof()
        if proof:
            self.bank.shoe_close(proof)
            self.proofs[proof["id"]] = proof
            while len(self.proofs) > SHOES_KEEP:
                self.proofs.popitem(last=False)
        self.shoe = None

    def void(self, reason, now=None):
        """Раунд отменён (сбой, башмак кончился, стол закрывают): банк возвращает всё, что списал с этим ref.
        Башмак закрываем: его можно проверить до этого места."""
        if self.ref is not None:
            self.bank.void_round(self.ref)
            self.history.append({"ref": self.ref, "no": self.round_no, "t": time.time(), "void": reason,
                                 "shoe": self.shoe.no if self.shoe else None,
                                 "shoe_id": self.shoe.info()["id"] if self.shoe else ""})
        for i, s in enumerate(self.seats):
            if s is not None:
                s.hands, s.insurance, s.charged = [], None, 0
                if s.leaving:
                    self.seats[i] = None
        self.dealer, self.hole_shown, self.turn, self.ref = [], False, None, None
        if self.shoe is not None:
            self._close_shoe()
        self.shuffle = None
        now = time.time() if now is None else now
        self.phase, self.deadline = ("betting", now + BET_TIME) if self.players() else ("idle", None)
        self.version += 1

    # ---------- что видят браузеры ----------
    def view(self, pid=None, now=None):
        """Состояние для браузера. Закрытая карта крупье — "back", пока её не открыли. Ставки, карты, ходы — всем."""
        now = time.time() if now is None else now
        me = self.seat_of(pid) if pid is not None else None
        dealer = list(self.dealer)
        if len(dealer) > 1 and not self.hole_shown:
            dealer[1] = "back"
        shown = [c for c in dealer if c != "back"]
        seats = []
        for i, s in enumerate(self.seats):
            if s is None:
                seats.append(None)
                continue
            seats.append({"pid": s.pid, "name": s.name, "avatar": s.avatar, "bet": s.bet, "last_bet": s.last_bet,
                          "insurance": s.insurance, "online": s.online, "leaving": s.leaving,
                          "hands": [h.view() for h in s.hands]})
        data = {
            "code": self.code, "name": self.name, "phase": self.phase, "round": self.round_no, "n": self.n,
            "left": max(0.0, round(self.deadline - now, 1)) if self.deadline is not None else None,
            "min": self.min_bet, "max": self.max_bet, "step": self.step, "seats": seats, "me": me,
            "mine": self.seats_of(pid) if pid is not None else [], "max_seats": MAX_SEATS,
            "dealer": {"cards": dealer, "value": hand_value(shown)[0] if shown else 0},
            "turn": list(self.turn) if self.turn else None,
            "shoe": self.shoe.info() if self.shoe else None,
            "can": self.can(pid),
        }
        return data

    def can(self, pid):
        """Какие кнопки показать игроку (решает всё равно act). bet и insurance — списки моих мест, где можно;
        hit / stand / double / split — для места, чья сейчас очередь (если оно моё)."""
        mine = self.seats_of(pid) if pid is not None else []
        out = {"bet": [], "insurance": [], "hit": False, "stand": False, "double": False, "split": False,
               "sit": pid is not None and len(mine) < MAX_SEATS and None in self.seats}
        if not mine:
            return out
        for i in mine:
            s = self.seats[i]
            if self.phase in ("idle", "betting", "done") and not s.leaving:
                out["bet"].append(i)
            if self.phase == "insurance" and s.playing and s.insurance is None \
                    and self.bank.available(s.pid) >= s.hands[0].bet // 2:
                out["insurance"].append(i)
        if self.phase == "turns" and self.turn and self.turn[0] in mine:
            i = self.turn[0]
            s = self.seats[i]
            h = s.hands[self.turn[1]]
            money = self.bank.available(s.pid) >= h.bet
            out.update(hit=can_hit(h.cards, h.split_aces), stand=True,
                       double=money and can_double(h.cards, h.split_aces),
                       split=money and can_split(h.cards, h.split_aces, len(s.hands)))
        return out

    def seated(self):
        """Сколько людей за столом (для /api/health: не обновлять сайт посреди раунда)."""
        return len(self.players())

    def busy(self):
        """Идёт раунд с деньгами на столе."""
        return self.ref is not None
