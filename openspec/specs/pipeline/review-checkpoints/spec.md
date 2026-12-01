# pipeline/review-checkpoints Specification

## Purpose
定义审核检查点机制——根据 Play.audit_mode 在关键步骤后暂停流水线，等待人工审核决策后恢复。

## Requirements

### Requirement: 审核模式暂停

系统 SHALL 根据 Play.audit_mode 决定是否在检查点暂停流水线：
- NONE：无暂停，全自动运行
- KEY_CHECKPOINTS：在大纲完成（OUTLINE）、分集剧本完成（EPISODE_SCRIPT）、素材完成（ASSETS）3 个检查点暂停
- EVERY_STEP：每个步骤完成后都暂停

#### Scenario: KEY_CHECKPOINTS 在大纲后暂停

- **WHEN** Play.audit_mode=KEY_CHECKPOINTS，大纲 Asset 变为 READY
- **THEN** 流水线暂停，Play 状态标记为 PAUSED_AT_OUTLINE，不派发 episode_script 任务

#### Scenario: NONE 模式全自动

- **WHEN** Play.audit_mode=NONE，大纲 Asset 变为 READY
- **THEN** 流水线不暂停，直接派发 episode_script 任务

### Requirement: 审核通过恢复

系统 SHALL 提供 POST /api/plays/{id}/approve/ 端点，接受 review_point 参数。审核通过后创建 ReviewLog（decision=APPROVED），清除暂停状态，恢复派发下游任务。

#### Scenario: 审核通过大纲

- **WHEN** 用户对 PAUSED_AT_OUTLINE 状态的 Play 调用 approve（review_point=OUTLINE）
- **THEN** 创建 ReviewLog decision=APPROVED，Play 暂停状态清除，Dispatcher 派发 episode_script 任务

### Requirement: 审核驳回回退

系统 SHALL 提供 POST /api/plays/{id}/reject/ 端点，接受 review_point 和 comment。驳回后创建 ReviewLog（decision=REJECTED），将对应步骤的 Asset 标记为 SUPERSEDED，重新派发该步骤任务。

#### Scenario: 驳回分集剧本

- **WHEN** 用户对 Episode 3 的剧本审核驳回
- **THEN** 创建 ReviewLog decision=REJECTED, comment 填入意见，Episode 3 的 EPISODE_SCRIPT Asset 标 SUPERSEDED，重新派发 episode_script 任务

### Requirement: 审核修改

系统 SHALL 支持 decision=MODIFIED 的审核，用户在审核时直接修改产出内容。修改后 Asset 更新为新版本，旧版本标 SUPERSEDED，继续派发下游。

#### Scenario: 修改后继续

- **WHEN** 用户审核大纲时修改了部分内容（decision=MODIFIED, modifications 填入 diff）
- **THEN** 大纲 Asset 更新为新版本，旧版本 SUPERSEDED，继续派发 episode_script 任务
