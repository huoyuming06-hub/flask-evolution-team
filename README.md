# Flask 演化分析

经常改动的源码文件，是否也包含分支较多的函数？项目选取 [Flask](https://github.com/pallets/flask) 从 2.0.0 到 3.1.0 的六个发布版本，用 Git 追踪改动，用 Python AST 度量函数结构，再按源码路径关联两类结果。研究对象为 `src/flask/`，测试目录为 `tests/`。

## 快速运行

使用 Python 3.11 或 3.12，无须安装第三方 Python 包。离线分析只需 Python 和样本。完整测试还需要可在终端执行的 Git，因为采集测试会在临时目录中建立仓库、分支和标签。先在项目根目录准备数据。电子材料中的 `source` 已含 `data/flask.zip`，可跳过采集。单独从 GitHub 克隆本项目时，需要 Git 和完整的 Flask 历史。以下命令只在没有样本时执行。

```sh
git clone --bare https://github.com/pallets/flask.git data/flask.git
python -m evolution.prepare --repo data/flask.git --out data/flask.zip
```

程序核对六个标签对应的提交号并保留上游许可文件。接下来执行以下命令，依次运行测试、生成离线结果、比较归组方案并核对拆分个案。

```sh
python -m unittest discover -s tests -v
python -m evolution.run --sample data/flask.zip --require-all --out outputs/run1
python recheck.py --sample data/flask.zip --report outputs/run1/report.json
python register_case.py --sample data/flask.zip --report outputs/run1/report.json
```

打开 `outputs/run1/index.html` 即可离线查询，结果数据保存在同目录下的 `report.json`。程序会拒绝覆盖已有输出。再次运行时请同时修改后三条命令中的目录名。Windows 可将 `python` 换成 `py -3.12`。

## 怎样复核结果

固定样本有 654 条候选提交和 134 份源码快照。按末版可达性筛选后保留 652 条非合并提交，其中 267 条修改源码，82 条同时修改测试。六个版本共有 2,166 条有效函数记录和 87 条跨文件迁移候选。

`recheck.py` 复用样本读取器，使用文件对应提交集合的交集核对共同修改次数，再用 `ast.walk` 核对函数名与位置。它读取报告中的函数分值和迁移候选，独立重算按路径的秩相关，并列出三对路径的全部八种归组方案。脚本的标准输出是 JSON。

| 输出字段 | 观察单位 | 结果示例 |
| --- | --- | --- |
| `by_path` | 末版有有效函数的 20 个路径 | 改动次数与最高分的秩相关为 −0.067102 |
| `migration_pairs` | 三对发生迁移的旧路径与新路径 | blueprints.py 的 43 次和 4 次改动中有 3 次重叠 |
| `grouped` | 三对都归并后的 18 组 | 组内提交去重，改动次数与最高分的秩相关为 0.417896 |
| `scenarios` | 不归并、归并一对、两对或三对 | 三对都归并，改用组内全部函数分值的中位数时为 −0.185688 |

结果取决于文件拆分情况和函数统计方法。分支分值衡量选定的语法结构，无法单独用来判断缺陷概率。共同修改反映同一次提交的改动范围，不能据此推断函数调用关系。

## 个案复核

在 Flask 2.3.0 的 [blueprints.py 第 331 至 362 行](https://github.com/pallets/flask/blob/2.3.0/src/flask/blueprints.py#L331-L362)，Blueprint.register 的一个条件体包含九条直接子语句。在 3.0.0 的 [sansio/blueprints.py 第 331 至 407 行](https://github.com/pallets/flask/blob/3.0.0/src/flask/sansio/blueprints.py#L331-L407)，这个条件体改为调用 _merge_blueprint_funcs。

脚本 `register_case.py` 只检查上述固定方法，核对外层判断、调用目标、九条语句的顺序和语法树，并与报告中的函数位置和分值逐项比对。运行后查看 JSON 中的 `line_pairs` 和 `equal_statements`。旧方法的分值为 28，新方法为 23，提取的方法为 6。扣除每个方法的 1 分基础分，拆分前后都包含 27 个决策。整函数的函数体已经变化，无法通过整函数匹配找到这次重构。

## 模块与合并记录

| 模块 | 代码与文档 | 复核要点 |
| --- | --- | --- |
| 数据与集成 | [样本](docs/inputs.md)、[接口](docs/interfaces.md)、[补充分析](recheck.py) | 标签指向、样本完整性、模块缺失、并列秩、路径去重 |
| Git 历史 | [分析方法](docs/history-analysis.md) · [PR #3](https://github.com/huoyuming06-hub/flask-evolution-team/pull/3) | 提交去重、区间划分、测试同改、文件热点 |
| AST 分析 | [计分与匹配](docs/function-analysis.md) · [PR #2](https://github.com/huoyuming06-hub/flask-evolution-team/pull/2) | 函数定位、分支计分、作用域与迁移候选 |
| 离线展示 | [页面复核](docs/viewer-checks.md) · [PR #1](https://github.com/huoyuming06-hub/flask-evolution-team/pull/1) | 版本趋势、热点与函数联查、筛选和导出 |

用 `python -m evolution.run --demo --out outputs/demo` 可在没有样本时查看[演示数据](examples/demo.json)。演示数据只用于接口与页面调试。完整验收必须使用真实样本和 `--require-all`。

仓库保留程序、测试、说明和小型演示数据。离线样本、上游仓库和运行结果保存在本地。
