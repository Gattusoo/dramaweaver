# Spec Delta

## Purpose

定义 AI 配置体系——AIProvider（含限流/熔断参数）、AIModel（含能力描述/成本配置）、AgentConfig 智能体配方（主模型 FK + A+B 混合降级链 + prompt 模板 + 风格参数 + 默认行为参数），支撑多 provider 可切换、带降级策略的 AI 调用链路。

## ADDED Requirements

### Requirement: AIProvider 供应商实体

系统 SHALL 支持 AIProvider 实体，记录 AI 供应商配置，包含 name（供应商名称）、provider_type（LLM / TTS / IMAGE / VIDEO）、base_url（API 地址）、api_key_encrypted（加密存储的密钥）、is_active（是否启用）、priority（降级优先级，数字越小越优先）、rate_limit（JSON：max_rpm / max_concurrent）、timeout_seconds（超时阈值）、retry_count（重试次数）。同一 provider_type 下允许多个 provider 存在，通过 priority 排序形成全局降级链。

#### Scenario: 创建 LLM 供应商

- **WHEN** 管理员创建 AIProvider name="DeepSeek"、provider_type=LLM、base_url="https://api.deepseek.com"、priority=1
- **THEN** AIProvider 记录创建成功，is_active 初始为 true，api_key_encrypted 加密存储

#### Scenario: 同类型多供应商降级排序

- **WHEN** 系统存在 3 个 provider_type=LLM 的 AIProvider，priority 分别为 1（DeepSeek）、2（OpenAI）、3（Qwen）
- **THEN** 全局降级链顺序为 DeepSeek → OpenAI → Qwen

### Requirement: AIModel 模型实体

系统 SHALL 支持 AIModel 实体，关联 AIProvider，包含 model_name（供应商侧模型标识）、display_name（用户可见名称）、model_type（LLM / TTS / IMAGE / VIDEO）、capabilities（JSON：max_tokens / supported_voices / image_sizes / supports_reference）、cost_config（JSON：input_per_1k / output_per_1k / cost_per_image / cost_per_second）、is_active。一个 AIProvider 可关联多个 AIModel。

#### Scenario: 创建 LLM 模型

- **WHEN** 为 DeepSeek provider 创建 AIModel model_name="deepseek-v3"、model_type=LLM、capabilities={"max_tokens": 64000}、cost_config={"input_per_1k": 0.001, "output_per_1k": 0.002}
- **THEN** AIModel 记录创建成功，关联到 DeepSeek 的 AIProvider

#### Scenario: 图像模型能力标记

- **WHEN** 创建 SD-XL 模型，capabilities 中 supports_reference=true
- **THEN** 系统标记该模型支持 IP-Adapter 参考图输入，可供 consistency_mode=REFERENCE_IMAGE 的 Play 使用

### Requirement: AgentConfig 智能体配方

系统 SHALL 支持 AgentConfig 实体作为生产配方的完整定义，包含 name（配方名）、description（描述）、主模型 FK（llm_model / tts_model / image_model / video_model，均关联 AIModel）、降级链 JSON 字段（llm_failover / tts_failover / image_failover / video_failover，值为 AIModel ID 数组）、降级参数（retry_count / retry_backoff / fallback_on_limit）、默认行为参数（default_audit_mode / default_redo_granularity / consistency_mode）、prompt_templates（JSON：各步骤的 system prompt 模板）、style_params（JSON：画风/比例/BGM库/字幕样式/转场风格）、is_template（是否系统预置模板）、created_by（创建者 FK）。

#### Scenario: 创建霸总短剧配方

- **WHEN** 用户创建 AgentConfig name="霸总短剧生产配方 v1"，llm_model 指向 deepseek-v3，image_model 指向 SD-XL，default_audit_mode=KEY_CHECKPOINTS，consistency_mode=REFERENCE_IMAGE
- **THEN** AgentConfig 记录创建成功，llm_failover 等降级链字段初始为 null（将使用全局 priority 降级）

#### Scenario: 配方级自定义降级链

- **WHEN** 用户为 AgentConfig 设置 llm_failover=[2, 3]（AIModel ID 为 GPT-4o 和 Qwen-Max）
- **THEN** 该配方的 LLM 降级链为 deepseek-v3(主) → GPT-4o → Qwen-Max，覆盖全局 priority 顺序

### Requirement: A+B 混合降级链解析

系统 SHALL 在解析降级链时先检查 AgentConfig 的配方级 failover 字段（方案 A），当该字段为 null 或空数组时 fallback 到全局 AIProvider.priority 排序（方案 B）。配方级降级链优先级高于全局 priority。降级链解析时 SHALL 跳过已尝试的 provider 和当前处于熔断状态（OPEN）的 provider。

#### Scenario: 配方级降级链生效

- **WHEN** AgentConfig.llm_failover=[GPT-4o, Qwen-Max] 且主模型 deepseek-v3 调用失败
- **THEN** 系统按 llm_failover 顺序尝试 GPT-4o，再尝试 Qwen-Max，不使用全局 priority

#### Scenario: 空降级链 fallback 全局

- **WHEN** AgentConfig.llm_failover=null 且主模型调用失败
- **THEN** 系统查询同 provider_type=LLM 的所有 active AIProvider 按 priority 排序，跳过已尝试的和熔断中的，选择下一个可用 provider

### Requirement: AgentConfig 系统预置模板

系统 SHALL 支持标记 AgentConfig 为系统预置模板（is_template=true）。模板配方不可删除，可被用户克隆后修改。用户创建 Play 时 SHALL 选择一个 AgentConfig（可以是模板或自定义配方）。

#### Scenario: 克隆系统模板

- **WHEN** 用户选择克隆 is_template=true 的"霸总短剧生产配方 v1"
- **THEN** 系统创建一个新的 AgentConfig，is_template=false，复制全部配置字段，created_by 设为当前用户
