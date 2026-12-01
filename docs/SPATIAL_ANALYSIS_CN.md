# B 组空间与 OD 分析

比较 2025 和 2026 年各自 1–9 月、纽约当地时间 17:00 至 20:00（不含 20:00）的已记录 NYC TLC 行程。只纳入共享日历标记为 `Weekday` 的日期。Yellow 与 Green 各自统计，两个年份各有 188 个符合条件的日期。OD 指上车分区到下车分区。

## 样本口径与数据质量

| 指标 | 样本或分母 |
|---|---|
| 接客量 | 上车时间有效并落在选定窗口内，上车区在纽约五个行政区。日均接客量用当年接客量除以 188 天。 |
| OD 行程量 | 满足接客量条件，且下车区也在纽约五个行政区。目的地占比以同一车型、同一年、同一上车区的全部合格 OD 为分母。 |
| 平均有效时长 | 根据共享时间模块，起终点时间有效且实际经过时长大于 0、至多 360 分钟。用有效总分钟除以有效时长样本量。 |

B 的空间清洗保留了 42 个文件中的 83,277,166 条行程。本 Notebook 的比较窗口使用其中对应月份的 36 个本地 Parquet 文件，包含 70,217,453 条源记录。应用上述筛选后有 10,234,185 条有效接客和 10,175,258 条完整 OD。36 个源文件的窗口内有效上车、纽约五区接客及完整 OD 计数均与独立 DuckDB SQL 核对一致。 [按文件覆盖](../reports/spatial/coverage_by_source.csv) · [独立复算](../reports/spatial/source_crosscheck.csv) · [核对日志](../reports/spatial/verification.txt)

## 五个空间问题

1. **工作日晚间接客量同比怎样变化？** Yellow 由日均 27,877 次降到 25,863 次（−7.2%），Green 由 383 次降到 314 次（−18.1%）。对应的接客样本数为 Yellow 5,240,800 → 4,862,254、Green 72,093 → 59,038。 [结果总表](../reports/spatial/window_overview.csv)
2. **2026 年两个车型的接客热点在哪里？** Yellow 排第一的是 Midtown Center（283,629 次），Manhattan 占 Yellow 接客的 90.3%（4,390,344／4,862,254）。Green 排第一的是 East Harlem North（11,597 次），之后是 East Harlem South（10,775 次），两区合计占 Green 接客的 37.9%（22,372／59,038）。 [分区汇总](../reports/spatial/pickup_by_zone.csv) · [Yellow 接客地图](../reports/spatial/pickup_map.png)
3. **2026 年 Yellow 从 Midtown Center（161）出发最常去哪里？** Upper East Side South 排第一，为 21,763 次，占该起点有效 OD 的 7.7%（分母 282,665）。该起点前五个目的地合计 75,386 次，占 26.7%。 [Midtown Center 排名图](../reports/spatial/destinations_from_161.png)
4. **同一窗口内，2026 年 Yellow 从 JFK Airport（132）出发最常去哪里？** Times Sq/Theatre District 以 7,941 次排第一，JFK Airport 同区行程以 7,924 次排第二，两者仅差 17 次。JFK 起点的全部有效 OD 有 164,266 次，前五个目的地合计 26,804 次，占 16.3%。 [JFK 排名图](../reports/spatial/destinations_from_132.png) · [目的地排名数据](../reports/spatial/top_destinations.csv)
5. **同期平均有效行程时长怎么变？** Yellow 从 16.60 分钟升到 17.48 分钟（有效样本 5,184,800 → 4,799,771），Green 从 14.47 分钟升到 15.91 分钟（71,776 → 58,889）。 [结果总表](../reports/spatial/window_overview.csv)

## P3 和 P6 展示材料

### P3 数据与质量

> 空间清洗验证了 42 个文件、8,327.7 万条行程。我们选取两年均覆盖的 1–9 月工作日 17 点到 20 点做同比，对 36 个源文件逐一独立复算。窗口和分区筛选后得到约 1,023.4 万条接客记录，以及约 1,017.5 万条起终点都在纽约五区的 OD。

建议在页上并排列出源记录数、有效接客数、完整 OD 数，并标明每年各有 188 个纳入的日期。 [覆盖表](../reports/spatial/coverage_by_source.csv)

### P6 空间发现

> 2026 年同期，Yellow 日均接客量下降 7.2%，Green 下降 18.1%。Yellow 的接客热点在 Midtown Center。从该区出发的 Yellow 有 282,665 条有效 OD，最常去 Upper East Side South，占 7.7%。作为对照，JFK 起点前五个目的地占 16.3%，低于 Midtown Center 的 26.7%。

可以用接客地图定位热点，再用 Midtown Center 排名图解释起点和目的地分母。地图颜色是非线性的，色条以接客次数标示。 [接客地图](../reports/spatial/pickup_map.png) · [Midtown Center 排名图](../reports/spatial/destinations_from_161.png) · [JFK 排名图](../reports/spatial/destinations_from_132.png)

## 查看与复跑

打开已执行的 [空间分析 Notebook](../notebooks/02_spatial_analysis.ipynb) 可以查看结果表和三张图。若要复跑，在仓库根目录安装 `requirements-analysis.txt` 后执行 `python -m jupyter lab notebooks/02_spatial_analysis.ipynb`。默认从仓库旁边的 `../location_output/trips/` 读取 B 的清洗文件。若使用仓库数据目录下的原始 TLC 文件，在第一个代码单元将 `trips_dir` 改为 `project / "data" / "raw" / "tlc"`。需要每年 1–9 月的 Yellow 和 Green，共 36 份。复跑结果写入 `outputs/spatial/`，已交付的汇总和图存放在 `reports/spatial/`。 [Notebook 执行记录](../reports/spatial/notebook_execution.txt)

| 交接文件 | 用途 |
|---|---|
| [spatial.py](../src/analysis/spatial.py) | 对本地 Parquet 按时间窗口汇总分区接客、有效时长及 OD，并计算目的地排名。 |
| [spatial_maps.py](../src/analysis/spatial_maps.py) | `pickup_map` 接收 `PULocationID`、`pickup_count`，`destination_chart` 接收 `do_zone`、`trip_count`。 |
| [od_routes.parquet](../reports/spatial/od_routes.parquet) | 两年各车型、各起终点组合的行程计数，可直接用于这一选定窗口的 OD 查询。 |

Notebook 的输入是本地 Parquet，反映的是所选窗口内的历史行程。共同 PostgreSQL 的验收证据以相应数据库验证记录为准。
