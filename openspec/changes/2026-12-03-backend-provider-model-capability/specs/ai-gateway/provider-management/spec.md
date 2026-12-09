## MODIFIED Requirements

### Requirement: AIModel CRUD

系统 SHALL 提供 AIModel 的 CRUD API（/api/ai-models/），仅 admin 角色可操作。创建时关联 AIProvider，提供 model_name、display_name、model_type、api_protocol（可选，空表示继承 provider）、capabilities、cost_config。

- `(provider, model_name)` SHALL 唯一；应用层校验与数据库唯一约束同时生效。
- `model_type` SHALL 属于 `LLM / IMAGE / TTS / VIDEO`；该字段是路由能力键，SHALL NOT 仅作为展示字段。
- `api_protocol` 可空；非空时 SHALL 属于系统支持的协议集合且与 `model_type` 的能力族匹配；解析时优先于 `AIProvider.api_protocol`。兼容字段 `adapter_type` SHALL 可写但归一为 `api_protocol`（弃用提示），读取 SHALL 回显两者；两者归一后冲突返回 400 `protocol_conflict`。
- `capabilities.parameters` 若存在 SHALL 满足参数契约结构（见 ADDED「模型参数契约」）；非法结构返回 400。
- 删除模型前 SHALL 检查 `AgentConfig` 的 `llm_model` / `tts_model` / `image_model` / `video_model` / `assistant_model`、四个 `*_failover`、`assistant_failover` 与 `assistant_models` 三档中的引用；存在引用 SHALL 返回 409 `model_in_use`，响应信封顶层带 `references: [{config_id, config_name, field}]`（`data` 为 null），SHALL NOT 依赖 `SET_NULL` 静默清空配方。
- 提供 `POST /api/ai-models/bulk/`：请求 `{ids, action}`，`action ∈ enable | disable | delete`；`enable` / `disable` 幂等；`delete` 对每一项复用引用检查，返回 `deleted` 与 `blocked` 清单，任一项被阻止不影响其他项。

#### Scenario: 创建模型

- **WHEN** admin 为 DeepSeek provider 创建 AIModel model_name="deepseek-v3"
- **THEN** AIModel 创建成功，关联到 DeepSeek provider

#### Scenario: 模型名在 provider 内唯一

- **WHEN** admin 在同一 provider 下重复创建 model_name="deepseek-v3"
- **THEN** 返回 400 字段级错误，不创建重复行；数据库唯一约束同时兜底

#### Scenario: 删除被配方引用的模型

- **WHEN** admin 删除一个被 AgentConfig.llm_model 或 llm_failover 引用的模型
- **THEN** 返回 409 `model_in_use`，响应信封顶层 `references` 列出配置与字段（`data` 为 null）；模型仍存在，配方引用不变

#### Scenario: 批量下线未使用的错误导入模型

- **WHEN** admin POST `/api/ai-models/bulk/`，`action=disable`，ids 指向若干错误导入的模型
- **THEN** 这些模型 `is_active=false`，配方引用不受影响；再次执行幂等

#### Scenario: 批量删除含被引用项

- **WHEN** admin 批量删除的 ids 中部分模型被配方引用
- **THEN** 未被引用项被删除；被引用项保留并出现在 `blocked` 清单，返回 409 或逐项结果（HTTP 语义一致），不静默清空引用

## ADDED Requirements

### Requirement: 错误契约通道（本变更统一约定）

本变更引入的具名错误标识 SHALL 统一经两条既有通道传递，SHALL NOT 发明第三种错误信封：

1. **HTTP 400/409 错误体**：沿用既有 `{"detail": "..."}` 形状，detail 字符串以标识为前缀（如 `selection_required: ...`、`no_credential: ...`、`invalid_deep_model: ...`、`invalid_probe_target: ...`、`protocol_conflict: ...`、`invalid_model_name: ...`）；`model_in_use`（409）在**响应信封顶层** `references` 携带引用清单（`data` 为 null；沿用删除保护既有约定）。文档中写"返回 400 X"均指该通道，不新增 `code` 字段。
2. **运行时网关错误**：`protocol_capability_mismatch` 与 `no_model_for_capability` 一样 SHALL 作为 `AIGatewayError` 消息前缀抛出，由既有任务失败处理链落 `TaskRecord.error_message`；文档中写"抛出 X"指该通道。凡同一标识同时用于写入端点（导入/保存）与运行时，写入端点走通道 1（400），运行时走通道 2（任务失败）——"返回/抛出"并列即此含义，前端在 HTTP 层只见 400 detail。

`legacy_default_type` 为导入响应 `warnings` 数组成员，非错误。

#### Scenario: 写入端点错误形状

- **WHEN** 客户端 POST import 未提供 `models` 与 `model_names`
- **THEN** 响应为 HTTP 400，body 为 `{"detail": "selection_required: ..."}`（标识为 detail 前缀）；响应不含新增的 `code` 字段

#### Scenario: 运行时协议不匹配形状

- **WHEN** 运行期某 IMAGE 模型被配置为 `anthropic_messages`（仅 LLM 家族）并触发图像生成
- **THEN** 抛出 `AIGatewayError`，`str(e)` 以 `protocol_capability_mismatch:` 开头；该错误经既有任务失败链落 `TaskRecord.error_message`，前端在 HTTP 层看到的仍是任务失败契约，不出现第三种错误信封

## ADDED Requirements

### Requirement: 模型发现与导入的类型契约

模型发现接口 SHALL 返回可选的类型建议，但 SHALL NOT 把无法判断的模型静默标为 LLM。`GET /api/ai-gateway/providers/{id}/models/` 的 `models[]` SHALL 包含 `suggested_model_type`（可空）、`suggested_protocol`（可空，须为五类协议家族中支持该类型的实现；`openai_compat` 覆盖四类能力）、`model_type_source`（`upstream_metadata` / `name_heuristic` / `unknown`）与 `confidence`（`high` / `low` / `none`）；`existing` SHALL 保持字符串数组（向后兼容），`existing_models` SHALL 包含已导入模型的 `{model_name, model_type, api_protocol, is_active}`，`api_protocol` 读侧 SHALL 回显归一后的五类实现键。

导入接口 SHALL 接受显式选择 `models: [{model_name, model_type, api_protocol?}]`；每项 `model_type` SHALL 属于 `LLM / IMAGE / TTS / VIDEO`，可选 `api_protocol` SHALL 属于五类协议中支持该类型的实现（旧按能力协议名按别名归一为 `openai_compat`，读回不保留旧值），缺省继承 `provider.api_protocol`；若解析后的协议将 `model_name` 拼入 URL path（如 `gemini_generate`），`model_name` SHALL 通过共用的路径安全校验（`^[A-Za-z0-9._-]+$`、长度 ≤128、非 `.`/`..`），否则 SHALL 返回 400 `invalid_model_name` 且不落库。未提供 `models` 也未提供兼容字段 `model_names` 时 SHALL 返回 400 `selection_required`，SHALL NOT 默认导入全部模型。仅提供 `model_names` 时，系统 SHALL 按 provider 的默认类型导入，并在响应 `warnings` 中标注 `legacy_default_type`。已存在的 `(provider, model_name)` SHALL 跳过；请求类型或协议与既有不同时 SHALL 在 `conflicts` 中报告，SHALL NOT 静默改类型/协议。`imported` / `skipped` / `failed` / `conflicts` 计数 SHALL 与数据库实际变化一致。

#### Scenario: 混合模态发现不误标

- **WHEN** 聚合供应商 `/models` 同时返回文本、图像、视频模型，且上游未提供模态元数据
- **THEN** 文本模型可给出 `suggested_model_type=LLM`（启发式/上游元数据），图像/视频模型给出对应建议；无法判断的模型保持 `suggested_model_type=null`、`confidence=none`，不填 LLM

#### Scenario: 显式选择导入

- **WHEN** 客户端提交 `models=[{model_name:"agnes-2.5-flash",model_type:"LLM",api_protocol:"openai_compat"},{model_name:"agnes-image-2.1-flash",model_type:"IMAGE",api_protocol:"openai_compat"}]`
- **THEN** 只创建这两条 AIModel，类型分别为 LLM / IMAGE，协议均落为 `openai_compat`；其他发现结果不落库
- **AND** 提交旧按能力别名（`openai_chat` / `openai_images`）SHALL 同样归一为 `openai_compat`，读回不保留旧值

#### Scenario: 同 provider 混合模态导入

- **WHEN** 一个聚合 provider 下导入 LLM、IMAGE、TTS 三条模型，均 `api_protocol="openai_compat"`
- **THEN** 三条均保存成功并共享 `openai_compat` 家族；混合模态模型无需逐条指定协议
- **AND** 某模型若改用 `edge_speech` 等 `custom` 实现，则显式写入该实现；协议与类型不匹配的项（如 TTS 配 `anthropic_messages`）返回 400，不落库

#### Scenario: 路径插值协议的非法模型名

- **WHEN** 客户端以 `api_protocol="gemini_generate"` 导入 `model_name="../admin"`（或含 `?`/`%`/`\`/空白）
- **THEN** 返回 400 `invalid_model_name`，不创建/更新模型，不发起上游请求

#### Scenario: 缺少选择被拒

- **WHEN** 客户端 POST import 既不带 `models` 也不带 `model_names`
- **THEN** 返回 400 `selection_required`，不创建任何 AIModel

#### Scenario: 旧 model_names 兼容

- **WHEN** 客户端只提交 `model_names=["agnes-2.5-flash"]`
- **THEN** 按 provider 默认类型导入，响应 `warnings` 含 `legacy_default_type`

#### Scenario: 类型/协议冲突不静默覆盖

- **WHEN** 已存在 `agnes-image-2.1-flash` 为 IMAGE+openai_compat，客户端再次以 LLM+openai_compat 导入同名模型
- **THEN** 该模型进入 `conflicts`，已有行类型与协议不变

#### Scenario: 已导入模型标记

- **WHEN** 客户端 GET 供应商模型发现
- **THEN** `existing_models` 返回已导入模型的 `model_name / model_type / api_protocol / is_active`，供前端按模态/协议分组；`existing` 仍为字符串数组，旧客户端不受影响

### Requirement: 协议优先的供应商与模型配置

系统 SHALL 区分**协议家族**（API 线格式）与**厂商**（provider 连接）：适配器 SHALL 按「协议家族 × `model_type`」注册与分派，SHALL NOT 为每个 OpenAI 兼容厂商新增适配器类或厂商别名。支持的五类协议家族 SHALL 为 `openai_compat`（服务 LLM / IMAGE / TTS / VIDEO 四类能力，路径可经 `protocol_config` 覆盖）、`openai_responses`、`anthropic_messages`、`gemini_generate`（三者仅 LLM）与 `custom`（厂商专有单能力实现，如 `comfyui_workflow` / `bfl_async` / `azure_speech` / `cosyvoice_http` / `edge_speech` / `minimax_t2a` / `kling_async` / `hailuo_async`）。旧按能力协议名（`openai_chat` / `openai_images` / `openai_audio_speech` / `openai_videos` / `custom_openai`）SHALL 仅作写入别名归一为 `openai_compat`；`custom` 是家族分组键，SHALL NOT 作为可写 `api_protocol` 值。

`AIProvider.api_protocol` SHALL 表示默认协议；`AIModel.api_protocol` SHALL 可覆盖。协议解析顺序 SHALL 为 `model.api_protocol` → `provider.api_protocol` → 兼容 `adapter_type` 别名 → 按请求能力默认。协议 SHALL 支持请求能力（家族 `types` 含该 `model_type`），不匹配时：写入端点 SHALL 返回 400（detail 前缀 `protocol_capability_mismatch:`），运行时 SHALL 抛 `AIGatewayError`（消息前缀同），SHALL NOT 发起调用（错误通道见「错误契约通道」）。`adapter_type` 的既有厂商值 SHALL 继续可读可写并归一为五类协议（旧客户端不破坏），SHALL NOT 要求数据迁移；新增 OpenAI 兼容厂商 SHALL 只需创建 provider 与 AIModel，不得新增厂商专属别名。

`AIProvider.protocol_config`（JSON，可空）SHALL 仅用于 `openai_compat` 的路径覆盖，允许键 `models_path/chat_path/images_path/audio_path/videos_path`；值 SHALL 为 `/` 开头的相对路径，校验前 SHALL 先 `unquote` 并归一化，不得包含 `://`、字面或百分号编码的 `..`、`?`、`#`、`\`；拼接后的 path SHALL 仍以配置路径开头；不得覆盖 host/scheme。未配置时使用协议默认路径；切换生效协议时未显式清空存量 `protocol_config` SHALL 返回 400。系统 SHALL NOT 支持任意 wire-format 脚本或请求体映射。

#### Scenario: 同一协议服务多个厂商

- **WHEN** DeepSeek、Qwen、OpenRouter 三个 provider 均配置 `api_protocol="openai_compat"`
- **THEN** 它们共用 `openai_compat` 协议实现；新增同类厂商不新增适配器代码，仅新增 provider/model 数据

#### Scenario: 聚合供应商混合模态无需逐模型协议

- **WHEN** 一个 provider 的 `api_protocol="openai_compat"`，其下同时有 LLM / IMAGE / TTS / VIDEO 模型
- **THEN** 四类模型默认继承 `openai_compat`，按 `model_type` 分派到不同端点，无需逐模型指定协议
- **AND** 某模型若改用 `edge_speech` 等 `custom` 实现，则显式覆盖 `AIModel.api_protocol`，未覆盖的模型继续继承 provider 默认

#### Scenario: 旧 adapter_type 自动归一

- **WHEN** 存量 provider `adapter_type="deepseek"`、`api_protocol` 为空，调用 LLM
- **THEN** 解析为 `openai_compat`，调用行为与现状一致；读取仍回显原 `adapter_type`

#### Scenario: 旧 custom_openai 别名

- **WHEN** 存量 provider `adapter_type="custom_openai"`、`api_protocol` 为空、`protocol_config` 为空
- **THEN** 解析为 `openai_compat`，LLM 仍调用 `/chat/completions`，与改造前一致；显式提交 `api_protocol="custom_openai"` 归一为 `openai_compat`，不触发 `protocol_conflict`

#### Scenario: 旧 gemini 别名

- **WHEN** 存量 provider `adapter_type="gemini"`、`api_protocol` 为空
- **THEN** 解析为 `openai_compat`（既有的 Gemini OpenAI 兼容端点），不自动切到 `gemini_generate`；原生 Gemini 需显式配置 `api_protocol="gemini_generate"`

#### Scenario: 协议与能力不匹配

- **WHEN** 某 IMAGE 模型配置 `api_protocol="anthropic_messages"`（仅 LLM 家族）并触发图像生成
- **THEN** 写入端点返回 400（detail 前缀 `protocol_capability_mismatch:`），运行时抛 `AIGatewayError`（消息前缀同）；不发起上游调用、不产生 CostRecord

#### Scenario: 协议冲突

- **WHEN** 写请求同时提交 `api_protocol="openai_responses"` 与 `adapter_type="deepseek"`（归一为 `openai_compat`）
- **THEN** 返回 400 `protocol_conflict`，不写入

#### Scenario: 适配器目录按协议家族展示

- **WHEN** 客户端 GET 适配器/协议目录端点
- **THEN** 返回五类 `families`（含支持能力 `types` 与实现列表 `protocols`）；旧 `protocols` 分组保留且值归一为五类实现键；厂商名不再作为可选项

#### Scenario: 协议家族分组键不可写

- **WHEN** POST/PATCH provider 或 model 携带 `api_protocol="custom"`（或兼容字段 `adapter_type="custom"`）
- **THEN** 返回 400，`detail` 前缀 `unknown_protocol`，提示从 `custom` 家族的具体实现（`comfyui_workflow` / `edge_speech` / `kling_async` 等）中选择；不落库，不静默归一为 `openai_compat`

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

发现接口 SHALL 按协议家族从上游显式元数据映射：`openai_compat`（LLM 能力）/`openai_responses` 的 `supported_parameters`、`architecture.input_modalities/output_modalities`、`context_length`、`top_provider.max_completion_tokens`；`openai_compat`（TTS 能力；OpenRouter 主机）的 `/audio/speech/models` 中 `output_modalities[].supported_parameters`（`voice` → `voice_id`）。上游缺失字段 SHALL NOT 猜测；无法解析时 `parameters` 缺席。静态目录 SHALL 仅为官方文档可核实的模型声明参数，未知/自定义模型保持缺席。

`schema_version=1` 的 `parameters` 中 `strict` SHALL 为**必填布尔**，缺失或非布尔 SHALL 返回 400（严格性显式，不提供隐式默认）。`strict=true` SHALL 表示契约为权威：运行时仅下发 `fields` 声明的可协商参数；`strict=false` 或 `parameters` 缺席 SHALL 保持既有调用行为。导入模型 SHALL 保留发现结果中的 `capabilities.parameters`，已存在模型 SHALL NOT 被覆盖。管理员写入 `capabilities` SHALL 可写入 `source=manual` 的契约；落库的 `source` SHALL 属于 `upstream/static/manual`，管理员写入（POST/PATCH）时服务端 SHALL 归一为 `manual`（提交值不参与存储，缺失也写 `manual`），发现/导入由系统按来源写入，客户端 SHALL NOT 伪造系统来源；`parameters` 非对象、`schema_version≠1`、`strict` 缺失或非布尔、`fields` 非对象或字段描述非法时 SHALL 返回 400。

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

#### Scenario: 缺少 strict 的契约被拒

- **WHEN** admin PATCH `parameters={"schema_version":1,"fields":{"speed":{"type":"number"}}}`，未提供 `strict`
- **THEN** 返回 400；不隐式采用 `strict=true` 或 `false`；该模型运行时仍按无契约处理

#### Scenario: 手工契约 source 归一

- **WHEN** admin 通过 POST/PATCH 写入合法参数契约并提交 `source="upstream"`，或省略 `source`
- **THEN** 落库与读回均为 `source="manual"`；客户端不能伪造 `upstream/static` 来源

### Requirement: 协议探测与可用模型推荐

系统 SHALL 提供协议探测端点，使用户在填入 `base_url`（+ 凭证）后检测四种 LLM 线格式与可用模型，SHALL NOT 要求用户先猜 `adapter_type`。探测范围 SHALL 固定为四种 LLM 线格式：OpenAI 兼容（`probes[].protocol` 保留诊断标签 `openai_chat`）、`openai_responses`、`anthropic_messages`、`gemini_generate`；`recommendation` / `recommendation_limited` SHALL 归一为五类协议家族标识（OpenAI 兼容 → `openai_compat`）。SHALL NOT 探测 IMAGE/TTS/VIDEO 专用端点（这些按显式协议配置，并由既有模型发现接口拉取目录）：

- `POST /api/ai-gateway/providers/{id}/probe/`：已保存 provider；admin；使用库内 `base_url` 与平台 Key，忽略请求体 `base_url`。custom 属主凭证解析另立 change；取不到平台 Key 时 SHALL 返回 400 `no_credential`，SHALL NOT 发起无凭证探测。
- `POST /api/ai-gateway/providers/probe/`：未保存，body `{base_url, api_key, visibility}`；仅 admin；key SHALL 只用于本次探测，SHALL NOT 入库、回显或写入日志。未保存探测 SHALL 使用临时目标且 SHALL NOT 享受 `SAFE_FETCH_ALLOWED_HOSTS` 白名单豁免——实现接缝 SHALL 为 `safe_request`/`safe_stream` 新增 `allow_whitelist: bool = True` 参数（白名单判定变为 `allow_whitelist and _provider_whitelisted(provider)`），未保存探测传 `allow_whitelist=False`；SHALL NOT 通过构造带 base_url 的临时 provider 对象静默获得豁免。`base_url` 为空/非法 URL 或 `visibility` 非 `platform/custom` 时 SHALL 返回 400 `invalid_probe_target`；`visibility` 只影响建议/预填语义，不影响 SSRF 与权限判定。
- 请求可选 `{deep: bool, deep_model?: str}`；`deep` 默认 `false`；`deep_model` 必须是非空字符串、长度 ≤128 且匹配 `^[A-Za-z0-9._-]+$`（且不等于 `.`/`..`；类型/空值/非法字符 SHALL 返回 400 `invalid_deep_model`），提供时直接作为深探测模型，SHALL NOT 要求命中目录。未保存探测响应 SHALL 回显请求 `visibility`，已保存探测 SHALL 回显 `provider.visibility`（均仅前端预填/展示语义）。

探测请求 SHALL 通过 `join_api_url(base, protocol, path)` 归一 URL，且该 helper SHALL 被适配器、发现与探测共用（含 Claude 适配器），SHALL NOT 各自字符串拼接：OpenAI 兼容（诊断标签 `openai_chat`）/ `openai_responses` 按既有约定视为 base 含版本段（如 `/v1`），不自动补；`anthropic_messages` 剥离 base 末尾 `/v1` 后拼 `/v1/...`；`gemini_generate` 去重 `/v1beta`。已保存 provider 使用同一归一，避免探测通过而运行失败。

探测 SHALL 检查：`POST /chat/completions`（诊断标签 `openai_chat`，body `{}` + `Authorization: Bearer`）、`POST /responses`（openai_responses，body `{}` + `Authorization: Bearer`）、`POST /v1/messages`（anthropic_messages，body `{}` + `x-api-key` + `anthropic-version`）、`GET /v1beta/models`（gemini_generate，带 `x-goog-api-key`；200 且含 `models[]` 即 compatible），以及目录 `GET /models`（OpenAI 兼容，带 `Authorization: Bearer`）与 `GET /v1/models`（带 `x-api-key` + `anthropic-version`；仅作 Anthropic 目录，不复用为 OpenAI 证据）。`anthropic_messages` 的 compatible SHALL 仅由 POST `/v1/messages` 的 Anthropic 特征性错误证明；`GET /v1/models` 仅作模型目录，SHALL NOT 单独作为 Anthropic 证据（OpenAI 兼容网关同样提供该目录）。POST 默认 SHALL 发送 `{}` 或最小非法请求，仅以协议特征性 400/422 校验错误判定 `compatible`；POST 返回 HTTP 200 表示空请求被接受（无法证明协议且可能已有副作用），SHALL 标为 `unsupported` 并在响应 `warnings` 含 `use_deep_probe`，提示 `deep=true` 确认；目录 GET 的 200 且含预期 `data[]`/`models[]` SHALL 作为有效证据。SHALL NOT 发送有效生成请求、SHALL NOT 产生计费（浅探测）。

`deep=true` SHALL 仅对上述四种 LLM 协议、且浅探测为 `compatible` 的协议生效；`auth_required` SHALL 返回 `deep_skipped_auth`、`quota_limited` SHALL 返回 `deep_skipped_quota`、其它非 compatible SHALL 返回 `deep_skipped_incompatible`。测试模型 SHALL 优先使用显式 `deep_model`（不要求命中目录）；否则按协议过滤后选取：Gemini 要求目录项 `supportedGenerationMethods` 含 `generateContent`；OpenAI 系目录排除名称含 embedding/whisper/tts/dall-e/image/video/sora/moderation/transcribe/rerank 的项；Anthropic 取目录首项。选定后发 1-token 最小请求（OpenAI 兼容（诊断标签 `openai_chat`）/`anthropic_messages` 用 `max_tokens=1`，`openai_responses` 用 `max_output_tokens=1`，Gemini 用 `generationConfig.maxOutputTokens=1`）验证可用性；Gemini 目录候选在拼入路径前 SHALL 通过路径安全校验，不合格则跳过；成功 `usable=true`（`deep_status=usable`），失败 `usable=false`（`deep_status=failed`）。未提供 `deep_model` 且目录为空、无候选或无法确定测试模型时 SHALL 返回 `deep_status=unavailable`（兼容既有 `deep_unavailable` 文案），SHALL NOT 猜测模型名。`usable` 仅在 deep 实际执行时给布尔值；`deep_status` 仅在 `deep=true` 时出现。deep 会发送真实 1-token 请求，可能产生极小额输入 token 费用，须显式开启。IMAGE/TTS/VIDEO 不参与深度探测。

每项结果 SHALL 包含 `family`、`protocol`、`endpoint`、`status`（`compatible` / `auth_required` / `quota_limited` / `not_found` / `unsupported` / `error`）、`http_status` 与分类 `evidence`；`family` 为能力族（探测范围固定 `LLM`），`protocol` 为协议标识（OpenAI 兼容保留诊断标签 `openai_chat`，其余为五类实现键），二者层级不同；`deep=true` 时 SHALL 包含 `deep_status`（实际执行时另含 `usable` 布尔值；跳过/未执行时不出现 `usable`）；SHALL NOT 回显上游响应体。分类 SHALL 基于状态码与错误结构证据（只内部读取，不回显）：401/403，或 400 且含 Gemini `API_KEY_INVALID`/`PERMISSION_DENIED`、Anthropic `authentication_error` → `auth_required`；402 或 429（含 `insufficient_quota`）→ `quota_limited`（evidence 区分 `insufficient_quota`/`rate_limited`），该协议 SHALL 计入 `recommendation`（可与 compatible 并列）并在 `recommendation_limited` 中列出；不标 `usable`，SHALL NOT 归为 `unsupported`；404/405 → `not_found`。响应 SHALL 包含可用模型列表（按 `model_name` 合并去重；每目录按上游分页参数最多 4 页且总量 ≤200；`models_truncated` SHALL 为 true 当且仅当任一目录存在未读取的下一页（上游游标非空）或达到 200 条总量上限，恰好 200 且无下一页为 false）及每项 `suggested_model_type` / `suggested_protocol` / `model_type_source` / `confidence`，以及 `recommendation`（如 `openai_compat+gemini_generate` / `openai_compat` / `manual`）与 `recommendation_limited`（受限协议家族列表）。`models_source` SHALL 为数组，元素取值 `openai_catalog`（`/models`）/ `v1_catalog`（`/v1/models`）/ `gemini_catalog`（`/v1beta/models`），按命中目录去重（可能为空）；`v1_catalog` 仅作 Anthropic 目录，OpenAI 兼容目录由带版本段的 base 通过 `/models`（Bearer）获取，不复用 `/v1/models` 作为 OpenAI 证据；目录行的非 200 响应 SHALL 复用协议探测的同一状态分类函数（401/403→auth_required、402/429→quota_limited、404/405→not_found、其余 4xx/5xx→unsupported、网络/超时→error），不设独立目录状态枚举。Gemini 目录 200 但无 `generateContent` 模型时，gemini_generate SHALL 仍为 `compatible` 并附 `warnings:["probe_no_generative_model"]`，该目录不产生可生成建议。

探测 SHALL 只读：SHALL NOT 改写 provider 的 `api_protocol`/`protocol_config`、SHALL NOT 创建 AIModel、SHALL NOT 覆盖已有配置。四种 LLM 线格式均不匹配时，系统 SHALL 返回 `openai_compat`（仅当 `/models` 返回 OpenAI 形状数据）或 `manual` 建议，允许用户手动选择协议/填模型；SHALL NOT 自动创建。

探测请求 SHALL 走 `safe_request`（SSRF/DNS rebinding 防护，重定向逐跳校验 ≤3 跳、跳内网拒绝），单项超时 ≤8s；浅探测基础请求数 ≤6（3 个协议 POST + 3 个目录 GET），目录翻页每目录额外 ≤3 次（合计 ≤15 逻辑请求），计入总时长 ≤20s；`deep=true` 额外最多 4 次（每种 LLM 协议 1 次）；请求预算按逻辑探测请求计（每项含首跳至最终非 3xx 响应），重定向逐跳产生的额外出站请求 SHALL NOT 计入项数预算，但每一跳消耗同一单项超时与总时长预算；错误 SHALL 分类脱敏，不记录 key 或响应体。两个探测端点均仅 admin：普通用户 SHALL 返回 403、匿名 SHALL 返回 401。

#### Scenario: 混合端点探测

- **WHEN** 假端点实现 `/models`、`/chat/completions`、`/v1beta/models`，未实现 `/responses`
- **THEN** openai_chat 与 gemini_generate 为 `compatible`（前者 400 校验错误、后者 200 模型目录）、openai_responses 为 `not_found`；模型列表含对应模型与建议协议；未发送有效生成请求、无计费

#### Scenario: Gemini 原生协议探测

- **WHEN** 假端点 `GET /v1beta/models` 返回 `models[]`，每项含 `name`/`inputTokenLimit`/`outputTokenLimit`
- **THEN** gemini_generate 为 `compatible`；模型建议为 LLM + `gemini_generate`，`limits` 取自 `inputTokenLimit`/`outputTokenLimit`；不发送 generateContent 请求

#### Scenario: 认证失败分类

- **WHEN** OpenAI/Anthropic 探测返回 401，Gemini 目录返回 HTTP 400 且错误结构含 `API_KEY_INVALID`
- **THEN** 各协议状态均为 `auth_required`，不标 `compatible`；不泄露响应体

#### Scenario: 额度不足不误报不支持

- **WHEN** 端点对 OpenAI 探测返回 402（或 429 且错误含 `insufficient_quota`），Gemini 目录返回 200
- **THEN** OpenAI 兼容探测（诊断标签 `openai_chat`）为 `quota_limited`（evidence 区分 `insufficient_quota`）、gemini_generate 为 `compatible`；`recommendation` 含 `openai_compat`，且 `recommendation_limited` 含 `openai_compat`；不返回 `unsupported`

#### Scenario: /v1/models 不单独证明 Anthropic

- **WHEN** 假端点 `GET /v1/models` 返回 `data[]`，但 `POST /v1/messages` 返回 404
- **THEN** anthropic_messages 为 `not_found`，不因目录 200 标 `compatible`；目录项 `suggested_protocol` 保持 null/未知，不写 `anthropic_messages`

#### Scenario: base_url 版本段归一

- **WHEN** anthropic base_url=`https://api.anthropic.com/v1`，gemini base_url=`https://generativelanguage.googleapis.com/v1beta`
- **THEN** 实际请求为 `/v1/messages` 与 `/v1beta/models`，不出现 `/v1/v1/` 或 `/v1beta/v1beta/`

#### Scenario: 探测端点权限

- **WHEN** 普通用户或匿名调用两个探测端点
- **THEN** 普通用户 403、匿名 401；不发起任何上游请求

#### Scenario: 未保存探测不绕过 SSRF 白名单

- **WHEN** admin 用命中 `SAFE_FETCH_ALLOWED_HOSTS` 的 base_url 调用未保存探测
- **THEN** 仍按公网校验规则校验/拒绝，不因白名单跳过检查，不发起内网请求

#### Scenario: 未保存探测不持久化

- **WHEN** admin 调用未保存探测并传入 api_key
- **THEN** 探测完成返回结果；数据库无新 provider、无模型；响应/日志不含 key

#### Scenario: 全不匹配回退

- **WHEN** 四种协议端点均返回 404，但 `/models` 返回 OpenAI 形状的模型列表
- **THEN** `recommendation="openai_compat"`；不自动创建 provider/model，等待用户显式选择/导入

#### Scenario: 探测只读

- **WHEN** 对已有 provider 执行探测
- **THEN** provider.api_protocol/protocol_config、AIModel 均不变；仅返回探测结果

#### Scenario: 深度探测目录为空

- **WHEN** `deep=true` 且所有目录均未返回可用于该协议的模型，且未提供 `deep_model`
- **THEN** 对应协议返回 `deep_status=unavailable`（兼容 `deep_unavailable` 文案）；不猜测模型名、不发送生成请求、不产生计费

#### Scenario: 深度探测显式模型

- **WHEN** `deep=true`、`deep_model="gpt-4o-mini"`，但目录为空或未返回该模型
- **THEN** 直接以 `gpt-4o-mini` 发起 1-token 请求；成功 `usable=true`、`deep_status=usable`；不因"不在目录"返回 400

#### Scenario: 深探测模型名非法

- **WHEN** `deep=true` 且 `deep_model="../admin"`、`"a/b"` 或含 `?`/`%`/`\`/空白
- **THEN** 返回 400 `invalid_deep_model`，不发起任何深探测请求

#### Scenario: 深度探测跳过状态

- **WHEN** 某协议浅探测为 `auth_required`、另一协议为 `quota_limited`、其余为 `not_found`
- **THEN** 分别返回 `deep_skipped_auth`、`deep_skipped_quota`、`deep_skipped_incompatible`；不发起深探测请求

#### Scenario: 已保存 provider 无平台 Key

- **WHEN** admin 对仅配置了属主凭证、无平台 Key 的 custom provider 调用已保存探测
- **THEN** 返回 400 `no_credential`，不发起上游请求；未保存探测仍可用传入 key

#### Scenario: base_url 缺版本段提示

- **WHEN** base_url=`https://api.openai.com`，`openai_chat` 与 `GET /models` 均 404，`/responses` 亦 404
- **THEN** 响应 `warnings` 含 `base_url_may_miss_version`；`/responses` 单独 404 不触发该警告

#### Scenario: Gemini 仅目录但无生成模型

- **WHEN** `GET /v1beta/models` 200，但所有模型 `supportedGenerationMethods` 均不含 `generateContent`
- **THEN** gemini_generate 仍为 `compatible`，`warnings` 含 `probe_no_generative_model`；不产生可生成模型建议
