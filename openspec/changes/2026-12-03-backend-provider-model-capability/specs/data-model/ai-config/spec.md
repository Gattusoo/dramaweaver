## MODIFIED Requirements

### Requirement: AIProvider 供应商实体

系统 SHALL 支持 AIProvider 实体作为**连接与凭证目录**，记录 name（供应商名称）、provider_type（LLM / TTS / IMAGE / VIDEO，仅作为默认能力/展示提示）、api_protocol（调用协议标识，五类协议家族实现键；空表示按请求能力取默认）、protocol_config（JSON，可空，仅 `openai_compat` 的路径覆盖）、adapter_type（**兼容字段，已弃用**，可写但归一为 `api_protocol`，旧厂商别名按别名解析）、base_url（API 地址）、api_key_encrypted（平台 Key，可选）、visibility（platform / custom）、is_active、priority、rate_limit、timeout_seconds、retry_count。同一 provider_type 下允许多个 provider 存在，通过 priority 排序形成全局降级链。

协议是**API 家族**而非厂商，且与能力 `model_type` 正交：五类家族为 `openai_compat`（服务 LLM / IMAGE / TTS / VIDEO，路径可经 `protocol_config` 覆盖）、`openai_responses`、`anthropic_messages`、`gemini_generate`（三者仅 LLM）与 `custom`（厂商专有单能力实现：`comfyui_workflow` / `bfl_async` / `azure_speech` / `cosyvoice_http` / `edge_speech` / `minimax_t2a` / `kling_async` / `hailuo_async`）。同一协议家族 SHALL 服务多个厂商；新增 OpenAI 兼容厂商 SHALL NOT 要求新增协议实现或厂商专属别名。`api_protocol` 与 `adapter_type` 同时提交且归一后不一致时 SHALL 返回 400 `protocol_conflict`。`adapter_type` 的既有厂商值（openai/deepseek/qwen/gemini/claude/.../custom_openai、dall_e/seedream/jimeng、openai_tts/volcengine_doubao、kling/hailuo 等）SHALL 继续可读可写并按别名归一解析，不要求数据迁移；旧按能力协议名（`openai_chat` / `openai_images` / `openai_audio_speech` / `openai_videos` / `custom_openai`）SHALL 归一为 `openai_compat`，旧 `gemini` 归一为 `openai_compat`，原生 Gemini 需显式 `gemini_generate`。`custom` 是家族分组键，SHALL NOT 作为可写 `api_protocol` 值。

平台供应商（visibility=platform）SHALL 仅由平台管理员配置，可携带平台 Key，可经白名单指向内网。自定义供应商（visibility=custom）SHALL 由已认证用户创建，SHALL NOT 携带平台 Key，SHALL 仅接受公网 HTTPS。用户自带 Key SHALL 存储于用户凭证表，SHALL NOT 存入本目录。

#### Scenario: 创建 LLM 供应商

- **WHEN** 管理员创建 AIProvider name="DeepSeek"、provider_type=LLM、api_protocol="openai_compat"、base_url="https://api.deepseek.com"、priority=1、visibility=platform
- **THEN** AIProvider 记录创建成功，is_active 初始为 true，api_key_encrypted 加密存储平台 Key

#### Scenario: 同一协议服务多个厂商

- **WHEN** 管理员分别创建 DeepSeek、Qwen、OpenRouter 三个 provider，均配置 api_protocol="openai_compat"
- **THEN** 三者共用同一个协议家族实现；新增同类厂商只需创建 provider 与模型，不新增适配器代码

#### Scenario: 旧 adapter_type 兼容

- **WHEN** 存量 provider 的 adapter_type="deepseek" 且 api_protocol 为空
- **THEN** 解析层把 adapter_type 归一为 `openai_compat`，调用与发现行为不变；读取仍回显原 adapter_type

#### Scenario: 协议冲突被拒

- **WHEN** 请求同时提交 api_protocol="openai_responses" 与 adapter_type="deepseek"（归一为 openai_compat）
- **THEN** 返回 400 `protocol_conflict`，不写入

#### Scenario: openai_compat 路径覆盖

- **WHEN** provider.api_protocol="openai_compat"（或存量别名 `custom_openai`）、protocol_config={"chat_path":"/custom/chat","models_path":"/custom/models"}
- **THEN** 调用使用这些相对路径拼接到 base_url；未配置的路径使用协议默认；`..`、`://` 或查询串返回 400

#### Scenario: 同类型多供应商降级排序

- **WHEN** 系统存在 3 个 provider_type=LLM 的 AIProvider，priority 分别为 1（DeepSeek）、2（OpenAI）、3（Qwen）
- **THEN** 全局降级链顺序为 DeepSeek → OpenAI → Qwen

#### Scenario: 用户创建自定义供应商

- **WHEN** 普通用户创建 visibility=custom、api_protocol="openai_compat"、base_url 为公网 HTTPS 的供应商
- **THEN** 目录行创建成功，不携带平台 Key，仅创建者本人与平台管理员可见其配置

#### Scenario: 内网服务仅平台管理员可配

- **WHEN** 普通用户尝试创建 base_url 指向内网地址的自定义供应商
- **THEN** 返回 400；内网服务（Ollama 等）只能由平台管理员经 visibility=platform 与白名单配置

### Requirement: AIModel 模型实体

系统 SHALL 支持 AIModel 实体，关联 AIProvider，包含 model_name（供应商侧模型标识）、display_name（用户可见名称）、model_type（LLM / TTS / IMAGE / VIDEO）、api_protocol（可选的模型级协议覆盖，空表示继承 provider）、capabilities（JSON：max_tokens / supported_voices / image_sizes / supports_reference / supports_tools / supports_vision / parameters 等）、cost_config（JSON：input_per_1k / output_per_1k / cost_per_image / cost_per_second）、is_active。一个 AIProvider 可关联多个 AIModel，且这些模型 SHALL 允许具有不同的 `model_type` 与不同 `api_protocol`；`AIProvider.provider_type` 仅作为默认值/历史提示，SHALL NOT 限制其下模型的类型或协议。

同一 provider 下 `model_name` SHALL 唯一；系统 SHALL 同时提供应用层校验与数据库唯一约束。`capabilities.parameters` 为可选的模型参数契约（结构见 `ai-gateway/provider-management`），存在时其 `fields` 描述该模型可接受的调用参数。

#### Scenario: 创建 LLM 模型

- **WHEN** 为 DeepSeek provider 创建 AIModel model_name="deepseek-v3"、model_type=LLM、capabilities={"max_tokens": 64000}、cost_config={"input_per_1k": 0.001, "output_per_1k": 0.002}
- **THEN** AIModel 记录创建成功，关联到 DeepSeek 的 AIProvider

#### Scenario: 图像模型能力标记

- **WHEN** 创建 SD-XL 模型，capabilities 中 supports_reference=true
- **THEN** 系统标记该模型支持 IP-Adapter 参考图输入，可供 consistency_mode=REFERENCE_IMAGE 的 Play 使用

#### Scenario: 同一 Provider 承载多模态模型

- **WHEN** 一个聚合 provider 下同时创建 `model_type=LLM` 与 `model_type=IMAGE` 的模型
- **THEN** 两条模型均保存成功；路由按各自 `model_type` 选择，provider_type 不限制模型类型

#### Scenario: 模型级协议覆盖

- **WHEN** provider.api_protocol="openai_compat"，其下 LLM/IMAGE/VIDEO 模型均继承默认，某 TTS 模型 api_protocol="edge_speech"（custom 实现）
- **THEN** TTS 模型调用走 `edge_speech`，其余模型继续继承 `openai_compat`；协议与模型能力正交，无需为不同模态分别指定 `openai_compat`

#### Scenario: 模型参数契约

- **WHEN** 某 TTS 模型 capabilities.parameters.fields 声明 voice_id 枚举与 response_format=["pcm"]
- **THEN** 该模型保存成功；运行时按该契约协商参数，未知参数不下发

#### Scenario: 重复模型名被拒

- **WHEN** 同一 provider 下创建第二个同名 model_name
- **THEN** 应用层返回 400；数据库唯一约束拒绝写入

### Requirement: AgentConfig 智能体配方

系统 SHALL 支持 AgentConfig 实体作为生产配方的完整定义，包含 name（配方名）、description（描述）、主模型 FK（llm_model / tts_model / image_model / video_model，均关联 AIModel）、降级链 JSON 字段（llm_failover / tts_failover / image_failover / video_failover，值为 AIModel ID 数组）、降级参数（retry_count / retry_backoff / fallback_on_limit）、默认行为参数（default_audit_mode / default_redo_granularity / consistency_mode）、prompt_templates（JSON：各步骤的 system prompt 模板）、style_params（JSON：画风/比例/BGM库/字幕样式/转场风格）、is_template（是否系统预置模板）、created_by（创建者 FK）。

写入（创建/更新/克隆）时，所有模型引用 SHALL 通过 `is_model_usable_for_user(request.user, model)` 校验：platform 模型对任意已认证用户可用；custom 模型仅当其供应商 `created_by` 为当前用户、且当前用户对该供应商有启用凭证、且模型与供应商均启用时可用。校验 SHALL 覆盖 `llm/tts/image/video/assistant_model_id`、四个 `*_failover`、`assistant_failover` 与 `assistant_models` 三档。不可用时 SHALL 返回 400 字段级错误并带原因（含模型/供应商名），SHALL NOT 保存配置或创建克隆。

在上述可用性校验之外，写入时 SHALL 校验模型能力类型：`llm_model` / `assistant_model` SHALL 为 `model_type=LLM`；`image_model` SHALL 为 `IMAGE`；`tts_model` SHALL 为 `TTS`；`video_model` SHALL 为 `VIDEO`；`llm_failover` / `assistant_failover` 每项 SHALL 为 LLM，其余 failover 每项 SHALL 与对应类型一致。类型不匹配 SHALL 返回 400 字段级错误，SHALL NOT 保存。PATCH SHALL 只校验本次提交的字段；历史错误数据 SHALL 不阻塞无关字段更新，但运行期 SHALL 跳过错误类型候选。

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

#### Scenario: 模型类型不匹配被拒

- **WHEN** 用户提交 `llm_model_id` 指向一个 `model_type=IMAGE` 的模型，或 `llm_failover` 含 IMAGE 模型
- **THEN** 返回 400，错误挂到对应字段并说明期望类型为 LLM
- **AND** 配方不落库

#### Scenario: PATCH 不校验未提交字段

- **WHEN** 配方历史数据中 `image_model` 类型错误，用户只 PATCH `description`
- **THEN** 更新成功；已有的错误 image_model 不在本次校验范围，运行期仍会被能力路由跳过

### Requirement: A+B 混合降级链解析

系统 SHALL 在解析降级链时先检查 AgentConfig 的配方级 failover 字段（方案 A），当该字段为 null 或空数组时 fallback 到全局 AIProvider.priority 排序（方案 B）。配方级降级链优先级高于全局 priority。降级链解析时 SHALL 跳过已尝试的 provider 和当前处于熔断状态（OPEN）的 provider。方案 B SHALL 只选择 `model_type` 与请求能力一致的 active 模型；provider 下没有匹配模型时 SHALL 跳过该 provider，SHALL NOT 回退任意 active 模型。方案 A 中类型不匹配的模型 SHALL 在运行期跳过并记录 `model_capability_rejected`。

#### Scenario: 配方级降级链生效

- **WHEN** AgentConfig.llm_failover=[GPT-4o, Qwen-Max] 且主模型 deepseek-v3 调用失败
- **THEN** 系统按 llm_failover 顺序尝试 GPT-4o，再尝试 Qwen-Max，不使用全局 priority

#### Scenario: 空降级链 fallback 全局

- **WHEN** AgentConfig.llm_failover=null 且主模型调用失败
- **THEN** 系统遍历所有 active AIProvider（不按 provider_type 过滤）并按 priority 排序，再按请求能力（`model_type`）过滤其模型；跳过已尝试的和熔断中的，选择下一个可用 provider

#### Scenario: 全局 fallback 不选错类型模型

- **WHEN** 全局 fallback 遍历到一个只有 IMAGE 模型的 provider
- **THEN** 跳过该 provider，不把 IMAGE 模型当作 LLM 候选；继续寻找同能力的模型
