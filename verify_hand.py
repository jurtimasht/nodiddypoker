"""Check a hand yourself:  python verify_hand.py proof.json

The file comes from the site: History -> a hand -> Fair shuffle -> Download proof.
A blackjack shoe proof ("kind": "bj-shoe") is checked too: the whole 312-card shoe and every card dealt from it.
A Diddy Rush run ("kind": "rush", from the game's Fair window) too: the lane of the car and the payout.
A Le Diddy spin ("kind": "slot"): the fingerprint here; the whole spin is replayed by `python slot.py proof.json`.
Written separately from the site's own code (fair.py, static/fair.js) on purpose and needs nothing but Python.
The protocol is described in README.md, "Provably fair shuffle"."""
import hashlib
import hmac
import json
import sys

ALL_CARDS = sorted(rank + suit for rank in "23456789TJQKA" for suit in "shdc")


def digest(*parts):
    blob = b""
    for part in parts:
        raw = part if isinstance(part, bytes) else str(part).encode("utf-8")
        blob += len(raw).to_bytes(4, "big") + raw
    return hashlib.sha256(blob).digest()


def shuffle_from(combined):
    """The combined seed -> (which deck is played, deal order)."""
    buffer, counter = [], 0

    def pick(n):
        nonlocal buffer, counter
        while True:
            if not buffer:
                block = digest("ndp/stream", combined, counter.to_bytes(4, "big"))
                counter += 1
                buffer = [int.from_bytes(block[i:i + 4], "big") for i in range(0, 32, 4)]
            x = buffer.pop(0)
            if x < (1 << 32) // n * n:
                return x % n
    deck, order = pick(4), list(range(52))
    for i in range(51, 0, -1):
        j = pick(i + 1)
        order[i], order[j] = order[j], order[i]
    return deck, order


def expected_positions(seen):
    """Deck position -> the card the player saw there. Positions follow from the rules, not from the server's word."""
    n, hole, out = seen["seats"], seen["hole_count"], {}
    for seat, cards in seen["hole"].items():
        for k, card in enumerate(cards):
            if card != "back":
                out[int(seat) * hole + k] = card
    pos = n * hole
    boards = [seen["board"]] + ([seen["board2"]] if seen["double_board"] else [])
    for start, count in ((0, 3), (3, 1), (4, 1)):
        pos += 1                                    # burn card
        for board in boards:
            for k in range(count):
                if start + k < len(board):
                    out[pos + k] = board[start + k]
            pos += count
    return out


def shoe_from(server_seed, combined):
    """Blackjack: the server seed + the combined seed -> the shoe order (position -> card number 0..311)."""
    buffer, counter, key = [], 0, digest("ndp/bj-shoe", server_seed, combined)

    def pick(n):
        nonlocal buffer, counter
        while True:
            if not buffer:
                block = digest("ndp/stream", key, counter.to_bytes(4, "big"))
                counter += 1
                buffer = [int.from_bytes(block[i:i + 4], "big") for i in range(0, 32, 4)]
            x = buffer.pop(0)
            if x < (1 << 32) // n * n:
                return x % n
    order = list(range(312))
    for i in range(311, 0, -1):
        j = pick(i + 1)
        order[i], order[j] = order[j], order[i]
    return order


def verify_shoe(proof):
    """A blackjack shoe: 6 decks, the order locked by the server before the players' seeds, every dealt card checked."""
    sid, lock, server_seed = bytes.fromhex(proof["id"]), bytes.fromhex(proof["lock"]), bytes.fromhex(proof["server_seed"])
    results = []
    witness = proof.get("witness")
    if witness:
        same = witness["lock"] == proof["lock"]
        listed = {str(s["seat"]): s["hash"] for s in proof["seeds"]}
        if witness.get("hashes"):
            same = same and witness["hashes"] == listed
        results.append(("locked before the deal", same, "the browser saw this lock before any seed was revealed"))
    else:
        results.append(("locked before the deal", None, "this browser was not at the table when the shoe was shuffled"))
    results.append(("the server seed fits the lock", digest("ndp/bj-lock", sid, server_seed) == lock, ""))

    seats = [s["seat"] for s in proof["seeds"]]
    ok = seats == sorted(set(seats)) and all(
        digest("ndp/seed", sid, lock, s["seat"], bytes.fromhex(s["seed"])).hex() == s["hash"] for s in proof["seeds"])
    people = sum(s["by"] == "player" for s in proof["seeds"])
    results.append(("seeds match their hashes", ok, f"{people} from players, {len(seats) - people} from the server"))
    results.append(("somebody else's seed is in", True if people else None,
                    "" if people else "every seed was made by the server: this shoe proves nothing"))

    parts = []
    for s in proof["seeds"]:
        parts += [s["seat"], bytes.fromhex(s["seed"])]
    combined = digest("ndp/bj-combine", sid, proof["table"], proof["shoe"], lock, *parts)
    order = shoe_from(server_seed, combined)
    results.append(("the seeds give this shoe", combined.hex()[:8] == proof["fp"], f"6 decks, {len(order)} cards"))

    canon = [rank + suit for rank in "23456789TJQKA" for suit in "shdc"] * 6    # the shoe before shuffling
    dealt = proof["dealt"]
    spots = [d[0] for d in dealt]
    ok = len(spots) == len(set(spots)) and all(isinstance(p, int) and 0 <= p < 312 for p in spots)
    ok = ok and all(canon[order[p]] == card for p, card in dealt)
    results.append(("every card dealt matches", ok, f"{len(dealt)} cards"))
    retries = proof.get("aborted", [])
    results.append(("no reshuffles", True if not retries else None, "; ".join(a["reason"] for a in retries)))
    return results


# Diddy Rush: mode -> (chance of a car on each lane, out of 25; number of lanes). Return to player is 98%.
RUSH_MODES = {"easy": (1, 24), "medium": (3, 22), "hard": (5, 20), "diddy": (10, 15)}


def rush_car_lane(server_seed, client_seed, ref, mode):
    """The first lane where a number 0..24 from the seeds is below the mode's chance (lanes + 1: no car at all)."""
    chance, lanes = RUSH_MODES[mode]
    combined = digest("ndp/rush", server_seed, client_seed, ref, mode)
    buffer, counter = [], 0
    for lane in range(1, lanes + 1):
        while True:
            if not buffer:
                block = digest("ndp/stream", combined, counter.to_bytes(4, "big"))
                counter += 1
                buffer = [int.from_bytes(block[i:i + 4], "big") for i in range(0, 32, 4)]
            x = buffer.pop(0)
            if x < (1 << 32) // 25 * 25:
                break
        if x % 25 < chance:
            return lane
    return lanes + 1


def rush_multiplier_x100(mode, lanes_crossed):
    """0.98 / (1 - chance/25) ** lanes, rounded down to hundredths, in integers only."""
    chance, _ = RUSH_MODES[mode]
    return (98 * 25 ** lanes_crossed) // ((25 - chance) ** lanes_crossed)


def verify_rush(proof):
    server_seed = bytes.fromhex(proof["server_seed"])
    results = [("the server seed fits the fingerprint", digest("ndp/rush-lock", server_seed).hex() == proof["lock"],
                "the fingerprint was shown before the bet")]
    lane = rush_car_lane(server_seed, bytes.fromhex(proof["client_seed"]), proof["ref"], proof["mode"])
    lanes = RUSH_MODES[proof["mode"]][1]
    results.append(("the seeds give this car lane", lane == proof["crash"],
                    "no car on any lane" if lane > lanes else f"car on lane {lane}"))
    step, bet, paid = proof["step"], proof["bet"], proof["payout"]
    if proof["status"] == "lost":
        results.append(("hit on that lane, nothing paid", step == lane and paid == 0, f"lane {step}"))
    else:
        want = bet * rush_multiplier_x100(proof["mode"], step) // 100
        results.append(("cashed out before the car at the table multiplier", 1 <= step < lane and 0 < paid <= want,
                        f"{step} lanes, paid {paid} of {want}"))
    return results


def verify(proof):
    """List of (what was checked, True / False / None if it can't be checked, details)."""
    if proof.get("v") == 1 and proof.get("kind") == "bj-shoe":
        return verify_shoe(proof)
    if proof.get("v") == 1 and proof.get("kind") == "rush":
        return verify_rush(proof)
    if proof.get("v") == 1 and proof.get("kind") == "slot":
        seed = bytes.fromhex(proof["server_seed"])
        return [("the server seed fits the fingerprint", digest("ndp/slot-lock", seed).hex() == proof["lock"],
                 "the fingerprint was shown before the spin"),
                ("the spin itself", None, "a slot spin has too many rules to repeat here: run python slot.py proof.json")]
    if proof.get("v") != 1:
        return [("format", False, "unknown proof version")]
    sid, root = bytes.fromhex(proof["id"]), bytes.fromhex(proof["root"])
    results = []

    witness = proof.get("witness")
    if witness:
        same = witness["root"] == proof["root"]
        listed = {str(s["seat"]): s["hash"] for s in proof["seeds"]}
        if witness.get("hashes"):
            same = same and witness["hashes"] == listed
        results.append(("locked before the deal", same, "the browser saw this deck lock before any seed was revealed"))
    else:
        results.append(("locked before the deal", None, "this browser was not at the table when the shuffle started"))

    seats = [s["seat"] for s in proof["seeds"]]
    ok = seats == sorted(set(seats)) and all(
        digest("ndp/seed", sid, root, s["seat"], bytes.fromhex(s["seed"])).hex() == s["hash"] for s in proof["seeds"])
    people = sum(s["by"] == "player" for s in proof["seeds"])
    results.append(("seeds match their hashes", ok, f"{people} from players, {len(seats) - people} from the server"))
    results.append(("somebody else's seed is in", True if people else None,
                    "" if people else "every seed was made by the server: this hand proves nothing"))

    parts = []
    for s in proof["seeds"]:
        parts += [s["seat"], bytes.fromhex(s["seed"])]
    combined = digest("ndp/combine", sid, proof["table"], proof["hand"], root, *parts)
    played, order = shuffle_from(combined)
    results.append(("the seeds pick the deck", played == proof["deck"] and combined.hex()[:8] == proof["fp"],
                    f"deck {played + 1} of 4"))

    genuine, deck_hashes = len(proof["decks"]) == 4, []
    for i, deck in enumerate(proof["decks"]):
        if i == played:
            commits = [bytes.fromhex(c) for c in deck.get("commits", [])]
            genuine = genuine and len(commits) == 52 and "key" not in deck
        else:
            key, cards = bytes.fromhex(deck.get("key", "")), deck.get("cards", [])
            genuine = genuine and sorted(cards) == ALL_CARDS
            commits = [digest("ndp/card", hmac.new(key, k.to_bytes(4, "big"), "sha256").digest(), c)
                       for k, c in enumerate(cards)]
        deck_hashes.append(digest("ndp/deck", b"".join(commits)))
    genuine = genuine and digest("ndp/root", sid, *deck_hashes) == root
    results.append(("unused decks are genuine", genuine, "3 sealed decks opened: 52 different cards in each"))

    want = expected_positions(proof["seen"])
    commits = proof["decks"][played].get("commits", []) if played < len(proof["decks"]) else []
    opened = {o["pos"]: o for o in proof["open"]}
    ok = set(opened) == set(want) and len(opened) == len(proof["open"]) and len(commits) == 52
    for pos, card in want.items():
        o = opened.get(pos)
        ok = bool(ok and o and o["card"] == card
                  and digest("ndp/card", bytes.fromhex(o["salt"]), card).hex() == commits[order[pos]])
    ok = ok and len(set(want.values())) == len(want)
    results.append(("every card you saw matches", ok, f"{len(want)} cards"))
    retries = proof.get("aborted", [])
    results.append(("no reshuffles", True if not retries else None, "; ".join(a["reason"] for a in retries)))
    return results


def main():
    if len(sys.argv) != 2:
        print(__doc__)
        return 2
    with open(sys.argv[1], encoding="utf-8") as f:
        proof = json.load(f)
    try:
        results = verify(proof)
    except (KeyError, TypeError, ValueError, IndexError, AttributeError) as exc:
        print(f"[FAIL] the proof is damaged ({exc!r})")
        return 1
    for name, ok, info in results:
        print(f"[{'FAIL' if ok is False else ' -- ' if ok is None else ' OK '}] {name}" + (f": {info}" if info else ""))
    bad = any(ok is False for _, ok, _ in results)
    print("NOT FAIR: something does not match." if bad else "Everything that can be checked matches.")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
