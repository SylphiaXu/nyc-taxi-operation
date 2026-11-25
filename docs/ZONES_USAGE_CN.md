# NYC Taxi 空间与距离清洗

本次处理 2025 年 1 月至 2026 年 9 月的 Yellow 和 Green 行程。原始 Parquet 来自 `2025/2025` 和 `2026/2026`，分区对照表和 Shapefile 来自 `Weather_Zones_Dictionaries/Weather_Zones_Dictionaries`。脚本逐月读取，结果写入 `location_output`。

提交目录内有清洗脚本、分区表、Shapefile、质量报告和运行记录。42 个清洗后的月度 Parquet 保存在项目原目录的 `location_output/trips/`。

## 运行

复跑时使用项目原目录的 `clean_location.py`，让脚本与原始数据文件夹处在同一层。此次运行使用 Python 3.12、pandas 3.0.1 和 PyArrow 26.0.1。

```powershell
python -m pip install pandas==3.0.1 pyarrow==26.0.1
python clean_location.py --pilot
python clean_location.py
```

`--pilot` 处理 2025 年 1 月的 Green 和 Yellow，保留独立的试跑报告。全量运行会重新处理这两份文件，并写出全部月份的报告。

## 清洗规则

- 每个原始行程保留原有字段、行序和上下车编号。用 `PULocationID`、`DOLocationID` 分别匹配 `LocationID`，新增上、下车的区域名、行政区和状态。
- `pu_location_status` 和 `do_location_status` 使用 `nyc`（纽约五区）、`newark_airport`（1）、`unknown`（264）、`outside_nyc`（265）、`missing`（原值缺失）、`unmapped`（对照表没有这个编号）。有效上车区的行程可以用于接客量统计，即使下车区未知。
- 分区表有 265 个编号。原始地图的 263 个编号为 1–263，其中 1 是 Newark Airport。地图保留原始坐标系。
- `trip_distance` 保留原始英里数。新增 `distance_status`，值为 `positive`、`zero`、`negative`、`missing`（空值或 NaN）或 `nonfinite`（正负无穷）。任何有限正值都记为 `positive`，其含义只是大于零。报告记录每个文件的最大正距离，便于讨论异常上限。

## 工作记录

| 路径 | 内容 |
|---|---|
| `clean_location.py` | 清洗函数和运行入口 |
| `location_output/zones.csv` | 分区对照表及 `location_status`、`is_nyc`、`has_geometry` |
| `location_output/taxi_zones/` | 解包后的 Shapefile。打开 `taxi_zones.shp` 时，同目录的配套文件一起使用 |
| `location_output/pilot_quality_report.csv` | 2025 年 1 月试跑报告 |
| `location_output/quality_report.csv` | 每个文件的进出行数、上／下车区状态、里程状态和最大正距离 |
| `location_output/pilot_run.log`、`location_output/full_run.log` | 本次实际运行的逐文件记录 |
| `location_output/verification.log` | 逐文件核对原始字段、行序、行数和报告计数的记录 |

## 本次结果

- 试跑处理 Green 48,326 行、Yellow 3,475,226 行。全量处理 42 个月度文件、83,277,166 行，逐批核对了每个文件的原始字段值和行序。
- 上车区未知 121,860 行，下车区未知 158,556 行。两端均没有空编号或对照表里找不到的编号。
- 零英里 2,541,186 行。最大记录为 397,994.37 英里，来自 `yellow_tripdata_2025-07.parquet`，原始值已保留。

## 和公共流程合并

A 可以从此提交目录导入函数和分区表，对同一批行程调用清洗函数。

```python
import pandas as pd
from clean_location import clean_location

zones = pd.read_csv("location_output/zones.csv", keep_default_na=False)
trips = clean_location(trips, zones)
```

公共流程定好后，再根据团队约定把公共底表和分区表导入 PostgreSQL。
