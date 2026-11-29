"""Разовая смена масштаба балансов Đ: все балансы делятся на N (по умолчанию 10, округление вниз).

Решение Саши 2026-11-29: ставки, старт и Collect уменьшены в 10 раз — балансы тоже.
Запускает чат «Сервер» с «да» Саши, ОДИН раз, при ОСТАНОВЛЕННОМ покере:

    sudo systemctl stop poker
    sudo -u poker env POKER_DATA=/opt/poker/data /opt/poker/.venv/bin/python rescale_balances.py           # проверка, ничего не меняет
    sudo -u poker env POKER_DATA=/opt/poker/data /opt/poker/.venv/bin/python rescale_balances.py --yes     # выполнить

Что делает:
  1. Отказывается, если покер запущен (кто-то слушает порт POKER_PORT, по умолчанию 5300, или служба poker активна).
  2. Отказывается, если балансы уже делились (в журнале есть строка «rescale») — второй запуск поделил бы ещё на N.
  3. Отказывается, если сходимость баланса уже нарушена (журнал ≠ балансам).
  4. Делает копию базы рядом: poker.db.bak-rescale-<время>.
  5. Одной транзакцией:
     а) «поднимает» всех из снимка кэш-столов: стек игрока, севшего с баланса (paid), — обратно на его баланс
        (строка журнала «restore», ref = стол), севший бесплатно уходит без возврата; снимки столов очищаются;
     б) потом каждому балансу — balance // N и строка журнала «rescale» (так возвращённое тоже делится).
  6. Проверяет сходимость до и после (журнал = балансам, «выдано» = балансы). Не сошлось — откат и ошибка.
"""
import argparse
import json
import os
import socket
import sqlite3
import sys
import time


def poker_running(port):
    try:
        with socket.create_connection(("127.0.0.1", port), timeout=1):
            return True
    except OSError:
        pass
    try:                                             # служба poker (на сервере) — запущена?
        import subprocess
        r = subprocess.run(["systemctl", "is-active", "--quiet", "poker"], timeout=5)
        return r.returncode == 0 and os.environ.get("POKER_IGNORE_SERVICE") != "1"
    except (OSError, subprocess.SubprocessError):
        return False


def main(argv=None):
    ap = argparse.ArgumentParser(description="Divide every Đ balance by N (one-time).")
    ap.add_argument("--factor", type=int, default=10)
    ap.add_argument("--yes", action="store_true", help="really do it (without it — only a dry run)")
    args = ap.parse_args(argv)
    if args.factor < 2:
        print("factor must be 2 or more")
        return 2
    port = int(os.environ.get("POKER_PORT", "5300"))
    if poker_running(port):
        print(f"REFUSED: the poker server is running (port {port}). Stop it first.")
        return 3
    import profiles                              # открывает базу в POKER_DATA (после проверки порта)
    db = profiles.db
    done = db.execute("SELECT MIN(t) FROM chip_moves WHERE reason = 'rescale'").fetchone()[0]
    if done is not None:
        print(f"REFUSED: balances were already rescaled at {time.strftime('%Y-%m-%d %H:%M:%S', time.localtime(done))}. Not again.")
        return 7
    # кто сидит в снимке кэш-столов: севшие с баланса получат стек обратно (до деления)
    back, free, tables = [], 0, []
    for r in db.execute("SELECT code, state FROM cash_tables"):
        st = json.loads(r["state"])
        tables.append(r["code"])
        for ps in st.get("players") or []:
            stack = max(0, int(ps.get("stack") or 0))
            if ps.get("paid") and ps.get("pid") is not None and stack > 0 and profiles.by_id(ps["pid"]) is not None:
                back.append((ps["pid"], stack, r["code"]))
            elif ps.get("name"):
                free += 1
    at_tables = sum(x[1] for x in back)
    before = profiles.wallet_audit(at_tables=at_tables)
    if not before["journal_ok"]:
        print(f"REFUSED: the journal already disagrees with balances for players {before['bad_pids']}.")
        return 5
    rows = db.execute("SELECT pid, balance FROM wallet ORDER BY pid").fetchall()
    returned = {}
    for pid, stack, _code in back:
        returned[pid] = returned.get(pid, 0) + stack
    bal = {r["pid"]: r["balance"] + returned.get(r["pid"], 0) for r in rows}
    for pid in returned:
        bal.setdefault(pid, returned[pid])
    print(f"seated with chips from the balance: {len(back)} (back to the balance: {at_tables:,}); seated for free: {free}")
    print(f"players: {len(bal)}, balances now (with stacks back): {sum(bal.values()):,}, after: {sum(v // args.factor for v in bal.values()):,}")
    for pid, v in list(bal.items())[:20]:
        print(f"  {pid}: {v:,} -> {v // args.factor:,}")
    if not args.yes:
        print("dry run — nothing changed. Run again with --yes.")
        return 0
    backup = profiles.DB_PATH.with_name(f"poker.db.bak-rescale-{int(time.time())}")
    with sqlite3.connect(backup) as dst:
        db.backup(dst)
    print(f"backup: {backup}")
    now = time.time()
    try:
        for pid, stack, code in back:                # а) встали: стек — на баланс (как кэш-аут), снимки — пустые
            profiles._move(pid, stack, "restore", code, now)
        for code in tables:
            db.execute("DELETE FROM cash_tables WHERE code = ?", (code,))
        mid = profiles.wallet_audit(at_tables=0)
        if not mid["journal_ok"] or mid["drift"] != before["drift"]:
            raise RuntimeError(f"books do not add up after standing everyone up: {mid}")
        changes = 0
        for r in db.execute("SELECT pid, balance FROM wallet ORDER BY pid").fetchall():   # б) деление
            old, new = r["balance"], r["balance"] // args.factor
            if new == old:
                continue
            db.execute("UPDATE wallet SET balance = ? WHERE pid = ? AND balance = ?", (new, r["pid"], old))
            db.execute("INSERT INTO chip_moves (pid, t, delta, reason, ref, balance_after) VALUES (?, ?, ?, 'rescale', ?, ?)",
                       (r["pid"], now, new - old, f"/{args.factor}", new))
            changes += 1
        after = profiles.wallet_audit(at_tables=0)
        if not after["journal_ok"] or after["drift"] != before["drift"]:
            raise RuntimeError(f"books do not add up after rescale: {after}")
        db.commit()
    except Exception as exc:
        db.rollback()
        print(f"FAILED, nothing changed: {exc!r}")
        return 6
    print(f"done: {len(back)} stacks back to the balance, {changes} balances divided by {args.factor}; journal ok, drift {after['drift']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
