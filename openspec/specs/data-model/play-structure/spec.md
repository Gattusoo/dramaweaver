# data-model/play-structure Specification

## Purpose
定义短剧生产链路的树形数据结构——Play、Episode、Scene、Shot 四级层级关系，以及 Character 角色实体（含定妆照引用、声线绑定）和 VoiceProfile 声线配置，支撑从剧本到分镜的完整结构化数据表达。

## Requirements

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

### Requirement: Play 状态追踪

系统 SHALL 为 Play 维护一个 status 字段，取值为 DRAFT / OUTLINING / SCRIPTING / STORYBOARDING / ASSET_GEN / COMPOSING / COMPLETED / PUBLISHED。Play 的 status 是其下所有 Episode status 的汇总：当所有 Episode 的 status 为 COMPLETED 时，Play 的 status 自动变为 COMPLETED。

#### Scenario: Play 状态汇总

- **WHEN** 一个有 10 集的 Play 的最后一集 Episode status 变为 COMPLETED
- **THEN** Play 的 status 自动更新为 COMPLETED

### Requirement: Episode 层级

系统 SHALL 支持在一个 Play 下创建多个 Episode，每个 Episode 包含 episode_number（集号）、title（标题）、synopsis（该集摘要）、status（独立状态：PENDING / SCRIPTING / STORYBOARDING / ASSET_GEN / COMPOSING / COMPLETED）。Episode 之间相互独立——不同 Episode 可同时处于不同 pipeline 阶段。

#### Scenario: 集间独立状态

- **WHEN** Episode 1 的 status 为 COMPLETED 而 Episode 2 的 status 为 SCRIPTING
- **THEN** 系统正常保存两种状态，不产生冲突

#### Scenario: 集号唯一性

- **WHEN** 在同一 Play 下创建 episode_number=1 的 Episode，但该 Play 已有 episode_number=1
- **THEN** 系统拒绝创建并返回唯一性约束错误

### Requirement: Scene 层级

系统 SHALL 支持在一个 Episode 下创建多个 Scene，每个 Scene 包含 scene_number（场景号）、location（地点）、time_of_day（时段：DAY / NIGHT / DUSK / DAWN）、description（环境描述）、mood（情绪标签）、status（PENDING / DONE）。

#### Scenario: 按集创建场景

- **WHEN** 为 Episode 1 创建 scene_number=1、location="总裁办公室"、time_of_day=DAY 的 Scene
- **THEN** 该 Scene 成功创建，status 初始为 PENDING，归属于 Episode 1

### Requirement: Shot 层级

系统 SHALL 支持在一个 Scene 下创建多个 Shot，每个 Shot 包含 shot_number（分镜号）、shot_type（镜头类型：CLOSE_UP / WIDE / MEDIUM / EXTREME_CLOSEUP）、visual_prompt（画面描述 prompt）、dialogue（对白文本）、dialogue_character（对白角色 FK）、action_note（动作指示）、emotion_tag（情绪标注）、duration_estimate（时长预估秒数）、status（PENDING / READY / REDO）。

#### Scenario: 创建带对白的分镜

- **WHEN** 为 Scene 1 创建 shot_number=1、shot_type=CLOSE_UP、dialogue="你以为你还能逃吗"、dialogue_character 指向霸总角色的 Shot
- **THEN** 该 Shot 成功创建，status 初始为 PENDING

### Requirement: Character 角色实体

系统 SHALL 支持在一个 Play 下创建多个 Character，每个 Character 包含 name（角色名）、role（PROTAGONIST / SUPPORTING / ANTAGONIST）、description（性格背景描述）、appearance_prompt（外貌描述 prompt，用于生成定妆照）、reference_image（定妆照 Asset FK）、voice_profile（声线 FK）、lora_model_id（LoRA 模型 ID，仅 consistency_mode=LORA 时使用）。

#### Scenario: 创建角色并绑定声线

- **WHEN** 为 Play 创建角色"顾景深"，role=PROTAGONIST，绑定 voice_profile 为"成熟男声-霸总"
- **THEN** Character 记录创建成功，reference_image 初始为 null（待定妆照生成后填充）

### Requirement: VoiceProfile 声线配置

系统 SHALL 支持 VoiceProfile 实体，包含 name（声线名称）、gender（MALE / FEMALE）、provider（AI 供应商 FK）、voice_id（供应商侧 voice ID）、parameters（JSON：speed / pitch / emotion）、preview_url（试听音频 URL）。

#### Scenario: 创建声线配置

- **WHEN** 用户创建 VoiceProfile name="温柔女声-女主"、gender=FEMALE、provider 指向 CosyVoice、voice_id="cosy_female_01"
- **THEN** VoiceProfile 记录创建成功，可供 Character 绑定

### Requirement: 级联删除策略

系统 SHALL 在删除 Play 时级联删除其下所有 Episode、Scene、Shot。删除 Episode 时级联删除其下所有 Scene 和 Shot。删除 Scene 时级联删除其下所有 Shot。删除 Play 时 Character 和关联的 Asset 记录同步删除。

#### Scenario: 删除短剧级联

- **WHEN** 用户删除一个拥有 10 集、每集 5 个场景的 Play
- **THEN** 系统删除该 Play 及其下所有 Episode（10条）、Scene（50条）、Shot 记录，同时删除关联的 Character 和 Asset 记录
