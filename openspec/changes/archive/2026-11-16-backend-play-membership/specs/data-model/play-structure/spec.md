# Spec Delta

## MODIFIED Requirements

### Requirement: Play 创建与配置

系统 SHALL 允许已认证用户创建 Play（短剧），包含以下字段：title（标题）、synopsis（剧情简介）、genre（类型）、total_episodes（总集数）、agent_config（关联的智能体配方）、created_by（创建者）。Play SHALL 支持 audit_mode（审核模式：NONE / KEY_CHECKPOINTS / EVERY_STEP）、redo_granularity（重做粒度：SHOT / SCENE / EPISODE）、consistency_mode（角色一致性方案：REFERENCE_IMAGE / LORA / NONE）三个用户可选配置项。

系统 SHALL 在 Play 上新增 `gen_params`（创作参数）JSON 字段，承接创作时选定的 `create_type`（创作类型）、`style`（画面风格）、`aspect_ratio`（画面比例）、`duration`（时长）、`count`（数量）。`gen_params` 缺省为空 dict，流水线在字段缺省时 SHALL 回退到模型/配方的默认值，SHALL NOT 改变既有生成行为。

创建者即属主：系统 SHALL 在创建 Play 时同事务创建 `role=owner, status=active` 的 PlayMember 行（见 `auth/membership`）。Play 的协作者管理 SHALL 由剧内成员表承担；`authorized_users` 字段 SHALL 在成员数据迁移完成后删除。Play SHALL 支持冻结状态（`frozen_reason`）：被平台管理员冻结的剧拒绝生成与发布类操作，属主可见冻结状态与原因。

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

- **WHEN** 用户创建 Play 时提交 gen_params={"create_type":"文生短剧","style":"电影感","aspect_ratio":"9:16","duration":"1-2 分钟","count":2}
- **THEN** 该 Play 的 gen_params 完整保存这五个键值
- **AND** 读取该 Play 时 gen_params 原样返回

#### Scenario: gen_params 缺省时回退默认

- **WHEN** 创建 Play 时未提交 gen_params（或为空 dict）
- **THEN** 流水线按既有默认行为生成，SHALL NOT 因 gen_params 缺失而失败或改变输出

#### Scenario: 冻结状态

- **WHEN** 平台管理员冻结某剧并填写原因
- **THEN** 属主在剧详情可见冻结状态与原因；生成/发布类操作返回业务码 4003；解冻后操作恢复
