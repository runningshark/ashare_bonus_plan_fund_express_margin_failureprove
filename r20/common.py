# -*- coding: utf-8 -*-
"""第十三轮共用（和前十二轮相同）：读 qlib 格式的A股日线，算涨跌停价、可交易性、成本和统计量。"""
import os
import numpy as np
import pandas as pd

H = os.path.dirname(os.path.abspath(__file__))
Q = os.path.join(H, "data", "qlib_bin")
CACHE = os.path.join(H, "data", "panel_r20.npz")

START = "2009-01-01"          # 留一年给 252 天的指标预热
TEST0 = "2010-01-01"          # 统计从这天开始
SPLIT = "2019-01-01"          # 训练段到 2018 年底，验证段 2019 年起
END = "2026-11-30"            # 数据版本 2026-12-01，最后一天不用
FIELDS = ["open", "high", "low", "close", "factor", "amount"]

# 成本（每边）：佣金 0.025%，滑点 0.10%；卖出加印花税（2023-08-28 起 0.05%，之前 0.10%）
COMM, SLIP = 0.00025, 0.0010
ETF_SIDE = 0.0005             # 指数择时按 ETF 交易：每边 0.05%（佣金 + 滑点，无印花税）


def stamp(dates):
    d = pd.DatetimeIndex(dates)
    return np.where(d >= pd.Timestamp("2023-08-28"), 0.0005, 0.0010)


def _read(code, field, cal):
    a = np.fromfile(os.path.join(Q, "features", code, field + ".day.bin"), dtype="<f4")
    st = int(a[0]); v = a[1:].astype(np.float64)
    s = np.full(len(cal), np.nan); s[st:st + len(v)] = v
    return s


def is_stock(code):
    c = code.upper()
    return (c.startswith("SH6") or (c.startswith("SZ0") ) or c.startswith("SZ30")) and not c.startswith("SZ399")


def load():
    """返回 dict：dates、codes，以及每个字段 (天, 股票) 的矩阵。复权价 = 原始字段；原始价 = 复权价 / factor。"""
    if os.path.exists(CACHE):
        z = np.load(CACHE, allow_pickle=False)
        return {k: z[k] for k in z.files}
    cal = pd.DatetimeIndex(open(os.path.join(Q, "calendars", "day.txt")).read().split())
    codes = [l.split("\t")[0] for l in open(os.path.join(Q, "instruments", "all.txt")).read().strip().split("\n")]
    codes = sorted(c.lower() for c in codes if is_stock(c))
    keep = (cal >= pd.Timestamp(START)) & (cal <= pd.Timestamp(END))
    out = {f: np.full((keep.sum(), len(codes)), np.nan, dtype=np.float32) for f in FIELDS}
    first = np.zeros(len(codes), dtype=np.int64)
    for j, c in enumerate(codes):
        for f in FIELDS:
            s = _read(c, f, cal)
            if f == "close":
                nz = np.where(~np.isnan(s))[0]
                first[j] = nz[0] if len(nz) else len(cal)
            out[f][:, j] = s[keep]
    # 上市以来第几个交易日（按全历史日历；2000 年以前上市的从 2000-01-04 算起）
    k0 = np.where(keep)[0][0]
    out["age"] = (np.arange(k0, k0 + keep.sum())[:, None] - first[None, :]).astype(np.int32)
    out["dates"] = np.array(cal[keep].strftime("%Y-%m-%d")).astype("U10")
    out["codes"] = np.array(codes).astype("U8")
    idx = {}
    for c in ["sh000300", "sh000905", "sh000852"]:
        idx[c] = _read(c, "close", cal)[keep]
    out["idx_codes"] = np.array(list(idx)).astype("U8"); out["idx_close"] = np.vstack([idx[c] for c in idx]).T
    out["cal_all"] = np.array(cal.strftime("%Y-%m-%d")).astype("U10")
    np.savez(CACHE, **out)
    return out


def r2(x):
    """按交易所规则四舍五入到分。"""
    return np.floor(x * 100 + 0.5) / 100


def limit_pct(codes, dates):
    d = pd.DatetimeIndex(dates)
    p = np.full((len(d), len(codes)), 0.10)
    cy = np.array([c.startswith("sz30") for c in codes])
    star = np.array([c.startswith("sh688") or c.startswith("sh689") for c in codes])
    p[:, star] = 0.20
    p[np.ix_(d >= pd.Timestamp("2020-08-24"), cy)] = 0.20
    return p


def prepare(P):
    """加上原始价、涨跌停价和几个常用标记。"""
    f = P["factor"].astype(np.float64)
    for k in ["open", "high", "low", "close"]:
        P["raw_" + k] = r2(P[k] / f)                                        # 原始价，四舍五入到分
    cadj = pd.DataFrame(P["close"]).ffill().values
    fprev = pd.DataFrame(f).ffill().values
    fprev = np.vstack([np.full(f.shape[1], np.nan), fprev[:-1]])
    rprev = pd.DataFrame(P["raw_close"]).ffill().values
    rprev = np.vstack([np.full(f.shape[1], np.nan), rprev[:-1]])
    exr = np.abs(f / fprev - 1) > 1e-3                                      # 除权除息日（复权因子明显变化）
    ref = np.where(exr, r2(np.vstack([np.full(cadj.shape[1], np.nan), cadj[:-1]]) / f), rprev)   # 昨收（按今天的除权口径）
    P["ref"] = ref
    p = limit_pct(P["codes"], P["dates"])
    P["up"] = r2(ref * (1 + p)); P["dn"] = r2(ref * (1 - p))
    tol = 0.005
    P["close_up"] = P["raw_close"] >= P["up"] - tol          # 收在涨停
    P["close_dn"] = P["raw_close"] <= P["dn"] + tol          # 收在跌停
    P["open_up"] = P["raw_open"] >= P["up"] - tol            # 开盘就涨停：买不进
    P["open_dn"] = P["raw_open"] <= P["dn"] + tol            # 开盘就跌停：卖不出
    P["touch_up"] = P["raw_high"] >= P["up"] - tol
    P["valid"] = ~np.isnan(P["open"]) & ~np.isnan(P["close"]) & (P["amount"] > 0)
    # 股票池：沪深主板、创业板、科创板，上市满 60 个交易日，当天有成交
    P["univ"] = P["valid"] & (P["age"] >= 60) & ~np.isnan(ref)
    return P


def nw_t(x, lag=10):
    x = np.asarray(x, dtype=float); x = x[~np.isnan(x)]; n = len(x)
    if n < 5:
        return np.nan
    if n < 20:
        lag = 0          # 第二轮看过结果以后加的：事件只有二三十个日子时不做 Newey-West 修正（第一轮没有这种情况）
    e = x - x.mean(); g = (e @ e) / n
    for L in range(1, min(lag, n - 1) + 1):
        g += 2 * (1 - L / (lag + 1)) * (e[L:] @ e[:-L]) / n
    return x.mean() / np.sqrt(g / n) if g > 0 else np.nan


def ols_alpha(y, x, lag=10):
    """y = a + b x，返回 (a, a 的 Newey-West t, b)。"""
    y = np.asarray(y, float); x = np.asarray(x, float); m = ~np.isnan(y) & ~np.isnan(x); y, x = y[m], x[m]
    X = np.column_stack([np.ones(len(x)), x]); b = np.linalg.lstsq(X, y, rcond=None)[0]; e = y - X @ b; n = len(y)
    XtX_inv = np.linalg.inv(X.T @ X); u = X * e[:, None]; S = u.T @ u
    for L in range(1, lag + 1):
        G = u[L:].T @ u[:-L]; S += (1 - L / (lag + 1)) * (G + G.T)
    V = XtX_inv @ S @ XtX_inv
    return b[0], b[0] / np.sqrt(V[0, 0]), b[1]


def maxdd(r):
    eq = np.cumprod(1 + np.nan_to_num(r)); return float((eq / np.maximum.accumulate(eq) - 1).min())
