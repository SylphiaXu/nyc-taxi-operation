# B 验收与实跑记录

在本机的独立 PostgreSQL 18.7 实例中恢复了 [A 的全量验证备份](https://github.com/SylphiaXu/nyc-taxi-operation/actions/runs/45674896489)。源清单和分区小时数据覆盖 42 个 Yellow／Green 文件、83,277,166 条输入和 2,742,484 条分区小时汇总，天气范围是 2025 年。常规团队加载方式见 [A → B 接收教程](../../docs/handoff/START_HERE_B_CN.md)。

| 记录 | 验收内容 |
|---|---|
| [B_acceptance.json](B_acceptance.json) | A 原版接收脚本的数据库模式返回 PASS，逐区核对 262 区的冻结查询。 |
| [B_dashboard_examples.json](B_dashboard_examples.json) | 七个真实 PostgreSQL 场景及其耗时，包括工作日期、行政区、天气、对照、空状态和提示。 |
| [B_tests.txt](B_tests.txt) | 本次完整测试执行记录。 |

## 交给 C 的运行路径

筛选通过 Python 的 `get_dashboard_data` 进入 PostgreSQL 的分区小时查询。一份筛选结果同时用于分区地图、小时曲线、汇总值与历史提示。地图边界使用 GeoJSON，键为整数 `zone_id`。离线 OD 图从行程明细计算，供空间分析和展示使用。 [接口说明](../../docs/handoff/B_TO_C_DASHBOARD_CN.md) · [空间分析](../../docs/SPATIAL_ANALYSIS_CN.md)

数据库恢复、查询和测试使用本机独立实例，运行时间属于本次环境。C 的 Streamlit 页面可以使用接口说明和样例开始接线。
