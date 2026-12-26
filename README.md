# NoDiddyPoker

Poker for friends: three cash tables (NL Hold'em, PLO4, PLO5 double-board bomb pot), lobby with
accounts, photos, a Diddy leaderboard (who cracked the biggest all-in favourites), chat, hand history with replay, time banks, all-in equity.

Live at `https://alexandertarakanov.app/poker/`. Everyone has their own account (nickname + password,
works from any device). Creating an account needs an invite code; the owner sets it in the lobby.

> Parked since 2026-12-26 (site redesign): the casino, All-in or Fold and the chip balance are off whatever the config says (`PARKED` in `server.py`), and the Home cards are hidden in `static/lobby.html`. Code and data are kept. Run with `POKER_SHOW_PARKED=1` to see them.

## What is where

| File | What it does |
|---|---|
| `server.py` | Web server (aiohttp): pages, WebSocket for the tables, lobby API, online list |
| `engine.py` | All poker rules: dealing, betting (no limit / pot limit), side pots, bomb pot, double board, showdown, equity, timers, hand history |
| `profiles.py` | Accounts (nickname + password, logins per device, invite code), profile photos, all-time statistics (SQLite in `data/`) |
| `fair.py` | Provably fair shuffle: locked decks, seeds from players, proofs (see below) |
| `verify_hand.py` | Checks a downloaded proof of a hand, a blackjack shoe or a Diddy Rush run. Written separately from the site's code |
| `blackjack.py` | Blackjack (casino): rules, payouts and the shared table. No network or database inside. The server runs it at `/casino` and `/ws/casino` only with `"casino": {"enabled": true}` and the wallet on (off by default) |
| `test_blackjack.py` | Blackjack tests: exact cases and a fuzz of 20,000 rounds with bots (also run from `test_engine.py`) |
| `rush.py` | Diddy Rush (casino, NDP Originals): multipliers (98% return to player) and the provably fair car lane. No network or money inside. The server runs it at `/rush` and `/api/rush` only with `"rush": {"enabled": true}` and the wallet on (off by default). Optional `"max_win"` caps one payout |
| `slot.py` | Le Diddy (casino slot, NDP Originals): 6×5 cluster pays, tumbles, gold squares, spotlight reveal, free spins, bonus buys, 98% for every way to play. No network or money inside. Runs at `/slot` and `/api/slot` only with `"slot": {"enabled": true}` and the wallet on. `python slot.py proof.json` replays a spin |
| `slot_tune.py` | Not part of the site: simulates millions of spins to tune `slot.TUNE` to 98% per mode (`python slot_tune.py big`) |
| `test_slot.py` | Le Diddy tests: clusters, tumbles, every feature, bonuses, max win, seeds, rough RTP (money and API tests are in `test_accounts.py`) |
| `test_rush.py` | Diddy Rush tests: multipliers, car lane, proofs (also run from `test_engine.py`; money and API tests are in `test_accounts.py`) |
| `tournament.py` | Tournaments (MTT): the "tournament director" — seating, blind levels, busts and places, moving players between tables, bots for test tournaments. No network or database inside, so it is fully tested |
| `test_mtt.py` | Tournament tests: whole tournaments of bots, start to finish (also run at the end of `test_engine.py`) |
| `test_engine.py` | Automatic tests for the rules (run them before every change) |
| `test_fair.py` | Tests for the fair shuffle (also run at the end of `test_engine.py`) |
| `test_accounts.py` | Tests for sign-up, login, passwords and owner tools (also run at the end of `test_engine.py`) |
| `static/table.*` | The table page (HTML / JS / CSS) |
| `static/fair.js` | The browser's side of the fair shuffle: makes the player's seed, verifies a hand |
| `static/throwables.js` | Things players throw at each other: drawings and animations |
| `static/lobby.*` | The lobby page |
| `static/originals.js` | The lobby's NDP Originals tab: casino games as tiles (Diddy Rush, Blackjack) |
| `static/rush.*`, `static/diddy.js` | The Diddy Rush page and the NDP Originals drawings (the Diddy figure, cars, plates, slot symbols) |
| `static/slot.*` | The Le Diddy slot page: plays back the spin the server already decided |
| `static/admin.*` | The owner's page `/admin` (tournaments, players, news, invite code, Update site). Others get "not found" |
| `static/i18n.js` | English / Russian switch: dictionary and patterns for everything on screen |
| `static/` (rest) | Fonts, logo, images |
| `config.example.json` | Table settings (names, blinds, buy-ins, game type, `seats`: 7, or 2 for heads-up). The server uses its own copy in `/etc/poker/config.json` |

All the game logic is on the server. The browser only shows what the server sends.

## Provably fair shuffle

Cash tables only (tournaments use the system random generator). Inspired by CoinPoker's old decentralized RNG, with SHA-256.

1. **Lock.** The server shuffles 4 decks and seals every card: `salt = HMAC-SHA256(deck key, index)`, `commit = H("ndp/card", salt, card)`.
   One `root` hash of all 208 commits goes to every browser first.
2. **Commit.** Each browser makes `seed = H("ndp/phrase", phrase, 32 random bytes)` and sends only `H("ndp/seed", id, root, seat, seed)`.
   Who did not answer gets a seed from the server, fixed at the same moment and marked.
3. **Reveal.** Everyone sees all the hashes, then the browsers send the seeds. A browser refuses if the root changed or its own hash is not in the list.
   No seed within 1.5 s: the shuffle is thrown away, shown to everybody, and a new one starts without that player's seed.
4. **Shuffle.** `combined = H("ndp/combine", id, table, hand, root, seat, seed, seat, seed, ...)` (seats ascending) feeds a stream of 32-bit
   big-endian words `H("ndp/stream", combined, counter)`; numbers below n use rejection sampling. The first number picks 1 deck of 4,
   then Fisher-Yates from 51 down to 1 orders its cards.
5. **Deal.** Every seat has fixed places in the deck: `seat * hole_cards + k`. Boards come after all seats (empty ones too), one burn card before each street.
   So nobody can change the board by sitting out at the last moment.
6. **Proof.** After the hand: the 3 unused decks in full, the played deck's 52 commits, all seeds, and the cards you were allowed to see with their salts.
   Folded, burned and undealt cards stay sealed.

`H(tag, parts...)` is SHA-256 over every part with its 4-byte big-endian length in front; numbers are written as decimal text, ids / keys / hashes as raw bytes.

**Check a hand:** History, open a hand, **Verify the shuffle**. Or download the proof and run `python verify_hand.py proof.json`.

**What it does not prove.** The server deals, so it knows the cards; this shows that nobody steered the shuffle, not that nobody can peek.
A hand where all seeds came from the server proves nothing. A rigged deck among the 4 is caught 3 times out of 4 (per hand), not always.
Each thrown-away shuffle is listed in the proof: many of them is a bad sign. A server that chooses who is dealt in can't change the cards, but sees the deck before betting.

WebSocket messages: server `{"type":"fair","phase":"commit"|"reveal"|"ready"|"aborted","id",...}`, browser `{"type":"seed_commit"|"seed_reveal","id","value"}` (64 hex characters).

### Blackjack shoe (casino, not live yet)

All blackjack cards are open, so the whole 6-deck shoe (312 cards) can be shown once it is finished. The scheme is simpler and catches a swap every time:

1. **Lock.** The server makes a 32-byte `server_seed` and sends only `lock = H("ndp/bj-lock", id, server_seed)` before any player's seed.
2. **Commit / reveal** of the players' seeds exactly as above, with `lock` in place of `root` (the browser runs the same code).
3. **Shuffle.** `combined = H("ndp/bj-combine", id, table, shoe, lock, seat, seed, ...)`; the stream of words comes from
   `H("ndp/stream", H("ndp/bj-shoe", server_seed, combined), counter)`; Fisher-Yates from 311 down to 1 orders the 312 cards
   (6 × the 52 cards in the order `2s 2h 2d 2c 3s ... Ac`).
4. **Deal.** Cards go strictly in order from position 0 (burned). The plastic cut card is at 75 %: the round is finished, then a new shoe.
5. **Proof** (`"kind": "bj-shoe"`) after the shoe is closed: `server_seed`, all seeds, and every dealt card with its position.
   `python verify_hand.py proof.json` checks it.

**What it does not prove.** The server knows the order of the shoe while it is played (it can peek, it can't steer). A shoe where all seeds came
from the server proves nothing. Nothing can be checked in the middle of a shoe, only after it is closed.

### Diddy Rush run (casino)

One player, one run: Diddy hops lane by lane, the multiplier grows, a car ends the run.

1. **Lock.** Each player always has a next `server_seed` waiting; the page shows only `lock = H("ndp/rush-lock", server_seed)`.
2. **Bet.** The browser sends the bet, a random 32-byte `client_seed` and the `lock` it saw. If the lock is not the current one, there is no bet.
3. **Car lane.** `combined = H("ndp/rush", server_seed, client_seed, ref, mode)`; words come from `H("ndp/stream", combined, counter)`
   (as in the poker shuffle). For lane 1, 2, … take a number 0..24 (rejecting the uneven tail): below the mode's chance (easy 1, medium 3,
   hard 5, diddy 10 out of 25) means the car is on that lane. No such lane: no car at all.
4. **Payout.** After `i` lanes the multiplier is `98 × 25^i // (25 − chance)^i` hundredths, the payout `bet × that // 100` (rounded down).
   For every lane, the chance to get there × the exact multiplier is exactly 98%.
5. **Proof** (`"kind": "rush"`) after the run: both seeds, the lock, the car lane, the lanes crossed and the payout. The game's Fair window
   checks it in the browser; `python verify_hand.py proof.json` checks it too (`GET /api/rush/proof/<n>` gives the file).

**What it does not prove.** The server knows the car lane during the run (it can peek, it can't steer). An unfinished run waits for the
player: closing the site or a server restart does not end it.

### Le Diddy spin (casino slot)

1. **Lock.** As in Diddy Rush: the page shows `lock = H("ndp/slot-lock", server_seed)` of the player's next seed before the spin.
2. **Spin.** The browser sends the mode, the bet, a random `client_seed` and the lock it saw. The server plays the whole thing at once
   (every tumble, reveal and free spin) from `H("ndp/slot", server_seed, client_seed, ref, mode)` → `H("ndp/stream", …, counter)` words,
   and writes the cost and the win in one transaction. The browser only animates the result.
3. **Proof** (`"kind": "slot"`) right after the spin: both seeds, the mode, the bet, the win. `python slot.py proof.json` replays it
   with the open rules (`rules` is the version of the numbers in `slot.py`; a spin can only be replayed by the same version).

## Run it on your computer

You need Python 3.12+.

```bash
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt      # Windows: .venv\Scripts\pip install -r requirements.txt
POKER_DEV=1 .venv/bin/python server.py          # Windows (PowerShell): $env:POKER_DEV=1; .venv\Scripts\python server.py
```

Open http://127.0.0.1:5300/ — create an account, join a table. `POKER_DEV=1` makes you the "owner":
you don't need an invite code, and you see the owner tools (invite code, reset password, delete account).
To play against yourself, create a second account in a private window. Your local accounts and photos go to `data/` (not uploaded to GitHub).

## Tests

```bash
.venv/bin/python test_engine.py
```

It must end with `ВСЁ ХОРОШО` ("all good"). It plays thousands of random hands and checks that
no chips are lost, pots are split correctly, etc. Takes about 2–3 minutes.

## How changes go live

1. Make a branch, change things, run the tests.
2. Push to GitHub (a Pull Request into `main` is nice, so Sanya can read what changed).
3. The server looks at `main` on GitHub every 2 minutes. When there is a new version it runs the
   tests on it (nothing is installed yet).
4. Sanya sees the new version in the lobby — the list of changes and whether the tests passed —
   and presses **Update site**. The server waits until nobody is sitting at a table, installs the
   new version and restarts. If the site does not come up, it goes back to the previous version.

So nothing reaches the live site until the tests pass **and** Sanya presses the button.

Please don't put passwords, keys or player data into the repository.
