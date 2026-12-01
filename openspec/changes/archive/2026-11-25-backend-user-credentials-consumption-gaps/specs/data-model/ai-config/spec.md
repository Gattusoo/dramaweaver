# Spec Delta

## MODIFIED Requirements

### Requirement: AgentConfig 智能体配方

系统 SHALL 支持 AgentConfig 实体作为生产配方的完整定义，包含 name（配方名）、description（描述）、主模型 FK（llm_model / tts_model / image_model / video_model，均关联 AIModel）、降级链 JSON 字段（llm_failover / tts_failover / image_failover / video_failover，值为 AIModel ID 数组）、降级参数（retry_count / retry_backoff / fallback_on_limit）、默认行为参数（default_audit_mode / default_redo_granularity / consistency_mode）、prompt_templates（JSON：各步骤的 system prompt 模板）、style_params（JSON：画风/比例/BGM库/字幕样式/转场风格）、is_template（是否系统预置模板）、created_by（创建者 FK）。

写入（创建/更新/克隆）时，所有模型引用 SHALL 通过 `is_model_usable_for_user(request.user, model)` 校验：platform 模型对任意已认证用户可用；custom 模型仅当其供应商 `created_by` 为当前用户、且当前用户对该供应商有启用凭证、且模型与供应商均启用时可用。校验 SHALL 覆盖 `llm/tts/image/video/assistant_model_id`、四个 `*_failover`、`assistant_failover` 与 `assistant_models` 三档。不可用时 SHALL 返回 400 字段级错误并带原因（含模型/供应商名），SHALL NOT 保存配置或创建克隆。

#### Scenario: 创建霸总短剧配方

- **WHEN** 用户创建 AgentConfig name="霸总短剧生产配方 v1"，llm_model 指向 deepseek-v3，image_model 指向 SD-XL，default_audit_mode=KEY_CHECKPOINTS，consistency_mode=REFERENCE_IMAGE
- **THEN** AgentConfig 记录创建成功，llm_failover 等降级链字段初始为 null（将使用全局 priority 降级）

#### Scenario: 配方级自定义降级链

- **WHEN** 用户为 AgentConfig 设置 llm_failover=[2, 3]（AIModel ID 为 GPT-4o 和 Qwen-Max）
- **THEN** 该配方的 LLM 降级链为 deepseek-v3(主) → GPT-4o → Qwen-Max，覆盖全局 priority 顺序

#### Scenario: 引用他人私有模型被拒

- **WHEN** 用户 A 创建/更新配方，llm_model_id 或任一 failover 指向用户 B 的 custom 供应商模型
- **THEN** 返回 400，`data.errors.<field>` 指明该模型属于其他用户的私有供应商
- **AND** 配方不落库/不更新

#### Scenario: 引用本人无凭证的自定义模型被拒

- **WHEN** 用户 A 引用自己 custom 供应商的模型，但未配置启用凭证（或凭证被停用）
- **THEN** 返回 400，字段错误提示缺少凭证
- **AND** platform 模型不受影响

#### Scenario: 引用本人有凭证的自定义模型成功

- **WHEN** 用户 A 引用自己 custom 供应商的模型，且存在启用凭证
- **THEN** 创建/更新成功；运行期 `annotate_chain_with_source` 将其标注为 source=credential

#### Scenario: 克隆含不可用模型的配方被拒

- **WHEN** 用户克隆一个模板/他人配方，其中任一模型引用对当前用户不可用
- **THEN** 返回 400，不创建副本
