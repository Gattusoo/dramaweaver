# Spec Delta

## ADDED Requirements

### Requirement: 分集审查

助手 SHALL 提供 review_episode 工具，对指定分集做确定性检查并返回问题清单（问题代码、严重度、说明、所在场景与镜头）与统计信息。检查 SHALL 包括：空场景、镜头缺画面描述、对白未指定角色、对白中的说话人不在角色表、预估时长短于对白所需时长、镜头缺图片或配音、出场角色缺定妆照或声线、单集预估总时长超出配置范围。审查 SHALL NOT 修改任何数据，也 SHALL NOT 调用模型。

#### Scenario: 发现时长不足

- **WHEN** 镜头对白有 40 个字，预估时长为 3 秒
- **THEN** 返回 duration_too_short 警告，指明场景与镜头编号

#### Scenario: 发现未知说话人

- **WHEN** 镜头对白为"王经理：你被开除了"，角色表中没有王经理
- **THEN** 返回 unknown_speaker 警告

#### Scenario: 无问题

- **WHEN** 分集所有镜头字段完整、素材齐全、时长在范围内
- **THEN** 返回空问题清单与统计信息
