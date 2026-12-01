# 交给 A 的 2026 天气数据

范围是纽约本地 2026 年 1 月 1 日 00:00 至 9 月 30 日 23:00，覆盖 8 个 ERA5 网格和 262 个上车分区。3 月 8 日 02:00 为纽约春季跳时。总计 52,408 个网格小时、1,716,362 个唯一分区小时。五项天气测量均无缺失，分区小时键无重复。

`NYC_Hourly_Weather_2026_ERA5.csv` 由仓库记录的 Open-Meteo 请求重建，SHA-256 为 `c256aafbb9ce9f41113f706b49576f51e32c2c33087815bd0782fe577cc4b68f`，与团队来源记录一致。各网格的原始 HTTP JSON 字节校验另列于报告。温度和风速取上车小时起点的值，降水量、雨量和降雪量对应上车小时累计。

`weather_zone_hour_2026_01_to_09.parquet` 已通过 A 的加载器试装。A 在团队数据库配置完成后，在项目根目录运行下列命令。

```bash
python -m src.database load-weather --parquet "/解压路径/weather_zone_hour_2026_01_to_09.parquet"
python -m src.database available
```

`C_2026_Weather_Acceptance.json` 含原文件校验与数据质量记录。恢复后的 A/B 本地测试库试装期间，两车型各 9 个月的降雨覆盖查询共 18 项通过。试装事务随后回滚。正式数据库的覆盖范围以 A 加载后的查询为准。

天气来自 [Open-Meteo Historical Weather API](https://open-meteo.com/en/docs/historical-weather-api) 的 ERA5 数据。
