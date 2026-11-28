# B下一步：空间分析、公共查询与交给C的接口

## B的交付清单

1. 在自己的机器通过check_B_handoff.py --database，并保存outputs/handoff/B_acceptance.json。
2. 提出3–5个空间问题，保留可执行Notebook和结果。例如：同一晚间哪些区域方向相反；相邻区域是否共享周末规律；同一区域不同车型是否有不同节奏。
3. 复用src/database/queries.py，补齐当前筛选下的小时曲线、具体星期、borough/zone与天气/费用查询。
4. 提供zone_id可直接连接的GeoJSON；给C固定的输入输出样例。
5. 新增统一入口get_dashboard_data(filters)。这仍是B待开发内容，当前交付没有伪装为已实现的界面后端。
6. 接入src.insights.catalog，在构建真实query context后返回1–2条提示；向C交付完整错误约定。

## 建议的目录与接口

待新增：src/services/dashboard.py。已有查询入口：zone_summary、city_time_profile、available_data。

| 返回项 | 含义 |
|---|---|
| meta | 真正生效的筛选、覆盖范围、样本分母、提示context |
| summary | 当前筛选指标 |
| zone_table | 区域指标表 |
| hourly_profile | 相同条件下的小时曲线 |
| comparisons | 合法对照结果，没有对照就明确缺失 |
| insights | 已匹配卡片及证据范围；前端只展示，不另猜触发条件 |

条件包含date_start、date_end、service、hours、weekday_numbers/day_types、borough/zone_ids、weather_class、nyc_only/location_scope、view。

一组日期中的小时17/18/19表示17–20点。具体星期筛选需加入SQL，不要只给提示context写“Friday”却仍查询全部工作日。

## 现有函数的能力与缺口

- zone_summary支持日期、车型、小时、区域ID、日类型、天气类和NYC范围，可返回接客/费用/时长及分母。
- city_time_profile只有年份与全市时间维度，不支持任意区域/天气筛选，不能把它直接当成选定区域曲线。
- 当前zone_summary不足以自动保证跨2025/2026日期的完整天气覆盖。B应提前检查：天气条件不为all时，任一所选日期缺覆盖就明确提示；不要静默只用有天气的一部分。
- 普通零接客小时计入eligible_hours，未加载的月份和不确定DST小时不是零。
- 两车型汇总的小时分母是实际时钟小时，不是服务小时数相加；提示仍以单车型匹配。
- 车费/时长各自使用有效样本，按分子分母汇总，不平均各区/各小时的均值。
- 目的地、距离、中位数、支付方式分布需要明细或新粒度表，不从上车分区汇总硬推。

## 52条提示怎么接

```python
from src.insights.catalog import load_catalog, select_hints
cards = load_catalog()
context = {
    "service_type":"green", "zone_id":74, "location_scope":"single_zone",
    "year":2025, "months":list(range(1,13)), "weekdays":[6,7],
    "hours":[20,21,22,23], "nonholiday":True, "weather_class":"all",
    "view":"general", "start_date":"2025-01-01", "end_date":"2025-12-31"
}
matched = select_hints(context, cards, max_cards=2, allow_background=True)
```

上例仅演示Green、East Harlem North、全年周末晚间，不是任意筛选的默认提示。上面的context必须由实际生效的SQL筛选产生。

- start_date/end_date用于识别部分月份、单日或跨年范围；比证据更窄的查询只能展示有明确标签的背景。
- 如果传入date表示单一天，即使未手动设置date_specific，也不会把全年卡片标为当前精确结果。
- months是实际参与查询的月份；若月份不连续，SQL也必须明确排除中间月份。
- nonholiday=True仅表示已排除联邦节假日，不能把包含假日的所有日期标成普通工作日。
- location_scope=single_zone仅用于一个明确分区；严格五区全市用nyc_only。旧全市卡片是source_all_pickups，不会自动套用。
- 加入学校假期、支付方式、目的地等未建模的条件时，设置extra_filters=True，待新证据齐备后再扩展卡片。
- 页面view分别是general、hourly_profile、period_comparison、holiday_overview。未开发对应页面时，相关卡片不会出现。
- 3条天气候选published=False，交C复核再发布；不要为了让界面有提示就打开全部。

## B → C验收

- C不改SQL就能更换支持的筛选，得到真实结果。
- 地图、表格、曲线、提示范围一致。
- 2026＋雨天显示缺天气覆盖；无记录、未加载与小样本可区分。
- 至少提供5个固定场景及输出，记录实际查询耗时；不预先声称某个未测延迟。
- C主要负责界面与天气解释，B继续负责查询和空间错误，A继续负责数据库与口径支持。

