# 函数分支与迁移候选

## 复现

```sh
python -m unittest discover -s tests -p test_structure.py -v
python -m evolution.run --sample data/flask.zip --out outputs/structure
```

读取 `outputs/structure/report.json` 的 `structure`。版本汇总、函数明细和迁移候选分别保存在 `versions`、`functions`、`moves`。再次运行时更换输出目录。

## 作用域与计分

对源码字节运行 `ast.parse`，按类名、外层函数名和当前函数名构造限定名。同步和异步函数分别计分。遇到嵌套类、函数或 lambda 时停止向内累计，具名嵌套函数单独统计。排除装饰器名为 `overload` 或属性名为 `overload` 的声明。别名可能漏识别。

| 语法 | 计分 |
| --- | --- |
| 每个有效函数 | 起始 1 分 |
| if、elif、条件表达式、for、async for、while、每个异常处理分支 | 各加 1 |
| 有 k 个操作数的 and 或 or | 加 k−1 |
| 推导式与生成器 | 每个 for 加 1，每个过滤条件再加 1 |
| match | 纯捕获和通配模式不加分，其余分支各加 1，每个守卫再加 1 |

这里使用的是静态分支分值，10 分是对比分布的观察阈值。它不衡量实际运行时间或缺陷概率。

## 如何判断迁移

去掉函数体首部文档字符串，不比较外层签名、装饰器和行号。排除空体、单条表达式、单条 pass 或 raise，以及含模块根节点在内不足 8 个 AST 节点的短体。用短函数名和函数体 AST 序列组成匹配键。相邻版本中两边均唯一且路径改变才列为候选。跨文件移动伴随改名或逻辑变化时可能漏记。

| 版本 | 2.0.0 | 2.1.0 | 2.2.0 | 2.3.0 | 3.0.0 | 3.1.0 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| 有效函数 | 353 | 356 | 383 | 357 | 354 | 363 |
| 分值至少为 10 | 12 | 12 | 11 | 11 | 10 | 12 |

固定样本共 2,166 条函数记录，87 条迁移候选集中在 2.3.0 到 3.0.0。可对照 [2.3.0 的 Flask.add_url_rule](https://github.com/pallets/flask/blob/2.3.0/src/flask/app.py#L1007) 与 [3.0.0 的 App.add_url_rule](https://github.com/pallets/flask/blob/3.0.0/src/flask/sansio/app.py#L607)，两处均为 12 分。外部依赖与所属类可能不同，函数体相同不能保证所有行为相同。

## 复核记录

样本 SHA-256 为 `a8df21819676f90ce225c3a71244e422a92afb5767d2d137351db95857259ed7`，与交接说明一致。

手算 2.1.0 的 `src/flask/helpers.py` 中 `url_for`：函数本身 1 分；`if` 共 9 处（`appctx is None`、`reqctx is not None`、`endpoint[:1] == "."`、`blueprint_name is not None`、`url_adapter is None`、`scheme is not None`、`not external`、`old_scheme is not None`、`anchor is not None`）各 1 分；`except BuildError` 1 分，合计 11 分。2.2.0 中 `url_for` 只保留一条 `return current_app.url_for(...)`，为 1 分。结果与 `report.json` 的明细一致，说明从 2.1.0 到 2.2.0 该函数的分支实现被移入 `Flask.url_for`。

补充边界用例 `test_match_guard_on_wildcard_only_counts_guard`：`case _ if flag` 属于纯通配模式，模式本身不加分，但守卫仍计 1 分，因此该例子总分 2（起始 1 分 + 守卫 1 分）；`case x` 同样是纯捕获，不加分。

已知限制：`from typing import overload as ov` 后再用 `@ov` 装饰时，`overload()` 只比较装饰器名或属性名，无法识别别名，重载声明会被当作实现计入。要支持别名需要跟踪导入绑定，本次未实现，模块说明中的“别名可能漏识别”即指此类情况。

## 答辩自查

- 嵌套函数单独计分，是为了让外层函数的分数只反映自身控制流；若并入外层，内层改动会同时抬高外层分数，既重复统计，也无法看出改动实际发生在哪一层。
- 相邻版本出现多个同名同体函数时放弃匹配，是因为此时无法确定是哪一个函数发生了迁移；强行配对可能把未移动的函数记成迁移，宁缺毋滥。
