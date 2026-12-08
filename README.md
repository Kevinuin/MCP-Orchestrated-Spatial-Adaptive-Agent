# MOSAA · MCP-Orchestrated Spatial Adaptive Agent

> 面向城市空间政策与地块指标的可解释问答智能体：**两个真实 MCP 服务** + **LangGraph Plan-Execute-Reflect 编排** + **有证据、有版本、会拒答**的 Web 工作台。

<p align="center">
  <img alt="Python 3.11+" src="https://img.shields.io/badge/Python-3.11%2B-3776AB?logo=python&logoColor=white">
  <img alt="FastAPI" src="https://img.shields.io/badge/API-FastAPI-009688?logo=fastapi&logoColor=white">
  <img alt="LangGraph" src="https://img.shields.io/badge/Orchestration-LangGraph-1c3d5a">
  <img alt="MCP" src="https://img.shields.io/badge/Tools-MCP%20stdio-6b21a8">
  <img alt="React + TypeScript" src="https://img.shields.io/badge/Web-React%20%2B%20TypeScript-149eca?logo=react&logoColor=white">
  <img alt="License: MIT" src="https://img.shields.io/badge/license-MIT-22c55e">
</p>

<p align="center">
  <img src="docs/assets/architecture.svg" alt="MOSAA 架构：React 工作台 → FastAPI → LangGraph 编排 → 两个 MCP 服务（政策检索 / 地块指标）" width="920">
</p>

<p align="center">
  <img src="docs/assets/frontend-answer.webp" alt="复合问答：地块表、证据卡片与工具/反思轨迹" width="920">
</p>
<p align="center"><sub>复合问答：先查地块指标，再检索政策条文；回答下方是证据卡片与执行轨迹。</sub></p>

<p align="center">
  <img src="docs/assets/frontend-refusal.webp" alt="拒答：证据不支撑时给出机器可读错误码与原因" width="920">
</p>
<p align="center"><sub>拒答：找到资料但不足以支撑结论时，明确给出原因与错误码，而不是"暂无结果"。</sub></p>

> 截图位于 `docs/assets/`，替换同名文件即可更新 README 首屏。

---

## ⚠️ Data Disclaimer（数据声明）

> **本项目仓库内的所有"政策"与"地块"数据均为合成的 Mock 数据，不是真实政策、真实地块或真实行政区划数据，不得用于实际规划、法律、投资或政务决策。**

| 路径 | 内容 | 用途 |
|:--|:--|:--|
| `knowledge/urban_policy/*.md` | 3 篇**虚构**政策（机构名、条款号、数值、生效日期均为编造） | 覆盖阈值判断、缺失字段、条款冲突、引用格式等边界 |
| `data/fixtures/plots.csv` + `plots.meta.json` | 40 行**合成**地块（区县名沿用真实地名，但地块、面积、绿地率、容积率均为构造值） | 覆盖 `gte/gt/lte/lt` 边界、极值、空结果、截断等场景 |
| `eval/dataset/*.jsonl` | 基于上述合成数据构造的评测集 | 验证链路可复现，**不代表真实业务准确率** |

- 数据中不含任何真实个人信息、真实地块坐标或未公开的政务数据；地名仅用于让示例可读。
- README 与 `eval/MEASURED.md` 中的指标（P@1、通过率等）都是**合成语料上的可复现数字**，不能外推为生产效果。

### Data-agnostic：换数据不换代码

MOSAA 把"数据"与"能力"解耦：政策检索、地块查询、编排、拒答都只依赖**契约**（`mosaa_contracts`）与目录约定，不依赖具体文件内容。

| 替换对象 | 做法 | 代码改动 |
|:--|:--|:--|
| 政策库 | 把符合 front-matter 约定的 Markdown 放进 `MOSAA_POLICY_DIR`（默认 `knowledge/urban_policy/`） | 无；服务首次调用时重建索引 |
| 地块指标 | 按空间契约 2.0.0（8 列，含 `far`/`as_of`/`dataset_version`）准备 CSV，运行 `python scripts/build_spatial_db.py --csv <your.csv>` | 无；只读 SQLite 由脚本生成 |
| 评测集 | 用 `scripts/build_eval_sets.py` 的模板替换问题与期望值 | 无；`--check` 防漂移 |

真实数据接入时，契约校验会在**建库/建索引阶段显式失败**（而不是悄悄给出错误答案）；随后跑一遍 `pytest` 与 `python -m eval.runner --task all`，即可确认新数据没有破坏链路。换句话说：**换 raw data 即可无缝接入，边界与拒答逻辑保持不变。**

---

## 这个项目解决什么

城市空间问题很少是"查一条政策"就能回答的：

- **"哪些地块绿地率低于 30%，要承担什么补建义务？"** 需要同时查**结构化指标**（哪些地块、数值多少）和**政策条文**（依据哪一条、义务是什么）。
- 政策与数据都有版本：回答必须能说清**引用了哪份文件的第几条**、**地块数据是哪一版**。
- 查不到、只查到一半、问题越界，是三种不同的失败，不能统一回一句"暂无结果"。

MOSAA 的做法：把能力拆成两个独立进程的 MCP 工具，由编排层判断**需要哪些能力**、**证据是否足够**，再决定**回答 / 补查 / 重规划 / 拒答**，并把全过程结构化地送到前端。

## 架构

```
Browser (React + Vite)
   │  /api/v1/chat · /chat/stream (SSE: started → node* → tool* → answer → done)
   ▼
FastAPI  ──►  LangGraph 状态机
                guardrail → intent → route_capabilities
                   ├─ 无工具 ─────────────► 直接回答
                   └─ 有工具 → plan_tasks → execute_tools → reflect
                                              ├─ sufficient → generate → faithfulness
                                              ├─ empty/unsupported → retry/replan（≤2 轮）
                                              └─ 越界/不可用 → refuse（带错误码）
   │
   ├── MCP stdio ──► urban_policy      search_urban_policy      (BM25/向量/精排可降级)
   └── MCP stdio ──► spatial_metrics   query_spatial_metrics    (只读 SQLite + 白名单校验)
```

**共享契约**（`mosaa_contracts`，Pydantic v2 + 导出 JSON Schema + 漂移检查）：

| 契约 | 内容 |
|:--|:--|
| 空间数据 2.0.0 | 8 列、`gte/gt/lte/lt` 边界、`far`、`as_of`/`dataset_version` |
| 工具 1.2.0 | `ToolOutcome` 信封、错误码表、`meta.degraded/truncated`、平铺参数 |
| 错误码 | 请求/编排/工具/传输/模型五层，A/B/C 三类拒答各归其位 |

## 关键设计

| 问题 | 做法 |
|:--|:--|
| 工具怎么接 | 两个 **独立 FastMCP 进程**（stdio JSON-RPC）；客户端做允许列表 + 信封校验；stdout 只走协议、日志走 stderr |
| 编排怎么选工具 | 规则化能力路由（地块号、区县、用地别名、中文比较词、百分比归一化），离线可复现；在线 LLM 只做计划且受能力集合约束 |
| 证据够不够 | Reflector 分三成因：**空**（`EVIDENCE_INSUFFICIENT`）、**不支撑**（`EVIDENCE_UNSUPPORTED`）、**越界**（`QUERY_OUT_OF_SCOPE`）；工具不可用单独上报，绝不伪装成"没有数据" |
| 防死循环 | 反思 ≤2 轮、工具调用 ≤6 次、新计划必须与旧计划不同；工具失败允许一次同参重试 |
| 降级 | 无向量模型 → BM25；无精排 → 跳过；`degraded` 从 envelope 一路传到 UI 徽标 |
| 可解释 | 前端五块：轨迹条 / 证据卡片 / 地块表 / 拒答横幅 / 降级徽标；API 增量 8 字段，旧客户端零改动 |

## 快速开始

```bash
# 1) 后端（Python 3.11+；本仓库开发环境为 3.14）
uv sync --extra dev                                   # 推荐：按 uv.lock 安装
# 或：python -m venv venv && ./venv/bin/pip install -e ".[dev]"
./venv/bin/python scripts/build_spatial_db.py          # 生成只读 SQLite 指标库
./venv/bin/python -m uvicorn --factory app.main:create_app --host 127.0.0.1 --port 8002

# 2) 前端（Node 20+）
cd frontend && npm ci && npm run dev        # http://127.0.0.1:5173
```

一键（WSL 下 Node 为 Windows 版时的镜像方案）：

```bash
./scripts/dev_web.sh
```

> WSL 提示：若 `node` 是 Windows 版，Windows 进程不能以 `\\wsl.localhost\...` 为工作目录，脚本会把前端镜像到 `/mnt/g/mosaa-web` 再启动 Vite。

## API 示例

```bash
curl -s http://127.0.0.1:8002/api/v1/chat \
  -H 'Content-Type: application/json' \
  -d '{"message":"哪些地块绿地率低于 30%，要承担什么补建义务","user_id":"u_demo"}'
```

响应（节选）：

```json
{
  "answer": "按条件命中 18 个地块……依据《城市绿地率控制与补建义务办法（示例）》第三条……",
  "capabilities": ["spatial_metrics", "policy_search"],
  "evidences": [{"doc_title": "...", "section": "第三条 绿地率不足的补建义务", "score": 7.75, "score_kind": "bm25"}],
  "spatial": {"rows": [{"plot_id": "PLOT-0002", "green_ratio": 0.22, "far": 2.1}], "matched_count": 18, "dataset_version": "2026.01"},
  "reflection": {"status": "sufficient", "action": "continue", "attempt": 0},
  "tools": [{"name": "query_spatial_metrics", "summary": "18 个地块"}, {"name": "search_urban_policy", "summary": "5 条证据"}],
  "degraded": true,
  "index_version": "policy-367007dfbe"
}
```

## 评测

```bash
./venv/bin/python scripts/build_eval_sets.py --check
./venv/bin/python -m eval.runner --task all
```

| 任务 | 规模 | 指标 | 结果 |
|:--|--:|:--|:--|
| 能力路由 | 60 | 能力集合完全匹配 | **100%** |
| 政策检索 | 40 | P@1 / R@3 / 章节命中 | **95% / 100% / 97.5%** |
| 地块指标 | 30 | 集合匹配 / 计数准确 | **100% / 100%** |
| 端到端 | 15 | 通过率 / 拒答分类 | **100% / 100%** |

口径与边界见 [`eval/MEASURED.md`](eval/MEASURED.md)：示例语料（3 政策 / 40 地块）、BM25 单路、离线模板答案；数字可复现，但不外推到生产规模。

## 测试

```bash
./venv/bin/python -m pytest -q          # 后端 200+ 项
cd frontend && npm test -- --run         # 组件与 SSE 解码
./venv/bin/python -m mypy
./venv/bin/python scripts/check_legacy.py
```

## 目录

```
app/            API、LangGraph 编排、MCP 客户端、响应装配、会话/幂等
mcp_servers/    FastMCP 服务：urban_policy、spatial_metrics
mosaa_contracts/共享契约（Pydantic + JSON Schema + 漂移检查）
mosaa_core/     领域无关检索内核（分块、BM25、向量、RRF、精排、索引版本）
knowledge/urban_policy/  合成示例政策语料（虚构，非真实政策）
data/fixtures/           合成地块样例（40 行，含 far/as_of）
frontend/       React + TypeScript 工作台
eval/           四套空间评测集 + runner + 实测口径
specs/          SDD 规范：shared / F1 / F2 / F4 / F5 / F6
.sdd/           项目宪法：使命、技术栈、全局规范、路线图、迁移台账
scripts/        建库、语料检查、数据集生成、残留扫描、一键启动
```

## 规范先行（SDD）

本项目按"规范 → 契约 → 任务 → 代码 → 验证"推进，每个功能有 spec/plan/tasks 三件套与验收 AC；退役同样走登记与残留扫描。入口：[`specs/`](specs/)、[`.sdd/`](.sdd/)。

## 已知边界

- **数据为合成 Mock**：`knowledge/` 与 `data/fixtures/` 均为构造数据，不是真实政策或地块，详见上方 **Data Disclaimer（数据声明）**；接入真实数据请替换 raw data（契约不变、代码不变）。
- 本机无向量模型/精排模型时走 BM25 降级；在线 LLM 路径需配置 Key 后另行验证。
- 开发机为 Python 3.14，部分依赖版本高于 `pyproject.toml` 锁定值（见 `.sdd/roadmap.md` R11）。

## License

MIT
