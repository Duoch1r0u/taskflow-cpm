# 小组 GitHub 协作与提交前检查指南

> 本指南用于配合课程《期末小组项目指南》第二章“开发流程与 GitHub 要求”与第五章“学术诚信与安全”，帮助 3–4 人小组在推送到 GitHub 后完成真实的多人协作留痕。

## 1. 本地仓库当前状态（`v0.1.0`）

本地已完成以下工程基础并打上 `v0.1.0` 标签：
- Define 阶段：`docs/PRD.md`、`docs/architecture.md`
- Implement 阶段：`src/taskflow/` 全套核心引擎、SQLite 存储、CLI 与 Web 看板
- Verify 阶段：`tests/` 41 条自动化测试全部通过，`.github/workflows/ci.yml` 已就绪

## 2. 推送到 GitHub 后组员需要完成的真实协作步骤

为满足课程要求（“真实、持续的版本演进”“严禁伪造 PR、Review”），建议小组按如下步骤在 GitHub 上完成多人协作：

1. **创建远端仓库并推送基线**：
   ```bash
   git remote add origin <你的GitHub仓库URL>
   git push -u origin main --tags
   ```
2. **在 GitHub 创建 Issues（Plan 阶段）**：
   使用 `.github/ISSUE_TEMPLATE/feature_issue.md` 拆分至少 4–6 个真实改进或验证 Issue（例如：`#1 增加任务工期敏感度分析导出`、`#2 补充看板任务编辑弹窗`、`#3 完善边界压测用例`、`#4 校对项目报告复现章节`），标注负责人与依赖关系。
3. **基于 `feature/*` 分支开发与 PR 互审（Implement & Review 阶段）**：
   - 每位组员配置自己的 `git config user.name` 与 `user.email`；
   - 从 `main` 切出 `feature/issue-x-...` 分支开发并提交；
   - 发起 Pull Request，确保 GitHub Actions CI 变绿，并由**另一名组员**做真实人工 Review（评论 + Approve 后合并）。
4. **更新报告第 4 章**：
   - 统计 GitHub 仓库中真实的 Issue、PR、Review 数量与典型案例链接，更新 `docs/project_report.md` 第 4 章后重新导出 PDF。
