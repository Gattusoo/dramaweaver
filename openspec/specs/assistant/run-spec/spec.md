# assistant/run-spec Specification

## Purpose

用户可读运行摘要（RunSpec）：每轮 assistant 运行在开始时固化运行契约——所用配方、模型、工具面、预算上限、计划模式、审批模式——以 `AssistantRun.run_spec / run_spec_hash` 持久化。运行摘要向用户回答"这一轮用了什么、打算干什么、上限多少"；上下文从 snapshot 恢复，不重新推导；不承诺用旧 prompt 重跑。

## Requirements

### Requirement: RunSpec 分层与持久化

系统 SHALL 为每个真实模型轮次构建冻结的 `RunSpec`，并分为身份、配置、上下文三层：

- 身份：`task_record_id / session_id / play_id`，只用于定位，不参与 hash。
- 配置：`schema_version / mode / prompt_template_hash / memory_revision / skill_registry_hash / tool_profile / policy_profile / tool_names / tool_manifest_hash / tool_surface_hash / model_route / deployment_mode / budget`。
- 上下文：`prompt_hash / selected_skills / play_state`。

`spec_hash` SHALL 只对配置字段按稳定序列化计算 SHA-256。`prompt_hash` SHALL 对实际 system prompt 计算，并在计算前归一化已知随机围栏（`MEM-*`、`MEMREC-*`），保证同一状态两次构建稳定。工具面 SHALL 记录实际发给模型的工具名、P0-1 `manifest_hash` 与实际 schema hash；未登记清单的动态工具 SHALL 按未知工具标记，SHALL NOT 猜测元数据。`play_state` SHALL 只记录可用的内容 revision/digest，SHALL NOT 使用 `Play.updated_at` 冒充内容版本。

`RunSpec` SHALL 写入 `AssistantRun.run_spec / run_spec_hash`，SHALL NOT 写入 `TaskRecord.input_summary`。重派、重试、恢复克隆 SHALL NOT 复制 RunSpec。单 Agent 轮次 SHALL 在协作决策返回“不协作”后、进入工具循环前构建；协作轮次 SHALL 只记录 `mode` 与参与角色，SHALL NOT 冒充单 Agent 契约。合成的 `ASSISTANT_TURN` 成功记录 SHALL NOT 被要求携带 RunSpec。

RunSpec 构建或落库失败 SHALL 只记日志并标记 `run_spec_missing`，SHALL NOT 阻断模型轮次。序列化上限 SHALL 为 8 KB；超限时丢弃技能明细并标记 `truncated=true`。技能 SHALL 只存名称、来源与正文 hash 等元数据，SHALL NOT 存技能正文。

#### Scenario: 身份与上下文不进配置 hash

- **WHEN** 仅 `task_record_id` 或 `play_state` 变化，配置字段不变
- **THEN** `spec_hash` 不变

#### Scenario: 随机围栏归一化后稳定

- **WHEN** 同一状态下两次构建实际 system prompt，随机内存围栏 token 不同
- **THEN** 两次 `prompt_hash` 相同

#### Scenario: 重派不复制快照

- **WHEN** 一个任务被重派或恢复克隆
- **THEN** 新任务不自动继承旧 `RunSpec`，必须按当前配置重新构建

#### Scenario: 协作轮不冒充单 Agent

- **WHEN** 本轮进入协作模式
- **THEN** RunSpec 记录 `mode=collaboration` 与参与角色，不记录伪造的单 Agent 工具面

#### Scenario: 快照失败不阻断

- **WHEN** 技能库读取或 RunSpec 落库抛异常
- **THEN** 模型轮次正常完成，摘要标记 `run_spec_missing`，恢复不自动继续

#### Scenario: 超限截断

- **WHEN** RunSpec 序列化超过 8 KB
- **THEN** 丢弃技能明细并标记 `truncated=true`，保留配置字段与 hash

### Requirement: 用户可读运行摘要

系统 SHALL 在 `GET /api/assistant/runs/{run_id}` 提供用户可读运行摘要，至少包含：运行状态、模型显示名、运行模式、参与技能名称、工具名称/数量、耗时、费用、失败原因或恢复状态。原始 hash 与完整 `RunSpec` SHALL 只出现在会话所有者或管理员可见的 `diagnostics` 字段，SHALL NOT 默认展示给普通参与者。摘要 SHALL NOT 包含 prompt 正文、模型输出正文或密钥。

#### Scenario: 用户看到可读摘要

- **WHEN** 会话所有者读取一次已结束运行
- **THEN** 响应包含模型、工具/技能、耗时、费用与状态的人类可读字段

#### Scenario: 普通参与者看不到原始契约

- **WHEN** 非所有者、非管理员读取运行摘要
- **THEN** 响应不包含完整 `RunSpec`、hash 或内部路由细节

#### Scenario: 失败原因可读

- **WHEN** 运行以失败结束
- **THEN** 摘要返回脱敏后的失败原因与是否可恢复，而不是仅返回错误码

### Requirement: 配置兼容性判断

系统 SHALL 提供 `compatible(stored, current)`，比较全部配置字段并返回变化项列表。任一配置字段变化、`schema_version` 未知或存储契约缺失时，系统 SHALL 判定不兼容，SHALL NOT 自动恢复运行。空快照 SHALL 视为兼容，供首次运行使用。上下文 SHALL 从 snapshot/事件恢复，SHALL NOT 为恢复而重新推导当前 prompt 或当前短剧状态。

#### Scenario: 模型或预算变化

- **WHEN** 当前 `model_route` 或 `budget` 与存储不同
- **THEN** 返回不兼容，变化项包含对应字段

#### Scenario: 工具面变化

- **WHEN** 当前 `tool_surface_hash` 或 `tool_manifest_hash` 与存储不同
- **THEN** 返回不兼容，变化项包含工具面字段

#### Scenario: 未知 schema

- **WHEN** 存储的 `schema_version` 高于当前实现
- **THEN** 返回不兼容，并提示契约版本未知

#### Scenario: 上下文变化不触发重推

- **WHEN** 短剧文本在暂停期间被编辑，但配置字段未变
- **THEN** 兼容性判断不重新推导 prompt，恢复使用 snapshot 中记录的上下文
