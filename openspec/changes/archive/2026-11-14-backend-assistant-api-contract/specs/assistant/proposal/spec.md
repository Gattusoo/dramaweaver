# Spec Delta

## ADDED Requirements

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
