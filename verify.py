# -*- coding: utf-8 -*-
"""复现A股第二十轮的失败条目（T01–T05）：py verify.py
第一次会先下载约 570 MB 的固定版本日线（核对 SHA-256）和东方财富的分红、业绩快报、基金持股、两融数据（r20/dl20.py），全部跑完约 10 分钟（两融下载另要半小时），内存要 6 GB 左右。
东方财富的数据没有固定版本，所以不按小数点比：判定相同、t 相差不超过 0.5 就算一致。"""
import json, os, subprocess, sys
H = os.path.dirname(os.path.abspath(__file__)); d = os.path.join(H, "r20")
e = json.load(open(os.path.join(H, "expected.json"), encoding="utf-8")); bad = 0
subprocess.run([sys.executable, "dl20.py"], cwd=d, check=True)
subprocess.run([sys.executable, "-W", "ignore", "r20.py"], cwd=d, check=True, stdout=subprocess.DEVNULL)
o = json.load(open(os.path.join(d, "results", "results20.json"), encoding="utf-8"))
for k, x in e.items():
    v = o[k]; ok = v["verdict"] == "失败" and abs(v["t"] - x["t"]) <= 0.5; bad += not ok
    print(("一致" if ok else "不一致") + " 第 %d 条 %s：%+.3f%%（t %.2f，原来 %.2f）%s" % (x["no"], k, 100 * v["mean"], v["t"], x["t"], v["verdict"]))
print("全部一致" if not bad else "有不一致的")
