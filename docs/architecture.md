# TaskFlow-CPM 系统架构设计

## 1. 总体架构

TaskFlow-CPM 采用经典的**分层模块化架构（Domain / Engine / Storage / Interface）**，确保排期核心算法与存储、CLI 及 Web 接口完全解耦，便于独立单元测试与验收验证。

```mermaid
flowchart TD
    subgraph Interfaces["接口层 (Interfaces)"]
        CLI["CLI 命令行 (Typer)<br/>src/taskflow/cli.py"]
        WEB["本地 Web 服务与静态 UI<br/>src/taskflow/web.py"]
    end

    subgraph Application["应用服务层 (Application Service)"]
        SVC["ProjectService<br/>事务协调 / 导入导出 / 业务编排"]
    end

    subgraph Domain["核心领域与算法层 (Pure Domain & Engine)"]
        MODELS["领域模型与校验<br/>Project, Task, ScheduleResult"]
        CPM["CPM 排期引擎<br/>环检测 + 拓扑排序 + ES/EF/LS/LF"]
        CONFLICT["工时冲突检测器<br/>按日按人聚合负载与超载诊断"]
        EXPORTER["报告导出器<br/>Markdown / JSON 格式化"]
    end

    subgraph Storage["持久化层 (Storage)"]
        SQLITE["SQLite Repository<br/>WAL 模式 / 参数化 SQL / 外键约束"]
    end

    CLI --> SVC
    WEB --> SVC
    SVC --> MODELS
    SVC --> CPM
    SVC --> CONFLICT
    SVC --> EXPORTER
    SVC --> SQLITE
```

## 2. 核心模块职责

| 模块文件 | 职责说明 |
| --- | --- |
| `src/taskflow/models.py` | 定义 `TaskInput`、`TaskSchedule`、`ConflictReport`、`ProjectSummary` 等强类型 Pydantic 数据模型及领域异常类。 |
| `src/taskflow/engine.py` | 纯函数式 CPM 调度引擎：Kahn 拓扑排序、环路径追踪、前向/后向推导、关键路径提取。无任何 I/O 依赖。 |
| `src/taskflow/conflict.py` | 基于调度结果计算每个工作日各成员的总投入工时，检测超过每日上限的冲突窗口。 |
| `src/taskflow/storage.py` | 基于标准库 `sqlite3` 的持久化仓库，使用 `BEGIN IMMEDIATE` 事务保证任务、依赖写操作的原子性。 |
| `src/taskflow/service.py` | 串联 Storage 与 Engine 的核心用例编排（创建项目、增删改任务并实时验证 DAG、导入导出 JSON/Markdown）。 |
| `src/taskflow/cli.py` | 提供 `init`、`add-task`、`update-task`、`delete-task`、`schedule`、`conflicts`、`import`、`export`、`serve` 等子命令。 |
| `src/taskflow/web.py` | 基于 Python 标准库 `ThreadingHTTPServer` 的 REST API 与单页可视化甘特图/关键路径看板。 |

## 3. 关键设计决策与取舍

### 决策 1：排期时间粒度采用整数工作日（`duration_days >= 1`）+ 小数工时（`Decimal` 或 `round(..., 2)`）
- **方案对比**：方案 A 支持任意分钟级时间戳与日历节假日；方案 B 将任务工期统一建模为正整数工作日（`int >= 1`），每日工时采用精确浮点舍入校验（保留 2 位小数）。
- **选择与理由**：选择方案 B。对于课程项目与小型团队排期，整数工作日足以表达天级甘特图与关键路径，同时彻底消除了长链累加时浮点工期导致的 `Slack == 1e-15` 误判（使 `slack == 0` 成为严格数学等价判断）。代价是不支持半天级任务依赖，已在 PRD“不做清单”中明确界定。

### 决策 2：持久化选用单文件 SQLite + 纯内存引擎重算，而非在数据库缓存 `ES/EF/LS/LF`
- **方案对比**：方案 A 在任务表里持久化冗余的 `ES/EF/LS/LF` 字段并在局部更新时做增量修补；方案 B 仅在 SQLite 中持久化事实源（任务定义与有向依赖边），每次读取排期时由纯函数 `solve_cpm()` 全量重算。
- **选择与理由**：选择方案 B。增量修补在删除或修改中间依赖时极易引发脏数据（违反验收标准 AC-3）；对于百级以内任务的团队项目，O(V+E) 拓扑重算耗时在微秒级，全量重算从根本上消除了状态不一致 bug，也使引擎函数完全无副作用、极易做属性测试。

### 决策 3：Web 看板采用 Python 标准库 HTTP Server + 零构建单页 HTML，而非 React/Vite 前后端分离
- **方案对比**：方案 A 引入 Node.js + React + Vite 构建前端；方案 B 由 `taskflow.web` 直接提供 REST JSON API 及内嵌自包含的单页 HTML/CSS/JS（SVG 甘特图与关键路径高亮）。
- **选择与理由**：选择方案 B。本系统核心评估标准强调“在本地或统一环境中一键复现”，零 Node.js 依赖让任何装有 Python 3.11+ 的机器都能 `taskflow serve` 一键启动本地可视化看板，且避免了前端构建产物污染仓库。代价是前端缺少复杂组件生态，对于单看板 MVP 完全够用。
