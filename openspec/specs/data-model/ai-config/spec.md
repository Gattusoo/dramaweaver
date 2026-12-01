# data-model/ai-config Specification

## Purpose
定义 AI 配置体系——AIProvider（含限流/熔断参数）、AIModel（含能力描述/成本配置）、AgentConfig 智能体配方（主模型 FK + A+B 混合降级链 + prompt 模板 + 风格参数 + 默认行为参数），支撑多 provider 可切换、带降级策略的 AI 调用链路。

## Requirements

### Requirement: AIProvider 供应商实体

系统 SHALL 支持 AIProvider 实体作为**供应商目录**，记录 name（供应商名称）、provider_type（LLM / TTS / IMAGE / VIDEO）、adapter_type（适配器实现标识）、base_url（API 地址）、api_key_encrypted（**平台 Key**，可选——仅平台供应商携带）、visibility（platform / custom）、is_active（是否启用）、priority（降级优先级，数字越小越优先）、rate_limit（JSON：max_rpm / max_concurrent）、timeout_seconds（超时阈值）、retry_count（重试次数）。同一 provider_type 下允许多个 provider 存在，通过 priority 排序形成全局降级链。

平台供应商（visibility=platform）SHALL 仅由平台管理员配置，可携带平台 Key，可经白名单指向内网。自定义供应商（visibility=custom）SHALL 由已认证用户创建，SHALL NOT 携带平台 Key，SHALL 仅接受公网 HTTPS（见 `ai-gateway/provider-management`）。用户自带 Key SHALL 存储于用户凭证表（见 `ai-gateway/credentials`），SHALL NOT 存入本目录。

#### Scenario: 创建 LLM 供应商

- **WHEN** 管理员创建 AIProvider name="DeepSeek"、provider_type=LLM、base_url="https://api.deepseek.com"、priority=1、visibility=platform
- **THEN** AIProvider 记录创建成功，is_active 初始为 true，api_key_encrypted 加密存储平台 Key

#### Scenario: 同类型多供应商降级排序

- **WHEN** 系统存在 3 个 provider_type=LLM 的 AIProvider，priority 分别为 1（DeepSeek）、2（OpenAI）、3（Qwen）
- **THEN** 全局降级链顺序为 DeepSeek → OpenAI → Qwen

#### Scenario: 用户创建自定义供应商

- **WHEN** 普通用户创建 visibility=custom、adapter_type=openai_compatible、base_url 为公网 HTTPS 的供应商
- **THEN** 目录行创建成功，不携带平台 Key，仅创建者本人与平台管理员可见其配置

#### Scenario: 内网服务仅平台管理员可配

- **WHEN** 普通用户尝试创建 base_url 指向内网地址的自定义供应商
- **THEN** 返回 400；内网服务（Ollama 等）只能由平台管理员经 visibility=platform 与白名单配置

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

### Requirement: AgentConfig 助手模型字段契约

AgentConfig 序列化 SHALL 对创作助手相关字段采用写读不对称契约：写侧接受 `assistant_model_id`（AIModel 主键，可空）、`assistant_failover`（AIModel id 数组）、`assistant_budget`（对象，仅允许 `max_cost` / `max_collab_cost` / `max_iterations` / `max_tool_calls` / `max_tool_attempts` / `max_total_tool_attempts` / `tool_retry_backoff_ms`）与 `assistant_models`（多级助手模型三档字典）；读侧 SHALL 返回完整嵌套的 `assistant_model` 对象，SHALL NOT 回显 `assistant_model_id`，SHALL 原样回显 `assistant_models`（未配置时为空对象 `{}`）。`assistant_model_id` 指向的模型与 `assistant_failover` 中的每个模型 SHALL 支持工具调用（`capabilities.supports_tools=true`），否则 SHALL 返回 HTTP 400。白名单内每个字段 SHALL 被下游实际消费，SHALL NOT 出现"序列化器接受但消费方不读取"或"消费方读取但序列化器拒绝"的错配。

`null` 仅 SHALL 被金额类字段（`max_cost`、`max_collab_cost`）接受，语义为"显式不限制"；`max_iterations` 与 `max_tool_calls` SHALL 只接受正整数。韧性三字段（`max_tool_attempts` 单工具尝试上限、`max_total_tool_attempts` 整轮全局尝试上限、`tool_retry_backoff_ms` TRANSIENT 退避基数毫秒）SHALL 被序列化器接受，对应 `runner.budget_of` 已消费的 `DEFAULT_BUDGET` 键；三者 SHALL 只接受正整数（`max_total_tool_attempts` 额外接受 `0`，语义为按 `max_tool_calls * 2` 推导），SHALL NOT 接受 `null`。

`assistant_models` SHALL 仅接受对象，键白名单为 `small` / `medium` / `large`（未知键 SHALL 返回 HTTP 400，SHALL NOT 静默剔除——拼错档位名必须被拒绝而非误认为已生效）；每档值为 AIModel 主键或 `null`（`null` = 清空该档）；指向的模型 SHALL 满足 `model_type=LLM`、`is_active=true` 且所属供应商启用；`medium` / `large` 还 SHALL 满足 `capabilities.supports_tools=true`，`small` 允许无工具模型（运行期压缩/摘要以 `supports_tool_calls=False` 消费），否则 SHALL 返回 HTTP 400 带字段级错误。PATCH SHALL 按档合并（未提交档位保持不变，`null` 删除该档，显式 `{}` 清空全部）；PUT SHALL 整体替换。空对象或未配置 SHALL 保持单档回退语义（运行时 `select_model_for_task` 缺档回退 `assistant_model`，行为不变）。

#### Scenario: 读取配方

- **WHEN** 客户端 GET /api/agent-configs/{id}/
- **THEN** `assistant_model` 为嵌套 AIModel 对象
- **AND** 响应中不含 `assistant_model_id`

#### Scenario: 写入不支持工具调用的模型

- **WHEN** PATCH `assistant_model_id` 指向 `capabilities.supports_tools=false` 的模型
- **THEN** 返回 HTTP 400，说明助手模型须支持工具调用

#### Scenario: 预算字段白名单

- **WHEN** PATCH `assistant_budget` 含未知键或非正数值
- **THEN** 返回 HTTP 400

#### Scenario: 协作费用上限可写入

- **WHEN** PATCH `assistant_budget` 为 `{"max_collab_cost": 2.5}`
- **THEN** 保存成功，生效值为 ¥2.50

#### Scenario: 协作费用上限显式不限制

- **WHEN** PATCH `assistant_budget` 为 `{"max_collab_cost": null}`
- **THEN** 保存成功，生效值为不限制

#### Scenario: 迭代次数拒绝 null

- **WHEN** PATCH `assistant_budget` 为 `{"max_iterations": null}`
- **THEN** 返回 HTTP 400

#### Scenario: 韧性重试上限可写入

- **WHEN** PATCH `assistant_budget` 为 `{"max_tool_attempts": 5, "tool_retry_backoff_ms": 500}`
- **THEN** 保存成功并回显，运行时韧性循环按新上限生效

#### Scenario: 全局尝试上限的推导值

- **WHEN** PATCH `assistant_budget` 为 `{"max_total_tool_attempts": 0}`
- **THEN** 保存成功，运行时按 `max_tool_calls * 2` 推导全局上限

#### Scenario: 韧性字段拒绝 null

- **WHEN** PATCH `assistant_budget` 为 `{"max_tool_attempts": null}`
- **THEN** 返回 HTTP 400

#### Scenario: 三档模型配置可写入

- **WHEN** PATCH `assistant_models` 为 `{"small": 1, "medium": 2, "large": 3}`（三个均为支持工具调用的启用 LLM）
- **THEN** 保存成功并原样回显，运行时按复杂度 <0.4 / 0.4-0.7 / >0.7 选档

#### Scenario: 未知档位键被拒绝

- **WHEN** PATCH `assistant_models` 为 `{"mid": 2}`
- **THEN** 返回 HTTP 400，说明仅接受 small/medium/large

#### Scenario: 清空单档

- **WHEN** PATCH `assistant_models` 为 `{"small": null}`
- **THEN** 保存成功，该档回退 `assistant_model` 单档语义

#### Scenario: 档位指向非 LLM 模型被拒绝

- **WHEN** PATCH `assistant_models` 为 `{"small": <某 IMAGE 模型 pk>}`
- **THEN** 返回 HTTP 400，说明档位模型须为 LLM（medium/large 还须支持工具调用）

#### Scenario: small 档允许无工具模型

- **WHEN** PATCH `assistant_models` 为 `{"small": <supports_tools=false 的启用 LLM pk>}`
- **THEN** 保存成功（该档供压缩/摘要以 `supports_tool_calls=False` 消费）

#### Scenario: PATCH 单档 null 不影响其他档

- **WHEN** 现有配置为 `{"small": 1, "medium": 2}`，PATCH 为 `{"small": null}`
- **THEN** 保存为 `{"medium": 2}`，`small` 回退 `assistant_model` 单档语义

#### Scenario: 未配置时读侧回显空对象

- **WHEN** GET 未配置 `assistant_models` 的配方
- **THEN** `assistant_models` 为 `{}`
