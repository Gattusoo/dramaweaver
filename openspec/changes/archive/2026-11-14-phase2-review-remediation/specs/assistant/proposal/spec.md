# Spec Delta

## MODIFIED Requirements

### Requirement: 提案而非直写

助手的写类工具 SHALL 只创建 AssistantProposal，SHALL NOT 直接修改 Asset、Scene、Shot、Character，也 SHALL NOT 直接派发生成任务。提案类型包括：大纲、分集剧本、场景、镜头的字段修改；插入镜头、删除镜头、新增场景的结构修改；角色修改与新增；以及生成请求（重做镜头、重做场景、生成预览）。提案 SHALL 记录目标、过期判定所需的基准（资产版本号、字段快照或有序 id 列表）、白名单字段 payload、修改说明和受影响的资产列表；生成请求 SHALL 记录预计任务数。为同一目标创建新提案时，系统 SHALL 将该目标已有的 PENDING 提案标记为 STALE。分集剧本提案若编辑了具体场景，任一被编辑场景在应用前被删除 SHALL 判定为过期（409 + STALE），不得以跳过快照的方式误判有效，也不得在应用阶段抛未分类异常。

#### Scenario: agent 改写剧本

- **WHEN** 用户请求"第3集结尾反转再狠一点"，agent 调用 propose_episode_script_edit(3)
- **THEN** 新增一条 PENDING 提案，base_version 等于第3集剧本当前的 READY 版本号；Asset 和 Scene 都未改变

#### Scenario: agent 请求重新生成

- **WHEN** agent 调用 request_generation 请求重做场景 1，场景有 3 个镜头其中 2 个有对白
- **THEN** 新增一条 GENERATION 提案，预计任务数为 5，未派发任何任务

#### Scenario: 角色重名

- **WHEN** agent 提议新增角色"林总"，而本剧已有同名角色
- **THEN** 工具返回错误，不创建提案

#### Scenario: 编辑目标场景被删除

- **WHEN** 分集剧本提案编辑了场景 2，应用前场景 2 已被删除
- **THEN** 返回 409 并标记该提案为 STALE
- **AND** 原剧本与场景数据保持不变
