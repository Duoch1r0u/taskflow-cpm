# TaskFlow-CPM 项目报告

**课程项目**：AI 辅助软件开发与 Agent 评估实践（Track A 软件开发 · 自主选题）  
**仓库基线版本**：`v0.1.0`

---

## 1 摘要

在课程小组项目与小型研发迭代中，多人并行协作常因前置依赖不清、工期估算失准及个人多任务并行超载而引发延期风险。为此，本项目基于 Track A 自主选题设计并实现了轻量级软件 MVP —— **TaskFlow-CPM（任务依赖排期与关键路径分析系统）**。系统采用“领域模型—纯函数调度引擎—SQLite 原子化存储—CLI/Web 双接口”分层架构，围绕**任务依赖有向无环图（DAG）校验与环检测**、**关键路径法（CPM）自动排期与全量重算**、**负责人每日工时冲突检测**三大核心能力展开构建。系统全量采用 Python 3.11+（Pydantic、Typer 与标准库 `sqlite3`/`http.server`）实现，零 Node.js、Docker 或外部云 API 依赖。基于仓库 `pytest` 自动化测试套件验证，41 项单元、基准验收、边界异常与端到端集成测试全部通过（通过率 100%），内置基准数据集与手工参考答案完全一致。

---

## 2 问题与需求

### 2.1 目标用户与痛点

目标用户为 **3–10 人课程项目小组与小型敏捷研发团队**。传统表格或口头拆解任务存在三类典型问题：（1）容易引入隐性循环依赖；（2）任务工期调整后难以及时重算 `ES/EF/LS/LF` 与关键路径；（3）成员在同一工作日承担多项并行任务时缺乏工时超载预警。

### 2.2 MVP 范围与“不做清单”

**MVP 核心功能（聚焦 3 项）**：
1. **F1 任务与依赖管理**：支持项目的创建/导入与任务的增删改查；实时执行 DAG 环检测与前置引用存在性校验，非法变更原子性回滚。
2. **F2 CPM 拓扑排期引擎**：确定性计算各任务的最早/最晚起止时间（`ES/EF/LS/LF`）、总浮动时间（`Slack`）、最短总工期（`Makespan`）及严格关键路径；任务变更或删除后全量重算。
3. **F3 工时冲突检测与看板导出**：按“负责人 × 工作日”聚合每日投入工时，检测超过每日上限（默认 `8.0h`）的冲突并支持导出 Markdown/JSON 报告与本地 SVG 甘特图看板。

**明确不做的内容（Out of Scope）**：多用户账号与商业级 RBAC 权限系统、云端部署与 WebSocket 实时协同、自动启发式资源平衡重排（Resource Leveling）、节假日日历与跨时区映射。

### 2.3 需求—验收测试对应表

| 需求编号 | 核心功能 | 可检查验收标准 | 对应测试文件 |
| --- | --- | --- | --- |
| **AC-1** | 依赖校验与环检测 | 自环、二元环、深层环及未知依赖均被精确拦截并抛出领域异常，数据库保持零变更。 | `tests/test_dag_validation.py` |
| **AC-2** | CPM 不变量成立 | 对任意合法 DAG 满足 `slack == ls - es >= 0`、`ES[v] >= EF[u]`、`LF[u] <= LS[v]`，关键路径工期和等于 `makespan`。 | `tests/test_cpm_engine.py` |
| **AC-3** | 修改/删除重算一致性 | 修改关键任务工期或删除中间节点后，重算结果与从零重建该图完全一致。 | `tests/test_cpm_engine.py` |
| **AC-4** | 基准数据集吻合度 | `diamond_benchmark.json` 与 `software_release.json` 结果与手工核算 100% 一致。 | `tests/test_acceptance.py` |
| **AC-5** | 工时冲突检测准确 | 累计日工时 `> capacity` 准确告警；`<= capacity`（含浮点边界 `5.33 + 2.67 = 8.0`）零误报。 | `tests/test_conflict_detector.py` |
| **AC-6** | 异常与边界防护 | 非正整数工期、布尔值/NaN/Inf/超限工时、非法 ID、损坏 JSON 均返回明确错误码而不崩溃。 | `tests/test_error_handling.py` |
| **AC-7** | 持久化与端到端复现 | CLI 与本地 Web REST API 写入 SQLite 后可跨连接恢复，导出与查询一致。 | `tests/test_integration_cli_web.py` |

---

## 3 系统设计

### 3.1 分层架构与核心模块

系统划分为接口层（`cli.py`、`web.py` + `static/index.html`）、应用服务层（`service.py`）、纯领域算法层（`models.py`、`engine.py`、`conflict.py`、`exporter.py`）与持久化层（`storage.py`）。核心算法层完全不依赖 SQLite 或 HTTP 框架，所有输入经过 Pydantic 严格校验后进入计算流程。

### 3.2 关键设计决策与取舍

1. **排期时间粒度采用整数工作日（`duration_days >= 1`）+ `Decimal` 工时累加**：
   - *取舍*：放弃分钟级时间戳与半天小数工期。原因在于长链浮点累加易出现 `1e-15` 精度漂移导致 `slack == 0` 误判；整数工作日使关键路径判断严格等价，而工时检测内部使用 `Decimal` 避免 `5.33 + 2.67` 二进制浮点误差。
2. **SQLite 仅存储事实源，读取时全量纯函数重算而非缓存 `ES/EF/LS/LF`**：
   - *取舍*：放弃在数据库表中冗余缓存排期字段并在局部修改时做增量修补。全量 `O(V+E)` 拓扑重算在百级任务下耗时在微秒级，且彻底消除了删除或修改历史依赖后易产生的脏数据风险（直接保障 AC-3）。
3. **零 Node.js 依赖的本地 `ThreadingHTTPServer` + 单页 HTML 看板**：
   - *取舍*：放弃 React/Vite 前后端分离构建链。仅依赖 Python 标准库提供 REST API 与内嵌 SVG 甘特图看板，使评审环境与任意同学的本地电脑都能通过一条命令一键复现。

---

## 4 开发过程

### 4.1 阶段演进与 Git 记录

项目严格遵循指南表 3 的 **Define → Plan → Implement → Review → Verify → Release** 工程流程推进，已推送至 GitHub 仓库（`https://github.com/Duoch1r0u/taskflow-cpm`）：
1. **Define**：完成 `docs/PRD.md` 与 `docs/architecture.md`，明确 MVP 边界与 AC-1~AC-7 验收标准（`2a0d073`）。
2. **Implement（核心层与应用层）**：完成领域模型、Kahn 拓扑排序 + 3 色 DFS 环追踪引擎、工时冲突检测、SQLite 存储、Typer CLI、Web 看板与基准 JSON（`b101ff8`、`be4feb8`）。
3. **Verify & CI**：补齐 6 个测试模块共 41 条自动化测试并全部通过；配置 GitHub Actions 多版本 Python CI 工作流与 Issue/PR 模板（`36b8d62`、`5b0b946`）。
4. **Issue → 分支 → PR → 修复 → 合并**：在 GitHub 创建 Issue `#1`，切出 `feature/issue-1` 分支完善测试说明（`dd84925`）；针对 GitHub Actions 在 Python 3.12+ 环境下因 `--no-build-isolation` 缺失 `setuptools` 失败的问题定位修复（`5abb4fd`），经 PR `#2` 自查 Review 且三版本 CI 全绿后合并至 `main`（`52c2252`）。

### 4.2 个人独立开发与 GitHub 工程留痕

本项目由个人独立完成全部模块的设计、实现、测试与部署验证，严格通过 GitHub Issue、feature 分支、Pull Request、自查 Review 与 CI 检查完成规范开发留痕：

| 工程指标 | 真实数量 / 状态 | 典型案例说明 |
| --- | --- | --- |
| **GitHub Issues** | 1 个（已关闭） | `#1` 补充测试套件说明并在关联 PR 合并后自动关闭 |
| **Feature 分支与 PR** | 1 分支 / 1 PR（已合并） | `feature/issue-1` → PR `#2`（`Closes #1`），含自查 Review 评论后合并 |
| **GitHub Actions CI** | 3 矩阵全绿通过 | Python 3.11 / 3.12 / 3.13 下 `pytest` 与 CLI 冒烟验证全部通过 |
| **Commit 与 Release Tag** | 9+ Commits / 1 Tag | 分阶段结构化演进提交与发布标签 `v0.1.0` |

### 4.3 AI 编程工具与工程方法使用方式

开发过程将课程中的 **Context Engineering** 与 **Harness Engineering** 思想落地于具体工程约束中：先产出 `PRD.md` 与 `architecture.md` 固化接口契约与不变量，再逐层生成代码，并通过强类型校验（`ConfigDict(extra="forbid")`）、参数化测试及 CLI 端到端冒烟脚本构建自动化反馈闭环，对 AI 生成的边界逻辑（如“关键边必须满足 `EF[u] == ES[v]` 而非仅两端点 `slack == 0`”）进行了专项测试验证。

---

## 5 评估

### 5.1 测试设计与对照基线

- **测试环境**：Windows + Python 3.14.7 + pytest 9.1.1 + Pydantic 2.13.4 + Typer 0.25.1。
- **评估指标**：（1）需求验收测试覆盖率与通过率；（2）30 组随机 DAG 数学不变量满足率；（3）固定基准数据集与独立手工推导（Baseline）的误差率；（4）异常输入拦截率。

### 5.2 自动化测试执行结果

执行 `python -m pytest -v`，共收集 **41 项**测试，**41 项全部通过（100% PASSED）**，耗时 `1.20s`：

| 测试模块 | 对应验收标准 | 用例数 | 通过数 | 核心验证内容 |
| --- | --- | ---: | ---: | --- |
| `test_dag_validation.py` | AC-1 | 6 | 6 | 自环/二元环/深层环拦截、未知依赖、重复 ID、SQLite 原子回滚 |
| `test_cpm_engine.py` | AC-2, AC-3 | 4 | 4 | 空图/单节点、非紧致关键边陷阱、30 组随机 DAG 不变量、改删重算 |
| `test_conflict_detector.py` | AC-5 | 3 | 3 | `5.33+2.67=8.0` 浮点零误报、并行超载精确差值、串行任务零误报 |
| `test_acceptance.py` | AC-4 | 3 | 3 | `diamond_benchmark`、`software_release`、多独立连通分量基准对比 |
| `test_error_handling.py` | AC-6 | 23 | 23 | 参数化校验非法工期（含 `bool`）、NaN/Inf 工时、非法 ID、损坏 JSON |
| `test_integration_cli_web.py` | AC-7 | 2 | 2 | CLI 全生命周期持久化与导出、HTTP REST API 及 `422` 环拒绝 |
| **合计** | **AC-1 ~ AC-7** | **41** | **41** | **全量通过（无跳过或放宽断言）** |

### 5.3 基准数据集对比分析

1. **`diamond_benchmark.json`（6 任务）**：系统计算 `Makespan = 13 天`，关键路径 `A -> D -> E -> F`，`B` 浮动时间 `1` 天、`C` 浮动时间 `3` 天；检测到成员 `u2` 在 Day 3–6 并行承担 `B(6h)+D(4h)=10h/day`（超载 `+2.00h`），共 4 条冲突。与独立手工核算 100% 吻合。
2. **`software_release.json`（8 任务）**：系统计算 `Makespan = 14 天`，关键路径 `T1 -> T2 -> T3 -> T5 -> T7 -> T8`，`T4` 与 `T6` 浮动时间为 `1` 天；检测到 `alice` 在 Day 4–6（`T3+T4=10h`）及 `carol` 在 Day 8（`T5+T6=9h`）超载，共 4 条冲突，与手工参考答案 100% 一致。

---

## 6 局限与反思

1. **未自动执行资源平衡（Resource Leveling）**：当前系统仅检测并高亮每日工时冲突，尚未在非关键任务的 `Slack` 窗口内自动推迟开工时间（如将 `T4` 延后以缓解 `alice` 冲突）。
2. **仅支持整数工作日与相对天数**：暂未映射到真实公历日期与周末/节假日排除规则，也未支持多用户在线鉴权。
3. **单人开发模式下缺少异视角人工代码审查**：本项目由个人独立完成，虽严格走完了 Issue、feature 分支、PR、自查 Review 与 CI 检查闭环，但未经过多人交叉人工 Review，在交互文案与极端用例补充上仍有通过同伴评审进一步完善的空间。
4. **重做改进方向**：若迭代 `v0.2.0`，将优先增加“在 `Slack` 范围内自动平抑非关键任务以消除超载”的启发式调度器，并补充工期敏感度（What-if）对比视图。

---

## 附录 A 复现说明

完整依赖清单与使用说明见仓库 [README.md](../README.md) 与 [pyproject.toml](../pyproject.toml)。在仓库根目录执行以下命令即可复现本报告中的所有测试与基准数据：

```bash
# 1. 安装依赖
pip install -r requirements.txt

# 2. 运行全部 41 项自动化验收与集成测试（Windows PowerShell）
$env:PYTHONPATH="src"; python -m pytest -v

# 3. 复现两个内置基准数据集输出
$env:PYTHONPATH="src"
python -m taskflow import examples/diamond_benchmark.json --db demo.db
python -m taskflow schedule diamond-benchmark --db demo.db
python -m taskflow conflicts diamond-benchmark --db demo.db

python -m taskflow import examples/software_release.json --db demo.db
python -m taskflow schedule software-release-mvp --db demo.db

# 4. 启动本地 Web 甘特图看板（访问 http://127.0.0.1:8765）
python -m taskflow serve --db demo.db --port 8765
```
