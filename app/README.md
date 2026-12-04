# Streamlit 网页

应用使用 B 的 `get_dashboard_data(filters)`。同一份查询结果提供上车分区图、纽约本地时段图、天气与基础车费图，以及分区结果 CSV。

## 启动

在仓库根目录执行。数据库设置与 A 的数据加载和验收流程共用。[A 的数据库交接](../docs/handoff/START_HERE_B_CN.md) · [B 的接口交接](../docs/handoff/B_TO_C_DASHBOARD_CN.md)

```bash
python -m pip install -r requirements-app.txt
python -m src.database check
python -m streamlit run app/streamlit_app.py
```

默认筛选使用已核验样例，2025 年 1 月绿车、纽约五区、17:00–20:00、全部天气。装入现有完整仓库后会显示 10,943 条有效接客、93 个符合条件的小时和 10,914 条有效基础车费样本。

应用读取数据库中实际加载的行程和天气范围。当前 A/B 验证备份提供 2025 全年天气及截至 2026 年 9 月的行程。选择缺少天气的范围时可查看全部天气下的行程，限定天气类别时页面会提示覆盖情况。可在侧栏选择当前天气和对照天气，查看两组平均基础车费和有效样本数。

## Weather impact

Open **天气与收费**, choose **2025 Yellow taxi review example** or **Use dashboard filters**, and click **Run weather comparison**. The zone map, borough-to-zone treemap, ranked bars and CSV use the same matched estimates. Switch the outcome to compare recorded pickup rates, mean base fares or time in the taxi. [Weather impact methods and reproduction](../docs/WEATHER_IMPACT.md)

## 2026 月档试跑

独立入口支持 2025 和 2026 月档。用对应月份的已核验天气 Parquet 做查询。以下命令只输出收费和天气质量报告，附加 `--write-parquet` 时也保存行程级结果。

```bash
python -m src.etl.fare_weather --input data/raw/green_tripdata_2026-01.parquet \
  --weather PATH_TO_VALIDATED_WEATHER_PARQUET --outdir outputs/c_pilot
```

缺失金额及未匹配天气保留为空。网页天气范围随通过核验并加载到本地 PostgreSQL 的天气表更新。
