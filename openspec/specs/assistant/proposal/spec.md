# assistant/proposal Specification

## Purpose
定义创作助手的修改提案：agent 只能生成提案而不直接写库，用户在审核暂停或完成状态下应用或丢弃提案，应用时做权限、状态与过期校验并以新版本落库。

## Requirements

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

### Requirement: 提案应用

系统 SHALL 提供 apply 接口，在单个事务中依次完成：校验写权限；校验短剧状态为 PAUSED_AT_* 或 COMPLETED（生成预览除外）；校验提案生成后目标未被修改（有资产的目标比较 base_version，Scene/Shot/Character 目标比较字段快照，结构提案比较场景内镜头或分集内场景的有序 id 列表）；对有文本资产的目标创建 version+1 的 READY 资产并将旧版本标记为 SUPERSEDED；同步 Scene/Shot/Character 结构化字段；写入 ReviewLog(MODIFIED)。插入镜头 SHALL 将其后镜头编号顺延；删除镜头 SHALL 先将其素材标记为 SUPERSEDED（保留历史记录）再删除镜头，并将其后镜头编号前移。apply 创建的新资产 SHALL NOT 触发流水线自动派发（不得因资产变为 READY 而重新生成下游）。redo=true 时 SHALL 对受影响的最小粒度触发重做；对不适用重做的提案（大纲、删除镜头、生成请求）SHALL 返回 400。生成请求的 apply SHALL 派发对应任务并在提案中记录任务 id；同一集已有进行中的预览时 SHALL 返回 409。apply SHALL NOT 自动通过审核检查点。

#### Scenario: 版本冲突

- **WHEN** 提案生成之后目标资产已被他人更新到新版本，用户点击应用
- **THEN** 返回 409，提案标记为 STALE，资产保持不变

#### Scenario: 流水线运行中

- **WHEN** 短剧状态为 STORYBOARDING 时调用 apply
- **THEN** 返回 409，提示需在暂停或完成状态下应用

#### Scenario: 下游读到新内容

- **WHEN** 在 PAUSED_AT_SCRIPT 状态下应用场景提案，随后通过审核
- **THEN** 分镜任务的 prompt 使用更新后的 Scene.description

#### Scenario: 插入镜头

- **WHEN** 场景有镜头 1、2、3，应用"在镜头 1 之后插入"的提案
- **THEN** 新镜头编号为 2，原镜头 2、3 变为 3、4，未派发任何任务

#### Scenario: 删除镜头

- **WHEN** 场景有镜头 1、2、3，镜头 2 有 READY 图片，应用删除镜头 2 的提案
- **THEN** 镜头 2 被删除，其图片标记为 SUPERSEDED 且仍可查询，原镜头 3 变为 2，提案记录保留并标记为 APPLIED

#### Scenario: 结构已变化

- **WHEN** 插入镜头的提案生成后，该场景被手工新增了一个镜头
- **THEN** 返回 409，提案标记为 STALE

#### Scenario: 应用生成请求

- **WHEN** 在 PAUSED_AT_ASSETS 状态下应用重做镜头的生成请求
- **THEN** 派发该镜头的图片与配音任务，提案记录任务 id，短剧状态不变

### Requirement: 提案权限

提案 SHALL 对可访问该短剧的用户可见；只有 can_write_play 为真的用户 SHALL 能执行 apply 或 discard。

#### Scenario: 只读成员应用提案

- **WHEN** 被授权只读访问该短剧的 viewer 调用 apply
- **THEN** 返回 403，提案保持 PENDING，资产不变

#### Scenario: 应用不触发重新生成

- **WHEN** 在 COMPLETED 状态下应用分集剧本提案且 redo=false
- **THEN** 新剧本版本落库，不派发任何生成任务，短剧状态不变

### Requirement: 提案序列化与应用冲突契约

提案序列化 SHALL 在基础字段之外返回：`target_label`（面向用户的目标展示名，按 `kind` 生成，如「大纲」「第 3 集剧本」「第 2 集 · 场景 1 · 镜头 4」「角色 · 林总」）、`base_snapshot`（提案生成时目标的字段快照，供客户端渲染 diff 与判断过期）、`impacted_summary`（受影响资产按 `asset_type` 计数的对象，如 `{"STORYBOARD": 4, "IMAGE": 4}`，无影响资产时为 `{}`）。以上字段 SHALL 只读。提案 apply 冲突时 SHALL 返回 HTTP 409，响应体除 `detail` 外 SHALL 携带提案最新 `status`（如 `STALE`）；经统一错误信封渲染后，该 `status` SHALL 位于响应体顶层，使客户端无需回查即可切换卡片状态。

#### Scenario: 提案列表展示字段

- **WHEN** 客户端 GET /api/assistant/proposals/?play=1
- **THEN** 每条提案包含 `target_label`、`base_snapshot`、`impacted_summary`

#### Scenario: 应用过期提案

- **WHEN** 提案生成后目标已被修改，用户对该 PENDING 提案调用 apply
- **THEN** 返回 HTTP 409
- **AND** 响应体顶层 `status` 为 `"STALE"`

#### Scenario: 无影响资产

- **WHEN** 提案的 `impacted_asset_ids` 为空
- **THEN** `impacted_summary` 为 `{}`
