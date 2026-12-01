# assistant/learning Specification

## Purpose

让创作助手随使用变聪明：从成功轮次沉淀可复用经验到技能库，按触发条件检索并注入上下文，以 Laplace 平滑置信度衡量可靠性；同时提供策略推荐与 A/B 实验，用数据判断哪种策略更有效，而不是依赖直觉调参。

## Requirements

### Requirement: 技能库记录

系统 SHALL 提供 `SkillLibrary` 技能库，字段包括唯一技能名、技能类型、触发条件、执行步骤、成功次数、失败次数、置信度、来源轮次与作用域（全局或指定短剧）。技能 SHALL 可停用；停用技能 SHALL 不参与检索与注入。同一作用域下技能名 SHALL 唯一。技能库列表 SHALL 对非管理员同时返回其可访问短剧的技能与全局技能；显式按短剧过滤时 SHALL 只返回该短剧技能（不含全局技能）。

#### Scenario: 创建与停用技能

- **WHEN** 用户 POST /api/assistant/skill-library/ 提交技能名、类型、触发条件与执行步骤
- **THEN** 返回 201 与新技能记录，成功/失败次数均为 0
- **AND** 该技能被停用后不再出现在检索结果中

#### Scenario: 同名技能冲突

- **WHEN** 在相同作用域下创建已存在的技能名
- **THEN** 返回 400 并提示技能名重复

#### Scenario: 非管理员可见全局技能

- **WHEN** 非管理员 GET /api/assistant/skill-library/ 且库中存在全局技能
- **THEN** 返回结果包含全局技能与该用户可访问短剧的技能
- **AND** 请求带 `?play=<id>` 时只返回该短剧的技能

### Requirement: 经验提取与技能库更新

系统 SHALL 从成功轮次中提取结构化经验（技能名、触发条件、执行步骤），并在成功/失败后更新对应技能的成功次数与失败次数。LLM 提取失败时 SHALL 使用启发式提取，不得使轮次失败。启发式通用兜底 SHALL NOT 用用户文本切片（单字符）充当触发条件；触发条件为空时 SHALL 以技能名补一条多字符触发条件，避免污染关键词检索打分。

#### Scenario: 成功轮次沉淀技能

- **WHEN** 一轮任务以 `done` 结束且产生了提案
- **THEN** 系统提取经验并写入或更新技能库
- **AND** 对应技能的成功次数递增

#### Scenario: 提取失败静默降级

- **WHEN** 经验提取的 LLM 调用失败
- **THEN** 使用启发式规则生成经验
- **AND** 轮次状态不受影响

#### Scenario: 通用兜底不产生单字符触发

- **WHEN** 启发式提取未命中任何关键词
- **THEN** 返回的触发条件为空列表
- **AND** 经 `extract_experience` 补齐后触发条件只含技能名，不含单字符

### Requirement: 技能检索与注入

系统 SHALL 按当前用户请求文本匹配技能触发条件（关键词/短语命中打分），返回最相关的前 5 条技能，并在 `ENABLE_LEARNING` 与 `ENABLE_SKILL_LIBRARY` 均开启时，以"可能适用"的形式注入助手 system prompt（仅名称、描述与触发条件，不含全文）。

#### Scenario: 命中触发条件

- **WHEN** 用户请求包含"反转"且技能库中存在触发条件含"反转"的技能
- **THEN** 检索结果包含该技能
- **AND** 结果数量不超过 5，按匹配得分降序

#### Scenario: 开关关闭不注入

- **WHEN** `ENABLE_SKILL_LIBRARY=False`
- **THEN** system prompt 中不出现技能库段落
- **AND** 轮次仍正常执行

### Requirement: 技能置信度与策略推荐

系统 SHALL 以 Laplace 平滑公式计算技能置信度 `(success+1)/(success+failure+2)`，并在样本量达到阈值后推荐成功率最高的策略；样本不足时 SHALL 返回空推荐而不是猜测。

#### Scenario: 置信度计算

- **WHEN** 技能成功 9 次、失败 1 次
- **THEN** 置信度为 0.8333（保留 4 位）
- **AND** 置信度大于 0.8 的技能在检索排序中优先

#### Scenario: 样本不足不推荐

- **WHEN** 所有策略样本量均低于阈值
- **THEN** `optimize_strategy` 返回空推荐

### Requirement: A/B 策略实验

系统 SHALL 提供策略实验：按变体权重与分桶键确定性分配变体，记录每个变体的成功/失败结果，并输出含各变体成功率与样本量的报告。分配 SHALL 对同一分桶键稳定（重复请求得到同一变体）。

#### Scenario: 确定性分桶

- **WHEN** 以同一分桶键连续两次请求分配
- **THEN** 两次返回相同变体

#### Scenario: 实验报告

- **WHEN** 变体 A 成功 8 次失败 2 次、变体 B 成功 5 次失败 5 次
- **THEN** 报告包含两变体成功率 0.8 与 0.5，并标记 A 为当前最优
