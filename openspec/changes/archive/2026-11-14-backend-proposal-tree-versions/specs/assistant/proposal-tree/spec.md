# Spec Delta

## ADDED Requirements

### Requirement: 提案父子链

系统 SHALL 支持提案之间的父子关系，并 SHALL 提供查询接口返回某提案的祖先链、子提案与同组备选。祖先链 SHALL 按从根到父的顺序返回，并 SHALL 在遇到环或超过深度上限时停止。

#### Scenario: 查询提案树

- **WHEN** 用户 GET /api/assistant/proposals/{id}/tree/
- **THEN** 返回 `proposal`、`ancestors`（根→父）、`children`、`alternatives`
- **AND** 无权访问该提案时返回 404

### Requirement: 多方案并存与选择

同一目标的多方案 SHALL 可共享一个 `alternative_group` 并同时保持 PENDING；创建新备选 SHALL NOT 使同组其它备选失效，但 SHALL 使组外的同目标旧提案失效。选择某个备选应用后，同组其余 PENDING 备选 SHALL 标记为 STALE。

#### Scenario: 备选并存

- **WHEN** 同一目标连续创建 3 个同组备选
- **THEN** 3 条提案均为 PENDING

#### Scenario: 选择其一

- **WHEN** 用户对其中一个备选调用 select
- **THEN** 该提案为 APPLIED
- **AND** 同组其余备选为 STALE

### Requirement: 方案对比

系统 SHALL 提供并排对比：返回每个提案的类型、摘要、标签、payload 差异、受影响资产数量与成本估算；结果顺序 SHALL 与请求中的 id 顺序一致；跨短剧或不可见的提案 SHALL 被拒绝。

#### Scenario: 对比两方案

- **WHEN** POST /api/assistant/proposals/compare/ {ids: [a, b]}
- **THEN** 返回两条记录，顺序为 a、b
- **AND** `differences` 列出 payload 中取值不同的键

#### Scenario: 非法对比

- **WHEN** 请求包含不存在或无权访问的提案
- **THEN** 返回 404
- **AND** 跨短剧对比返回 400

### Requirement: 多方案生成

系统 SHALL 支持一次生成最多 3 个风格不同的剧本方案，风格由 pacing / tone / structure / ending 四轴控制。方案之间文本相似度 SHALL 低于 0.7；不达标的方案 SHALL 以更强差异指令重试一次，仍不达标则丢弃。全部方案 SHALL 落为同一备选组的提案，生成失败时 SHALL 返回明确错误。

#### Scenario: 生成三方案

- **WHEN** agent 调用 propose_multiple 指定 3 个风格
- **THEN** 创建 3 条同组提案，标签各不相同
- **AND** 返回结果包含 alternative_group 与每个提案的 id

#### Scenario: 重复方案被丢弃

- **WHEN** 两个风格产出的文本相似度 ≥ 0.7 且重试后仍相似
- **THEN** 只保留一条提案
- **AND** 返回的 discarded 计数加一

#### Scenario: 开关关闭

- **WHEN** `ENABLE_MULTI_PROPOSAL=False`
- **THEN** 工具返回错误提示未启用
