# Flask 演化分析

经常改动的源码文件，是否也包含分支较多的函数？项目选取 [Flask](https://github.com/pallets/flask) 从 2.0.0 到 3.1.0 的六个发布版本，用 Git 追踪改动，用 Python AST 度量函数结构，再按源码路径关联两类结果。研究对象为 `src/flask/`，测试目录为 `tests/`。

## 准备样本

已有组内共享的 `flask.zip` 时，直接把它放在 `data/flask.zip`，无需解压。若要自行采集，在项目根目录执行以下命令。Windows 可把 `python` 换成 `py -3.12`。

```sh
git clone --bare https://github.com/pallets/flask.git data/flask.git
python -m evolution.prepare --repo data/flask.git --out data/flask.zip
python -m unittest discover -s tests -v
```

采集会核对六个标签的提交编号，保留各版本的上游许可文件，并拒绝覆盖已有样本。[样本字段与复核步骤](docs/inputs.md) 说明怎样从同一份数据独立开展历史分析和 AST 分析。

## 运行与验收

在仓库根目录打开终端。下面三条命令分别用于单模块开发、独立调试页面和合并后验收。每次选择一个新目录，避免覆盖原结果。

```sh
python -m evolution.run --sample data/flask.zip --out outputs/first
python -m evolution.run --demo --out outputs/demo
python -m evolution.run --sample data/flask.zip --require-all --out outputs/final
```

查看输出目录里的 `report.json`。常规模式会在 `missing` 中列出尚未接入的模块。两项分析和页面都可用时，打开同目录的 `index.html` 即可离线查看。演示模式使用虚构的小样本，允许页面单独运行。最终验收拒绝演示数据和缺失的模块。

接口字段、开发步骤和校验范围见 [模块说明](docs/interfaces.md)。[演示数据](examples/demo.json) 只用于接口测试，不能作为 Flask 实验结果。

## 模块分工

| 模块 | 负责人 | 独立交付 | 验证重点 |
| --- | --- | --- | --- |
| 数据与集成 | 组长 | 固定版本、导出离线样本、运行入口和接口检查 | 标签指向、样本完整性、模块缺失和错误处理 |
| Git 历史 | A | `evolution/activity.py` 和对应测试 | 提交去重、区间划分、源码与测试同改、文件热点 |
| AST 分析 | B | `evolution/structure.py` 和对应测试 | 函数定位、分支计分、嵌套定义与重载 |
| 离线展示 | C | `evolution/viewer.py`、页面资源和对应测试 | 版本趋势、热点与函数联查、筛选和导出 |

上表是开发任务。每位成员从主分支创建自己的分支，用自己的账号提交实现和测试。在合并请求中附运行方法、实际输出、一个边界案例和结论的局限，交由另一位成员复核。

## 共同约定

- 使用 Python 3.11 或 3.12 和标准库。只有重新采集样本时需要本地完整的 Flask Git 仓库。
- 分析模块接收相同的离线样本，各自返回可序列化的结果。页面读取合并结果，离线打开即可查询。
- 路径采用仓库相对路径，保留 `src/flask/` 前缀。版本顺序以样本清单为准。提交以完整 Git 对象编号去重。
- 样本、上游仓库和运行结果留在本地。仓库只提交项目代码、测试、说明和小型演示数据。
- 用 `python -m unittest discover -s tests -v` 运行已合入的测试。合并前先检查 `git diff --cached`，避免提交本地数据或个人信息。
