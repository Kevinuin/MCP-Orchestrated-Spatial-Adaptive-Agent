# MOSAA 实测数字（2026-12-08）

> 语料：`data/fixtures/urban_policy/` 3 份示例政策（25 个 chunk）；地块：`data/fixtures/plots.csv` 40 行合成数据。
> 环境：Python 3.14.4、离线 LLM（`OfflineLLMProvider`）、政策服务 **BM25（无向量模型）**、无精排、SQLite 只读。
> 命令：`./venv/bin/python -m eval.runner --task all`（报告写入 `eval/reports/`，不入库）
> 数据集：`eval/dataset/{routing_60,retrieval_40,spatial_30,e2e_15}.jsonl`，由 `scripts/build_eval_sets.py` 生成，`--check` 可校验漂移。

## 结果

| 任务 | 规模 | 指标 | 数值 |
|:--|--:|:--|:--|
| 能力路由 | 60 | 能力集合完全匹配率 | **100.0%** |
| 政策检索 | 40 | P@1 / R@3 / 章节命中率 | **95.0% / 100.0% / 97.5%** |
| 地块指标 | 30 | 集合完全匹配率 / 计数准确率 | **100.0% / 100.0%** |
| 端到端 | 15 | 通过率 / 拒答分类正确率 | **100.0% / 100.0%** |

同轮报告标识：`eval/reports/run-20261208-145514.json`（`*.json` 被 gitignore，不在仓库内）。

## 口径与边界（必须一起读）

1. 这是**示例语料上的可复现数字**，不是生产规模结论；3 份政策、40 个地块，样本量不足以做统计推断。
2. 政策检索为 **BM25 单路**（本机无向量模型、无精排），因此不能与旧项目报告里 hybrid + cross-encoder 的数字横向比较；旧数字属于另 一套语料与另一套口径，已随评测集删除而下线。
3. `P@1 = 0.95` 的两处失败是同一类：问句里的通用词（"补建""绿地率""30%"）在更新单元办法中出现更密集，BM25 把更新单元文档排在前面；`R@3 = 1.0` 说明正确文档始终在前三，端到端回答不受影响。
4. 端到端通过率 100% 依赖离线模板答案（数字来自工具、条文来自检索），不代表接入在线 LLM 后的生成质量。
5. 路由准确率 100% 是**规则与数据集同源迭代**的结果；数据集由人工写期望，规则按语义触发词调整（`下限/上限/标准/处理/约束/要求` 等），存在过拟合风险，换语料需重跑。

## 复现

```bash
./venv/bin/python scripts/build_eval_sets.py --check
./venv/bin/python -m eval.runner --task all
```

预期输出四行摘要（routing / retrieval / spatial / e2e）与上表一致；报告写入 `eval/reports/run-<timestamp>.json`。
