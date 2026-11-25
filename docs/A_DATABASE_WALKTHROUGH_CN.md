# A：数据库与时间分析，按步骤完成

这份说明对应 A 的交付：可重复加载的 PostgreSQL 数据库、数据核对，以及时间视角的分析。B 负责进一步的空间/OD 查询，C 负责天气/车费分析和 Streamlit 页面。

## 先看清系统里有什么

原始 TLC 文件和清洗明细继续保留在 Drive/本地文件夹，不上传到 GitHub。数据库保存经过核对的区域小时汇总、日历和天气；页面通过 Python 查询数据库。这样先实现可用的 MVP，保留后续从明细扩展 OD、支付方式和行程分布分析的路径。

| 表 | 一行代表什么 | 用途 |
|---|---|---|
| `taxi.dim_calendar` | 一天，2025–2026 共 730 天 | 星期、假日、学校日历、夏令时 |
| `taxi.dim_zone` | 一个官方区域，另加缺失值桶 | 名称、行政区、合法 NYC 范围 |
| `taxi.source_batch` | 一个已加载的月度源文件 | 来源哈希、字节数、行数、加载版本 |
| `taxi.fact_zone_hour` | 一个源文件中的上车区域和实际 UTC 小时 | 接客次数、有效车费合计、有效行程时长合计及各自样本数 |
| `taxi.zone_weather_map` | 一个区域对应的天气网格 | 防止把共享天气当成独立观测 |
| `taxi.weather_hour` | 一个天气网格的一个 UTC 小时 | 气温、降水、风速及天气分类 |
| `taxi.city_time_hour` | 一种出租车的一个全市实际小时 | 含零接客小时的时间分析 |
| `taxi.load_audit` | 一次加载操作 | 排查和复现 |

区域小时表不含目的地、逐笔分布、空驶时间或车辆数量。因此它支持区域/时间/天气筛选和加总，不能直接做 OD、行程中位数、每车收入或利润。B 做 OD 时需另从清洗明细生成专用汇总。

## 第 1 步：拿到代码和导入包

先打开仓库的 `feature/a-postgresql-warehouse` 分支，选择 Code → Download ZIP，解压。也可运行：

```powershell
git clone --branch feature/a-postgresql-warehouse https://github.com/SylphiaXu/nyc-taxi-operation.git
cd nyc-taxi-operation
```

以下命令均在包含 `README.md`、`requirements.txt` 的项目根目录执行。Windows 已有 Anaconda 的话，打开 Anaconda Prompt，先运行：

```bat
conda create -n nyc-taxi python=3.12 -y
conda activate nyc-taxi
python -m pip install -r requirements.txt
```

在 Anaconda Prompt 中，下面所有 `.\.venv\Scripts\python.exe` 都直接写成 `python`，不需要另外建立 `.venv`。以后每次打开窗口先执行 `conda activate nyc-taxi`，再进入项目目录。

没有 Anaconda 而使用普通 Python 的话，使用另一种办法（两种任选其一）：

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
```

下载 [A_PostgreSQL_Data_Bundle.zip](https://drive.google.com/file/d/1R7n0HY-jiEFLloUDt-8NxrceHo6O19JF/view)，解压到 `data/prepared`，确认该目录下直接有 `manifest.json`、`sources`、`reference`。这个包是由全部 42 个清洗月度文件生成的数据库输入，不是完整原始行程的替代品。

## 第 2 步：启动一个数据库

两个办法任选一个，不需要都做。

**已安装 PostgreSQL，愿意使用项目独立实例：**

```powershell
.\.venv\Scripts\python.exe scripts/bootstrap_postgres.py --bin-dir "C:\Program Files\PostgreSQL\18\bin"
```

脚本使用项目内的独立目录、端口 55432 和随机密码，不修改已有 PostgreSQL 实例。成功后会生成仅本机使用的 `.env`。只有看到成功提示、下一步可连接，才算数据库可用；若连接超时，保留错误信息，不要继续宣称已经建好数据库。

**已安装并启动 Docker Desktop：**先复制 `.env.example` 为 `.env`，将 `PGUSER` 改为 `taxi_owner`，`PGPASSWORD` 改为自己设置的密码，保留数据库名 `taxi_operations` 和端口 55432。

```powershell
docker compose up -d
```

密码和 `.env` 不上传到 GitHub；老师需要的连接信息按课程要求在 Canvas 单独提交。若选择团队云数据库，使用云服务提供的主机、端口、用户、密码及 SSL 参数填写 `.env`，不使用本机地址供其他电脑连接。

## 第 3 步：先建空表，再加载数据

已下载并解压完整导入包的话，可以用一个命令完成本节所有加载，并核对包内文件的哈希、参考表和最终数据库数量：

```bat
python scripts/load_database_bundle.py --directory data/prepared
```

成功时最后出现 `Database loaded and reconciled`，核对报告保存在 `outputs/database_check.json`。若只想先检查导入包是否完整，追加 `--validate-only`，此时不连接数据库。

下面是分步命令，帮助理解这一键脚本分别做了什么；已经使用上面命令成功加载，就不必再执行一遍：

```powershell
.\.venv\Scripts\python.exe -m src.database init
.\.venv\Scripts\python.exe -m src.database load-references
.\.venv\Scripts\python.exe -m src.database load-prepared --directory data/prepared/sources
.\.venv\Scripts\python.exe -m src.database refresh-city
.\.venv\Scripts\python.exe -m src.database load-grid-weather --csv data/reference/weather_grid_hours_2025.csv.gz --metadata data/reference/weather_grid_hours_2025.json
```

这些命令依次创建 `taxi` 表、加载参考表、加载每月区域小时汇总、生成全市小时表、加载天气。重复加载同一文件应显示 `unchanged`，而不是把数量翻倍。发生错误时该月的数据库修改会回滚，先前成功的月份保留，可修复后重新执行。

天气目前只有已复核的 2025 年。2026 年能分析行程时间，但不能把缺失天气当成晴天或无降水。

## 第 4 步：核对，而不是只看“命令没报错”

```powershell
.\.venv\Scripts\python.exe -m src.database check
.\.venv\Scripts\python.exe -m src.database available
```

完整包的预期结果：

| 项目 | 预期 |
|---|---:|
| 月度源文件 | 42：Yellow/Green 各 21 个月 |
| 原始输入 | 83,277,166 行；1,432,696,813 字节 |
| 有效上车时间 | 83,264,670 行 |
| 有效行程时长 | 82,268,857 行 |
| 行程覆盖 | 2025 全年 + 2026 年 1–9 月 |
| 默认 NYC 区域 | 262 个；全量参考另保留 EWR/未知记录 |

有效车费、有效时长和有效接客的样本分母不同。全市核对保留未知区域，默认五区分析才排除未知/EWR，这两组总数不要直接判定为错误。

## 第 5 步：跑 A 的第一张时间结果表

```powershell
.\.venv\Scripts\python.exe -m src.database time-profile --year 2025 --output outputs/time_profile_2025.csv
.\.venv\Scripts\python.exe -m src.database zone-summary --start 2025-01-01 --end 2025-01-31 --services yellow green --hours 17 18 19 --output outputs/january_evening_zones.csv
```

第一张表按车型、日历类型、上车小时显示接客次数、观察小时数、每小时平均接客量和平均行程时长。先回答：**工作日、周末和联邦假日的高峰是在同一个小时吗？高接客小时是否也对应较长行程？**

不要用全年总数直接比较只有少数天的假日和很多天的普通工作日。`avg_trips_per_hour` 使用实际符合条件的小时数，包含正常的零接客小时。接客次数描述已经完成的行程，不等于全部需求。

随后再通过 `zone_summary(..., day_types=[...])` 下钻同一时间窗口的区域差异，并与 B/C 共同完成时间 × 区域 × 天气分析。2026 年只与 2025 年相同的 1–9 月比较，不与 2025 全年直接比较。

交互式分析已放在 `notebooks/02_database_time_analysis.ipynb`。在 Anaconda Prompt 的项目目录运行：

```bat
python -m pip install -r requirements-analysis.txt
python -m jupyter lab
```

在网页中打开该 notebook，从上往下执行。它先核对数据库，再输出日历类型的小时曲线、有效时长曲线和区域下钻表。没有实际执行的单元格不代表已有结论。

## 第 6 步：交接给 B 和 C

```python
from src.database.connection import connect
from src.database.queries import zone_summary, city_time_profile, available_data

with connect(autocommit=True) as db:
    print(available_data(db))
    result = zone_summary(
        db, start_date="2025-01-01", end_date="2025-01-31",
        services=["yellow", "green"], hours=[17,18,19],
        day_types=["Weekday"],
    )
```

传入条件，返回 pandas 表格。C 可以直接把表格交给 Streamlit 展示；B 在这些基础上扩展空间、OD 查询。日期尚未加载时应显示“数据未加载”，不能当成零接客。

**异步协作方法：**A 发分支链接、导入包和 `check` 结果；B/C 各自在本机加载同一包，可先独立开发。正式展示前只安排一次整合，在一台电脑上启动 PostgreSQL 和 Streamlit；如果以后需要同时远程使用，再配置团队云数据库。

## A 需要能向老师解释的四句话

1. 我设计了关系表和源文件加载记录，让各维度使用相同的日历、区域键和 UTC 小时。
2. 我按源文件核对输入、有效时间和数据库聚合数，重复运行不会重复计数。
3. 我使用本地时间解释高峰、用 UTC 计算实际时长；无法消歧的秋季夏令时小时不伪造为零。
4. 我通过工作日、周末和假日的小时接客曲线研究高峰变化，并与区域、天气的分析交叉验证。

## 当前验证状态怎么看

本文件是操作说明，不代替执行证据。GitHub Actions 的 `postgres` 使用真实 PostgreSQL 测试，`actual-pilot` 从官方源复跑 Green 2025-01；只有成功的运行及其 `verification.json` 才能作为数据库已经实际导入的证据。`actual-full` 只在显式带 `[verify-full]` 的分支提交执行全量验证。这里的验证实例是临时的，不是持续在线的团队云数据库。

天气数据来源与许可：Open-Meteo ERA5 历史数据，按照 CC BY 4.0 标注来源；完整说明见 `docs/WEATHER_SOURCE.md` 及天气快照 JSON。用于分析历史条件，不能当成街道实测或未来预报。
