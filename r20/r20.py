# -*- coding: utf-8 -*-
"""A股第二十轮：高送转预案、业绩快报、公募基金增持和重仓、融资余额总量择时。先 py dl20.py 下载数据，再 py r17.py（写 results/results18.json）。
规则见《事先登记_A股第二十轮.md》。成本、涨跌停、统计量沿用前几轮（engine1）。"""
import json, os, gzip, gc
import numpy as np
import pandas as pd
import engine1 as E1
from engine1 import P, D, T, N, VALID, UNIV, CLOSE, STAMP, ev_stats, _exit, CUM_OO, xsec, xs_stats, idx_stats
import glob
from common import H, COMM, SLIP

E1.THR = 3.5
CODES = list(P["codes"]); CIDX = {c: i for i, c in enumerate(CODES)}
EM = os.path.join(H, "data", "em")
np.seterr(invalid="ignore", divide="ignore")
for _k in ("raw_open", "raw_high", "raw_low", "raw_close", "up", "dn", "ref", "touch_up", "high", "low", "factor", "close_up", "close_dn"):
    P.pop(_k, None)
for _k in ("R_CO", "R_CC"):
    setattr(E1, _k, None)
gc.collect()
MAIN = np.array([c.startswith("sh60") or c.startswith("sz00") for c in CODES])
MAINM = np.broadcast_to(MAIN, (T, N))
DPOS = {d: i for i, d in enumerate(D)}


def rows(name):
    with gzip.open(os.path.join(EM, name), "rt", encoding="utf-8") as f:
        for l in f:
            yield json.loads(l)


def tidx(day):
    k = int(np.searchsorted(D, pd.Timestamp(day[:10])))
    return k if k < T else None


def code_of(s):
    s = str(s)
    return ("sh" if s.startswith("6") else "sz") + s


def trades_fixed_noov(entry, hold, cost=1.0):
    """t 收盘出信号，t+1 开盘买，持有 hold 天开盘卖；同一只股票持仓期间不重复进场。"""
    entry = entry & UNIV
    out = []
    for j in np.where(entry.any(0))[0]:
        ts = np.where(entry[:, j])[0]; free = 0; i = 0
        while i < len(ts):
            t = ts[i]
            if t < free: i = np.searchsorted(ts, free); continue
            e = t + 1
            if e >= T - 1 or not VALID[e, j] or P["open_up"][e, j]: i += 1; continue
            x, px = _exit(j, e + hold)
            if x is None: break
            g = px / P["open"][e, j] - 1
            net = (1 + g) * (1 - cost * (COMM + SLIP + STAMP[x])) / (1 + cost * (COMM + SLIP)) - 1
            out.append((e, j, x, g, net, np.expm1(CUM_OO[x] - CUM_OO[e])))
            free = x; i = np.searchsorted(ts, free)
    return np.array(out) if out else np.zeros((0, 6))


def mask(keys, lag=0):
    m = np.zeros((T, N), bool)
    for t, j in keys:
        if t + lag < T: m[t + lag, j] = True
    return m




def bonus_plan(lo):
    out = set()
    for r in rows("bonus.jsonl.gz"):
        if (r.get("BONUS_IT_RATIO") or 0) < lo or not r.get("PLAN_NOTICE_DATE"): continue
        c = code_of(r["SECURITY_CODE"]); t = tidx(r["PLAN_NOTICE_DATE"])
        if c in CIDX and t is not None: out.add((t, CIDX[c]))
    return sorted(out)


def express(lo):
    out = set()
    for r in rows("express.jsonl.gz"):
        d = r.get("NOTICE_DATE") or r.get("UPDATE_DATE"); g = r.get("JLRTBZCL"); npv = r.get("PARENT_NETPROFIT")
        if not d or g is None or npv is None or npv <= 0 or g < lo: continue
        c = code_of(r["SECURITY_CODE"]); t = tidx(d)
        if c in CIDX and t is not None: out.add((t, CIDX[c]))
    return sorted(out)


def fund_hold():
    """基金合计持股占流通股比例；报告期结束后 122 个自然日才可用。返回 (水平, 比上一期的变化)。"""
    by = {}
    for r in rows("orghold.jsonl.gz"):
        if r.get("ORG_TYPE") != "01" or r.get("FREESHARES_RATIO") is None: continue
        c = code_of(r["SECURITY_CODE"])
        if c in CIDX: by.setdefault(CIDX[c], {})[r["REPORT_DATE"][:10]] = r["FREESHARES_RATIO"]
    lev = np.full((T, N), np.nan, np.float32); chg = np.full((T, N), np.nan, np.float32)
    for j, d in by.items():
        ks = sorted(d); prev = None
        for k in ks:
            t = int(np.searchsorted(D, pd.Timestamp(k) + pd.Timedelta(days=122)))
            if t < T:
                lev[t, j] = d[k]
                if prev is not None and (pd.Timestamp(k) - pd.Timestamp(prev)).days < 100: chg[t, j] = d[k] - d[prev]
                else: chg[t, j] = np.inf          # 上一期缺失：这一期没有变化值，不沿用旧值
            prev = k
    lev = pd.DataFrame(lev).ffill().to_numpy(copy=True); chg = pd.DataFrame(chg).ffill().to_numpy(copy=True)
    chg[~np.isfinite(chg)] = np.nan
    return lev.astype(np.float32), chg.astype(np.float32)


def margin_total():
    tot = {}
    for f in sorted(glob.glob(os.path.join(EM, "rzrq", "*.jsonl.gz"))):
        t = DPOS.get(pd.Timestamp(os.path.basename(f)[:10]))
        if t is None: continue
        s = 0.0; n = 0
        with gzip.open(f, "rt", encoding="utf-8") as fh:
            for l in fh:
                r = json.loads(l)
                if r.get("RZYE"): s += r["RZYE"]; n += 1
        if n: tot[t] = s
    return pd.Series(tot).sort_index()


def margin_pos(k):
    s = margin_total(); w = s.index.values; v = s.values
    pos = np.full(T, np.nan)
    for i in range(k, len(w)):
        pos[w[i]] = 1.0 if v[i] > v[i - k] else 0.0
    return pd.Series(pos).ffill().fillna(0.0).values


NAMES = {"T01": "高送转预案公告", "T02": "业绩快报大增", "T03": "基金增持最多", "T04": "基金重仓", "T05": "融资余额总量择时"}


def main():
    R = {}

    def ev(key, a, hold, variants):
        s = mask(a)
        mk = lambda c: trades_fixed_noov(s, hold, c)
        st = ev_stats(mk(1.0)); st["t_cost2"] = ev_stats(mk(2.0))["t"]; z = ev_stats(mk(0.0)); st["mean_cost0"], st["t_cost0"] = z["mean"], z["t"]
        st["variants"] = {k: {kk: ev_stats(f())[kk] for kk in ("mean", "t", "n")} for k, f in variants(s).items()}
        st["verdict"], st["criteria"] = E1.verdict(st, st["variants"], False); st["kind"] = "event"; st["name"] = NAMES[key]; R[key] = st
        print(key, NAMES[key], "事件", len(a), st["verdict"], "超额 %+.3f%% t %.2f 训练 %.2f 验证 %.2f n %d" % (100 * st["mean"], st["t"], st["t_train"], st["t_val"], st["n"]),
              {k: (round(v["t"], 2), v["n"]) for k, v in st["variants"].items()}, flush=True)
        gc.collect()

    main_ = lambda s, h=20: trades_fixed_noov(s & MAINM, h)
    ev("T01", bonus_plan(5), 20, lambda s: {"持有 5 天": lambda: trades_fixed_noov(s, 5), "送转 ≥ 10": lambda: trades_fixed_noov(mask(bonus_plan(10)), 20), "只要主板": lambda: main_(s)})
    ev("T02", express(50), 20, lambda s: {"持有 60 天": lambda: trades_fixed_noov(s, 60), "同比 ≥ 100%": lambda: trades_fixed_noov(mask(express(100)), 20), "只要主板": lambda: main_(s)})

    def xs(key, score):
        mk = lambda c, q=0.1, f="M", ex=None: xsec(score, q, f, False, extra=ex, cost=c)
        st = xs_stats(*mk(1.0)); st["t_cost2"] = xs_stats(*mk(2.0))["t"]; z = xs_stats(*mk(0.0)); st["mean_cost0"], st["t_cost0"] = z["mean"], z["t"]
        V = {"20%": lambda: mk(1.0, q=0.2), "每周": lambda: mk(1.0, f="W"), "只要主板": lambda: mk(1.0, ex=MAINM)}
        st["variants"] = {k: {kk: xs_stats(*f())[kk] for kk in ("mean", "t")} for k, f in V.items()}
        st["verdict"], st["criteria"] = E1.verdict(st, st["variants"], False); st["kind"] = "xsec"; st["name"] = NAMES[key]; R[key] = st
        print(key, NAMES[key], st["verdict"], "超额 %+.2f%%/年 t %.2f 训练 %.2f 验证 %.2f" % (100 * st["mean"], st["t"], st["t_train"], st["t_val"]),
              {k: round(v["t"], 2) for k, v in st["variants"].items()}, flush=True)
        gc.collect()
    lev, chg = fund_hold()
    cov = lambda a: float(np.mean(np.isfinite(a[E1.T0:])[UNIV[E1.T0:]]))
    print("基金持股覆盖率 水平 %.3f 变化 %.3f" % (cov(lev), cov(chg)), flush=True)
    xs("T03", chg); xs("T04", lev); del lev, chg; gc.collect()

    p4, p2, p8 = margin_pos(4), margin_pos(2), margin_pos(8)
    print("T05 持仓比例 %.2f" % p4[E1.T0:].mean(), flush=True)
    st = idx_stats(p4, delay=1); st["t_cost2"] = idx_stats(p4, delay=1, side=2 * E1.ETF_SIDE, shift=False)["t"]
    z = idx_stats(p4, delay=1, side=0.0, shift=False); st["mean_cost0"], st["t_cost0"] = z["mean"], z["t"]
    V = {"2 周": lambda: idx_stats(p2, delay=1, shift=False), "8 周": lambda: idx_stats(p8, delay=1, shift=False), "中证1000": lambda: idx_stats(p4, code="sh000852", delay=1, shift=False)}
    st["variants"] = {k: {kk: f()[kk] for kk in ("mean", "t")} for k, f in V.items()}
    st["verdict"], st["criteria"] = E1.verdict(st, st["variants"], True); st["kind"] = "index"; st["name"] = NAMES["T05"]; R["T05"] = st
    print("T05", st["verdict"], "择时超额 %+.2f%%/年 t %.2f 训练 %.2f 验证 %.2f 平移 p %.3f" % (100 * st["mean"], st["t"], st["t_train"], st["t_val"], st["shift_p"]),
          {k: round(v["t"], 2) for k, v in st["variants"].items()}, flush=True)

    os.makedirs(os.path.join(H, "results"), exist_ok=True)
    json.dump(R, open(os.path.join(H, "results", "results20.json"), "w", encoding="utf-8"), ensure_ascii=False, indent=1,
              default=lambda o: bool(o) if isinstance(o, np.bool_) else float(o))


if __name__ == "__main__":
    main()
