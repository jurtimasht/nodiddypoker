"""Подбор чисел Le Diddy под возврат 98% для каждого способа играть (обычный спин, Hunt, Spotlight, After Party,
White Party). Не часть сайта: запускается руками, печатает TUNE — его переносим в slot.py.

  python slot_tune.py            # подобрать (несколько минут)
  python slot_tune.py check      # проверить текущий TUNE из slot.py: RTP каждого способа ± погрешность
  python slot_tune.py big [k]    # то же на всех ядрах и в миллионах розыгрышей (k — во сколько раз больше)

Как подбираем: выигрыш символов растёт ровно пропорционально TUNE["pay"], выигрыш фишек — пропорционально
множителю фишек режима. Поэтому один раз считаем средние «при единице» и решаем простые уравнения:
- обычный спин: фишки базы дают 25% ставки (BASE_CHIP_SHARE), остальное — символы и бонусы, всего 0.98;
- After Party в среднем 98 ставок (цена 100), White Party — 245 (цена 250), у Main Stage множитель как у White;
- Spotlight-спин в среднем 49 ставок (цена 50); Hunt — подбираем вес пакетика, чтобы 3 ставки возвращали 2.94.
Потолок 10 000 ставок при подборе не учитываем (он срабатывает очень редко), проверка check его учитывает."""
import copy
import os
import statistics
import sys

import slot

RTP = 0.98
BASE_CHIP_SHARE = 0.25
UNIT = {"pay": 1.0, "chip": {k: 1.0 for k in ("base", "spot", "after", "white", "main")}, "hunt_bag": slot.WEIGHTS[slot.BAG],
        "free_spot": slot.TUNE["free_spot"]}


def rng():
    return slot.Rng(os.urandom(32))


def base_parts(n, mode="spin", tune=UNIT):
    """Средние «при единице» одного спина: символы, фишки (в ставках) и частота 3 / 4 / 5+ пакетиков."""
    s = c = 0
    bags = {"after": 0, "white": 0, "main": 0}
    for _ in range(n):
        g = slot.Game(rng(), mode, tune)
        rec, _g, _u = g.spin("spot" if mode == "spot" else "base", set(), force_spot=mode == "spot")
        s += g.parts["sym"]
        c += g.parts["chip"]
        if rec["bags"] >= 3:
            bags["main" if rec["bags"] >= 5 else "white" if rec["bags"] == 4 else "after"] += 1
    return s / n / 100, c / n / 100, {k: v / n for k, v in bags.items()}


def bonus_parts(kind, n, tune=UNIT):
    s = c = 0
    for _ in range(n):
        g = slot.Game(rng(), "spin", tune)
        g.bonus(kind)
        s += g.parts["sym"]
        c += g.parts["chip"]
    return s / n / 100, c / n / 100


def tune(n_base=400_000, n_bonus=40_000):
    print("base…", flush=True)
    Bs, Bc, P = base_parts(n_base)
    print(f"  symbols {Bs:.4f}  chips {Bc:.4f}  bonus after 1/{1 / P['after']:.0f} white 1/{1 / max(P['white'], 1e-9):.0f} "
          f"main 1/{1 / max(P['main'], 1e-9):.0f}", flush=True)
    parts = {}
    for kind in ("after", "white", "main"):
        parts[kind] = bonus_parts(kind, n_bonus)
        print(f"{kind}: symbols {parts[kind][0]:.2f}  chips {parts[kind][1]:.2f}", flush=True)
    As, Ac = parts["after"]
    Ws, Wc = parts["white"]
    Ms, Mc = parts["main"]
    cb = BASE_CHIP_SHARE / Bc
    # 0.98 = S·Bs + 0.15 + P3·98 + P4·245 + P5·(S·Ms + cw·Mc),  cw = (245 − S·Ws) / Wc
    k = Bs + P["main"] * (Ms - Ws * Mc / Wc)
    rest = RTP - BASE_CHIP_SHARE - P["after"] * 98 - P["white"] * 245 - P["main"] * 245 * Mc / Wc
    S = rest / k
    ca = (98 - S * As) / Ac
    cw = (245 - S * Ws) / Wc
    print("spot…", flush=True)
    Ss, Sc, _ = base_parts(n_bonus, "spot")
    cs = (49 - S * Ss) / Sc
    t = {"pay": round(S, 4), "chip": {"base": round(cb, 4), "spot": round(cs, 4), "after": round(ca, 4),
                                       "white": round(cw, 4), "main": round(cw, 4)}, "hunt_bag": slot.WEIGHTS[slot.BAG],
         "free_spot": slot.TUNE["free_spot"]}
    # Hunt: вес пакетика, при котором 3 ставки возвращают 2.94 (бонусы ценой как у купленных)
    def hunt_ev(w):
        tt = copy.deepcopy(t)
        tt["hunt_bag"] = w
        hs, hc, hp = base_parts(n_bonus * 2, "hunt", tt)
        ev_main = S * Ms + cw * Mc
        return hs + hc + hp["after"] * 98 + hp["white"] * 245 + hp["main"] * ev_main
    lo, hi = slot.WEIGHTS[slot.BAG], slot.WEIGHTS[slot.BAG] * 8
    for _ in range(11):
        mid = (lo + hi) // 2
        ev = hunt_ev(mid)
        print(f"hunt bag {mid}: {ev / 3:.3f}", flush=True)
        if ev / 3 < RTP:
            lo = mid
        else:
            hi = mid
        if hi - lo <= 1:
            break
    t["hunt_bag"] = lo if abs(hunt_ev(lo) / 3 - RTP) < abs(hunt_ev(hi) / 3 - RTP) else hi
    print("\nTUNE =", t)
    return t


def check(t=None, n=300_000):
    """RTP каждого способа играть по-настоящему (play(), с потолком) и погрешность (±2 стандартные ошибки)."""
    t = t or slot.TUNE
    sizes = {"spin": n, "hunt": n // 3, "spot": n // 20, "after": n // 40, "white": n // 60}
    for mode, size in sizes.items():
        xs = [slot.play(os.urandom(32), b"tune", f"t:{i}", mode, t)["x100"] / 100 / slot.MODES[mode] for i in range(size)]
        m, se = statistics.fmean(xs), statistics.pstdev(xs) / len(xs) ** 0.5
        print(f"{mode:6} RTP {m * 100:6.2f}% ± {2 * se * 100:.2f}%   ({size} plays)", flush=True)


def _chunk(args):
    """Кусок большой проверки (в отдельном процессе): суммы выигрыша, квадратов, символов и фишек."""
    mode, n, t = args
    sx = sx2 = ss = sc = 0.0
    for _ in range(n):
        g = slot.Game(rng(), mode, t)
        g.play()
        x = g.x100 / 100 / slot.MODES[mode]
        sx += x
        sx2 += x * x
        ss += g.parts["sym"] / 100 / slot.MODES[mode]
        sc += g.parts["chip"] / 100 / slot.MODES[mode]
    return n, sx, sx2, ss, sc


def bigcheck(plays, t=None):
    """Большая проверка на всех ядрах: RTP каждого способа ± 2 стандартные ошибки и доли символов / фишек.
    plays — {способ: сколько розыгрышей}."""
    import multiprocessing
    t = t or slot.TUNE
    out = {}
    with multiprocessing.Pool() as pool:
        for mode, total in plays.items():
            parts = pool.map(_chunk, [(mode, total // 64, t)] * 64)
            n = sum(p[0] for p in parts)
            sx, sx2, ss, sc = (sum(p[i] for p in parts) for i in range(1, 5))
            m = sx / n
            se = ((sx2 / n - m * m) / n) ** 0.5
            out[mode] = (m, se, ss / n, sc / n)
            print(f"{mode:6} RTP {m * 100:6.2f}% ± {2 * se * 100:.2f}%   symbols {ss / n * 100:.1f}%  chips {sc / n * 100:.1f}%   ({n} plays)", flush=True)
    return out


if __name__ == "__main__":
    if sys.argv[1:] == ["check"]:
        check()
    elif sys.argv[1:2] == ["big"]:
        k = float(sys.argv[2]) if len(sys.argv) > 2 else 1.0
        bigcheck({m: int(v * k) for m, v in {"spin": 4_000_000, "hunt": 2_000_000, "spot": 400_000,
                                               "after": 100_000, "white": 40_000}.items()})
    else:
        check(tune())
