## MODIFIED Requirements

### Requirement: Play 创建与配置

系统 SHALL 允许已认证用户创建 Play（短剧），包含以下字段：title（标题）、synopsis（剧情简介）、genre（类型）、total_episodes（总集数）、agent_config（关联的智能体配方）、created_by（创建者）。Play SHALL 支持 audit_mode（审核模式：NONE / KEY_CHECKPOINTS / EVERY_STEP）、redo_granularity（重做粒度：SHOT / SCENE / EPISODE）、consistency_mode（角色一致性方案：REFERENCE_IMAGE / LORA / NONE）三个用户可选配置项。

系统 SHALL 在 Play 上新增 `gen_params`（创作参数）JSON 字段，承接创作时选定的 `create_type`（创作类型）、`style`（画面风格）、`aspect_ratio`（画面比例）、`duration`（时长）、`count`（数量）。`gen_params` 缺省为空 dict，流水线在字段缺省时 SHALL 回退到模型/配方的默认值，SHALL NOT 改变既有生成行为。

`gen_params` SHALL 支持模型高级参数动态键。每个模型通过 `capabilities.gen_params.advanced` 自述其支持的参数集合（schema），前端按 schema 渲染控件。高级参数值与高频参数平铺存储在 `gen_params` JSON 中，后端不感知 advanced schema 的存在。

创建者即属主：系统 SHALL 在创建 Play 时同事务创建 `role=owner, status=active` 的 PlayMember 行（见 `auth/membership`）。Play 的协作者管理 SHALL 由剧内成员表承担；`authorized_users` 字段 SHALL 在成员数据迁移完成后删除。Play SHALL 支持冻结状态（`frozen_reason`）：被平台管理员冻结的剧拒绝生成与发布类操作，属主可见冻结状态与原因。

编辑 Play 时，系统 SHALL 支持可选布尔字段 `regenerate_outline`（默认 false）。当且仅当请求同时修改 `synopsis` 且 `regenerate_outline=true` 时，系统 SHALL 在保存后转换状态机到大纲生成阶段并派发 `generate_outline` 任务，已审核的大纲资产 SHALL 标记为 SUPERSEDED 而非物理删除。Play 处于 DRAFT 时该字段 SHALL 被忽略；存在在途 OUTLINE 任务时系统 SHALL 返回 409。

编辑 Play 减少 `total_episodes` 时，系统 SHALL 在同一事务内删除 episode_number 大于新值的分集及其下游场景、镜头与资产。若存在引用将删分集的在途任务，系统 SHALL 返回 409 并列出冲突集数。增加 `total_episodes` 时系统 SHALL NOT 自动创建分集（由前端补建，保持现状）。

#### Scenario: 创建新短剧

- **WHEN** 已认证用户提交包含 title="隐婚霸总"、genre="霸总"、total_episodes=10 的创建请求
- **THEN** 系统创建一条 Play 记录，status 初始为 DRAFT，audit_mode / redo_granularity / consistency_mode 取关联 AgentConfig 的默认值
- **AND** 该 Play 的 created_by 设为当前用户
- **AND** 该 Play 的 gen_params 初始为空 dict
- **AND** 同事务创建该用户的 owner 成员行

#### Scenario: 创建时指定自定义配置

- **WHEN** 用户创建 Play 时显式指定 audit_mode=EVERY_STEP
- **THEN** 该 Play 的 audit_mode 为 EVERY_STEP，覆盖 AgentConfig 的默认值

#### Scenario: 创建时携带创作参数

- **WHEN** 用户创建 Play 时提交 gen_params={"create_type":"文生短剧","style":"电影感","aspect_ratio":"9:16","duration":"1-2 分钟","count":1,"camera":"推进","cfg_scale":0.5}
- **THEN** 该 Play 的 gen_params 完整保存所有键值（含高级参数 camera / cfg_scale）
- **AND** 读取该 Play 时 gen_params 原样返回

#### Scenario: gen_params 缺省时回退默认

- **WHEN** 创建 Play 时未提交 gen_params（或为空 dict）
- **THEN** 流水线按既有默认行为生成，SHALL NOT 因 gen_params 缺失而失败或改变输出

#### Scenario: 冻结状态

- **WHEN** 平台管理员冻结某剧并填写原因
- **THEN** 属主在剧详情可见冻结状态与原因；生成/发布类操作返回业务码 4003；解冻后操作恢复

#### Scenario: 修改简介但不重新生成

- **WHEN** 属主 PATCH 一部已有大纲的 Play，仅修改 synopsis 且未传 regenerate_outline
- **THEN** 系统保存新简介，现有大纲与后续阶段内容保持不变，不派发任何生成任务

#### Scenario: 修改简介并重新生成大纲

- **WHEN** 属主 PATCH 一部非 DRAFT 的 Play，修改 synopsis 且 regenerate_outline=true
- **THEN** 系统保存新简介，状态机进入大纲生成阶段并派发 generate_outline 任务
- **AND** 旧大纲资产标记为 SUPERSEDED，不被物理删除

#### Scenario: 大纲重生遇到在途任务

- **WHEN** PATCH 携带 regenerate_outline=true 时该 Play 已有进行中的 OUTLINE 任务
- **THEN** 系统返回 409，不保存本次修改，不重复派发任务

#### Scenario: 草稿阶段忽略重生标志

- **WHEN** PATCH 一部 status=DRAFT 的 Play 并携带 regenerate_outline=true
- **THEN** 该字段被忽略，系统仅保存字段修改；大纲生成仍由 start 入口触发

#### Scenario: 减少总集数同步收缩分集

- **WHEN** 属主将 total_episodes 从 12 改为 10，且第 11、12 集没有在途任务
- **THEN** 系统在同一事务内删除第 11、12 集及其场景、镜头与资产
- **AND** Play 的 total_episodes 更新为 10

#### Scenario: 收缩分集遇到在途任务

- **WHEN** 减少 total_episodes 时，将被删除的分集存在进行中的生成任务
- **THEN** 系统返回 409 并在响应中列出冲突集数，Play 与分集数据保持不变

#### Scenario: 修改配方不影响已有内容

- **WHEN** 属主修改 agent_config / audit_mode / redo_granularity / consistency_mode
- **THEN** 系统仅保存新配置，已生成的资产、剧本与分镜保持不变，新配置作用于后续执行
