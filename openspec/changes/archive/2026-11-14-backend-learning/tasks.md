# Tasks

> 对应主升级计划 `2026-11-11-agent-maturity-upgrade` Phase 2.2。前端技能库/实验可视化在 `shortplayweb/openspec`，不在本变更内。

## 1. 数据模型

- [x] 1.1 新增 `SkillLibrary` 模型（name/scope/play/skill_type/trigger_conditions/execution_steps/success_count/failure_count/confidence/source_turn/is_active）并生成迁移
- [x] 1.2 新增 `StrategyExperiment` 模型（name/description/variants JSON/status/stats JSON/created_by）并生成迁移

## 2. 学习服务

- [x] 2.1 置信度计算（Laplace 平滑）与更新函数
- [x] 2.2 `extract_experience`：从成功轮次提取结构化经验（LLM + 启发式降级）
- [x] 2.3 `update_skill_library`：成功/失败计数累加与置信度刷新
- [x] 2.4 `search_skills`：触发条件匹配打分，返回前 5
- [x] 2.5 `optimize_strategy`：按成功率推荐，样本不足返回空
- [x] 2.6 A/B 实验：确定性分桶、结果记录、报告生成

## 3. 循环与 API

- [x] 3.1 runner 集成：每轮注入相关技能；成功轮次提取经验并更新技能库（开关门控 + 失败静默）
- [x] 3.2 技能库管理 API（列表/创建/更新/归档）
- [x] 3.3 实验 API（列表/创建/报告/记录结果）
- [x] 3.4 管理命令 `seed_skill_library` 预置 50 条技能模板（幂等）

## 4. 验证

- [x] 4.1 单元测试：置信度、提取、更新、检索、推荐、分桶、报告
- [x] 4.2 集成测试：runner 注入与沉淀、API 权限与校验
- [x] 4.3 回归：全量后端测试通过；`openspec validate` 通过
