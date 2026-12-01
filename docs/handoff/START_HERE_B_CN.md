# B从这里开始：A的数据库与时间分析交接
更新：2026-11-28。接收人B；界面开发同学C也从这里获取样例。

## 今天拿到什么

| 内容 | 入口 |
|---|---|
| 数据库代码、建表和加载器 | [A数据库逐步教程](../A_DATABASE_WALKTHROUGH_CN.md) |
| 45,114,560字节的42来源接入包 | [团队Drive下载](https://drive.google.com/file/d/1R7n0HY-jiEFLloUDt-8NxrceHo6O19JF/view) |
| 大文件校验和、覆盖范围、预期数量 | [b_handoff.json](../../data/manifests/b_handoff.json) |
| 一条真实数据库查询及其预期结果 | [case_manifest.json](../../data/sample/handoff/case_manifest.json)、[262区CSV](../../reports/database/actual_zone_query.csv) |
| 52条提示及范围规则 | [可读目录](../../reports/insights/README.md)、[JSON](../../data/reference/insight_catalog.json) |
| 可运行的接收检查 | [check_B_handoff.py](../../scripts/check_B_handoff.py) |
| B的起步Notebook | [03_B_handoff_start.ipynb](../../notebooks/03_B_handoff_start.ipynb) |
| B接下来交给C的内容 | [任务与接口约定](B_TASKS_AND_INTERFACE_CN.md) |
| 三人排期与会议流程 | [团队执行单](TEAM_EXECUTION_CN.md) |

数据包已确认存在。B需要用自己的Google账号确认下载权限；本次没有改动共享权限。大文件继续存Drive，仓库提供处理代码、字典、证据和入口。

## 1. 取得正确代码

A的数据库交付在PR #1。未合并到main时，网页切换到feature/a-postgresql-warehouse，再点Code → Download ZIP并解压。也可以：

```text
git clone --branch feature/a-postgresql-warehouse https://github.com/SylphiaXu/nyc-taxi-operation.git
cd nyc-taxi-operation
```

后面命令均在项目根目录运行；不是进入scripts文件夹运行。使用Git协作时，B/C从当前交付提交各开自己的开发分支；不要覆盖A的交付分支。PR审查并合并后再按团队约定同步main。

## 2. 先检查交接文件，不连接数据库

Windows用Anaconda Prompt。没有项目环境时创建一次；已有同名环境直接activate，不重复create：

```text
conda create -n nyc-taxi python=3.12 -y
conda activate nyc-taxi
python scripts/check_B_handoff.py
```

预期看到PASS和database_checked=false。这一步只说明交接文件完整，**不表示B的数据库已经建好**。不需要A的密码，也不读取.env。

之后安装分析环境：

```text
python -m pip install -r requirements-analysis.txt
```

## 3. 加载同一个数据包到B自己的数据库

下载并解压到data/prepared，确认下面直接包含manifest.json、sources和reference，不是又嵌套了一层同名文件夹。

数据包ZIP的SHA-256：
86da1cd0dfd5d1b471a4f991a30bbb04e87026885b925cdbab7780cb9dd1c995

Windows已安装PostgreSQL18时，按A教程启动项目实例：

```text
python scripts/bootstrap_postgres.py --bin-dir "C:\Program Files\PostgreSQL\18\bin"
python scripts/load_database_bundle.py --directory data/prepared
```

其他操作系统或已有Docker环境使用A教程的对应路径；不要照抄A电脑的用户名和绝对文件路径。脚本生成B自己本机使用的连接配置。127.0.0.1永远指运行代码的这台电脑，不是远程连接A的电脑。

加载后：

```text
python -m src.database check
python -m src.database available
python scripts/check_B_handoff.py --database
```

最后一条会连接B本地PostgreSQL，核对来源计数，并实际执行冻结样例查询、逐区比较结果。成功才说明这次接收完成。失败时保留错误、当前版本和查询条件，不要通过改预期CSV来消除错误。

## 4. 冻结样例的条件是什么

- 2025-01-01至2025-01-31，Green。
- 上车小时17、18、19，即17:00–20:00。
- **所有日类型，天气不限，NYC-only。不是工作日专用样例。**
- 31天×3小时=93个时钟小时；保留正常零记录小时。
- 预期返回262区，包括没有接客记录的区。CSV按此前真实PostgreSQL执行结果保存于reports/database。
- 已知例子：East Harlem South，2347条、93小时；East Harlem North，2120条、93小时。核对完整结果请用脚本，不只核对两行。
- 样例源自2026-11-25真实数据库验证，不声称在本次交接时重新访问了A的私人数据库。

## 5. 先看Notebook和提示，再继续开发

```text
python scripts/reproduce_handoff_time.py
python -m jupyter lab
```

打开notebooks/03_B_handoff_start.ipynb。默认RUN_DATABASE=False，可以先查看已验证样例、时间汇总和提示匹配；配置好B本地数据库后再改为True运行数据库部分。

这份Notebook同时区分“已保存的验证结果”“本机实时查询”“独立的提示演示”。不要把一月份Green样例旁的全年其他条件提示说成该查询结论。

## 6. 接收完成后的第一件开发工作

先跑通一组日期/时段/车型/分区，再按[B的任务单](B_TASKS_AND_INTERFACE_CN.md)封装给C的查询入口。不需要先重做全部清洗。

A提供的是数据底座、查询基础和候选结论。B仍要理解空间维度、复核自己的结论并解释样本；C仍要审核天气/费用分析并完成界面。Streamlit和get_dashboard_data还没有被本次交付实现。

## 数据使用边界

- 原始输入42份，83,277,166条；有效接客83,264,670条；有效时长82,268,857条。
- 行程2025全年＋2026年1–9月；天气2025全年。缺2026天气不能当作无降水。
- fact_zone_hour保存上车区域小时汇总；没有目的地、距离分布、每车供给、空驶或司机成本。
- city_time_profile是全来源地点口径；严格五区汇总和单区域曲线需要正确筛选后另算。
- 52条是有范围的历史卡片，3条天气候选默认关闭。单日、单小时与未建页面不会强行匹配全部卡片。

