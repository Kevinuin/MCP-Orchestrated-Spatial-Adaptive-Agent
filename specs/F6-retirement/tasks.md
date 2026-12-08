# F6 · 原子任务（退役）

> 版本：v0.1 · 规范：[spec.md](spec.md) · 方案：[plan.md](plan.md)
> 规则：一批一提交；每批后测试必须绿；删除清单逐项可审计。

## 执行状态

| 任务 | 内容 | 交付 |
|:--|:--|:--|
| T0 | 登记与扫描脚本 | ✅ 迁移登记表 v0.5；`scripts/check_legacy.py` clean |
| T1 | B1 语料/文档 | ✅ 39 篇语料与 `docs/` 已删；README 重写 |
| T2 | B2 工具/ORM/契约 | ✅ 工具、skills、订单模型/仓库/种子、`schemas/order.py` 已删 |
| T3 | B3 旧检索/提示词 | ✅ `app/retrieval/` 与 provider 删除；prompts 重写；容器/服务简化 |
| T4 | B5 编排残留 | ✅ 旧节点/fallback/技能匹配删除；IntentLabel 收敛为 4 类 |
| T5 | 测试清理 | ✅ 旧测试删除；新增 MCP-free app smoke（4 项） |
| T6 | 扫描与回归 | ✅ 212 passed；mypy 119；ruff clean；前端 7 + build；routing 100% |
| T7 | 台账 | ✅ B1–B5 关闭（待处理 0）；README/roadmap/tech-stack 更新 |

## 删除的测试（审计表）

| 测试 | 删除理由 |
|:--|:--|
| test_action_confirmation / test_orders | 订单确认与订单路由已删 |
| test_adaptive_router / test_intent_overlay / test_query_rewrite / test_self_rag | 旧检索路由与改写已删 |
| test_bm25 / test_embeddings / test_reranker / test_hybrid_retrieval / test_cleaning / test_compression | 旧检索内核已由 `mosaa_core` 取代 |
| test_knowledge_corpus / test_knowledge_tools（如有） | 电商语料已删 |
| test_cli / test_offline_answer（若引用旧答案） | CLI/离线电商答案已删 |

## 验收命令

```bash
./venv/bin/python scripts/check_legacy.py
./venv/bin/python -m pytest -q
./venv/bin/python -m mypy
./venv/bin/python -m ruff check app eval scripts mcp_servers mosaa_core tests --ignore UP042
cd frontend && npm test -- --run && npm run build
./venv/bin/python -m eval.runner --task routing
```
