# 东方财富数据中心分页下载器 -> jsonl.gz
import sys, json, gzip, time, urllib.request, urllib.parse, concurrent.futures as cf, os
U="https://datacenter-web.eastmoney.com/api/data/v1/get"
def get(params, tries=6):
    url=U+"?"+urllib.parse.urlencode(params)
    for k in range(tries):
        try:
            with urllib.request.urlopen(urllib.request.Request(url,headers={"User-Agent":"Mozilla/5.0"}),timeout=40) as r:
                d=json.loads(r.read())
            return d
        except Exception as e:
            time.sleep(2+3*k)
    raise RuntimeError("fail "+url)
def dl(report, cols, sort, out, flt=None, workers=4, ps=500):
    base={"reportName":report,"columns":cols,"pageSize":ps,"sortColumns":sort,"sortTypes":",".join("1" for _ in sort.split(",")),"source":"WEB","client":"WEB"}
    if flt: base["filter"]=flt
    d=get(dict(base,pageNumber=1)); r=d.get("result")
    if not r: print(report,"empty",d.get("message")); return 0
    pages=r["pages"]; rows={1:r["data"]}
    def f(p): return p, get(dict(base,pageNumber=p))["result"]["data"]
    with cf.ThreadPoolExecutor(workers) as ex:
        for p,data in ex.map(f, range(2,pages+1)): rows[p]=data
    n=0
    with gzip.open(out,"wt",encoding="utf-8") as fo:
        for p in sorted(rows):
            for x in rows[p]: fo.write(json.dumps(x,ensure_ascii=False)+"\n"); n+=1
    print(report, pages, "pages", n, "rows ->", out, flush=True); return n
if __name__=="__main__":
    a=json.loads(sys.argv[1]); dl(**a)
