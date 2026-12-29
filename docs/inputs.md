# 离线样本

运行 `python -m evolution.prepare --repo data/flask.git --out data/flask.zip` 会读取已有的完整 Git 仓库。采集只读取 Git 对象，不检出源码，不安装或运行 Flask。六个标签及其固定提交见 [sample.py](../evolution/sample.py) 的 `PINS`。

```python
from pathlib import Path
from evolution.sample import read_sample

sample = read_sample(Path("data/flask.zip"))
print(sample.tags)
print(len(sample.history))
print([len(sample.sources[tag]) for tag in sample.tags])
```

| 字段 | 约定 |
| --- | --- |
| `tags` | 顺序固定为 2.0.0、2.1.0、2.2.0、2.3.0、3.0.0、3.1.0 |
| `history` | 以完整提交编号排序的一组非合并提交，顺序不代表时间 |
| `history[i]["sha"]`、`day` | 提交编号、提交者日期。日期用于展示，区间归属使用可达关系 |
| `history[i]["seen_in"]` | 从哪些发布标签能追溯到这次提交，按版本顺序排列 |
| `history[i]["changes"]` | 每条含 `path`、`added`、`deleted`。二进制文件增删行数均为 `None`。关闭重命名识别，移动按旧路径删除和新路径新增记录 |
| `sources[tag][path]` | 该标签下 `src/flask/` 内的 Python 源码字节，适合传给 `ast.parse`。无需导入目标模块 |

## 为什么有 654 个候选提交

以 2.0.0 为共同起点，对之后每个标签执行 `git rev-list --no-merges 2.0.0..标签`，取并集并保留版本归属。并集包含 654 条记录。只比较两个端点时，下面第一条命令应输出 652。第二条列出能从 3.0.0 追溯、但不能从 3.1.0 追溯的两个非合并提交。

```sh
git -C data/flask.git rev-list --no-merges --count 2.0.0..3.1.0
git -C data/flask.git rev-list --no-merges 3.1.0..3.0.0
```

六个版本分别有 21、21、22、22、24、24 个 Python 文件。这里统计的是各版本的文件快照，同一路径可以在不同版本中多次出现。

## 完整性与使用范围

样本是本项目的固定输入。归档含 `manifest.json`、`history.json` 和六个版本的源码及许可文件。读取时检查文件清单、逐文件 SHA-256、版本编号和记录格式。传输后还应将整个压缩包的校验值与提供方的值比较。内部清单不能证明来源。样本不包含提交作者、邮箱或提交消息字段。文件内容遵循对应版本的 Flask 上游许可。
