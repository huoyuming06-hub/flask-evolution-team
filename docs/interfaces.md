# 并行开发与验收

在项目根目录运行命令。按模块修改不同的文件，每位成员维护自己模块的单元测试。分析模块不修改样本，不依赖其他成员的实现，不直接写入输出目录。公共入口负责检查数据和保存结果。

## A · Git 历史

实现 `evolution/activity.py` 中的 `analyze(sample)`，返回含以下三个列表的字典。

| 列表 | 每行字段 | 判定依据 |
| --- | --- | --- |
| `periods` | `start, end, commits, source, joint` | 相邻标签成对出现，空区间也保留。每个计数单位都是一次提交 |
| `hotspots` | `path, commits` | 全区间内每个源码路径被多少个不同提交触及 |
| `pairs` | `left, right, commits` | 同一提交中的不同源码路径两两组合，按字符串升序确定左右 |

只纳入最终标签可达的候选提交，归到能首次追溯该提交的区间。源码和测试分别是 `src/flask/`、`tests/` 下的 Python 文件。一次提交改多个文件也只算一次源码提交。用 `python -m evolution.run --sample data/flask.zip --out outputs/history` 检查 `report.json` 中的 `activity`。

## B · Python AST

实现 `evolution/structure.py` 中的 `analyze(sample)`，返回以下三个列表。

| 列表 | 每行字段 | 判定依据 |
| --- | --- | --- |
| `versions` | `tag, functions, high` | 按标签排，每个版本统计有效函数数量和分值至少为 10 的数量 |
| `functions` | `tag, path, name, line, score` | 限定名、从 1 开始的行号与分值。包含异步和嵌套函数，排除重载声明 |
| `moves` | `start, end, from_path, from_name, from_line, to_path, to_name, to_line, score` | 相邻版本、不同路径。两端函数需能在明细中按名称、行号和分值定位 |

给出分支计分规则和迁移候选的匹配依据，用小样本覆盖重名、重载和嵌套定义。用 `python -m evolution.run --sample data/flask.zip --out outputs/ast` 检查 `report.json` 中的 `structure`。

## C · 离线查询

实现 `evolution/viewer.py` 中的 `render(report)`，返回完整 HTML 字符串。可在同一目录添加本模块使用的页面模板。运行 `python -m evolution.run --demo --out outputs/ui`，打开 `outputs/ui/index.html`。页面应标出模拟数据。检查图表、排序、查询、分页、无结果提示以及 CSV 导出是否覆盖全部匹配行。无需安装 Flask 或启动服务器。

[演示数据](../examples/demo.json) 中包含 `activity` 和 `structure`。两者就绪后，入口还会生成 `comparison`。其中 `files` 每行包含 `path, commits, functions, maximum`，`maximum` 可能为空。另有期末标签 `tag`、有效路径数 `n` 与 Spearman 系数 `rho`。

## 组长 · 关联与复核

按物理路径连接全区间改动次数和末版函数最高分。末版没有函数的路径保留在表中，不参加相关计算。末版有函数但没有改动的路径按 0 次处理。对两列分别按升序排秩，并列取平均秩，再计算两组秩的 Pearson 相关。样本过少或任一列恒定时返回空值。相关性不能证明改动频繁导致分支变多。

```sh
python -m unittest discover -s tests -v
python -m evolution.run --sample data/flask.zip --require-all --out outputs/acceptance
```

验收检查提交区间、计数范围、文件对、函数汇总、迁移位置和页面返回值。还要人工复算一对文件、抽查一个函数，并用浏览器确认搜索与导出行为。报告中的贡献按实际合入的改动和复核记录填写。
