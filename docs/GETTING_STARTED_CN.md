# 三人小组从这里开始

这个仓库整理的是你们在 Drive 已经完成的时间、空间、收费和天气工作，不代表最终数据库和网页已经完成。原有 Drive 文件没有删除或移动。

## GitHub 与 Drive 怎么分工

| 放 GitHub | 继续放 Drive／本地 |
|---|---|
| Python、Notebook、SQL、README、字段字典、小型参照表、质量报告 | 原始行程、29 个大明细分片、大型关联结果、数据库文件 |

GitHub 记录代码和真实协作过程；Drive 管理大数据。不要把整个项目文件夹拖到 GitHub，也不要把 ZIP 当成代码文件上传到仓库根目录后就结束。

## 每个人第一天要做的事

1. 每人使用自己的 GitHub 账号，接受仓库邀请，获取同一个仓库的最新代码。
2. 安装 Python 3.12，按根目录 README 创建环境、安装依赖，执行 `python -m pytest tests -q`。
3. 先用已有清洗结果分析，不必每个人重新运行全部清洗。
4. 按数据说明把需要的文件下载到对应本地目录；这些文件已被 `.gitignore` 排除。
5. 在自己的分析分支提交 Notebook，让另一位组员复核。

## A：现在可以直接开始时间分析

下载 Time 里的主 ZIP，然后在仓库根目录执行：

```bash
python scripts/import_time_package.py --zip 你下载的ZIP路径
python -m src.analysis.time_profiles --year 2025
jupyter lab
```

打开 `notebooks/01_time_analysis.ipynb`。已提供的时间汇总覆盖城市整体，不含分区；若分析“某个分区的高峰”，需要使用行程明细或新建分区小时汇总。不要用 1,000 行预览代替全量分析。

## B 与 C：接下来接入分析

- B 从 `src/etl/zones.py`、`data/reference/zones.csv` 和空间质量报告开始，新增 `02_spatial_analysis.ipynb`，负责解释区域和 OD 差异。
- C 从 `src/etl/fare.py`、`weather.py`、`fare_weather.py` 和交接说明开始，新增 `03_weather_fare_analysis.ipynb`。当前联合入口只支持 2025 年。
- 三人共同决定最有意思的现象，再在 `04_joint_analysis.ipynb` 里控制时间、分区、天气做交叉检验。未实际运行的文件不先创建成“完成版”。

## 下一阶段的明确任务

组员先复现 2025 年 1 月 Green 的联合 ETL 小试，核对行数、时间标记、分区和天气匹配、车费有效样本。通过后再进行 2025 全年联合运行。新入口已经通过 7 项集成检查，并实际处理 2025 年 1 月 Green 的 48,326 行；仍不能称已完成全量联合验证。

数据库先确认共同表结构和指标口径，再加载 PostgreSQL；最后由界面调用同一套查询。`sql/` 当前是时间模块的设计与查询参考，`app/` 当前只有待实现说明。

老师截图中的 MongoDB 是密钥提交的例子，不表示一定要加回 MongoDB。数据库密码／API 密钥只放本地配置，按老师要求单独交到 Canvas，不放 GitHub。课堂要求的“至少三项技术”还需以你们实际实现和课堂内容为准，不能把现有 PyArrow 代码写成 PySpark。
