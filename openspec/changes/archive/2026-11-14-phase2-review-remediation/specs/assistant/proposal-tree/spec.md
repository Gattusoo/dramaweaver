# Spec Delta

## MODIFIED Requirements

### Requirement: 多方案并存与选择

同一目标的多方案 SHALL 可共享一个 `alternative_group` 并同时保持 PENDING；创建新备选 SHALL NOT 使同组其它备选失效，但 SHALL 使组外的同目标旧提案失效。选择某个备选应用后，默认 SHALL 将同组其余 PENDING 备选标记为 STALE；选择接口显式传入 `discard_others=false` 时 SHALL 保留同组其余备选为 PENDING，组外的同目标旧提案仍 SHALL 失效。

#### Scenario: 备选并存

- **WHEN** 同一目标连续创建 3 个同组备选
- **THEN** 3 条提案均为 PENDING

#### Scenario: 选择其一

- **WHEN** 用户对其中一个备选调用 select
- **THEN** 该提案为 APPLIED
- **AND** 同组其余备选为 STALE

#### Scenario: 保留其他备选

- **WHEN** 用户调用 select 且 `discard_others=false`
- **THEN** 被选提案为 APPLIED
- **AND** 同组其余备选仍为 PENDING
- **AND** 组外同目标的旧 PENDING 提案为 STALE

### Requirement: 方案对比

系统 SHALL 提供并排对比：返回每个提案的类型、摘要、标签、payload 差异、受影响资产数量与成本估算；结果顺序 SHALL 与请求中的 id 顺序一致；跨短剧或不可见的提案 SHALL 被拒绝。每行的差异与成本估算 SHALL 实际计算并返回，不得因内部查询类型错误而静默返回 `null`。

#### Scenario: 对比两方案

- **WHEN** POST /api/assistant/proposals/compare/ {ids: [a, b]}
- **THEN** 返回两条记录，顺序为 a、b
- **AND** `differences` 列出 payload 中取值不同的键
- **AND** 每行 `diff` 与 `cost_estimate` 均非 `null`

#### Scenario: 非法对比

- **WHEN** 请求包含不存在或无权访问的提案
- **THEN** 返回 404
- **AND** 跨短剧对比返回 400
