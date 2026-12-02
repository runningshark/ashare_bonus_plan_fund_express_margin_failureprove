# -*- coding: utf-8 -*-
"""A股第一轮：py r1.py count（只数信号） / py r1.py（算全部，写 results/results1.json）
规则和判定见《事先登记_A股第一轮.md》。"""
import json, os, sys
import numpy as np
import pandas as pd
from common import (load, prepare, nw_t, ols_alpha, maxdd, stamp, COMM, SLIP, ETF_SIDE, TEST0, SPLIT, H)

THR = 3.0
P = prepare(load())
D = pd.DatetimeIndex(P["dates"]); T, N = P["open"].shape
CODES = P["codes"]
OPEN = pd.DataFrame(P["open"]).ffill().values          # 复权开盘（停牌沿用）
CLOSE = pd.DataFrame(P["close"]).ffill().values
VALID, UNIV = P["valid"], P["univ"]
LASTV = np.array([np.where(VALID[:, j])[0].max() if VALID[:, j].any() else -1 for j in range(N)])
T0 = np.searchsorted(D, pd.Timestamp(TEST0)); TS = np.searchsorted(D, pd.Timestamp(SPLIT))
STAMP = stamp(D)
MAIN = np.array([c.startswith("sh60") or c.startswith("sz00") for c in CODES])

# 每天开盘到第二天开盘的个股收益，全股票池等权（零成本）
with np.errstate(invalid="ignore", divide="ignore"):
    R_OO = OPEN[1:] / OPEN[:-1] - 1
    R_OO = np.vstack([R_OO, np.full(N, np.nan)])
    m = UNIV & np.vstack([VALID[1:], np.zeros(N, bool)])
    BENCH_OO = np.nanmean(np.where(m, R_OO, np.nan), axis=1)
    R_CO = np.vstack([P["open"][1:] / P["close"][:-1] - 1, np.full(N, np.nan)])     # 收盘到第二天开盘
    BENCH_CO = np.nanmean(np.where(m, R_CO, np.nan), axis=1)
    R_CC = np.vstack([P["close"][1:] / P["close"][:-1] - 1, np.full(N, np.nan)])
    BENCH_CC = np.nanmean(np.where(m, R_CC, np.nan), axis=1)
BENCH_OO = np.nan_to_num(BENCH_OO); BENCH_CO = np.nan_to_num(BENCH_CO); BENCH_CC = np.nan_to_num(BENCH_CC)
CUM_OO = np.concatenate([[0.0], np.cumsum(np.log1p(BENCH_OO))])   # CUM_OO[x] - CUM_OO[e] = 从 e 开盘到 x 开盘


def lag(a, k):
    out = np.zeros_like(a) if a.dtype == bool else np.full_like(a, np.nan)
    out[k:] = a[:-k]; return out


# ---------------------------------------------------------------- 事件类
def trades_fixed(sig, hold, entry_filter=None, cost=1.0):
    """sig[t, j]：今天收盘出信号，明天开盘买，买后第 hold 个交易日开盘卖。"""
    tt, jj = np.where(sig & UNIV); return _trades(tt, jj, tt + 1 + hold, entry_filter, cost)


def trades_cross(buy, sell, entry_filter=None, cost=1.0):
    """buy/sell 都是收盘出信号，第二天开盘成交。"""
    tt, jj, xx = [], [], []
    for j in range(N):
        b = np.where(buy[:, j] & UNIV[:, j])[0]
        if not len(b): continue
        s = np.where(sell[:, j])[0]
        k = np.searchsorted(s, b, side="right")
        ok = k < len(s)
        tt.append(b[ok]); jj.append(np.full(ok.sum(), j)); xx.append(s[k[ok]] + 1)
    tt, jj, xx = (np.concatenate(a) for a in (tt, jj, xx))
    return _trades(tt, jj, xx, entry_filter, cost)


def _exit(j, x):
    """计划在 x 开盘卖；停牌或开盘跌停就顺延，最多 20 天，之后按收盘算。"""
    for k in range(21):
        y = x + k
        if y >= T: return None, None
        if y > LASTV[j]: return y, CLOSE[LASTV[j], j]                         # 退市：按最后的价格
        if VALID[y, j] and not P["open_dn"][y, j]: return y, P["open"][y, j]
    return y, CLOSE[y, j]


def _trades(tt, jj, xx, entry_filter, cost):
    e = tt + 1; keep = e < T - 1
    tt, jj, xx, e = tt[keep], jj[keep], xx[keep], e[keep]
    ok = VALID[e, jj] & ~P["open_up"][e, jj]
    if entry_filter is not None: ok &= entry_filter[e, jj]
    tt, jj, xx, e = tt[ok], jj[ok], xx[ok], e[ok]
    rows = []
    for t_, j, x0, e_ in zip(tt, jj, xx, e):
        x, px = _exit(j, max(x0, e_ + 1))
        if x is None: continue
        g = px / P["open"][e_, j] - 1
        net = (1 + g) * (1 - cost * (COMM + SLIP + STAMP[x])) / (1 + cost * (COMM + SLIP)) - 1
        b = np.expm1(CUM_OO[x] - CUM_OO[e_])
        rows.append((e_, j, x, g, net, b))
    return np.array(rows) if rows else np.zeros((0, 6))


def trades_limit(sig, exit_close=False, cost=1.0):
    """A03 打板：今天按涨停价买入，明天开盘（或收盘）卖。"""
    tt, jj = np.where(sig & UNIV)
    keep = tt < T - 1; tt, jj = tt[keep], jj[keep]
    rows = []
    for t_, j in zip(tt, jj):
        ent = P["up"][t_, j] * P["factor"][t_, j]          # 涨停价换回复权口径
        x = t_ + 1
        if exit_close:
            if x > LASTV[j]: continue
            px = CLOSE[x, j]; b = BENCH_CC[t_]
        else:
            x, px = _exit(j, x)
            if x is None: continue
            b = np.expm1(np.log1p(BENCH_CO[t_]) + CUM_OO[x] - CUM_OO[t_ + 1])
        g = px / ent - 1
        net = (1 + g) * (1 - cost * (COMM + SLIP + STAMP[x])) / (1 + cost * (COMM + SLIP)) - 1
        rows.append((t_, j, x, g, net, b))
    return np.array(rows) if rows else np.zeros((0, 6))


def ev_stats(tr):
    """按进场日把超额取平均，再算均值和 t。"""
    if len(tr) == 0: return dict(mean=np.nan, t=np.nan, n=0)
    e = tr[:, 0].astype(int); ex = tr[:, 4] - tr[:, 5]
    s = pd.Series(ex).groupby(e).mean(); s = s[s.index >= T0]
    sel = e >= T0
    def part(lo, hi):
        z = s[(s.index >= lo) & (s.index < hi)].values; return float(np.mean(z)) if len(z) else np.nan, float(nw_t(z))
    mtr, ttr = part(T0, TS); mva, tva = part(TS, T)
    return dict(mean=float(s.mean()), t=float(nw_t(s.values)), mean_train=mtr, t_train=ttr, mean_val=mva, t_val=tva,
                n=int(sel.sum()), days=int(len(s)), net=float(tr[sel, 4].mean()), gross=float(tr[sel, 3].mean()),
                bench=float(tr[sel, 5].mean()), win=float((tr[sel, 4] > 0).mean()),
                med_net=float(np.median(tr[sel, 4])))


# ---------------------------------------------------------------- 横截面类
def rebal_days(freq):
    s = pd.Series(np.arange(T), index=D)
    key = D.to_period("M") if freq == "M" else D.to_period("W-FRI")
    last = s.groupby(key).max().values
    return last[(last >= T0 - 30) & (last < T - 1)]


def xsec(score, q, freq, low=True, extra=None, cost=1.0):
    rd = rebal_days(freq); rd = rd[rd >= rd[rd < T0].max()] if (rd < T0).any() else rd
    targets = {}
    for r in rd:
        ok = UNIV[r] & ~np.isnan(score[r])
        if extra is not None: ok &= extra[r]
        idx = np.where(ok)[0]
        if len(idx) < 50: continue
        v = score[r, idx]; k = max(1, int(round(q * len(idx))))
        o = np.argsort(v if low else -v, kind="stable")[:k]
        targets[r + 1] = idx[o]
    w = np.zeros(N); net = np.zeros(T); turn = np.zeros(T); bench = np.zeros(T)
    start = min(targets)
    for d in range(start, T - 1):
        if d in targets:
            tg = targets[d]; tw = np.zeros(N)
            can_sell = (VALID[d] & ~P["open_dn"][d]) | (np.arange(N) > -1) & (d > LASTV)
            locked = (w > 0) & ~can_sell
            tw[locked] = w[locked]
            free = max(0.0, 1 - w[locked].sum())
            buyable = np.zeros(N, bool); buyable[tg] = True
            buyable &= VALID[d] & ~P["open_up"][d] & ~locked
            tw[buyable] = free / len(tg)
            # 已经持有、本该继续持有但今天买不进（开盘涨停/停牌）的，保持原仓位
            keep_old = np.zeros(N, bool); keep_old[tg] = True
            keep_old &= (w > 0) & ~buyable & ~locked
            tw[keep_old] = np.minimum(w[keep_old], free / len(tg))
            dw = tw - w
            c = cost * (np.clip(dw, 0, None).sum() * (COMM + SLIP) + np.clip(-dw, 0, None).sum() * (COMM + SLIP + STAMP[d]))
            turn[d] = np.abs(dw).sum() / 2; w = tw
        else:
            c = 0.0
        r = np.nan_to_num(R_OO[d]); r[d > LASTV] = 0.0
        g = float(w @ r)
        net[d] = g - c
        bench[d] = BENCH_OO[d]
        w = w * (1 + r) / (1 + g) if (1 + g) > 0 else w
    return net, bench, turn


def xs_stats(net, bench, turn):
    ex = net - bench; sl = slice(T0, T - 1)
    def part(a, b):
        z = ex[a:b]; return float(z.mean() * 244), float(nw_t(z))
    mtr, ttr = part(T0, TS); mva, tva = part(TS, T - 1)
    yrs = (T - 1 - T0) / 244
    return dict(mean=float(ex[sl].mean() * 244), t=float(nw_t(ex[sl])), mean_train=mtr, t_train=ttr, mean_val=mva, t_val=tva,
                ann=float(np.prod(1 + net[sl]) ** (1 / yrs) - 1), bench_ann=float(np.prod(1 + bench[sl]) ** (1 / yrs) - 1),
                mdd=maxdd(net[sl]), turnover=float(turn[sl].sum() / yrs))


# ---------------------------------------------------------------- 指数类
IDX = {c: pd.Series(P["idx_close"][:, i]).ffill().values for i, c in enumerate(P["idx_codes"])}   # 第三轮：中证1000 缺 2025-04-16 一天，沿用前一天收盘
CAL = pd.DatetimeIndex(P["cal_all"])


def holidays(min_gap=6):
    """返回 (节前最后一个交易日在 D 里的位置, 是否春节)。"""
    out = []
    for a, b in zip(CAL[:-1], CAL[1:]):
        if (b - a).days >= min_gap and a >= D[0] and b <= D[-1]:
            out.append((int(np.searchsorted(D, a)), a.month in (1, 2) or (b.month in (1, 2))))
    return out


def idx_run(pos, code="sh000300", delay=0, side=ETF_SIDE):
    c = IDX[code]; r = np.zeros(T); r[1:] = c[1:] / c[:-1] - 1
    pos = np.nan_to_num(pos)
    if delay: pos = np.concatenate([np.zeros(delay), pos[:-delay]])
    held = np.concatenate([[0.0], pos[:-1]])                 # 第 t 天的收益用第 t−1 天收盘的仓位
    tc = np.abs(np.diff(np.concatenate([[0.0], pos]))) * side
    net = held * r - np.concatenate([[0.0], tc[:-1]])
    return net, r, held


def idx_stats(pos, code="sh000300", delay=0, side=ETF_SIDE, shift=True, seed=0):
    net, r, held = idx_run(pos, code, delay, side)
    sl = slice(T0 + 1, T)
    a, t, b = ols_alpha(net[sl], r[sl])
    def part(lo, hi):
        aa, tt_, _ = ols_alpha(net[lo:hi], r[lo:hi]); return float(aa * 244), float(tt_)
    mtr, ttr = part(T0 + 1, TS); mva, tva = part(TS, T)
    yrs = (T - T0 - 1) / 244
    out = dict(mean=float(a * 244), t=float(t), beta=float(b), mean_train=mtr, t_train=ttr, mean_val=mva, t_val=tva,
               ann=float(np.prod(1 + net[sl]) ** (1 / yrs) - 1), idx_ann=float(np.prod(1 + r[sl]) ** (1 / yrs) - 1),
               mdd=maxdd(net[sl]), idx_mdd=maxdd(r[sl]), exposure=float(held[sl].mean()))
    if shift:
        rng = np.random.default_rng(seed); p0 = np.nan_to_num(pos); n = T; cnt = 0
        for _ in range(1000):
            k = int(rng.integers(60, n - 60)); pn, rr, _ = idx_run(np.roll(p0, k), code, delay, side)
            aa, _, _ = ols_alpha(pn[sl], rr[sl], lag=0); cnt += aa >= a
        out["shift_p"] = cnt / 1000
    return out


def ma_pos(code, n):
    c = pd.Series(IDX[code]); return (c > c.rolling(n).mean()).astype(float).values


def pre_holiday_pos(ndays, cny_only=True):
    pos = np.zeros(T)
    for i, cny in holidays():
        if cny_only and not cny: continue
        lo = i - ndays
        if lo >= 0: pos[lo:i] = 1.0           # 第 i−ndays 天收盘买，第 i 天收盘卖
    return pos


def post_holiday_pos(ndays):
    pos = np.zeros(T)
    for i, _ in holidays():
        if i + ndays < T: pos[i:i + ndays] = 1.0
    return pos


def grid_pos(code, step, reset=True):
    c = IDX[code]; pos = np.full(T, np.nan); anchor = None; yr = None; cur = 0.5
    for t in range(T):
        if np.isnan(c[t]): continue
        if anchor is None or (reset and D[t].year != yr): anchor, yr = c[t], D[t].year
        k = np.fix(np.log(c[t] / anchor) / np.log(1 + step))
        cur = float(np.clip(0.5 - 0.1 * k, 0, 1)); pos[t] = cur
    return pos


# ---------------------------------------------------------------- 信号
def signals():
    cu, cd, tu = P["close_up"] & VALID, P["close_dn"] & VALID, P["touch_up"] & VALID
    prior5 = np.zeros_like(cu)
    for k in range(1, 6): prior5 |= lag(cu, k)
    S = {}
    S["A01"] = cu & ~prior5
    S["A02"] = cu & lag(cu, 1) & ~lag(cu, 2)
    S["A02_3"] = cu & lag(cu, 1) & lag(cu, 2) & ~lag(cu, 3)
    S["A03"] = tu & ~lag(cu, 1)
    S["A03_fail"] = S["A03"] & ~cu
    S["A04"] = cd
    S["A04_2"] = cd & lag(cd, 1)
    C = pd.DataFrame(CLOSE); A = pd.DataFrame(np.where(VALID, P["amount"], np.nan))
    hi19 = C.shift(1).rolling(19).max().values; hi59 = C.shift(1).rolling(59).max().values
    am20 = A.shift(1).rolling(20, min_periods=15).mean().values
    S["A05"] = VALID & (CLOSE > hi19) & (P["amount"] > 2 * am20)
    S["A05_60"] = VALID & (CLOSE > hi59) & (P["amount"] > 2 * am20)
    S["A05_3x"] = VALID & (CLOSE > hi19) & (P["amount"] > 3 * am20)
    dif = C.ewm(span=12, adjust=False).mean() - C.ewm(span=26, adjust=False).mean(); dea = dif.ewm(span=9, adjust=False).mean()
    dif, dea = dif.values, dea.values
    up = (dif > dea) & (lag(dif, 1) <= lag(dea, 1)); dn = (dif < dea) & (lag(dif, 1) >= lag(dea, 1))
    S["A06"] = (up & VALID, dn)
    S["A06_below"] = (up & VALID & (dif < 0), dn)
    S["A06_above"] = (up & VALID & (dif > 0), dn)
    for a, b in [(5, 20), (10, 60)]:
        fa, sb = C.rolling(a).mean().values, C.rolling(b).mean().values
        S["A07_%d_%d" % (a, b)] = (((fa > sb) & (lag(fa, 1) <= lag(sb, 1))) & VALID, (fa < sb) & (lag(fa, 1) >= lag(sb, 1)))
    return S


def scores():
    C = pd.DataFrame(CLOSE); A = pd.DataFrame(np.where(VALID, P["amount"], np.nan))
    ret = C.pct_change(fill_method=None).where(VALID)
    Z = {}
    Z["price"] = np.where(VALID, P["raw_close"], np.nan)
    Z["rev20"] = (C / C.shift(20) - 1).values; Z["rev5"] = (C / C.shift(5) - 1).values
    Z["mom12"] = (C.shift(21) / C.shift(250) - 1).values; Z["mom6"] = (C.shift(21) / C.shift(125) - 1).values
    Z["hi250"] = (C / C.rolling(250, min_periods=200).max()).values; Z["hi120"] = (C / C.rolling(120, min_periods=100).max()).values
    Z["vol60"] = ret.rolling(60, min_periods=50).std().values; Z["vol20"] = ret.rolling(20, min_periods=15).std().values
    Z["amt"] = (A.rolling(5, min_periods=3).mean() / A.rolling(60, min_periods=40).mean()).values
    return Z


def verdict(st, variants, timing):
    crit = [st["t"] >= THR, st["t_train"] >= 2 and st["t_val"] >= 2, st["t_cost2"] >= 2,
            all(v["mean"] > 0 for v in variants.values())]
    if timing: crit.append(st.get("shift_p", 1) <= 0.01)
    if all(crit): return "通过", crit
    if st["t"] >= 2 and st["mean_train"] > 0 and st["mean_val"] > 0: return "待观察", crit
    return "失败", crit


def main():
    count = len(sys.argv) > 1 and sys.argv[1] == "count"
    S = signals()
    if count:
        for k, v in S.items():
            m = v[0] if isinstance(v, tuple) else v
            print(k, "信号数（2010 起）", int((m & UNIV)[T0:].sum()))
        hs = holidays(); print("长假", len(hs), "其中春节", sum(c for _, c in hs))
        for i, c in hs: print("  节前最后一天", D[i].date(), "春节" if c else "")
        return
    R = {}
    ent_lt3 = np.ones((T, N), bool)
    with np.errstate(invalid="ignore", divide="ignore"):
        ent_lt3 = (P["raw_open"] / P["ref"] - 1) < 0.03
    mainmask = np.broadcast_to(MAIN, (T, N))

    def ev(key, mk, variants):
        st = ev_stats(mk(1.0)); st["t_cost2"] = ev_stats(mk(2.0))["t"]; z = ev_stats(mk(0.0)); st["mean_cost0"], st["t_cost0"] = z["mean"], z["t"]
        st["variants"] = {k: {kk: ev_stats(f())[kk] for kk in ("mean", "t", "n")} for k, f in variants.items()}
        st["verdict"], st["criteria"] = verdict(st, st["variants"], False); st["kind"] = "event"; R[key] = st
        print(key, st["verdict"], "超额 %+.3f%% t %.2f n %d" % (100 * st["mean"], st["t"], st["n"]), flush=True)

    ev("A01", lambda c: trades_fixed(S["A01"], 1, cost=c),
       {"拿 2 天": lambda: trades_fixed(S["A01"], 2), "只要主板": lambda: trades_fixed(S["A01"] & mainmask, 1),
        "开盘涨幅<3%": lambda: trades_fixed(S["A01"], 1, entry_filter=ent_lt3)})
    ev("A02", lambda c: trades_fixed(S["A02"], 1, cost=c),
       {"三连板": lambda: trades_fixed(S["A02_3"], 1), "拿 2 天": lambda: trades_fixed(S["A02"], 2)})
    ev("A03", lambda c: trades_limit(S["A03"], cost=c),
       {"只算炸板": lambda: trades_limit(S["A03_fail"]), "明天收盘卖": lambda: trades_limit(S["A03"], exit_close=True)})
    ev("A04", lambda c: trades_fixed(S["A04"], 1, cost=c),
       {"连续两个跌停": lambda: trades_fixed(S["A04_2"], 1), "拿 5 天": lambda: trades_fixed(S["A04"], 5)})
    ev("A05", lambda c: trades_fixed(S["A05"], 5, cost=c),
       {"60 日新高": lambda: trades_fixed(S["A05_60"], 5), "3 倍量": lambda: trades_fixed(S["A05_3x"], 5),
        "拿 10 天": lambda: trades_fixed(S["A05"], 10)})
    ev("A06", lambda c: trades_cross(*S["A06"], cost=c),
       {"零轴下方": lambda: trades_cross(*S["A06_below"]), "零轴上方": lambda: trades_cross(*S["A06_above"])})
    ev("A07", lambda c: trades_cross(*S["A07_5_20"], cost=c), {"10 / 60 日": lambda: trades_cross(*S["A07_10_60"])})

    Z = scores()

    def xs(key, mk, variants):
        st = xs_stats(*mk(1.0)); st["t_cost2"] = xs_stats(*mk(2.0))["t"]; z = xs_stats(*mk(0.0)); st["mean_cost0"], st["t_cost0"] = z["mean"], z["t"]
        st["variants"] = {k: {kk: xs_stats(*f())[kk] for kk in ("mean", "t")} for k, f in variants.items()}
        st["verdict"], st["criteria"] = verdict(st, st["variants"], False); st["kind"] = "xsec"; R[key] = st
        print(key, st["verdict"], "超额 %+.2f%%/年 t %.2f" % (100 * st["mean"], st["t"]), flush=True)

    ge2 = np.where(VALID, P["raw_close"], np.nan) >= 2
    xs("A08", lambda c: xsec(Z["price"], 0.1, "M", True, cost=c),
       {"20%": lambda: xsec(Z["price"], 0.2, "M", True), "每周": lambda: xsec(Z["price"], 0.1, "W", True),
        "去掉 2 元以下": lambda: xsec(Z["price"], 0.1, "M", True, extra=ge2)})
    xs("A09", lambda c: xsec(Z["rev20"], 0.1, "W", True, cost=c),
       {"5 天": lambda: xsec(Z["rev5"], 0.1, "W", True), "20%": lambda: xsec(Z["rev20"], 0.2, "W", True),
        "每月": lambda: xsec(Z["rev20"], 0.1, "M", True)})
    xs("A10", lambda c: xsec(Z["mom12"], 0.1, "M", False, cost=c),
       {"6 个月": lambda: xsec(Z["mom6"], 0.1, "M", False), "20%": lambda: xsec(Z["mom12"], 0.2, "M", False)})
    xs("A11", lambda c: xsec(Z["hi250"], 0.1, "M", False, cost=c),
       {"20%": lambda: xsec(Z["hi250"], 0.2, "M", False), "120 天": lambda: xsec(Z["hi120"], 0.1, "M", False)})
    xs("A12", lambda c: xsec(Z["vol60"], 0.1, "M", True, cost=c),
       {"20 天": lambda: xsec(Z["vol20"], 0.1, "M", True), "20%": lambda: xsec(Z["vol60"], 0.2, "M", True)})
    xs("A13", lambda c: xsec(Z["amt"], 0.1, "W", False, cost=c),
       {"每月": lambda: xsec(Z["amt"], 0.1, "M", False), "20%": lambda: xsec(Z["amt"], 0.2, "W", False)})

    def ix(key, pos, code, variants, timing=True):
        st = idx_stats(pos, code, shift=timing); st["t_cost2"] = idx_stats(pos, code, side=2 * ETF_SIDE, shift=False)["t"]
        z = idx_stats(pos, code, side=0.0, shift=False); st["mean_cost0"], st["t_cost0"] = z["mean"], z["t"]
        st["variants"] = {k: {kk: idx_stats(*f(), shift=False)[kk] for kk in ("mean", "t")} for k, f in variants.items()}
        st["verdict"], st["criteria"] = verdict(st, st["variants"], timing); st["kind"] = "index"; R[key] = st
        print(key, st["verdict"], "择时超额 %+.2f%%/年 t %.2f p %s" % (100 * st["mean"], st["t"], st.get("shift_p")), flush=True)

    hs = "sh000300"; zz = "sh000852"
    ix("A14", ma_pos(hs, 20), hs, {"60 日": lambda: (ma_pos(hs, 60), hs), "120 日": lambda: (ma_pos(hs, 120), hs),
                                   "中证1000": lambda: (ma_pos(zz, 20), zz), "晚一天": lambda: (ma_pos(hs, 20), hs, 1)})
    ix("A15", pre_holiday_pos(5), hs, {"3 天": lambda: (pre_holiday_pos(3), hs), "10 天": lambda: (pre_holiday_pos(10), hs),
                                       "中证1000": lambda: (pre_holiday_pos(5), zz), "晚一天": lambda: (pre_holiday_pos(5), hs, 1)})
    ix("A16", post_holiday_pos(3), hs, {"节后第 1 天卖": lambda: (post_holiday_pos(1), hs), "节后第 5 天卖": lambda: (post_holiday_pos(5), hs),
                                        "中证1000": lambda: (post_holiday_pos(3), zz)})
    ix("A17", grid_pos(hs, 0.03), hs, {"2% 格": lambda: (grid_pos(hs, 0.02), hs), "5% 格": lambda: (grid_pos(hs, 0.05), hs),
                                       "锚点不重设": lambda: (grid_pos(hs, 0.03, False), hs), "中证1000": lambda: (grid_pos(zz, 0.03), zz)},
       timing=False)
    os.makedirs(os.path.join(H, "results"), exist_ok=True)
    json.dump(R, open(os.path.join(H, "results", "results1.json"), "w", encoding="utf-8"), ensure_ascii=False, indent=1,
              default=lambda o: bool(o) if isinstance(o, np.bool_) else float(o))


if __name__ == "__main__":
    main()
