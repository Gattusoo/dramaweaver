## MODIFIED Requirements

### Requirement: AIModel CRUD

系统 SHALL 提供 AIModel 的 CRUD API（/api/ai-models/），仅 admin 角色可操作。创建时关联 AIProvider，提供 model_name、display_name、model_type、api_protocol（可选，空表示继承 provider）、capabilities、cost_config。

- `(provider, model_name)` SHALL 唯一；应用层校验与数据库唯一约束同时生效。
- `model_type` SHALL 属于 `LLM / IMAGE / TTS / VIDEO`；该字段是路由能力键，SHALL NOT 仅作为展示字段。
- `api_protocol` 可空；非空时 SHALL 属于系统支持的协议集合且与 `model_type` 的能力族匹配；解析时优先于 `AIProvider.api_protocol`。兼容字段 `adapter_type` SHALL 可写但归一为 `api_protocol`（弃用提示），读取 SHALL 回显两者；两者归一后冲突返回 400 `protocol_conflict`。
- `capabilities.parameters` 若存在 SHALL 满足参数契约结构（见 ADDED「模型参数契约」）；非法结构返回 400。
- 删除模型前 SHALL 检查 `AgentConfig` 的 `llm_model` / `tts_model` / `image_model` / `video_model` / `assistant_model`、四个 `*_failover`、`assistant_failover` 与 `assistant_models` 三档中的引用；存在引用 SHALL 返回 409 `model_in_use`，响应带 `references: [{config_id, config_name, field}]`，SHALL NOT 依赖 `SET_NULL` 静默清空配方。
- 提供 `POST /api/ai-models/bulk/`：请求 `{ids, action}`，`action ∈ enable | disable | delete`；`enable` / `disable` 幂等；`delete` 对每一项复用引用检查，返回 `deleted` 与 `blocked` 清单，任一项被阻止不影响其他项。

#### Scenario: 创建模型

- **WHEN** admin 为 DeepSeek provider 创建 AIModel model_name="deepseek-v3"
- **THEN** AIModel 创建成功，关联到 DeepSeek provider

#### Scenario: 模型名在 provider 内唯一

- **WHEN** admin 在同一 provider 下重复创建 model_name="deepseek-v3"
- **THEN** 返回 400 字段级错误，不创建重复行；数据库唯一约束同时兜底

#### Scenario: 删除被配方引用的模型

- **WHEN** admin 删除一个被 AgentConfig.llm_model 或 llm_failover 引用的模型
- **THEN** 返回 409 `model_in_use`，`data.references` 列出配置与字段；模型仍存在，配方引用不变

#### Scenario: 批量下线未使用的错误导入模型

- **WHEN** admin POST `/api/ai-models/bulk/`，`action=disable`，ids 指向若干错误导入的模型
- **THEN** 这些模型 `is_active=false`，配方引用不受影响；再次执行幂等

#### Scenario: 批量删除含被引用项

- **WHEN** admin 批量删除的 ids 中部分模型被配方引用
- **THEN** 未被引用项被删除；被引用项保留并出现在 `blocked` 清单，返回 409 或逐项结果（HTTP 语义一致），不静默清空引用

## ADDED Requirements

### Requirement: 模型发现与导入的类型契约

模型发现接口 SHALL 返回可选的类型建议，但 SHALL NOT 把无法判断的模型静默标为 LLM。`GET /api/ai-gateway/providers/{id}/models/` 的 `models[]` SHALL 包含 `suggested_model_type`（可空）、`suggested_protocol`（可空，须与建议类型同能力族）、`model_type_source`（`upstream_metadata` / `name_heuristic` / `unknown`）与 `confidence`（`high` / `low` / `none`）；`existing` SHALL 包含已导入模型的 `{model_name, model_type, api_protocol, is_active}`。

导入接口 SHALL 接受显式选择 `models: [{model_name, model_type, api_protocol?}]`；每项 `model_type` SHALL 属于 `LLM / IMAGE / TTS / VIDEO`，可选 `api_protocol` SHALL 属于支持协议且与类型同能力族，缺省继承 `provider.api_protocol`。未提供 `models` 也未提供兼容字段 `model_names` 时 SHALL 返回 400 `selection_required`，SHALL NOT 默认导入全部模型。仅提供 `model_names` 时，系统 SHALL 按 provider 的默认类型导入，并在响应 `warnings` 中标注 `legacy_default_type`。已存在的 `(provider, model_name)` SHALL 跳过；请求类型或协议与既有不同时 SHALL 在 `conflicts` 中报告，SHALL NOT 静默改类型/协议。`imported` / `skipped` / `failed` / `conflicts` 计数 SHALL 与数据库实际变化一致。

#### Scenario: 混合模态发现不误标

- **WHEN** 聚合供应商 `/models` 同时返回文本、图像、视频模型，且上游未提供模态元数据
- **THEN** 文本模型可给出 `suggested_model_type=LLM`（启发式/上游元数据），图像/视频模型给出对应建议；无法判断的模型保持 `suggested_model_type=null`、`confidence=none`，不填 LLM

#### Scenario: 显式选择导入

- **WHEN** 客户端提交 `models=[{model_name:"agnes-2.5-flash",model_type:"LLM",api_protocol:"openai_chat"},{model_name:"agnes-image-2.1-flash",model_type:"IMAGE",api_protocol:"openai_images"}]`
- **THEN** 只创建这两条 AIModel，类型/协议分别为 LLM+openai_chat / IMAGE+openai_images；其他发现结果不落库

#### Scenario: 同 provider 混合协议导入

- **WHEN** 一个聚合 provider 下导入 LLM（openai_chat）、TTS（openai_audio_speech）、IMAGE（openai_images）三条模型
- **THEN** 三条均保存成功，各模型记录自己的 api_protocol；协议与类型不匹配的项返回 400，不落库

#### Scenario: 缺少选择被拒

- **WHEN** 客户端 POST import 既不带 `models` 也不带 `model_names`
- **THEN** 返回 400 `selection_required`，不创建任何 AIModel

#### Scenario: 旧 model_names 兼容

- **WHEN** 客户端只提交 `model_names=["agnes-2.5-flash"]`
- **THEN** 按 provider 默认类型导入，响应 `warnings` 含 `legacy_default_type`

#### Scenario: 类型/协议冲突不静默覆盖

- **WHEN** 已存在 `agnes-image-2.1-flash` 为 IMAGE+openai_images，客户端再次以 LLM+openai_chat 导入同名模型
- **THEN** 该模型进入 `conflicts`，已有行类型与协议不变

#### Scenario: 已导入模型标记

- **WHEN** 客户端 GET 供应商模型发现
- **THEN** `existing` 返回已导入模型的 `model_name / model_type / api_protocol / is_active`，供前端按模态/协议分组

### Requirement: 协议优先的供应商与模型配置

系统 SHALL 区分**协议**（线协议）与**厂商**（provider 连接）：适配器 SHALL 按协议注册，SHALL NOT 为每个 OpenAI 兼容厂商新增适配器类或厂商别名。支持的协议 SHALL 至少包含 `openai_chat`、`openai_responses`、`anthropic_messages`、`gemini_generate`、`openai_images`、`openai_audio_speech`、`openai_videos`，以及线协议不同的 `comfyui_workflow`、`bfl_async`、`azure_speech`、`cosyvoice_http`、`edge_speech`、`minimax_t2a`、`kling_async`、`hailuo_async`；`custom_openai` SHALL 作为可配置路径的 OpenAI 兼容兜底协议。

`AIProvider.api_protocol` SHALL 表示默认协议；`AIModel.api_protocol` SHALL 可覆盖。协议解析顺序 SHALL 为 `model.api_protocol` → `provider.api_protocol` → 兼容 `adapter_type` 别名 → 按请求能力默认。协议 SHALL 与请求能力族匹配（LLM/IMAGE/TTS/VIDEO），不匹配 SHALL 返回/抛出 `protocol_capability_mismatch`，SHALL NOT 发起调用。`adapter_type` 的既有厂商值 SHALL 继续可读可写并归一为协议（旧客户端不破坏），SHALL NOT 要求数据迁移；新增 OpenAI 兼容厂商 SHALL 只需创建 provider 与 AIModel，不得新增厂商专属别名。

`AIProvider.protocol_config`（JSON，可空）SHALL 仅用于 `custom_openai` 的路径覆盖，允许键 `models_path/chat_path/images_path/audio_path/videos_path`；值 SHALL 为 `/` 开头的相对路径且不得包含 `://`、`..` 或查询串；不得覆盖 host/scheme。未配置时使用协议默认路径。系统 SHALL NOT 支持任意 wire-format 脚本或请求体映射。

#### Scenario: 同一协议服务多个厂商

- **WHEN** DeepSeek、Qwen、OpenRouter 三个 provider 均配置 `api_protocol="openai_chat"`
- **THEN** 它们共用 `openai_chat` 协议实现；新增同类厂商不新增适配器代码，仅新增 provider/model 数据

#### Scenario: 聚合供应商按模型覆盖协议

- **WHEN** 一个 provider 的 `api_protocol="openai_chat"`，其下 IMAGE 模型 `api_protocol="openai_images"`、TTS 模型 `api_protocol="openai_audio_speech"`、VIDEO 模型 `api_protocol="openai_videos"`
- **THEN** 各模型调用使用自己的协议；未覆盖的 LLM 模型继承 provider 默认

#### Scenario: 旧 adapter_type 自动归一

- **WHEN** 存量 provider `adapter_type="deepseek"`、`api_protocol` 为空，调用 LLM
- **THEN** 解析为 `openai_chat`，调用行为与现状一致；读取仍回显原 `adapter_type`

#### Scenario: 旧 custom_openai 别名

- **WHEN** 存量 provider `adapter_type="custom_openai"`、`api_protocol` 为空、`protocol_config` 为空
- **THEN** 解析为 `custom_openai` 协议，LLM 仍调用 `/chat/completions`，与改造前一致；显式提交 `api_protocol="custom_openai"` 不触发 `protocol_conflict`

#### Scenario: 旧 gemini 别名

- **WHEN** 存量 provider `adapter_type="gemini"`、`api_protocol` 为空
- **THEN** 解析为 `openai_chat`（既有的 Gemini OpenAI 兼容端点），不自动切到 `gemini_generate`；原生 Gemini 需显式配置 `api_protocol="gemini_generate"`

#### Scenario: 协议与能力不匹配

- **WHEN** 某 IMAGE 模型配置 `api_protocol="openai_chat"` 并触发图像生成
- **THEN** 返回/抛出 `protocol_capability_mismatch`，不发起上游调用、不产生 CostRecord

#### Scenario: 协议冲突

- **WHEN** 写请求同时提交 `api_protocol="openai_responses"` 与 `adapter_type="deepseek"`（归一为 `openai_chat`）
- **THEN** 返回 400 `protocol_conflict`，不写入

#### Scenario: 适配器目录按协议展示

- **WHEN** 客户端 GET 适配器/协议目录端点
- **THEN** 返回按能力族分组的协议列表（协议标识 + 展示名）；厂商名不再作为可选项

### Requirement: 模型参数契约（capabilities.parameters）

系统 SHALL 在 `AIModel.capabilities` 中支持可选的 `parameters` 子对象，作为该模型可接受的调用参数契约。结构 SHALL 为：

```json
{
  "schema_version": 1,
  "source": "upstream | static | manual",
  "strict": true,
  "fetched_at": "ISO-8601",
  "input_modalities": ["text", "image"],
  "output_modalities": ["text", "speech"],
  "limits": {"context_window": 128000, "max_output_tokens": 16384},
  "fields": {
    "<param>": {"type": "enum | integer | number | boolean | string | any", "values": [], "min": 0, "max": 0, "default": null, "required": false}
  }
}
```

`fields` 的键 SHALL 使用 Gateway 规范名（TTS 声线为 `voice_id`、格式为 `response_format`；IMAGE 为 `size/aspect_ratio/n/quality/style/seed`；VIDEO 为 `duration/aspect_ratio/mode/prompt/last_frame_image`；LLM 为 `temperature/max_tokens/top_p/response_format/tools` 等），协议适配器 SHALL 负责映射到各自线名。

发现接口 SHALL 按协议从上游显式元数据映射：`openai_chat`/`openai_responses` 的 `supported_parameters`、`architecture.input_modalities/output_modalities`、`context_length`、`top_provider.max_completion_tokens`；`openai_audio_speech` 的 OpenRouter `/audio/speech/models` 中 `output_modalities[].supported_parameters`（`voice` → `voice_id`）。上游缺失字段 SHALL NOT 猜测；无法解析时 `parameters` 缺席。静态目录 SHALL 仅为官方文档可核实的模型声明参数，未知/自定义模型保持缺席。

`strict=true` SHALL 表示契约为权威：运行时仅下发 `fields` 声明的可协商参数；`strict=false` 或 `parameters` 缺席 SHALL 保持既有调用行为。导入模型 SHALL 保留发现结果中的 `capabilities.parameters`，已存在模型 SHALL NOT 被覆盖。管理员 PATCH `capabilities` SHALL 可写入 `source=manual` 的契约；`parameters` 非对象、`schema_version≠1`、`fields` 非对象或字段描述非法时 SHALL 返回 400。

#### Scenario: OpenRouter LLM 参数映射

- **WHEN** 发现结果包含 `supported_parameters=["temperature","tools","response_format"]`、`context_length=128000`、`architecture.input_modalities=["text","image"]`
- **THEN** 模型 `capabilities.parameters.fields` 含对应字段（类型 `any`）、`limits.context_window=128000`；`supports_tools=true`、`supports_vision=true`

#### Scenario: OpenRouter TTS 参数映射

- **WHEN** 发现 HeyGen `heygen-voice-1-turbo`，其 `output_modalities[].supported_parameters` 声明 24 个 voice 值与 `response_format=["pcm"]`
- **THEN** 导入后 `parameters.fields.voice_id.values` 为这 24 个值（上游 `voice` 映射为 `voice_id`）、`response_format.values=["pcm"]`，不含未声明的 `speed`

#### Scenario: 上游缺参数不猜测

- **WHEN** 上游 `/models` 只返回模型 id，无 `supported_parameters`/architecture
- **THEN** 发现结果不写 `parameters`，`capabilities` 不凭空生成参数；调用沿用旧行为

#### Scenario: 导入保留契约

- **WHEN** 客户端显式导入一个带 `capabilities.parameters` 的 TTS 模型
- **THEN** AIModel.capabilities 保留该契约；再次导入同名模型跳过且不覆盖已有契约

#### Scenario: 非法手工契约被拒

- **WHEN** admin PATCH `capabilities={"parameters":{"schema_version":2,"fields":[]}}`
- **THEN** 返回 400 字段级错误，不写入

### Requirement: 协议探测与可用模型推荐

系统 SHALL 提供协议探测端点，使用户在填入 `base_url`（+ 凭证）后检测四种 LLM 线协议与可用模型，SHALL NOT 要求用户先猜 `adapter_type`。探测范围 SHALL 固定为 `openai_chat` / `openai_responses` / `anthropic_messages` / `gemini_generate`；SHALL NOT 探测 IMAGE/TTS/VIDEO 专用端点（这些按显式协议配置，并由既有模型发现接口拉取目录）：

- `POST /api/ai-gateway/providers/{id}/probe/`：已保存 provider；admin。
- `POST /api/ai-gateway/providers/probe/`：未保存，body `{base_url, api_key, visibility}`；仅 admin；key SHALL 只用于本次探测，SHALL NOT 入库、回显或写入日志。
- 请求可选 `{deep: bool}`；默认 `deep=false`。

探测 SHALL 检查：`POST /chat/completions`（openai_chat，body `{}`）、`POST /responses`（openai_responses，body `{}`）、`POST /v1/messages`（anthropic_messages，body `{}` + `anthropic-version`）、`GET /v1beta/models`（gemini_generate，带 `x-goog-api-key`；200 且含 `models[]` 即 compatible），以及目录 `GET /models`、`GET /v1/models`。POST 默认 SHALL 发送 `{}` 或最小非法请求，仅以协议特征性 400/422 校验错误判定 `compatible`；POST 返回 HTTP 200 表示空请求被接受（无法证明协议且可能已有副作用），SHALL 标为 `unsupported` 并提示 `deep=true` 确认；目录 GET 的 200 且含预期 `data[]`/`models[]` SHALL 作为有效证据。SHALL NOT 发送有效生成请求、SHALL NOT 产生计费。

`deep=true` SHALL 仅对上述四种 LLM 协议生效，用该协议对应目录中的首个模型发 1-token 最小请求（OpenAI/Anthropic 用 `max_tokens=1`，Gemini 用 `generationConfig.maxOutputTokens=1`）验证可用性；成功才标 `usable=true`。目录为空或无法确定测试模型时 SHALL 返回 `deep_unavailable`，SHALL NOT 猜测模型名。IMAGE/TTS/VIDEO 不参与深度探测。

每项结果 SHALL 包含 `family`、`protocol`、`endpoint`、`status`（`compatible` / `auth_required` / `not_found` / `unsupported` / `error`）、`http_status` 与分类 `evidence`；SHALL NOT 回显上游响应体。响应 SHALL 包含可用模型列表（按 `model_name` 合并去重）及每项 `suggested_model_type` / `suggested_protocol` / `model_type_source` / `confidence`，以及 `recommendation`（如 `openai_chat+gemini_generate` / `custom_openai` / `manual`）。

探测 SHALL 只读：SHALL NOT 改写 provider 的 `api_protocol`/`protocol_config`、SHALL NOT 创建 AIModel、SHALL NOT 覆盖已有配置。四种协议均不匹配时，系统 SHALL 返回 `custom_openai` 或 `manual` 建议，允许用户手动选择协议/填模型；SHALL NOT 自动创建。

探测请求 SHALL 走 `safe_request`（SSRF/重定向/DNS rebinding 防护），单项超时 ≤8s、浅探测总请求数 ≤6（3 个协议 POST + 3 个目录 GET），`deep=true` 额外最多 4 次（每种 LLM 协议 1 次）；错误 SHALL 分类脱敏，不记录 key 或响应体。

#### Scenario: 混合端点探测

- **WHEN** 假端点实现 `/models`、`/chat/completions`、`/v1beta/models`，未实现 `/responses`
- **THEN** openai_chat 与 gemini_generate 为 `compatible`（前者 400 校验错误、后者 200 模型目录）、openai_responses 为 `not_found`；模型列表含对应模型与建议协议；未发送有效生成请求、无计费

#### Scenario: Gemini 原生协议探测

- **WHEN** 假端点 `GET /v1beta/models` 返回 `models[]`，每项含 `name`/`inputTokenLimit`/`outputTokenLimit`
- **THEN** gemini_generate 为 `compatible`；模型建议为 LLM + `gemini_generate`，`limits` 取自 `inputTokenLimit`/`outputTokenLimit`；不发送 generateContent 请求

#### Scenario: 认证失败分类

- **WHEN** 端点对所有探测返回 401
- **THEN** 各协议状态为 `auth_required`，不标 `compatible`；不泄露响应体

#### Scenario: 未保存探测不持久化

- **WHEN** admin 调用未保存探测并传入 api_key
- **THEN** 探测完成返回结果；数据库无新 provider、无模型；响应/日志不含 key

#### Scenario: 全不匹配回退

- **WHEN** 四种协议端点均返回 404，但 `/models` 返回 OpenAI 形状的模型列表
- **THEN** `recommendation="custom_openai"`；不自动创建 provider/model，等待用户显式选择/导入

#### Scenario: 探测只读

- **WHEN** 对已有 provider 执行探测
- **THEN** provider.api_protocol/protocol_config、AIModel 均不变；仅返回探测结果

#### Scenario: 深度探测目录为空

- **WHEN** `deep=true` 且所有目录均未返回可用于该协议的模型
- **THEN** 对应协议返回 `deep_unavailable`；不猜测模型名、不发送生成请求、不产生计费
