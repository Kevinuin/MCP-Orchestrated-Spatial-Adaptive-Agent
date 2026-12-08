# MOSAA 路线图（Roadmap）

> 版本：v1.1 · 状态：**G1 已批准（2026-12-07）**；M1 进行中 · 最后更新：2026-12-07
> 上位文档：[mission.md](mission.md)、[tech-stack.md](tech-stack.md)、[global-standards.md](global-standards.md)
> 状态标记见 [global-standards.md §0](global-standards.md)。

---

## 1. 阶段原则

1. **小步可回滚**：每个里程碑结束必须处于"可运行 + 可 revert"状态，不允许跨里程碑的半成品残留。
2. **先契约后实现**：任何跨模块接口，先有 `specs/shared/` 与 `mosaa_contracts/`，再写实现。
3. **先登记后删除**：电商资产的删除必须先写进 [migration-register.md](migration-register.md)，且删除提交单独成提交。
4. **不承诺日期**：只承诺顺序、退出条件与门禁；工作量以任务数与 S/M/L 给出。
5. **验证优先于交付**：无法验证的里程碑不算完成（当前首要障碍是 R1）。

## 2. 里程碑总表

| 里程碑 | 目标 | 主要交付 | 退出条件 | 门禁 | 状态 |
|:--|:--|:--|:--|:--|:--|
| **M0** | 建立项目宪法与基线 | `.sdd/` 5 份文件；git 基线核实 | 5 份文件通过 G1；仓库干净可回滚 | **G1** | 已完成（G1 通过 2026-12-07） |
| **M1** | MCP 基建与样例数据 | `mosaa_contracts/`、MCP 客户端、MCP 服务骨架、政策/地块样例数据、数据库构建脚本 | 契约测试通过；`app` 能通过 stdio 调用一个 hello 工具；样例库可由脚本重建 | G2（共享契约） | **已完成（2026-12-07）**：39 项测试通过（契约 32 + stdio 往返 7）；`mcp` 1.27.2 已锁；两个服务 `health` 可被客户端调用 |
| **M2** | 两个领域工具 | `search_urban_policy`、`query_spatial_metrics`；TM-1 清除（检索内核抽到 `mosaa_core/`） | 两个工具可被 MCP 客户端调用并返回契约化结果；只读连接验证写入被拒 | F1/F2 逐任务批准 | **已完成（2026-12-08）**：F2 + F1 全部落地，TM-1 关闭；127 项可运行测试通过 |
| **M3** | 编排闭环 | Router 语义替换、Plan-Execute-Reflect 循环、反思拒答 | S2/S3/S4 在离线模式可跑通；反思在 `max_reflection_rounds` 内终止 | F4 批准 | **已完成（2026-12-08）**：能力路由 + 规则规划器 + Reflector 三成因；186 项测试通过 |
| **M4** | 对外契约与验收 | API/SSE 字段扩展、前端展示、评测集替换、S1–S6 e2e | 六条行为判据全部有用例；CI 绿 | F5 批准 | **已完成（2026-12-08）**：结构化字段 + SSE `tool` 事件；前端五块展示（7 项测试 + 构建通过）；四套空间评测集（routing 100% / retrieval 95% / spatial 100% / e2e 100%） |
| **M5** | 退役与收口 | 电商资产分批删除完成、残留扫描、最终验收报告 | `migration-register` 全部 closed；残留扫描白名单之外为零 | F6 批准 + 终验 | **已完成（2026-12-08）**：语料/文档/工具/ORM/检索全删；`check_legacy.py` clean；212 项测试通过 |

## 3. M0 详情（本轮）

### 3.1 交付

| 文件 | 内容 | 状态 |
|:--|:--|:--|
| [.sdd/mission.md](mission.md) | 定位、用户、核心问题、能力/非目标、成功判据 | 已写，待 G1 |
| [.sdd/tech-stack.md](tech-stack.md) | 三层进程边界、依赖方向、选型与替代、数据与配置、门禁、TM-1 | 已写，待 G1 |
| [.sdd/global-standards.md](global-standards.md) | 四态标记、依赖红线、四类横向约束、测试与变更纪律、多 Agent 隔离 | 已写，待 G1 |
| [.sdd/roadmap.md](roadmap.md) | 本文件：里程碑、依赖、风险、回滚 | 已写，待 G1 |
| [.sdd/migration-register.md](migration-register.md) | 电商资产登记表（保留/重写/退役）、批次与残留扫描 | 已写，待 G1 |

### 3.2 D4 基线核实的结论（诚实记录）

- 工作区**原本已有 git 仓库**：分支 `main`，工作区干净，329 个受控文件，`origin` 指向 fork（`Kevinuin/MCP-Orchestrated-Spatial-Adaptive-Agent`）。
- 因此"git init + 首次基线提交"**不需要新建**：基线提交为 `2a12a62`（fork 上游 HEAD），本轮文档作为其上的独立提交，可用 `git revert` 单独撤销。
- 上一轮我在阶段 0 报告中称"没有 `.git`"是**判断错误**（文件检索工具忽略了 `.git` 目录），此处更正；由此得出的"变更不可回滚"风险 R0 相应解除。
- M0 产出的 5 份文档作为**独立提交**提交，便于与基线区分并可单独 revert。

### 3.3 G1 验收结论（2026-12-07 通过）

Owner 结论：5 份文件全部阅读并批准；7 项清单逐项确认，其中三项业务决策的批复已回写 [mission.md](mission.md)（三类用户、非目标 1/4/5 保留、S3/S4 强化要求）。原文清单保留如下作为验收记录：

1. mission：三类目标用户与优先级是否认可？
2. mission：非目标 1/4/5（不做 GIS、不做鉴权、不做公网）是否认可？
3. mission：S1–S6 判据是否覆盖你关心的场景？是否需要增删？
4. tech-stack：三层进程边界（app / 两个 MCP 服务 / 契约包）与依赖方向是否认可？
5. tech-stack：TM-1（临时复用 `app/retrieval`，M2 末消除）是否接受？
6. global-standards：门禁数值（总覆盖 70%、新模块 85%）、提交规范、多 Agent 隔离规则是否认可？
7. roadmap：里程碑顺序（M1 基建 → M2 工具 → M3 编排 → M4 对外 → M5 退役）是否认可？

## 4. 里程碑详情与依赖

### 4.1 依赖 DAG

```
M0(.sdd) ──► M1(contracts + MCP 骨架 + 样例数据)
                     │
        ┌────────────┴─────────────┐
        ▼                          ▼
   M2a(F1 政策工具)          M2b(F2 指标工具)      ← 可并行，但共享 contracts
        └────────────┬─────────────┘
                     ▼
             M2c(TM-1 消除：mosaa_core 抽取)
                     ▼
             M3(F4 Router + Reflect 循环)
                     ▼
             M4(F5 API/前端/评测)
                     ▼
             M5(F6 退役收口 + 终验)
```

### 4.2 各里程碑的任务级要点（详细 `tasks.md` 在各 feature 批准后产出）

**M1（S/M/L：L）**
- `mosaa_contracts/`：`ToolDescriptor`、`ToolInvocation`、`ToolOutcome`、`PolicyEvidence`、`SpatialFact`、`ReflectionVerdict`、错误码枚举；导出 JSON Schema 供 MCP 使用。
- MCP 客户端：stdio 启动/握手/`tools/list`/`tools/call`/超时/重试/`trace_id` 透传/错误映射/白名单；假服务端用于测试。
- 服务骨架：`mcp_servers/urban_policy`、`mcp_servers/spatial_metrics` 各暴露一个 `health` 工具，验证端到端链路。
- **样例数据（D3）**：`data/fixtures/plots.csv`（30–50 行，含 `plot_id/district/area_m2/green_ratio/land_use/as_of/dataset_version`）、`data/fixtures/urban_policy/*.md`（3 份）+ 1 份小 PDF、`scripts/build_spatial_db.py`。
  > 本轮未执行 D3 的原因：样例字段必须先由 `specs/shared/spatial-data-contract.md` 定稿（G2 门禁），否则会把未批准的假设固化进数据文件。M1 第一件事即产出该契约并落数据。
- 退出：`pytest -m mcp` 绿；`python scripts/build_spatial_db.py --check` 可重建并校验；`app` 起进程能列出两个服务的工具清单。

**M2（L）**
- F1：政策库替换、`DocumentCategory` 语义替换、`document_id` 跨机可复现（L3 修正）、索引版本化、引用带页码/章节/生效期。
- F2：`plots` 表读取、条件过滤（district / area 区间 / green_ratio 阈值）、单位与口径校验、`as_of` 回显、只读连接。
- M2c：把检索内核从 `app/retrieval/` 抽到 `mosaa_core/`，`app/` 只保留编排适配；删除 TM-1。
- 退出：两个工具各自的契约测试 + 集成测试绿；TM-1 从 tech-stack 表中标记 closed。

**M3（M/L）**
- Router：意图/复杂度语义替换（政策 / 指标 / 复合 / 直接 / 拒答），保留规则兜底。
- Reflector：`sufficient / missing_aspects / action` 结构化裁决；`retry|replan|refuse` 三条边；`max_reflection_rounds` 上限与状态收敛判据；与现有 `faithfulness` 的分工必须写清（检索级 / 计划级 / 答案级）。
- 退出：S2/S3/S4 离线通过；注入"永不充分"的假工具验证必然终止。

**M4（M）**
- API/SSE：`evidence[]`、`spatial_facts[]`、`reflection`、`degraded_backends[]`；前端 `types.ts` 同步展示。
- 评测：`eval/dataset/` 换空间语料；`MEASURED.md` 重跑并注明口径；CI 覆盖率不下降。
- 退出：S1–S6 e2e 全绿；README 与 docs 叙事改为 MOSAA。

**M5（S）**
- 按 [migration-register.md](migration-register.md) 的批次完成剩余删除（B1–B5），每批单独提交 + 回滚窗口。
- 残留扫描（§5 词表）结果贴进最终报告。
- 退出：终验报告区分"已实现/已验证/未验证/不适用"。

## 5. 回滚策略

| 场景 | 回滚单位 | 命令 |
|:--|:--|:--|
| 文档/规范写错 | 单个提交 | `git revert <sha>` |
| 某个 MCP 工具不可用 | 该服务目录 + 注册配置 | revert 对应 feat 提交；服务可独立停用 |
| 索引/数据损坏 | 重建脚本 | `python scripts/build_spatial_db.py --rebuild`；政策索引删除后重建 |
| 退役误删 | 该批次提交 | 批次单独提交，`git revert` 即可恢复；回滚窗口 = 下一批次开始前 |
| 编排循环上线后回归 | M3 整体 | revert M3 分支合并提交，保留 M2 工具层 |

## 6. 风险登记

| ID | 风险 | 影响 | 触发/信号 | 缓解 | 状态 |
|:--|:--|:--|:--|:--|:--|
| **R1** | 验证环境不全：沙箱 ACL 问题已解除（Owner 授权 `danger-full-access`），但 WSL 内 venv 只有 pip；`pip install -e ".[dev]"` 在 **asyncpg** 处失败（Python 3.14 缺 `Python.h`）。当前仅装 pydantic/pytest/ruff/mypy | 全量 `pytest`（154 项）仍无法执行；仅契约与构建脚本的 32 项可跑 | `pip install -e .` → `fatal error: Python.h: No such file or directory` | 二选一：①装 `python3.14-dev` 后重装；②建 Python 3.11/3.12 venv（与 `requires-python` 和 CI 一致，推荐）；③Owner 手动跑全量并回传输出 | **部分解决**（契约层可验证，应用层未验证） |
| R2 | MCP 进程生命周期复杂（僵尸进程、启动超时、stdout 污染协议） | 问答偶发挂起 | 客户端握手超时率高 | 启动健康检查 + 进程回收 + 协议日志隔离（stdout 只走协议） | [待建] |
| R3 | 反思循环不收敛 | 请求超时、费用失控 | 单请求反思次数 > 上限 | `max_reflection_rounds=2` + 总步数上限 + 假工具必终止测试 | [待建] |
| R4 | 两份索引漂移（服务端索引与 app 侧不一致） | 回答引用了不存在的 chunk | 引用校验失败率 > 0 | 索引版本号写入每条证据并在回答回显；契约测试校验 | [待建] |
| R5 | TM-1 临时依赖被长期保留 | 边界被侵蚀，解耦名存实亡 | M2 末未清除 | M2 退出条件硬性绑定；PR 审查红线 | [待建] |
| R6 | 评测集不替换导致指标失真 | CI 绿但无意义 | `eval/dataset/` 仍含电商语料 | M4 硬性替换 + 口径重写 | [待建] |
| R7 | 真实政策数据缺失，样例不足以证明能力 | 验收被质疑"只对样例有效" | 用户提问超出样例覆盖 | 明确标注样例边界；把"真实数据接入"列为 M5 之后的独立里程碑 | [待建] |
| R8 | 反思与既有 `faithfulness` 拒答重复 | 双重拒答、阈值冲突 | 同一问题出现两种拒答理由 | 分层职责写入 F4 spec；单测覆盖各层边界 | [待建] |
| R9 | `document_id` 绝对路径问题（L3）未修 | 索引不可复现、Qdrant 重复点 | 两台机器 chunk_id 不同 | F1 中修正并重建索引 | [待建] |
| **R10** | Python 3.14 依赖错配：`mcp` 1.30+ 在 3.14 上要求 `starlette>=0.48`，而本项目 `fastapi 0.115` 要求 `starlette<0.42`；`sse-starlette` 亦有 2.x/3.x 分叉 | 开发机（3.14）单环境无法同时满足；CI（3.11/3.12）不受影响 | 3.14 下 `pip install -e ".[dev]"` 与 `mcp` 冲突 | 锁文件已解析为 `mcp 1.27.2`（兼容当前 starlette 边界）；中期方案：升级 fastapi/starlette 或把 3.14 从开发环境中排除 | **已知，绕行中** |
| **R11** | 开发环境版本高于锁定版本：langgraph 1.2.25（pin 0.2.x）、langchain-core 1.9.2（pin 0.3.x）、SQLAlchemy 2.1.10（pin 2.0.x），因 3.14 无法安装旧版 | 本项目代码在旧版上**未实测**；CI 使用锁文件版本 | `pip show langgraph` 与 `pyproject.toml` 不一致 | 代码只使用两版共有 API（StateGraph/START/END/get_graph）；在 3.11/3.12 环境用锁文件跑一次全量即可关闭 | **已知，待基线验证** |

## 7. 变更记录

| 日期 | 版本 | 变更 |
|:--|:--|:--|
| 2026-12-07 | v0.1 | M0 建立：5 份宪法文件；记录 D1–D5 决策；更正"无 .git"的错误判断；登记 R1–R9 |
| 2026-12-07 | v1.1 | G1 通过（5 份文件 v1.0）；回写 Owner 三项业务批复；R1 由"沙箱阻断"更新为"依赖未安装"；M1 启动，起草 `specs/shared/` 两份契约待 G2 |
| 2026-12-07 | v1.2 | G2 通过（契约 v1.0.0，8 项开放问题已裁定）；M1 第二阶段完成：`mosaa_contracts/`（Pydantic + JSON Schema 导出一致性校验）、样例数据（40 行地块 + 3 份政策占位）、`scripts/build_spatial_db.py`（只读校验）；32 项契约测试通过；R1 更新为 asyncpg/Python 3.14 阻塞 |
| 2026-12-07 | v1.3 | M1 完成：引入 `mcp` 1.27.2（锁文件 228 包已更新）、两个 FastMCP 服务骨架（`health` 工具）、`app/mcp/client.py`（stdio 发现/调用/错误翻译/白名单/审计）、7 项 stdio 往返测试；`app/mcp/__init__.py` 改为惰性再导出；新增 R10（3.14 starlette 依赖错配） |
| 2026-12-07 | v1.4 | M2 启动：F2（query_spatial_metrics）spec/plan/tasks 三件套完成（G3 待批）；提出契约增量 C1（`far`）/C2（`gt`/`lt`）→ 空间契约 2.0.0、工具契约 1.1.0；明确删除范围仅限被替代的假 MCP（其余留 F6） |
| 2026-12-08 | v1.5 | F2 完成（T2–T8）：`query_spatial_metrics` 工具 + 只读仓储 + 服务端 envelope；客户端 envelope 识别；`MCPToolAdapter` 与容器装配；假 MCP 退役（B2 首批 3 项）；87 项测试通过。遗留：全量 154 项未跑（R1/R10）、离线模式下 Planner 不会主动选用该工具（F4） |
| 2026-12-08 | v1.6 | F1 规范三件套出稿（G3 待批）：双路召回 + RRF + 精排、`mosaa_core` 抽离、降级可见（C3 `meta.degraded`）、语料目录与旧电商语料分离；提出 TM-1 以"抽内核 + 冻结旧路径"方式关闭 |
| 2026-12-08 | v1.7 | F1 完成（T0–T8）：工具契约 1.2.0（`degraded`）、`mosaa_core` 内核（解析/切分/BM25/向量/RRF/精排/索引）、`search_urban_policy` 工具、语料目录 `knowledge/urban_policy`、注册表验证；**TM-1 关闭**；127 项测试通过。M2 结束 |
| 2026-12-08 | v1.8 | M3 启动：F4 规范三件套出稿（G3 待批）。核心设计：能力路由（policy/metrics/both）+ 离线规则规划器（无需 LLM 选工具）+ Reflector 三成因（空/不支撑/越界）分派错误码；新增 `EVIDENCE_INSUFFICIENT`/`EVIDENCE_UNSUPPORTED`；反思轮次 ≤2、工具调用 ≤6、参数必须变化 |
| 2026-12-08 | v1.9 | F4 完成（T0–T9）：能力路由、规则规划器、Reflector、拒答分层、图重构、错误码表；186 项测试通过；新增 R11（开发环境版本高于锁文件） |
| 2026-12-08 | v2.0 | M4 启动：F5 规范三件套出稿（G3 待批）。API/SSE 结构化字段（evidences/spatial/reflection/tools/degraded/index_version）、前端五块展示、四套空间评测数据集（60/40/30/15）替换电商集；明确前端工具链缺失时的"未验证"处理 |
| 2026-12-08 | v2.1 | F5 完成（T0–T9）：ChatResponse 增量 8 字段、SSE `tool` 事件、响应装配纯函数、前端证据/地块/轨迹/拒答/降级、评测集与 runner 重写（MEASURED 实测 100/95/100/100）；后端 201 项 + 前端 7 项 + `npm run build` 通过；旧评测集删除（B4 评测部分关闭） |
| 2026-12-08 | v2.2 | F6 完成退役：删除 39 篇电商语料与全部 `docs/`、5 组工具与技能、订单类 ORM/仓储/种子、`app/retrieval` 旧内核、旧节点与电商提示词；意图与提示词重写为空间领域；身份改为 `mosaa`；新增残留扫描脚本。212 项测试、mypy 119 文件、ruff、前端 7 项测试与构建全部通过 |
