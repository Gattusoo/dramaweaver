# Spec Delta

## ADDED Requirements

### Requirement: 提案而非直写

助手的写类工具 SHALL 只创建 AssistantProposal，SHALL NOT 直接修改 Asset、Scene、Shot。提案 SHALL 记录目标、base_version、白名单字段 payload、修改说明和受影响的资产列表。为同一目标创建新提案时，系统 SHALL 将该目标已有的 PENDING 提案标记为 STALE。

#### Scenario: agent 改写剧本

- **WHEN** 用户请求"第3集结尾反转再狠一点"，agent 调用 propose_episode_script_edit(3)
- **THEN** 新增一条 PENDING 提案，base_version 等于第3集剧本当前的 READY 版本号；Asset 和 Scene 都未改变

### Requirement: 提案应用

系统 SHALL 提供 apply 接口，在单个事务中依次完成：校验写权限；校验短剧状态为 PAUSED_AT_* 或 COMPLETED；校验提案生成后目标未被修改（有资产的目标比较 base_version，Scene/Shot 目标比较可编辑字段快照）；对有文本资产的目标创建 version+1 的 READY 资产并将旧版本标记为 SUPERSEDED；同步 Scene/Shot 结构化字段；写入 ReviewLog(MODIFIED)。apply 创建的新资产 SHALL NOT 触发流水线自动派发（不得因资产变为 READY 而重新生成下游）。redo=true 时 SHALL 对受影响的最小粒度触发重做。apply SHALL NOT 自动通过审核检查点。

#### Scenario: 版本冲突

- **WHEN** 提案生成之后目标资产已被他人更新到新版本，用户点击应用
- **THEN** 返回 409，提案标记为 STALE，资产保持不变

#### Scenario: 流水线运行中

- **WHEN** 短剧状态为 STORYBOARDING 时调用 apply
- **THEN** 返回 409，提示需在暂停或完成状态下应用

#### Scenario: 下游读到新内容

- **WHEN** 在 PAUSED_AT_SCRIPT 状态下应用场景提案，随后通过审核
- **THEN** 分镜任务的 prompt 使用更新后的 Scene.description

### Requirement: 提案权限

提案 SHALL 对可访问该短剧的用户可见；只有 can_write_play 为真的用户 SHALL 能执行 apply 或 discard。

#### Scenario: 只读成员应用提案

- **WHEN** 被授权只读访问该短剧的 viewer 调用 apply
- **THEN** 返回 403，提案保持 PENDING，资产不变

#### Scenario: 应用不触发重新生成

- **WHEN** 在 COMPLETED 状态下应用分集剧本提案且 redo=false
- **THEN** 新剧本版本落库，不派发任何生成任务，短剧状态不变
