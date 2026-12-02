# -*- coding: utf-8 -*-
"""下载第二十轮用的数据：
1. A股日线：chenditc/investment_data 的 qlib 格式数据，固定用 2026-12-01 这一版（约 570 MB，核对 SHA-256），解压到 data/qlib_bin；
2. 东方财富数据中心（akshare 用的同一个接口）：分红送配、业绩快报、机构持股汇总（基金）、每周两融个股明细（两融约半小时），存到 data/em。
   东方财富的数据没有固定版本，本轮用的那一份的行数和 SHA-256 记在 em_snapshot.txt，重新下载的可能有小的差别。"""
import hashlib, os, sys, tarfile, urllib.request
from emdl import dl

URL = "https://github.com/chenditc/investment_data/releases/download/2026-12-01/qlib_bin.tar.gz"
SHA = "f75568b476c2d9e12d6d2326ac38c9894cd6d90944a12b2373a771ffa6c686a4"
H = os.path.dirname(os.path.abspath(__file__))
D = os.path.join(H, "data"); EM = os.path.join(D, "em")
os.makedirs(EM, exist_ok=True)
if not os.path.exists(os.path.join(D, "qlib_bin", "calendars", "day.txt")):
    f = os.path.join(D, "qlib_bin.tar.gz")
    if not os.path.exists(f):
        print("下载", URL); urllib.request.urlretrieve(URL, f)
    h = hashlib.sha256()
    with open(f, "rb") as fh:
        for b in iter(lambda: fh.read(1 << 20), b""): h.update(b)
    if h.hexdigest() != SHA: sys.exit("SHA-256 不一致：%s（应为 %s）" % (h.hexdigest(), SHA))
    with tarfile.open(f) as t: t.extractall(D, filter="data")
J = lambda n: os.path.join(EM, n)
JOBS = [
 ("bonus.jsonl.gz", "RPT_SHAREBONUS_DET", "ALL", "EX_DIVIDEND_DATE,SECURITY_CODE", "(EX_DIVIDEND_DATE>='2009-06-01')"),
 ("express.jsonl.gz", "RPT_FCI_PERFORMANCEE", "ALL", "SECURITY_CODE,REPORT_DATE,UPDATE_DATE", "(REPORT_DATE>='2008-01-01')"),
 ("orghold.jsonl.gz", "RPT_MAIN_ORGHOLD", "SECURITY_CODE,REPORT_DATE,ORG_TYPE,HOULD_NUM,TOTAL_SHARES,HOLD_VALUE,FREESHARES_RATIO,HOLDCHA,HOLDCHA_NUM,HOLDCHA_RATIO,TOTALSHARES_RATIO", "REPORT_DATE,SECURITY_CODE", "(ORG_TYPE=\"01\")(REPORT_DATE>='2008-01-01')"),
]
for out, rep, cols, sort, flt in JOBS:
    if not os.path.exists(J(out)): dl(rep, cols, sort, J(out), flt, workers=3)
# 每周最后一个交易日的两融个股明细（同第十五轮）
import json, gzip
import concurrent.futures as cf
import pandas as pd
from emdl import get
os.makedirs(J("rzrq"), exist_ok=True)
cal = pd.DatetimeIndex(pd.read_csv(os.path.join(D, "qlib_bin", "calendars", "day.txt"), header=None)[0])
cal = cal[(cal >= "2010-03-26") & (cal <= "2026-11-30")]
s = pd.Series(cal, index=cal); wk = s.groupby(cal.to_period("W-FRI")).max().values
def one(d):
    d = pd.Timestamp(d).strftime("%Y-%m-%d"); f = os.path.join(J("rzrq"), d + ".jsonl.gz")
    if os.path.exists(f): return
    base = {"reportName": "RPTA_WEB_RZRQ_GGMX", "columns": "DATE,SCODE,RZYE,RZMRE,RZCHE,RQYL,RQYE,RQMCL,SZ,RZYEZB", "pageSize": 500,
            "sortColumns": "SCODE", "sortTypes": "1", "source": "WEB", "client": "WEB", "filter": "(DATE='%s')" % d}
    r = get(dict(base, pageNumber=1)).get("result"); rows = []
    if r:
        rows += r["data"]
        for p in range(2, r["pages"] + 1): rows += get(dict(base, pageNumber=p))["result"]["data"]
    with gzip.open(f + ".tmp", "wt", encoding="utf-8") as fo:
        for x in rows: fo.write(json.dumps(x, ensure_ascii=False) + "\n")
    os.replace(f + ".tmp", f)
with cf.ThreadPoolExecutor(3) as ex: list(ex.map(one, wk))
print("数据就绪")
