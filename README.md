# TaskFlow-CPM

轻量级**任务依赖排期与关键路径分析系统（MVP）**，提供严格的有向无环图（DAG）环检测、关键路径法（CPM）前向/后向排期、负责人每日工时冲突检测、本地 Web 甘特图看板与命令行工具。

- **方向**：Track A（可独立运行的软件 MVP，自主选题）
- **核心特点**：纯 Python 实现，零 Node.js / Docker / 外部 API 依赖，100% 本地可复现

---

## 核心功能

1. **任务与依赖管理（CRUD + 循环依赖防护）**：支持增删改查任务与前置依赖；自动拦截自环、多跳循环依赖及无效依赖引用，数据库原子性回滚。
2. **关键路径法排期引擎（CPM）**：确定性拓扑排序 + 前向/后向推导，精确计算 `ES / EF / LS / LF / Slack`、项目最短总工期（`Makespan`）及所有严格关键路径；任务增删改后全量重算。
3. **每日工时冲突检测与本地看板**：按“负责人 × 工作日”聚合每日工时，检测超过每日上限（默认 `8.0h`）的并行冲突；支持导出 Markdown/JSON 报告及一键启动本地 Web 甘特图看板。

---

## 快速开始与本地复现

### 1. 环境准备

要求 Python 3.11+。在仓库根目录执行：

```bash
pip install -r requirements.txt
pip install -e . --no-build-isolation
```

（可选）如需自定义默认数据库路径或端口，可复制配置样例：

```bash
cp .env.example .env
```

### 2. 运行自动化测试（验收 / 单元 / 集成）

```bash
pytest -v
```

如果未执行 `pip install -e .`，也可通过设置 `PYTHONPATH=src` 直接运行：

```bash
# Linux / macOS
PYTHONPATH=src pytest -v

# Windows PowerShell
$env:PYTHONPATH="src"; python -m pytest -v
```

当前测试套件共包含 **41 项**自动化测试（覆盖 DAG 环检测、CPM 不变量、工时冲突、异常输入、基准验收与 CLI/Web 集成），全量运行约 1.2 秒通过。

### 3. CLI 快速演示（以内置基准数据集为例）

```bash
# 导入软件发布示例项目（8 个任务）
python -m taskflow import examples/software_release.json --db demo.db

# 查看 CPM 排期与关键路径
python -m taskflow schedule software-release-mvp --db demo.db

# 查看负责人每日工时冲突
python -m taskflow conflicts software-release-mvp --db demo.db

# 导出 Markdown 排期报告
python -m taskflow export software-release-mvp --format md --output schedule_report.md --db demo.db
```

### 4. 启动本地 Web 甘特图看板

```bash
python -m taskflow serve --db demo.db --port 8765
```

浏览器访问 `http://127.0.0.1:8765` 即可交互式添加/删除任务、查看 SVG 甘特图（红色高亮关键任务，虚线标注浮动时间 Slack）与工时冲突表。

---

## 目录结构

```text
taskflow-cpm/
├── .github/
│   ├── ISSUE_TEMPLATE/feature_issue.md
│   ├── pull_request_template.md
│   └── workflows/ci.yml           # GitHub Actions 自动化测试
├── docs/
│   ├── PRD.md                     # 产品需求与需求-验收对照表
│   ├── architecture.md            # 系统架构图与关键设计取舍
│   ├── github_collaboration_guide.md  # 小组 GitHub 协作与互审指南
│   └── project_report.md          # 项目报告正文源文件
├── examples/
│   ├── software_release.json      # 8 任务软件发布基准数据集
│   └── diamond_benchmark.json     # 6 任务经典菱形拓扑基准数据集
├── src/taskflow/
│   ├── models.py                  # Pydantic 领域模型与异常定义
│   ├── engine.py                  # 纯函数 DAG 校验与 CPM 调度引擎
│   ├── conflict.py                # 负责人每日工时冲突检测
│   ├── exporter.py                # Markdown / JSON 报告导出
│   ├── storage.py                 # SQLite 原子化持久化仓库
│   ├── service.py                 # 应用服务层用例编排
│   ├── cli.py                     # Typer 命令行接口
│   ├── web.py                     # 标准库 HTTP 服务与 REST API
│   └── static/index.html          # 零构建单页甘特图看板
├── tests/                         # 单元、基准验收、异常与端到端集成测试
├── .env.example
├── .gitignore
├── pyproject.toml
└── requirements.txt
```
