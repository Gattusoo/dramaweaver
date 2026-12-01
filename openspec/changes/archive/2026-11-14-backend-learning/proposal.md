# Proposal: 后端经验学习机制（Phase 2.2 / P1）

## Why

P0/2.1 的助手每次从零开始：成功任务的策略没有被沉淀，同类任务重复试错；也没有数据支撑"哪种策略更有效"。Phase 2.2 引入技能库与 A/B 实验：从成功轮次提取可复用经验，按触发条件检索注入上下文，用成功/失败计数计算置信度，并通过策略实验对比效果。

## What Changes

- 新增 `SkillLibrary` 模型：技能名、类型、触发条件、执行步骤、成功/失败计数、置信度、来源任务、作用域（全局或指定短剧）、启用状态。
- 新增 `StrategyExperiment` 模型：A/B 实验（变体、权重、成功/失败计数、状态），提供确定性分桶、结果记录与报告。
- 新增 `learning.py`：`extract_experience`（LLM 提取 + 启发式降级）、`update_skill_library`（成功/失败累加、置信度更新）、`search_skills`（触发条件匹配打分取前 5）、`optimize_strategy`（按成功率推荐，样本不足返回空）、置信度公式（Laplace 平滑 + 样本量加权）。
- 集成助手循环：每轮开始检索相关技能并以"可能适用"注入 system prompt（`ENABLE_LEARNING` + `ENABLE_SKILL_LIBRARY`）；轮次结束时从成功轮次提取经验并更新技能库（异步安全、失败静默）。
- 技能库管理 API：`GET/POST /api/assistant/skill-library/`、`PUT/PATCH /api/assistant/skill-library/{id}/`、`POST .../{id}/archive/`；实验 API：`GET/POST /api/assistant/experiments/`、`GET .../{id}/report/`、`POST .../{id}/outcome/`。
- 管理命令 `seed_skill_library`：预置 50 条短剧创作技能模板（幂等），可叠加历史成功轮次提取。

## Impact

- 能力：`assistant/learning`（ADDED）
- 代码：`apps/creation/assistant/{models.py,learning.py,runner.py,views.py}`、`application/urls.py`、迁移、管理命令
- 数据：`SkillLibrary`、`StrategyExperiment` 两张新表；可选 50 条种子
- 兼容：开关默认关闭；文件系统 Skills（`/api/assistant/skills/`）保持不变，DB 技能库走独立路径 `/api/assistant/skill-library/`
- 前端：技能库/实验可视化归 `shortplayweb/openspec`
