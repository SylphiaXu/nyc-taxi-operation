# C 部分交接｜2025 年 NYC 黄车与绿车的收费和天气

C 将收费字段统一为美元数值，标记收费异常，并把每趟行程关联到纽约本地上车分区和上车小时的天气。输入行的数量和顺序保留。金额缺失保留为 `NA`，实际记录的零值单独统计。

## 共享文件

| 文件 | 用途 |
| --- | --- |
| `clean_fare.py` | 新增收费清洗函数及命令行入口 |
| `run_fare_weather.py` | 新增联合入口，在同一份行程明细上清洗收费、关联天气并输出质量报告 |
| `prepare_weather.py` | 按既定分区—网格映射构建天气表，提供天气关联逻辑 |
| `weather_zone_hour.parquet` | 给行程关联天气用的已验证分区小时表 |
| `quality_report_2025.json` | 新增全年报告，包含按车型与月份统计的收费异常、天气数据质量和关联结果 |
| `HANDOFF.md` | 收费口径、全年结果和运行方法 |

## A、B、C 的数据接口

- A 的共同入口将行程明细传给 C。优先使用已标准化的 `pickup_datetime`。无时区的值按纽约本地时间解释，带时区的值先转换为纽约本地时间。原始黄车使用 `tpep_pickup_datetime`，绿车使用 `lpep_pickup_datetime`。
- B 保留上车分区 `PULocationID` 和下车分区 `DOLocationID`。C 用 `PULocationID` 对应天气表的 `zone_id`。行程已有的标识和其他字段随原行保留。
- C 只在纽约本地上车时间落入**源文件对应的月份**时匹配天气，窗口为当月 1 日 00:00 至下月 1 日 00:00（不含）。上车时间向下取整到小时后与天气表的 `pickup_hour` 左关联，右表键 `(zone_id, pickup_hour)` 唯一，关联前后核对行数。以 1 月绿车为例，A 的入口可调用 `run_fare_weather(trips, weather_zone_hour, service="green", source_month="2025-01")`，接收处理后的明细和质量报告。明细中的 `weather_matched` 和 `weather_match_reason` 记录匹配结果。
- 天气匹配失败时原行保留，天气测量和分类字段为空。报告依次归类为上车时间缺失或无法解析、跨源文件月份、月内分区超出天气覆盖、秋季重复小时、春季跳过小时和其他未匹配。`2025-11-02 01:00` 在纽约当地重复出现，天气表排除了两次观测。`2025-03-09 02:00` 是春季跳时不存在的本地小时。

## 收费分析口径

| 分析 | 使用字段及样本 |
| --- | --- |
| 行程数量 | 按 A、B 认可的行程范围计数。收费缺失或天气缺失的行仍可计入。 |
| 基础车费 | 用 `fare_amount`。典型基础车费可在 `fare_amount_usable` 样本上计算中位数，同时报告有效样本数。 |
| 乘客总收费 | 用 TLC 的 `total_amount`。典型总收费可在 `total_amount_usable` 样本上计算中位数，同时报告有效样本数。该字段包含已记录的收费组成，现金小费未纳入。 |
| 天气与收费对比 | 先选天气匹配成功的行，再用对应收费字段的有效样本。分车型报告行程数和有效收费样本数。 |

`fare_amount` 和 `total_amount` 的默认高值复核线均为 **严格大于 500 美元**。有效样本为大于 0 且不超过复核线的金额。这是项目的分析选择，高值、负值、零值和缺失值均在明细中保留，并在报告中计数。报告按字段记录原始空值、数值解析失败和转换后的缺失，分别核对 `payment_type`、`RatecodeID` 和绿车 `trip_type`。支付代码 0 对应 Flex Fare，支付代码 5 和费率代码 99 对应未知类别。[NYC TLC 黄车字典](https://www.nyc.gov/assets/tlc/downloads/pdf/data_dictionary_trip_records_yellow.pdf) · [NYC TLC 绿车字典](https://www.nyc.gov/assets/tlc/downloads/pdf/data_dictionary_trip_records_green.pdf)

## 全年核验结果

核验覆盖 2025 年黄车和绿车共 24 个逐月 Parquet。12 份绿车上传件的 SHA-256 逐月与 NYC TLC 公开文件一致。黄车附件超过 32 MiB 的工具传输上限，本次统计使用 TLC 的 12 份同名公开文件，上传件的校验值待核。收费清洗与天气关联均保留输入行。匹配率的分母为对应车型的全部输入行。[NYC TLC Trip Record Data](https://www.nyc.gov/site/tlc/about/tlc-trip-record-data.page)

| 指标 | 黄车 | 绿车 |
| --- | ---: | ---: |
| 输入与关联后行数 | 48,722,602 | 591,375 |
| 基础车费缺失／负值／零值／高值复核 | 0／2,848,620／21,614／844 | 0／1,736／2,733／26 |
| 总收费缺失／负值／零值／高值复核 | 0／973,721／6,801／1,210 | 0／1,774／932／27 |
| 天气匹配成功 | 48,601,626（99.7517%） | 589,192（99.6309%） |
| 天气未匹配 | 120,976 | 2,183 |
| 其中月内分区超出天气覆盖 | 109,099 | 1,880 |
| 其中跨源文件月份 | 214 | 248 |
| 其中秋季重复小时 | 11,663 | 55 |

核心金额全年缺失为 0。部分收费组成仍有缺失，例如黄车的 `congestion_surcharge` 和 `airport_fee` 各缺 11,611,894 条，绿车的 `payment_type` 缺 49,880 条。完整的分类计数见 JSON。天气表从 2025-01-01 00:00 覆盖至 2025-12-31 23:00（纽约本地），262 个分区对应 8 个 ERA5 网格，共 2,294,596 个分区小时，重复键和天气测量缺失均为 0。气温单位为 °C，总降水与雨量为 mm，降雪为 cm，风速为 km/h。

## 本地运行

将 Python 脚本和天气表放入同一目录，将行程 Parquet 放入 `raw/`。收费清洗可单独运行。加 `--report-only` 时只输出质量 JSON。

```bash
python3 -m pip install pandas numpy pyarrow
python3 clean_fare.py --input raw/green_tripdata_2025-01.parquet --outdir c_results
```

联合入口默认生成逐文件的 `*_fare_weather_quality.json`。

```bash
python3 run_fare_weather.py --input raw/*_tripdata_2025-*.parquet \
  --weather weather_zone_hour.parquet --outdir c_results
```

给团队生成合并明细时，加 `--write-parquet`。如 A 输出的文件改了名字，对单个文件明确指定 `--service green --source-month 2025-01`，按需用 `--pickup-col` 和 `--zone-col` 指定字段。

