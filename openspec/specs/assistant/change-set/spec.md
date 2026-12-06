# assistant/change-set Specification

## Purpose

助手原子变更集：一个跨实体创作意图（大纲、场景、镜头、对白、角色的协同修改）打包为单个审阅单位——一次提案、一次审批、整组应用或整组回退。提供聚合影响面（受影响素材/需重做镜头）与成本预估；应用失败时整组回滚，避免部分应用留下自相矛盾的半成品状态；LLM 一次调用表达完整意图，不再被迫当编排器。

## Requirements

### Requirement: 变更集创建与聚合

系统 SHALL 支持把 2-20 条提案操作（OUTLINE / EPISODE_SCRIPT / SCENE / SHOT / SHOT_CREATE / SHOT_DELETE / SCENE_CREATE / CHARACTER_EDIT / CHARACTER_CREATE / STORY_ASSET / GENERATION）组织为一个 `AssistantChangeSet`。创建 SHALL 在单个数据库事务内完成：任一操作校验失败时，SHALL NOT 留下提案、变更集或同目标旧提案的 STALE 标记。变更集 SHALL 聚合子提案的影响资产并集与费用估算，并仅拒绝真矛盾（同一镜头删+改、互斥字段值、插入锚点被删、字段重叠且值冲突）。`GENERATION` SHALL 固定排在最后执行。

#### Scenario: 创建成功并聚合

- **WHEN** 以 3 条针对不同场景/镜头的合法操作创建变更集
- **THEN** 返回一个 `PENDING` 变更集，包含 3 条按 `position` 排序的提案，`impacted_asset_ids` 为三者并集，`cost_estimate.estimated_cost` 为三者之和

#### Scenario: 创建失败零残留

- **WHEN** 第 2 条操作引用不属于本剧的镜头
- **THEN** 返回 400，且数据库中没有新增提案或变更集

#### Scenario: 真矛盾拒绝

- **WHEN** 同一变更集包含针对同一镜头的 `SHOT_DELETE` 与 `SHOT` 编辑
- **THEN** 返回 400 `conflict`，不落库

#### Scenario: 混合结构操作与编辑允许

- **WHEN** 同一变更集包含同一场景的 `SHOT_DELETE`（镜头 3）与另一个镜头的 `SHOT` 编辑（镜头 5）
- **THEN** 创建成功，应用时按稳定 ID 完成删除与编辑

#### Scenario: 生成请求进入同一变更集

- **WHEN** 操作列表包含内容编辑与 `GENERATION`
- **THEN** 创建成功，`GENERATION` 排在最后，费用估算包含生成部分

### Requirement: 原子审批应用

系统 SHALL 支持对 `PENDING` 变更集执行一次 `apply`：权限、短剧状态、全部子提案状态与过期判定 SHALL 在应用第一条之前完成预检；任一子提案 stale、非 PENDING 或存在冲突时，SHALL 不应用任何子提案，并将变更集与过期子提案置为 `STALE`。全部通过时，所有子提案 SHALL 在单个数据库事务内按「结构 → 字段/文本 → GENERATION」应用，任一运行时失败 SHALL 整组回滚并保持 `PENDING`。`GENERATION` 的 TaskRecord SHALL 与内容在同一事务内创建（defer_send），异步执行失败 SHALL NOT 回滚内容。处于 `PENDING` 变更集的子提案 SHALL NOT 能通过单提案 apply/discard 端点操作。

#### Scenario: 全有

- **WHEN** 对一个无 stale、权限与状态均合法的 3 条变更集 apply
- **THEN** 3 条提案全部变为 `APPLIED`，变更集变为 `APPLIED`，ReviewLog 逐条写入

#### Scenario: 全无

- **WHEN** 变更集中第 2 条的目标在创建后被修改（stale）
- **THEN** apply 返回 409，变更集为 `STALE`，第 1、3 条数据零变化

#### Scenario: 单提案端点被拦截

- **WHEN** 对某个属于 `PENDING` 变更集的子提案调用 `/api/assistant/proposals/{id}/apply/`
- **THEN** 返回 409，提示通过变更集审批

#### Scenario: 丢弃整组

- **WHEN** 对 `PENDING` 变更集调用 discard
- **THEN** 变更集与全部子提案变为 `DISCARDED`，数据零变化

#### Scenario: 生成失败不回滚内容

- **WHEN** 内容与 `GENERATION` 同组应用成功，之后生成任务执行失败
- **THEN** 内容保持已应用，变更集仍为 `APPLIED`，任务失败状态可查询

### Requirement: 变更集回滚

系统 SHALL 为 `APPLIED` 变更集提供整组回滚，撤销能力 SHALL 在回滚时按目标状态判定，SHALL NOT 在创建时以操作类型永久禁用。回滚前 SHALL 校验目标自应用后未被修改，并检查下游素材、引用与结构恢复可行性；任一不通过 SHALL 返回 409，列出 `blockers` 与 `inverse_available=true`，SHALL NOT 部分回滚。全部通过时 SHALL 按 `position` 逆序在单个事务内执行，子提案置为 `ROLLED_BACK`。系统 SHALL 提供 inverse 端点，在直接撤销被阻止时创建一个 `PENDING` 反向变更集供用户审批；`GENERATION` SHALL NOT 逆向执行。

#### Scenario: 字段回滚

- **WHEN** 对仅含 `SHOT` 字段编辑的已应用变更集回滚
- **THEN** 镜头字段恢复为应用前快照，变更集与子提案分别为 `ROLLED_BACK`

#### Scenario: 后续修改阻止回滚

- **WHEN** 应用后用户又修改了其中一个镜头，再回滚
- **THEN** 返回 409，列出冲突提案，任何字段都不回滚

#### Scenario: 结构可安全恢复时回滚

- **WHEN** 已应用含 `SHOT_DELETE` 的变更集，且被删镜头没有新素材或后续引用
- **THEN** 镜头按原 ID 与位置恢复、编号重排，变更集为 `ROLLED_BACK`

#### Scenario: 下游素材阻止直接回滚

- **WHEN** 已应用含 `SHOT_CREATE` 的变更集，且新镜头已生成素材
- **THEN** rollback 返回 409，携带 blockers 与 `inverse_available=true`

#### Scenario: 反向变更集

- **WHEN** 直接回滚被阻止后调用 inverse 端点
- **THEN** 创建一个 `PENDING` 反向变更集，用户预览后才应用

### Requirement: 聚合预览与默认关闭

系统 SHALL 提供变更集预览，返回逐提案 before/after/diff/cost 与整组聚合影响面、费用、stale problems。`ENABLE_CHANGE_SETS` SHALL 默认 `false`；关闭时 `propose_change_set` SHALL NOT 出现在工具面，现有单提案流程与工具面 SHALL 完全不变。关闭时 `/api/assistant/proposals/` 的可见集合 SHALL 与改造前一致。

#### Scenario: 预览聚合

- **WHEN** 预览一个 2 条变更集
- **THEN** 返回两条 preview、并集 impacted ids、费用合计与空 problems

#### Scenario: 开关关闭无变化

- **WHEN** `ENABLE_CHANGE_SETS=false`
- **THEN** `tool_specs()` 不含 `propose_change_set`，既有 assistant 测试全绿
