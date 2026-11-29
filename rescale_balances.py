"""Разовая смена масштаба балансов Đ: все балансы делятся на N (по умолчанию 10, округление вниз).

Решение Саши 2026-11-29: ставки, старт и Collect уменьшены в 10 раз — балансы тоже.
Запускает чат «Сервер» с «да» Саши, ОДИН раз, при ОСТАНОВЛЕННОМ покере:

    sudo systemctl stop poker
    sudo -u poker env POKER_DATA=/opt/poker/data /opt/poker/.venv/bin/python rescale_balances.py           # проверка, ничего не меняет
    sudo -u poker env POKER_DATA=/opt/poker/data /opt/poker/.venv/bin/python rescale_balances.py --yes     # выполнить

Что делает:
  1. Отказывается, если покер запущен (кто-то слушает порт POKER_PORT, по умолчанию 5300).
  2. Отказывается, если в снимке кэш-столов кто-то сидит (его фишки за столом — их делить отдельно было бы неверно).
  3. Отказывается, если сходимость баланса уже нарушена (журнал ≠ балансам).
  4. Делает копию базы рядом: poker.db.bak-rescale-<время>.
  5. Одной транзакцией: каждому балансу — balance // N и строка журнала chip_moves с причиной «rescale».
  6. Проверяет сходимость после (журнал = балансам, «выдано» = балансы). Не сошлось — откат и ошибка.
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
    seated = [(r["code"], len(json.loads(r["state"]).get("players") or [])) for r in db.execute("SELECT code, state FROM cash_tables")]
    seated = [(c, n) for c, n in seated if n]
    if seated:
        print(f"REFUSED: players are seated in the cash-table snapshot: {seated}. Let them leave first.")
        return 4
    before = profiles.wallet_audit(at_tables=0)
    if not before["journal_ok"]:
        print(f"REFUSED: the journal already disagrees with balances for players {before['bad_pids']}.")
        return 5
    rows = db.execute("SELECT pid, balance FROM wallet ORDER BY pid").fetchall()
    changes = [(r["pid"], r["balance"], r["balance"] // args.factor) for r in rows if r["balance"] // args.factor != r["balance"]]
    print(f"players: {len(rows)}, to change: {len(changes)}, balances now: {before['balances']:,}, "
          f"after: {sum(r['balance'] // args.factor for r in rows):,}")
    for pid, old, new in changes[:20]:
        print(f"  {pid}: {old:,} -> {new:,}")
    if not args.yes:
        print("dry run — nothing changed. Run again with --yes.")
        return 0
    backup = profiles.DB_PATH.with_name(f"poker.db.bak-rescale-{int(time.time())}")
    with sqlite3.connect(backup) as dst:
        db.backup(dst)
    print(f"backup: {backup}")
    now = time.time()
    try:
        for pid, old, new in changes:
            db.execute("UPDATE wallet SET balance = ? WHERE pid = ? AND balance = ?", (new, pid, old))
            db.execute("INSERT INTO chip_moves (pid, t, delta, reason, ref, balance_after) VALUES (?, ?, ?, 'rescale', ?, ?)",
                       (pid, now, new - old, f"/{args.factor}", new))
        after = profiles.wallet_audit(at_tables=0)
        if not after["journal_ok"] or after["drift"] != before["drift"]:
            raise RuntimeError(f"books do not add up after rescale: {after}")
        db.commit()
    except Exception as exc:
        db.rollback()
        print(f"FAILED, nothing changed: {exc!r}")
        return 6
    print(f"done: {len(changes)} balances divided by {args.factor}; journal ok, drift {after['drift']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
