# B → C Dashboard 接口交接

Streamlit 从 `src.services.dashboard` 导入 `get_dashboard_data`。地图、表格、小时曲线和提示共用一次调用的筛选结果。先按 A 的接收教程加载团队数据包并配置本地 PostgreSQL。下面的样例命令使用当前机器配置的数据库。 [A → B 数据接收教程](START_HERE_B_CN.md) · [Dashboard 服务](../../src/services/dashboard.py)

```bash
python scripts/check_B_handoff.py --database
python scripts/run_B_dashboard_examples.py
```

第一个命令核对加载范围与 A 保存的真实查询。第二个命令运行本接口的七个场景，记录实际返回值与用时到 `outputs/handoff/B_dashboard_examples.json`。可用 `--output 路径` 指定输出。`elapsed_ms` 记录一次 Python 调用的用时，包括服务为该调用建立的数据库连接。报告用 `checks` 标明单场景是否达标，用 `zone_table_total_rows` 记录区域表完整行数，`data.zone_table` 只保留前五行供阅读。任一校验不符时，脚本写出报告并以状态码 1 退出。以本机生成报告的 `status` 和案例用时为准。 [场景脚本](../../scripts/run_B_dashboard_examples.py)

## 一次查询

```python
from src.services.dashboard import get_dashboard_data

result = get_dashboard_data({
    "date_start": "2025-01-01",
    "date_end": "2025-01-31",
    "service": "yellow",
    "hours": [17, 18, 19],
    "weekday_numbers": [5],
    "borough": "Manhattan",
    "zone_ids": [161],
    "weather_class": "all",
    "nyc_only": True,
    "view": "hourly_profile",
})
```

服务默认在一个 PostgreSQL 只读快照中读取覆盖、主查询和对照。传入 `connection=` 时，由调用方管理连接及事务。

| 参数 | 前端处理 |
|---|---|
| `date_start`, `date_end` | 必填，ISO 日期，两端均含当天。按纽约当地日历和上车小时筛选。 |
| `service` | `green`、`yellow` 或两者组成的列表。省略或用 `all` 时选两种。 |
| `hours` | 0–23 的整数列表。`[17, 18, 19]` 表示 17:00 至 20:00，20:00 为排除边界。省略时选全部小时。 |
| `weekday_numbers`, `day_types` | 周一为 1，周日为 7。日类型可选 `Weekday`、`Weekend`、`Federal holiday`，两类筛选同时传入时取交集。省略时选全部。 |
| `borough`, `zone_ids` | `borough` 可用一个行政区名或列表，`zone_ids` 使用整数列表。两者同时传入时取交集。全来源模式中的 `-1` 表示缺失上车区的记录。 |
| `weather_class` | `all`（默认）、`rain`、`dry`、`other_precipitation`。`dry` 表示无降水。 |
| `nyc_only`, `location_scope` | `nyc_only` 默认开启，适合五区地图。可选 `location_scope` 为 `nyc_only`、`source_all_pickups` 或 `single_zone`，前两者须与显式传入的 `nyc_only` 一致，`single_zone` 须指定一个区域 ID。 |
| `view` | `general`（默认）、`hourly_profile`、`period_comparison`、`holiday_overview`。用于提示匹配。 |
| `compare_to` | 可选对象，只覆盖 `date_start`、`date_end`、`weather_class`，其余条件沿用主查询。 |

## JSON 返回字段

| 字段 | 内容 |
|---|---|
| `meta` | 状态 `status`、错误 `error`、小样本阈值 `sample_threshold`。参数通过检查后提供实际生效的 `filters`，读取数据库后提供 `coverage`，成功查询后提供 `insight_context`，可能为 `null`。 |
| `summary` | 本次筛选合计行，包含指标和 `sample_status`。 |
| `zone_table` | 区域记录列表，含 `zone_id`、`zone_name`、`borough`、指标和 `sample_status`。 |
| `hourly_profile` | 当地上车小时记录列表，含 `pickup_hour` 以及同口径指标和 `sample_status`。 |
| `comparisons` | 未请求时为 `{"status":"not_requested"}`。成功执行时有对照筛选、对照汇总、对照的样本状态和 `difference`。对照不可用时为 `{"status":"unavailable","error":{"code":"…","message":"…"}}`。 |
| `insights` | 最多两条有证据范围的历史提示。可为空列表。 |

### 图表、分母和空状态

- 地图读取 WGS84 GeoJSON，用 `feature.properties.zone_id` 和 `zone_table` 的整数 `zone_id` 连接。未匹配的图形可保留底图边界，标示筛选之外或无有效小时。只有查到 `eligible_hours > 0` 且 `trip_count == 0` 的区域才标为零接客。 [五区 GeoJSON](../../data/reference/taxi_zones.geojson)
- `trip_count` 是历史记录中的有效上车数。`avg_trips_per_hour` 用 `trip_count / eligible_hours`。`eligible_hours` 计不同的实际 UTC 时钟小时，正常零接客小时仍计入，合并两种车型时同一小时只计一次。全区或小时曲线以该层级的实际小时去重，勿把各区的小时相加。按天气筛选时，区域只计符合天气条件的观测小时。
- `avg_trip_duration_minutes` 用 `duration_minutes_sum / duration_trip_count`，单位分钟。`avg_base_fare` 用 `fare_amount_sum / fare_trip_count`，单位美元。展示两个样本量。`total_amount_sum` 有自己的 `total_amount_trip_count`。分母为零时比率为 `null`，页面可用 `—`。
- `meta.status` 或区域／小时的 `sample_status` 为 `ok` 时可正常展示。`low_sample` 表示有 1–29 条接客，显示样本数及小样本提示。`zero_pickups` 表示有符合条件的小时、接客数为零。`no_matching_hours` 表示符合条件的小时为零，页面应显示「筛选条件下没有可用小时」，此时小时比率为空。
- `meta.coverage` 提供各车型的加载月份和天气范围。选定天气条件时，任一选中区或小时缺观测都会返回覆盖错误。汇总的 `weather_observed_hours` 和 `weather_coverage_fraction` 按至少一区有观测的独立时钟小时统计。`weather_zone_hours_complete` 表示所选区与小时的组合是否全部有观测，无可用小时范围时为 `null`。 [共用指标口径](METRICS_AND_SCOPE_CN.md)

### 查询错误、对照和提示

`meta.status == "error"` 时显示 `meta.error.message`，按 `meta.error.code` 决定界面动作。错误返回的区域表和小时曲线为空。

| 错误码 | 界面动作 |
|---|---|
| `invalid_filter` | 让用户修改日期、区域、天气类或其它非法输入。 |
| `source_coverage` | 提示所选车型和月份缺行程源，允许用户改选已加载范围。 |
| `weather_coverage` | 提示缺少所选范围的天气，允许改为 `all` 或改选有覆盖的范围。 |
| `database_error` | 显示数据库查询失败并允许重试，保留当前筛选。 |

`comparisons.difference.avg_trips_per_hour` 是主查询每小时接客数减对照值。展示两侧日期、天气和有效小时数。任一比率为空时差值为空。对照若为 `unavailable`，仍可展示主查询并单独显示对照报错。

提示显示 `title_cn`、`text_cn`、`display_badge` 和 `scope_label`，以返回的 `match_type` 区分同口径历史描述、单次历史事件与较大范围背景。`insights` 为空时可隐藏提示区。同比提示要求单车型、上年同期、同天气条件且对照查询可用。目的地与 OD 见单独的离线空间分析。 [历史提示目录](../../reports/insights/README.md) · [B 空间分析](../SPATIAL_ANALYSIS_CN.md)

## 七个对接场景

| 场景 | 脚本校验 |
|---|---|
| 2025 年 1 月 Green，17:00–20:00，全部日类型和天气，纽约五区 | A 的冻结基线为 10,943 次接客、262 区、93 小时。 |
| 2025 年 1 月 Yellow，仅周五，Midtown Center（161），Manhattan | 仅该区，三个小时各纳入 5 个周五，共 15 小时。 |
| 2025 年 1 月 Yellow，雨天 | 天气筛选可用，有符合条件的小时和接客。 |
| 2026 年 1 月 Yellow，雨天 | 检出天气覆盖错误。 |
| 合并两车型，比较 2026 年 1 月与 2025 年 1 月 | 主查询和对照各有 93 个实际小时，返回小时接客率差。 |
| 日期为 2025-01-02（周四），筛选周五 | `no_matching_hours`，符合条件的小时为零，每小时接客率为空。 |
| 2025 年 Green，非节假日周末 20:00–24:00，East Harlem North | 至少返回一张与实际筛选范围一致的历史提示。 |

冻结结果可以独立查看。各场景的本机返回值和耗时由上面的脚本在已加载数据库上生成。 [A 冻结查询及口径](../../data/sample/handoff/case_manifest.json) · [A 冻结区表](../../reports/database/actual_zone_query.csv)
