# 数据字典与口径速查

| 表/字段 | 一行/数值代表什么 | 注意 |
|---|---|---|
| taxi.source_batch | 一个已加载的车型月度来源 | 保留哈希、字节数、输入/有效行数、版本 |
| taxi.fact_zone_hour | source_file × 上车zone_id × 实际UTC小时 | 不含逐笔目的地、每车供给、距离分布 |
| taxi.dim_calendar | 一个纽约本地日期 | 730天不代表2026全年都有行程 |
| taxi.dim_zone | 官方区域及来源特殊/缺失桶 | NYC-only为262区；全参考表含缺失桶266行 |
| taxi.zone_weather_map | 分区到天气网格的映射 | 262区共享8网格 |
| taxi.weather_hour | 一个网格的UTC小时 | 当前只加载2025，70,064行 |
| taxi.city_time_hour | 一种车型的全来源小时 | 包含普通零记录小时，与NYC-only口径不同 |
| trip_count | 有效上车时间的完成行程数 | 不是乘车请求、车辆数或全部需求 |
| eligible_hours | 真正纳入条件的观测时钟小时 | 保留普通零小时，排除不确定DST小时 |
| avg_trips_per_hour | trip_count / eligible_hours | 不是每车接单效率 |
| duration_trip_count | 有效时长样本数 | 与所有接客样本可不同 |
| avg_trip_duration_minutes | duration_minutes_sum / duration_trip_count | 不平均各小时均值；未控制距离/OD |
| fare_trip_count | 可用基础车费样本数 | 现有项目规则：有限且0<fare_amount<=500 |
| avg_base_fare | fare_amount_sum / fare_trip_count | 不是乘客全部支付或司机利润 |
| total_amount_sum | 可用total_amount合计 | 与基础车费的组成及有效样本不同 |

数据范围：Yellow/Green，2025-01至2026-09；原始输入1,432,696,813字节。时间使用纽约本地日历、UTC实际时刻关联；异常标记与计数的定义见已有时间/费用处理代码。

无降水dry不等于晴天；雨天与干燥天气对照需要时间/空间构成可比，不能将相关性称为降雨导致。天气缺失保留为缺失，不自动变成dry。

全市原始来源核对包括特殊/未知地点，默认地图/区域查询排除它们。两种口径数值不同不直接代表错误，但不能互相套用结论。

原始GB数据和prepared包通过团队Drive提供，代码、参考表、验收样例与提示目录进GitHub。.env和本机数据库目录不进入仓库。

