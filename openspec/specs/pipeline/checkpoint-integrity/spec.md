# pipeline/checkpoint-integrity Specification

## Purpose
定义审核检查点与生产数据的完整性约束：审核通过幂等、文本类资产版本递增、创建资源时写入归属用户，保证重复操作不会重复派发任务或丢失归属。

## Requirements

### Requirement: 审核通过幂等

approve SHALL 校验短剧当前状态与 review_point 对应的 PAUSED_AT_* 状态一致；不一致时 SHALL 返回 409，并 SHALL NOT 重复派发下游任务。

#### Scenario: 重复通过

- **WHEN** 对 PAUSED_AT_OUTLINE 的短剧连续调用两次 approve(OUTLINE)
- **THEN** 第一次成功并派发剧本任务，第二次返回 409，任务只派发一次

### Requirement: 文本类资产版本递增

OUTLINE、EPISODE_SCRIPT、STORYBOARD 资产创建时，version SHALL 为同一目标（短剧、分集、镜头）现有最大版本加 1。

#### Scenario: 重做分集剧本

- **WHEN** 第3集剧本已有 version=1，执行重做
- **THEN** 新资产 version=2，旧资产标记为 SUPERSEDED

### Requirement: 创建时写入归属

Play、AgentConfig 创建时 SHALL 将 created_by 设为当前用户；AssetLibrary 创建时 SHALL 将 owner 设为当前用户。

#### Scenario: producer 创建短剧

- **WHEN** producer 创建短剧
- **THEN** created_by 为该用户，该用户可以看到这部短剧并为其创建分集
