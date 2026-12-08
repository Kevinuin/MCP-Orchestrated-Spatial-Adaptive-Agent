# MOSAA 技术栈与架构边界（Tech Stack）

> 版本：v1.0 · 状态：**G1 已批准（2026-12-07）** · 最后更新：2026-12-07
> 上位文档：[mission.md](mission.md) · 下游文档：[global-standards.md](global-standards.md)、[roadmap.md](roadmap.md)、`specs/shared/*`
> 状态标记见 [global-standards.md §0](global-standards.md)。

---

## 1. 运行环境

| 项 | 取值 | 说明 |
|:--|:--|:--|
| Python | `>=3.11`；CI 覆盖 3.11 / 3.12 | 与现有 [pyproject.toml](../pyproject.toml) 一致；MCP 服务端与编排层同版本 |
| 操作系统 | WSL2 Ubuntu（开发）/ Linux（CI）/ Windows（可选） | 路径与换行由 [.gitattributes](../.gitattributes) 统一为 LF |
| 数据库 | SQLite（主）/ PostgreSQL（可选档位） | 演示档位只用 SQLite；Postgres 保留不承诺 |
| 前端 | React + TypeScript + Vite（现有） | 保留，仅扩展契约字段 |
| 包管理 | `pip install -e ".[dev]"`；锁文件 `uv.lock` | CI 已用 `uv lock --check` 校验漂移 |
| CI | GitHub Actions，ruff / mypy / pytest(≥70% cov) | 见 [.github/workflows/ci.yml](../.github/workflows/ci.yml) |

## 2. 现有技术栈盘点（重构前的真实状态）

| 层 | 组件 | 版本约束 | 现状 |
|:--|:--|:--|:--|
| Web | FastAPI + uvicorn + sse-starlette | 0.115 / 0.32 / 2.1 | [已实现] |
| 编排 | LangGraph + langchain-core | 0.2.50 / 0.3.20 | [已实现] 静态 DAG |
| 模型 | DeepSeek（OpenAI 兼容）+ 离线假实现 | — | [已实现] `llm_configured` 决定走谁 |
| 稠密检索 | `BAAI/bge-small-zh-v1.5`（512 维） | sentence-transformers 3.1（`[rerank]` extra） | [已实现] |
| 稀疏检索 | jieba + rank-bm25 | 0.42.1 / 0.2.2 | [已实现] |
| 精排 | `BAAI/bge-reranker-base` Cross-Encoder | 同上 | [已实现] |
| 向量库 | 内存默认 / Qdrant 可选 | qdrant-client 1.12 | [已实现] 启动时全量 ingest |
| 文档解析 | Unstructured（PDF/Office/图片） | `[docs]` extra 0.16 | [已实现] md 有降级路径 |
| 持久化 | SQLAlchemy 2.0 async + aiosqlite/asyncpg | 2.0.36 | [已实现] `create_all`，Alembic 未接入启动 |
| 缓存/限流 | 内存默认 / Redis 可选 | redis 5.2 | [已实现] |
| 观测 | prometheus-client + python-json-logger | 0.21 / 3.x | [已实现] |
| MCP | `mcp`（FastMCP）· 锁文件 1.27.2，范围 `>=1.26,<2` | 1.26–<2 | [已实现] 真 stdio 握手 + 工具发现 + 调用；旧假 MCP（`runtime`/`adapter`）仍在仓库但不参与新链路，M2 退役 |

## 3. 目标架构：三层进程边界 + 一个契约包

```
┌─────────────────────────────┐
│ 编排层 app/ (FastAPI + LangGraph)
│  router → planner → executor → reflector → generate
│  只做：编排、契约校验、证据合成、拒答
└──────┬───────────────────────────────┬──────────────────────┘
       │ MCP client (stdio)            │ MCP client (stdio)
       ▼                               ▼
┌──────────────────────┐        ┌──────────────────────────┐
│ mcp_servers/         │        │ mcp_servers/             │
│  urban_policy/       │        │  spatial_metrics/        │
│  拥有：政策库 + 索引  │        │  拥有：SQLite 只读连接     │
│  工具：search_urban_  │        │  工具：query_spatial_     │
│        policy        │        │        metrics           │
└──────────┬───────────┘        └────────────┬─────────────┘
           │ imports                          │ imports
           └────────────► mosaa_contracts/ ◄──┘
                    （仅 pydantic 模型 / JSON Schema /
                      错误码 / 枚举，无业务实现）
```

### 3.1 依赖方向（强制）

| 允许依赖 | 禁止依赖 |
|:--|:--|
| `app/` → `mosaa_contracts` | `app/` → `mcp_servers/*` 的任何模块（只能通过 MCP 协议） |
| `mcp_servers/*` → `mosaa_contracts` | `mcp_servers/*` → `app/*`（**唯一例外见 TM-1**） |
| `mcp_servers/*` → 自己的数据源 | 任一 MCP 服务 → 另一个 MCP 服务 |
| 测试 → 任意层（测试可越界） | `mosaa_contracts` → 任何上层（契约包必须无状态、无 IO） |

### 3.2 为什么是独立进程（D2 决策记录）

Owner 选择方案 A：**独立 FastMCP 进程**。理由与代价：

- 收益：工具边界是进程边界，可独立启动/替换/限流/审计；符合 MCP 语义；这是本项目相对原项目的核心卖点。
- 代价：索引与配置各自管理；一次问答多一次进程通信开销；需要处理进程生命周期、超时、崩溃重启。
- 已否决方案 B（in-process 适配器）：实现便宜，但"MCP 解耦"只剩包装，无法证明任何边界。

### 3.3 临时措施登记（必须在 M2 末消除）

| ID | 临时措施 | 原因 | 消除条件 | 责任人 |
|:--|:--|:--|:--|:--|
| TM-1 | ~~`mcp_servers/urban_policy` 初期 `import app.retrieval.*` 复用检索栈~~ | 避免在 M1 就做大规模搬移，先用通链路 | **已关闭（2026-12-08，F1）**：检索内核抽到 `mosaa_core/`，server 只依赖 `mosaa_core` + `mosaa_contracts`；`app/retrieval/` 冻结不再演进，随 F6/B4 删除。核查：`grep -rn "import app" mcp_servers/` 为空 | lead |

> 纪律：TM-1 存在期间，任何新增代码不得加深 `server → app` 依赖；PR 审查项之一。

## 4. 关键选型与替代方案

| 决策点 | 选择 | 备选 | 理由 |
|:--|:--|:--|:--|
| MCP 传输 | **stdio**（子进程） | streamable-http、SSE | 本地单机演示最小运维；http 作为 M4 之后扩展，配置项预留 |
| MCP 服务端框架 | **FastMCP**（`mcp` 包） | 手写 JSON-RPC | 工具声明 + schema 生成 + 生命周期都被框架覆盖 |
| 工具 schema 来源 | Pydantic 模型 → `inputSchema` | 手写 JSON Schema | 与现有 `Tool.input_model` 约定一致，避免两份真相 |
| 空间数据 | SQLite，`mode=ro` + `uri=true` | Postgres、DuckDB | 30–50 行样例即可闭环；只读连接从物理上禁止写坏数据 |
| 政策索引 | 复用现有 BM25 + 稠密 + RRF + 精排 | 换向量库/换嵌入模型 | 已有实现与测试，替换收益低、风险高 |
| 编排 | 继续用 LangGraph | 自研状态机 / 其他框架 | 现有图、状态、流式已被前端依赖 |
| 前端 | 保留现有 React 工作台 | 重写 | 契约字段可扩展，重写无收益 |

## 5. 数据与存储

### 5.1 空间指标库（F2 交付）

- 物理位置：`data/spatial/spatial_metrics.db`（**运行时生成，不入库**）。
- 数据来源：`data/fixtures/plots.csv`（**入库**，30–50 行，人可读、可 diff）+ `scripts/build_spatial_db.py`（入库）。
- 连接方式：`sqlite+aiosqlite:///file:...?mode=ro&uri=true`，只读；服务启动时校验表结构与数据版本。
- 表结构草案（字段定稿在 `specs/shared/spatial-data-contract.md`，G2 门禁）：

| 字段 | 类型 | 约束 | 说明 |
|:--|:--|:--|:--|
| `plot_id` | TEXT | PK | 地块唯一标识，如 `PLOT-0007` |
| `district` | TEXT | NOT NULL | 行政区/片区，用于条件过滤 |
| `area_m2` | REAL | > 0 | 地块面积，平方米 |
| `green_ratio` | REAL | `0 <= x <= 1` | 绿地率，**存小数不存百分数** |
| `land_use` | TEXT | NOT NULL | 用地性质（如 R2 / G1 / M0） |
| `as_of` | TEXT(ISO 日期) | NOT NULL | 数据截面日期 |
| `dataset_version` | TEXT | NOT NULL | 数据集版本，回答中必须回显 |

### 5.2 政策库（F1 交付）

- 物理位置：`knowledge/urban_policy/`（替换现有 39 篇电商政策）。
- 占位数据集：3 份 Markdown（可被现有 md 切块路径直接解析）+ 1 份小的真实 PDF（用于验证 PDF 解析路径），内容为城市绿地/城市更新主题的**示例条文**，文件头必须标注"示例数据，非真实政策"。
- 索引归属：`urban_policy` MCP 服务；启动时全量构建，索引落 `data/policy_index/`（gitignored）。

## 6. 检索与生成参数（沿用现值，改动需走契约流程）

| 参数 | 现值 | 位置 |
|:--|:--|:--|
| `retrieval_top_k_simple` / `_complex` | 3 / 8 | [app/config/settings.py](../app/config/settings.py) |
| `rrf_k` | 60 | 同上 |
| `rerank_top_n` | 5 | 同上 |
| `max_retrieval_hops` | 3 | 同上 |
| `max_agent_steps` / `max_tool_calls` | 8 / 6 | 同上 |
| `token_budget` | 128000（三级压缩 0.50/0.70/0.85） | 同上 |
| **新增** `max_reflection_rounds` | 2（建议值，F4 定稿） | 待建 |

## 7. 配置与密钥

| 分组 | 变量 | 说明 |
|:--|:--|:--|
| 模型 | `DEEPSEEK_API_KEY` / `LLM_*` | `SecretStr` 存储，日志与 `/capabilities` 只输出"已配置/未配置" |
| 检索 | `EMBEDDING_*` / `CROSS_ENCODER_*` / `RRF_K` / `*_TOP_K*` | 沿用 |
| MCP（新增） | `MCP_ENABLED`、`MCP_SERVERS`（JSON 数组：`name / transport / command / args / timeout_s / tool_allowlist`）、`POLICY_INDEX_DIR` | 子进程启动参数不得含密钥明文；密钥经环境变量传入 |
| 空间数据（新增） | `SPATIAL_DB_PATH`、`SPATIAL_DB_READONLY=true` | 只读连接 |
| 部署 | `DATABASE_URL` / `REDIS_URL` / `QDRANT_URL` | 演示档位留空 |

规则：任何密钥不得写入代码、日志、提交记录；新增环境变量必须同步 [.env.example](../.env.example) 与本文档。

## 8. 工程门禁

| 门禁 | 现状 | 目标 |
|:--|:--|:--|
| `ruff format --check .` / `ruff check .` | 已接入 CI，规则 E/F/I/UP/B，行宽 100 | 保持 |
| `mypy` | 已接入，`files = ["app", "eval"]`，关闭 `override` 检查 | 新增包 `mosaa_contracts/`、`mcp_servers/` 必须纳入 mypy 范围 |
| `pytest --cov=app --cov=eval --cov-fail-under=70` | 已接入 | 总覆盖率不下降；**新增模块单文件覆盖率 ≥85%** |
| `uv lock --check` | 已接入 | 新增 `mcp` 依赖必须同时更新锁文件 |
| MCP 集成测试 | — | `pytest -m mcp`：本地子进程 stdio 往返，不依赖网络 |
| 新增 MCP 集成测试 | — | 标记 `@pytest.mark.mcp`，默认离线可跑（用假服务端），不依赖网络 |

## 9. 依赖变更流程

1. 在 `tasks.md` 中登记"新增/升级依赖"任务，写明用途、版本区间、替代方案。
2. 修改 `pyproject.toml` 后同步 `uv.lock`，CI 会拦截漂移。
3. 若引入新运行时（如 PDF OCR、libreoffice），必须在 Dockerfile 与文档同步，不允许"本机能跑"。
4. 不在 `app/` 与 `mcp_servers/` 之间引入循环依赖；`import-linter` 类工具可后续引入（[待建]，不作为 M0 门禁）。

## 10. 现状 vs 目标：状态总表

| 能力 | 规则已定义 | 实现已完成 | 验证已通过 |
|:--|:--:|:--:|:--:|
| 三层进程边界 | 是（本文 §3） | 是（两个独立服务 + stdio 客户端） | 是（7 项 stdio 往返测试） |
| MCP 客户端（stdio、schema、超时、审计） | 是（tool-contract §2/§5/§6.1） | 是（`app/mcp/client.py`） | 是（客户端测试 + 集成测试） |
| `urban_policy` MCP 服务 | 是（契约 1.2.0） | 是（`health` + `search_urban_policy`，`mosaa_core` 内核） | 是（AC-1…AC-9 集成测试 + 内核单测） |
| `spatial_metrics` MCP 服务 + 只读 SQLite | 是（契约 2.0.0） | 是（`query_spatial_metrics`） | 是（AC-1…AC-9 集成测试） |
| 混合检索栈 | 是（现有） | 是（`mosaa_core`：BM25 + 向量 + RRF + 精排；旧 `app/retrieval` 冻结） | 是（25 项内核单测） |
| Plan-Execute-Reflect 循环 | 是（F4 spec） | 是（能力路由 + 规则规划器 + Reflector） | 是（10 项端到端 + 22 项单元） |
| 前端契约扩展（证据/地块/轨迹/拒答/降级） | 是（F5 spec） | 是（5 个组件 + SSE tool 事件） | 是（7 项 vitest + `npm run build` + 浏览器实测） |
| 电商资产退役 | 是（migration-register） | 部分（假 MCP 已删，38 项待处理） | 部分（T7 grep 校验） |

## 11. 明确不适用的技术项及理由

| 技术 | 不适用理由 |
|:--|:--|
| Kubernetes / Helm | 单机演示，进程数 ≤4，编排成本远超收益 |
| 消息队列 | 无异步任务队列需求；SSE 已覆盖流式输出 |
| 图数据库 | 空间关系目前只需"按条件过滤 + 主键查询"，SQLite 足够；真做拓扑再评估 |
| 多租户 / OAuth2 | 见 mission 非目标 4；M4 前仅本地演示 |
| 微服务框架（gRPC 等） | MCP 已提供进程间契约，再叠一层框架属于重复建设 |
