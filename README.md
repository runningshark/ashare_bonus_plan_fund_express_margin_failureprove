# .

**高送转预案公告、业绩快报大增、基金增持最多、基金重仓、融资余额总量择时：A股第二十轮，5 条全部失败。** 属于 [A股量化失败合集 ashare-failure-archive](https://github.com/runningshark/ashare-failure-archive)。

| # | 编号 | 规则 | 结论 | 关键数字 | 档案 |
|---|---|---|---|---|---|
| 139 | T01 | 高送转预案公告：每 10 股送转 ≥ 5 股的预案公告，次日开盘买，持有 20 天 | 确认失败（不显著） | 每笔超出随手进场 +0.06%（t = 0.14）；训练段 / 验证段 t −0.48 / 1.60 | [详情](reports/T01_high_transfer_plan.md) |
| 140 | T02 | 业绩快报大增：快报净利润同比 ≥ 50%，次日开盘买，持有 20 天 | 确认失败（显著为负） | 每笔超出随手进场 −0.64%（t = −2.09）；训练段 / 验证段 t −1.69 / −1.36 | [详情](reports/T02_express_report_growth.md) |
| 141 | T03 | 基金增持最多：每月买基金持股占流通股比例比上一期增加最多的 10% | 确认失败（为负） | 扣成本后超出等权全市场 −1.57%/年（t = −0.64）；训练段 / 验证段 t −0.93 / 0.02 | [详情](reports/T03_fund_increase.md) |
| 142 | T04 | 基金重仓：每月买基金合计持股占流通股比例最高的 10% | 确认失败（为负） | 扣成本后超出等权全市场 −3.37%/年（t = −1.24）；训练段 / 验证段 t −1.03 / −0.72 | [详情](reports/T04_fund_crowded.md) |
| 143 | T05 | 融资余额总量择时：全市场融资余额比 4 周前高就持有沪深300，否则空仓 | 确认失败（为负） | 择时超额 −1.89%/年（t = −0.73）；训练段 / 验证段 t −0.21 / −0.84；平移检验 p = 0.733 | [详情](reports/T05_margin_total_timing.md) |

- 总览：[FAILURE_REPORT.md](FAILURE_REPORT.md)；档案：[reports/](reports/)；登记和代码在 `r20/`（引擎沿用前几轮）
- 日线约 570 MB，不随仓库转发；其余数据从东方财富数据中心（akshare 用的同一个接口）下载。`py verify.py` 第一次运行时自动下载

```bash
git clone https://github.com/runningshark/.
cd .
pip install numpy pandas
py verify.py
```

不构成任何投资建议。
