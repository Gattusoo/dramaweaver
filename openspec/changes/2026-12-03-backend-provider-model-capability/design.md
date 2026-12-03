# Design: 供应商模型能力分型、协议适配与生命周期

## 1. 目标与边界

把“一个供应商只能是一种能力”的隐式假设，改成“**连接归 Provider，能力归 Model，路由按能力匹配**”：

```text
Provider = base_url / 凭证 / 超时 / 优先级 / 默认协议
Protocol = 线协议（请求/响应/工具/音频容器）
Model    = model_name / model_type / capabilities / 协议覆盖 / 计价
路由     = 请求能力（LLM/IMAGE/TTS/VIDEO/CHAT） ∩ Model 能力
```

不变：计费、任务类型、生产流水线、AgentConfig 的字段名与既有 API 路径。
新增：模型类型/能力校验、显式导入、生命周期保护、协议优先调用、参数契约与协商。

## 2. 跨领域依据

| 领域 | 模式 | 采用点 |
|---|---|---|
| Home Assistant | 集成（连接）与实体（domain + supported_features）分离 | Provider 与 Model 分离；路由按 model_type，不按 provider_type |
| Matter / Zigbee 桥 | 一个 bridge 暴露多个 endpoint/device type | 一个聚合 provider 可承载多模态模型 |
| Kubernetes | 调度 predicate 严格匹配；无匹配则 Pending 并给出原因 | 删除任意模型回退；链为空返回 `no_model_for_capability` |
| LSP / WebRTC / CUPS | 配置期 capability negotiation | 配方保存时校验模型类型，而非调用时才失败 |
| npm / apt | 可用索引 vs 已安装集合，显式安装 | 发现结果与 AIModel 两层；导入必须显式选择 |
| OpenRouter / LiteLLM | 统一模型目录带 modality/pricing，按能力路由 | model_type + capabilities 作为路由元数据 |
| ML 模型注册表 | task 元数据、alias、deprecation | 类型元数据一等公民；`is_active` 下线而非硬删 |

结论：这不是自创方案，而是把成熟系统已经收敛的“连接/能力分离”模式落到当前数据模型。

## 3. 决策

### D1 路由键 = AIModel.model_type + capabilities

- `provider_type` 保留为默认值、展示字段与历史兼容提示；**SHALL NOT** 再作为候选模型的过滤条件。
- `build_candidate_chain(agent_config, provider_type, ...)` 的语义变为“请求能力”：
  - `LLM`/`CHAT` → `model_type=LLM`
  - `IMAGE` → `IMAGE`；`TTS` → `TTS`；`VIDEO` → `VIDEO`
  - 额外能力（如 `supports_tools`、`supports_vision`）在助手/视觉链上继续过滤。
- 主模型与配方 failover 若类型不匹配：运行时跳过并记录 `model_capability_rejected`；由保存时校验阻止新错误。
- `global_fallback(provider_type)`：
  1. 只遍历 `is_active=True` 的 provider（保持 priority 排序）；
  2. 只选 `model_type=provider_type` 的 active 模型；
  3. 没有匹配模型就跳过该 provider，**不再回退任意模型**。
- 链为空：抛 `AIGatewayError("no_model_for_capability", provider_type=...)`，消息含请求能力与可用模型摘要；不发起任何调用、不产生 CostRecord。

被否决的替代：
- **按 provider_type 严格相等**：聚合供应商无法用，正是当前问题。
- **按名称推断类型**：脆弱且会静默错标；只允许作为低置信度建议。

### D2 协议优先：连接、协议、模型三层解耦

```text
Provider = base_url / 凭证 / 限额 / 优先级 / 默认协议
Protocol = 线协议（请求/响应/工具调用/音频容器格式）
Model    = 协议下的 model_name + model_type + capabilities + 计价
```

- 协议注册表 `PROTOCOLS`（按能力族）：
  - LLM：`openai_chat`（/chat/completions）、`openai_responses`（/responses）、`anthropic_messages`（/v1/messages）、`gemini_generate`（/v1beta/models/{model}:generateContent）。
  - IMAGE：`openai_images`（/images/generations）、`comfyui_workflow`、`bfl_async`。
  - TTS：`openai_audio_speech`（/audio/speech）、`azure_speech`、`cosyvoice_http`、`edge_speech`、`minimax_t2a`。
  - VIDEO：`openai_videos`（/videos）、`kling_async`、`hailuo_async`。
  - 兜底：`custom_openai`（可配置路径的 OpenAI 兼容协议，按请求能力映射到 chat/images/audio/videos/models 路径）。
- `AIProvider.api_protocol` 为默认协议，`AIModel.api_protocol` 为模型级覆盖（聚合供应商必需）；解析顺序：
  1. `model.api_protocol`
  2. `provider.api_protocol`
  3. 兼容旧 `provider.adapter_type` 别名
  4. 按请求能力默认（LLM→`openai_chat`，IMAGE→`openai_images`，TTS→`cosyvoice_http`，VIDEO→`kling_async`，与现状一致）
- 协议必须属于请求能力族；不匹配抛 `protocol_capability_mismatch`，不发起调用。
- `custom_openai` 的路径覆盖存于 `AIProvider.protocol_config`（JSON）：
  - 允许键：`models_path` / `chat_path` / `images_path` / `audio_path` / `videos_path`；值必须是 `/` 开头的相对路径（不得含 `://`、`..`、`?`）。
  - 未配置时使用协议默认路径；`custom_openai` 的线格式仍须 OpenAI 兼容，不支持任意请求体/脚本映射。
  - 路径只拼接到已通过 SSRF 校验的 `base_url`；不得用配置覆盖 host/scheme。
- 标准协议都不匹配时，`custom_openai` 是**手动兜底**；完全专有 wire format 需代码实现新协议（另立 change）。
- 旧 `adapter_type="custom_openai"` 归一为新 `custom_openai` 协议：`protocol_config` 为空时默认路径与旧 OpenAI 兼容行为一致；显式 `api_protocol="custom_openai"` 与旧值并存不构成 `protocol_conflict`。
- 兼容别名（旧客户端可写，归一为协议；只保留既有别名，不新增）：

| 旧 `adapter_type` | 协议 |
|---|---|
| openai / deepseek / qwen / sensenova / zhipu / kimi / moonshot / wenxin / doubao / hunyuan / minimax / gemini / ollama / siliconflow / openrouter / groq | `openai_chat` |
| custom_openai（旧别名） | `custom_openai`（默认路径，行为与旧 OpenAI 兼容一致） |
| claude | `anthropic_messages` |
| dall_e / seedream / jimeng / custom_openai_image | `openai_images` |
| sd_comfyui / comfyui | `comfyui_workflow` |
| flux | `bfl_async` |
| openai_tts / volcengine_doubao / custom_openai_tts | `openai_audio_speech` |
| azure_tts | `azure_speech` |
| cosyvoice | `cosyvoice_http` |
| edge_tts / edge | `edge_speech` |
| minimax_tts | `minimax_t2a` |
| kling | `kling_async` |
| hailuo | `hailuo_async` |

- 新增 OpenAI 兼容厂商（DeepSeek/Qwen/OpenRouter/Agnes/自定义端点）SHALL 只需 provider + model 两行数据，不新增代码。
- 聚合供应商同一 `base_url` 下：LLM 用 `openai_chat`（或 `openai_responses`/`anthropic_messages`/`gemini_generate`）、TTS 用 `openai_audio_speech`、图像用 `openai_images`、视频用 `openai_videos`，由 `AIModel.api_protocol` 指定；provider 默认协议只作为未覆盖时的兜底。
- Gemini generateContent 适配器：
  - 请求：`contents`（内部消息 → role user/model + parts；tool_result → functionResponse）、`systemInstruction`、`generationConfig`（`temperature`、`topP`←`top_p`、`maxOutputTokens`←`max_tokens`、`responseMimeType`←`response_format=json_object`）、`tools.functionDeclarations`；API Key 走 `x-goog-api-key` 头，不放 URL 查询串。
  - 响应：拼接 `candidates[].content.parts[].text`；`functionCall` 转内部 `tool_use`；`finishReason=MAX_TOKENS` → `stop_reason=max_tokens`；`usageMetadata.promptTokenCount/candidatesTokenCount` → 统一 usage。
  - 路径：`POST /v1beta/models/{model}:generateContent`；`base_url` 已含 `/v1beta` 时由 resolver 去重，不重复拼接。
  - 旧 `adapter_type="gemini"` 保持 `openai_chat`（既有 OpenAI 兼容端点）；原生 Gemini 只在显式 `api_protocol="gemini_generate"` 时使用。
- OpenAI Responses 适配器：
  - 请求：`input`（由内部 content-block 消息转换；user→input_text/input_image，assistant 文本→output_text，tool_use→function_call，tool_result→function_call_output）、`instructions`（system）、`max_output_tokens`（规范名 `max_tokens`）、`text.format`（规范名 `response_format`）、`tools`、`temperature`、`top_p`。
  - 响应：优先 `output_text`，否则拼接 `output[].content[].type=output_text`；`function_call` 项转 `tool_use` block；`usage.input_tokens/output_tokens`；`status=incomplete` 且 `incomplete_details.reason=max_output_tokens` → `stop_reason=max_tokens`。
  - `chat` 必须支持工具调用（创作助手依赖）；`generate` 支持单轮；流式可后置，默认降级为一次性 `generate`。
  - 测试用隔离 fake `/responses` 端点覆盖 generate、工具调用、错误 envelope、usage。
- OpenAI Videos 适配器：
  - 创建 `POST /videos`（`prompt`、`model`、`seconds`←`duration`、`size`←按契约映射 `aspect_ratio`、`input_reference`←参考图），返回任务 id；轮询 `GET /videos/{id}` 至 completed/failed；`GET /videos/{id}/content` 下载字节。
  - 异步语义与 `kling_async`/`hailuo_async` 对齐（提交→轮询→下载），复用任务超时/重试与失败分类；不在请求内同步等待。
  - 未在契约声明的 `seconds`/`size` 不下发，不猜测上游合法值；真实上游验证列为待办。

被否决的替代：
- **继续按厂商加别名**（现状）：20 个别名指向同一实现，接新厂商仍改代码，且协议错误无法在配置层发现。
- **同一端点建多个 provider（每种模态/协议一个）**：把耦合藏到运维步骤，凭证/限流/熔断重复配置；仅在无法指定模型级协议时作为临时方案。
- **provider 级 `adapters` map**：可行但配置面更大；模型级协议覆盖更精确，模型本来就是调用单位。
- **自动协议探测**：同一 base_url 无法可靠区分 Chat/Responses/Anthropic，探测会带来误判与额外请求。

### D3 发现：类型是建议，不是推断

`fetch_provider_models()` 的 `models[]` 增加：

```json
{
  "model_name": "agnes-image-2.1-flash",
  "display_name": "agnes-image-2.1-flash",
  "suggested_model_type": "IMAGE",
  "suggested_protocol": "openai_images",
  "model_type_source": "name_heuristic",
  "confidence": "low",
  "capabilities": {},
  "cost_config": {}
}
```

- 来源优先级：
  1. 上游显式元数据（如 OpenRouter `architecture.modality`）→ `upstream_metadata`，`high`；
  2. 保守名称启发式（image/video/tts/embed/vision 等）→ `name_heuristic`，`low`；
  3. 无法判断 → `suggested_model_type=null`，`model_type_source=unknown`，`confidence=none`。
- **SHALL NOT** 静默把 unknown 填成 `provider.provider_type`。
- `suggested_protocol` 来自协议探测/已知目录/类型默认，必须属于 `suggested_model_type` 的能力族；无法判断时为 null，由导入请求显式确认。
- 名称启发式仅用于 UI 预选，最终类型由导入请求显式确认。
- 发现入口 SHALL 先解析 provider 的 `api_protocol`（含旧 `adapter_type` 别名），再按协议选择 live/static 来源（见 D11）；不得按厂商名分支。

### D4 导入：显式选择，目录与启用两层

新契约：

```json
POST /api/ai-gateway/providers/{id}/models/import/
{
  "models": [
    {"model_name": "agnes-2.5-flash", "model_type": "LLM", "api_protocol": "openai_chat"},
    {"model_name": "agnes-image-2.1-flash", "model_type": "IMAGE", "api_protocol": "openai_images"},
    {"model_name": "heygen-voice-1-turbo", "model_type": "TTS", "api_protocol": "openai_audio_speech"}
  ]
}
```

- `models` 优先；每项 `model_type` 必须是 `LLM/IMAGE/TTS/VIDEO`，可选 `api_protocol` 必须存在且与类型同能力族；缺省继承 `provider.api_protocol`。
- 兼容 `model_names: [...]`：按 provider 默认类型导入，响应 `warnings` 含 `legacy_default_type`，并建议前端迁移到 `models`。
- 两者都缺失：`400 selection_required`，**不再默认导入全部**。
- 已存在的 `(provider, model_name)` 跳过；若已有类型或协议与新请求不同，返回 `conflicts: [{model_name, existing, requested}]`，不静默改类型/协议。
- `existing` 返回 `{model_name, model_type, api_protocol, is_active}`，供前端按模态/协议分组、标记已导入/已下线。
- 导入幂等；`imported/skipped/failed/conflicts` 计数与数据库实际变化一致（沿用现有 `import 计数与实际一致` 要求）。

### D5 配置期校验

`AgentConfigSerializer` 在现有 `is_model_usable_for_user` 之外增加类型校验：

| 字段 | 期望 model_type |
|---|---|
| `llm_model_id` / `assistant_model_id` | LLM |
| `image_model_id` | IMAGE |
| `tts_model_id` | TTS |
| `video_model_id` | VIDEO |
| `llm_failover` / `assistant_failover` | 每项 LLM |
| `image_failover` / `tts_failover` / `video_failover` | 每项对应类型 |
| `assistant_models.{small,medium,large}` | LLM（已有），medium/large 仍需 supports_tools |

- 错误挂到具体字段：`{field: ["模型 X 是 IMAGE，不能用于 llm_model"]}`，400。
- 读路径保持宽容（历史错误数据仍可 GET），写路径严格；运行期对旧数据跳过并记录事件。
- PATCH 只校验提交的字段；未提交字段保持原值，不因历史错误数据阻塞无关更新。

### D6 生命周期与引用完整性

- 数据约束：`UniqueConstraint(fields=["provider", "model_name"], name="uniq_aimodel_provider_name")`。
  - 迁移前审计重复项；有重复则迁移失败并给出清单，要求先人工合并/下线，不自动改 `model_name`（改名会改变供应商侧调用标识）。
  - 当前开发库无重复（2026-12-03 核查），迁移可直接落地。
- 删除保护检查：
  - `AgentConfig.llm_model/tts_model/image_model/video_model/assistant_model`
  - 四个 `*_failover`、`assistant_failover` 的 JSON id 数组
  - `assistant_models` 三档
  - 发现引用则 `409 model_in_use`，`references: [{config_id, config_name, field}]`；要求先解除引用。
- 批量端点：
  ```json
  POST /api/ai-models/bulk/
  {"ids": [1,2,3], "action": "disable"}
  ```
  - `enable`/`disable` 幂等；`delete` 逐项做引用检查，返回 `deleted / blocked`，任一 blocked 不中断其他项。
  - 权限沿用 `IsAdminOnly`。
- `is_active=false` 是常规下线；被引用模型允许 disable，不允许 delete。

### D7 provider test 的模型选择

- 请求可带 `model_id`；带则使用该模型（校验属于该 provider、is_active）。
- 未带：
  1. 优先 `model_type=provider.provider_type` 的 active 模型，按 id 排序；
  2. 没有则返回明确错误 `no_model_for_provider_type`，不再回退任意模型。
- 响应增加 `model_id` / `model_name` / `model_type` / `api_protocol`，让用户知道测的是哪个模型、走的哪种协议。
- 错误仍分类脱敏；但 `model_not_found` 等可安全分类的供应商错误 SHALL 映射为明确文案（不泄露响应体细节）。

### D8 迁移与审计

- 新迁移：新增 `AIProvider.api_protocol`、`AIModel.api_protocol`（均可空）与 `(provider, model_name)` 唯一约束；`adapter_type` 保留为兼容字段；无数据改写（旧值在解析层归一）。
- 审计命令：
  ```bash
  python manage.py audit_model_capabilities [--provider ID] [--json]
  ```
  报告：`model_type` 与 `provider_type` 不一致、重复 `(provider, model_name)`、被引用的模型、非法协议（含旧别名无法归一的）、未知类型的模型。只读，不写库。
- 现有 Agnes 数据处置（操作建议，不在代码中自动执行）：
  - 将真实图像/视频模型 PATCH 为对应 `model_type`，并设置模型级 `api_protocol`（如 `openai_images` / `kling_async`）；
  - 无法确认能力或已不存在的模型（如 `m`）批量 `disable` 或删除；
  - 重新执行 provider test，确认选中期望模型与协议。
- 不支持自动改类型：名称/元数据不足以可靠判断，错误自动迁移会造成新的静默错误。

### D9 兼容与回滚

- API 兼容：新导入契约对旧 `model_names` 保留；`selection_required` 是行为收紧，需要前端同步。`api_protocol` 为新增可写字段，`adapter_type` 读回显兼容；旧客户端只写 `adapter_type` 仍可运行。
- 路由兼容：类型不匹配的旧数据被跳过而非报错中断；链为空才失败，错误码可定位。
- 回滚：删除 `api_protocol` 迁移与唯一约束即可回到旧结构；旧 `adapter_type` 仍在，不涉及数据删除。
- 文档：`docs/API.md` 更新协议字段、发现/导入/test/批量端点；`docs/harness/decision-log.md` 记录“能力优先路由”“协议优先适配器”决策与“按厂商/按供应商拆分”的拒绝理由。

## 4. 全模态参数契约与运行时协商（P4）

### D10 参数契约：一个 schema，三种来源，严格性显式

`AIModel.capabilities.parameters`（自由 JSON，不改表）：

```json
{
  "schema_version": 1,
  "source": "upstream",
  "strict": true,
  "fetched_at": "2026-12-03T08:00:00Z",
  "input_modalities": ["text", "audio"],
  "output_modalities": ["speech"],
  "limits": {"context_window": 128000, "max_output_tokens": 16384},
  "fields": {
    "voice_id": {"type": "enum", "values": ["nadine", "tabitha", "..."], "default": "nadine", "required": true},
    "response_format": {"type": "enum", "values": ["pcm"], "default": "pcm", "required": true},
    "speed": {"type": "number", "min": 0.25, "max": 4.0}
  }
}
```

- `fields` 键统一用 Gateway 规范名（调用方与协商层看到的名称）：
  - LLM：`temperature / max_tokens / top_p / response_format / tools / tool_choice / seed / stop` 等；
  - IMAGE：`size / aspect_ratio / n / quality / style / seed / response_format`；
  - TTS：`voice_id / response_format / speed / instructions / language`；
  - VIDEO：`duration / aspect_ratio / mode / prompt / last_frame_image`。
- 协议适配器负责规范名 → 线名映射：Responses 的 `max_tokens`→`max_output_tokens`、`response_format`→`text.format`；Gemini 的 `max_tokens`→`maxOutputTokens`、`top_p`→`topP`、`response_format`→`generationConfig.responseMimeType`；TTS 的 `voice_id`→`voice`；Videos 的 `duration`→`seconds`、`aspect_ratio`→`size`、`last_frame_image`→`input_reference`；其余同名。
- 上游只给参数名数组（OpenRouter LLM `supported_parameters`）时，字段类型记为 `any`，只表达“支持”；TTS 的 `output_modalities[].supported_parameters` 带 enum/min/max/default，按原样映射。
- `source`：
  - `upstream`：发现接口从上游显式元数据映射，`strict=true`；
  - `static`：`KNOWN_MODELS` 中按协议声明的已知模型，`strict=true`；
  - `manual`：管理员 PATCH/AIModel 写入，`strict` 默认 `true`，可显式关闭。
- 兼容底线：没有 `parameters` 的模型，调用路径与现在完全一致；`strict=false` 同理。

### D11 发现：按协议选择来源，缺字段不猜

| 协议 | 发现来源 | 映射 |
|---|---|---|
| `openai_chat` / `openai_responses` | `GET {base_url}/models` | `supported_parameters[]` → `fields[name]={type:any}`；`tools` → `supports_tools=true`；`architecture.input_modalities` 含 image → `supports_vision=true`；`context_length` / `top_provider.max_completion_tokens` → `limits` |
| `anthropic_messages` | `GET {base_url}/v1/models` | 无参数元数据 → 无 `parameters`（旧行为） |
| `gemini_generate` | `GET {base_url}/v1beta/models` | `models[].name` 去 `models/` 前缀；`displayName`/`inputTokenLimit`/`outputTokenLimit`/`supportedGenerationMethods`；`inputTokenLimit`→`limits.context_window`、`outputTokenLimit`→`limits.max_output_tokens`；无 `supported_parameters` 时不猜 |
| `openai_audio_speech` | OpenRouter 主机：`GET {base_url}/audio/speech/models`；否则静态 | `output_modalities[].supported_parameters` → `fields`；`voice`→`voice_id`；`input_modalities` 原样 |
| `openai_images` | 静态目录 | 按模型声明 `size/n/quality/style/response_format` |
| 其他专有协议 | 静态目录 | 按适配器实际消费字段声明 |

- TTS live 仅当 `api_protocol=openai_audio_speech` 且 base_url host 为 `openrouter.ai` 时尝试；404/解析失败回退静态，不影响整体发现。
- Gemini 目录与 generateContent 共用 `base_url` 版本段去重（已以 `/v1beta` 结尾时不重复拼接）。
- 静态目录按协议分组；未知/自定义模型保持无契约（legacy），不按名称猜。
- 发现结果 `models[]` 携带 `capabilities.parameters`；导入原样落库，已存在模型不覆盖（重新发现不破坏人工修正）。
- ComfyUI `/object_info` 工作流参数发现不在本变更（P4 非目标），需要时另立 change。

### D12 协商：Gateway 单一执行点，警告可回显

网关在 `_invoke` 前调用 `negotiate_params(model, provider_type, payload)`：

1. 无契约或 `strict=false` → 原样返回，`warnings=[]`，适配器行为与现状一致。
2. `strict=true`：
   - 内部键永不裁剪：`model / prompt / system_prompt / messages / system / tools / text / voice_id / reference_images / image_url / last_frame_image / duration_seconds`（以及 `play/task_record/shot` 等 context 键，适配器本来就不读）。
   - 对声明字段做类型 / enum / min-max 校验；非法值取 `default`（无默认取首个 enum 值）并记 `param_invalid`；`required` 缺席同样取默认并记 `param_defaulted`。
   - 对“可协商 API 参数”中未声明的键：丢弃并记 `param_unsupported`。按能力族的可协商键白名单：
     - LLM：`temperature / max_tokens / top_p / response_format / seed / stop / presence_penalty / frequency_penalty`；
     - TTS：`voice_id / response_format / speed / instructions / language`；
     - IMAGE：`size / aspect_ratio / n / quality / style / seed / response_format`；
     - VIDEO：`duration / aspect_ratio / mode / prompt / last_frame_image`。
   - **不裁剪 `tools`**：工具能力由 `supports_tools` 与路由链控制；协商层静默裁剪会让工具调用退化成文本。
3. TTS 声线：
   - `voice_id` 命中声明 values → 使用；
   - 未命中或为空 → `default`（须在 values 内）否则首个值，记 `voice_substituted`（含 requested/effective/model）；
   - 声线选择发生在适配器调用前，`voice_id` 仍作为独立参数传给 `synthesize`。
4. 返回 `{effective, warnings, strict}`；Gateway 把结果挂到调用结果 `_negotiation`，不改变原有返回键。

警告码固定为：`param_unsupported` / `param_invalid` / `param_defaulted` / `voice_substituted`。警告 SHALL 结构化（dict：code/param/requested/effective/model），不只写日志。

### D13 音频容器归一、适配器默认值守卫与指纹

- TTS 适配器在协商模式（`_negotiation.strict=true`）下只发送 `fields` 中实际存在的值；SHALL NOT 再补 `speed=1` / `response_format=mp3` 等适配器默认值。未声明即不发送，由供应商默认决定。
- `response_format=pcm` 时，适配器把裸 PCM 封装为 WAV：
  - 默认 24kHz / 单声道 / 16-bit little-endian；可由 `capabilities.parameters.pcm = {"sample_rate": 24000, "channels": 1, "sample_width": 2}` 覆盖；
  - 响应已以 `RIFF` 开头（供应商自带容器）时不二次封装；
  - 封装后交给既有 `_validate_media_bytes`（ffprobe）校验；失败按任务失败处理，不落“伪音频”。
- 真实环境风险：OpenRouter/HeyGen 的 PCM 实际采样率与声道未验证（探测时账户 402），标记“待真实环境验证”，记录 owner/环境/截止日期。
- 适配器调用结果 `_negotiation` 由创作任务写入 `Asset.metadata.model_param_warnings`；`effective_params` 用于 `Asset.parameters`。
- 生成规格指纹：`normalize_spec` 的 model 标识增加 `parameter_schema`（契约规范化 JSON 的 SHA-256 前 16 位）；契约变化 → 指纹变化，避免复用旧参数产物；无契约时为空串，历史指纹不变。

### D14 协议探测：填 URL 后检测四种 LLM 协议与模型

目标：管理员只填 `base_url`（+ key），系统探测该端点实际支持哪种 LLM 线协议并拉取可用模型；不再要求先猜 `adapter_type`。探测范围固定为 `openai_chat` / `openai_responses` / `anthropic_messages` / `gemini_generate`；IMAGE/TTS/VIDEO 专用端点不在探测范围。

**入口**

- `POST /api/ai-gateway/providers/{id}/probe/`：已保存 provider，使用其平台 Key（custom 属主凭证解析另立 change）。
- `POST /api/ai-gateway/providers/probe/`：未保存，body `{base_url, api_key, visibility}`；仅 admin；key 仅用于本次探测，不入库、不回显、不写日志。
- 请求可选 `{deep: bool}`；默认 `deep=false`。

**探测矩阵**

| 协议 | 探测请求 | 判定 compatible 的证据 |
|---|---|---|
| `openai_chat` | `POST {base}/chat/completions` body `{}` | 400/422 且错误含 model/messages |
| `openai_responses` | `POST {base}/responses` body `{}` | 400/422 且错误含 model/input |
| `anthropic_messages` | `POST {base}/v1/messages` body `{}` + `anthropic-version` | 400/422 且错误含 model/messages/max_tokens |
| `gemini_generate` | `GET {base}/v1beta/models` + `x-goog-api-key` | 200 且 JSON 含 `models[]`；每个 model 有 `name` |
| 目录 | `GET {base}/models` | 200 且 JSON 含 `data[]`；解析 model id 与可选元数据 |
| 目录 | `GET {base}/v1/models` | 200 且 `data[]`；同时作为 `anthropic_messages` 证据 |

- `status`：`compatible` / `auth_required`（401/403）/ `not_found`（404/405）/ `unsupported`（其它 4xx/5xx 或无法判定）/ `error`（网络/超时）。
- 默认 `{}`/最小非法请求：**不产生生成内容、不计费**；POST 协议只有特征性 400/422 校验错误才算 compatible；POST 返回 200 表示空请求被接受（无法证明协议且可能已有副作用），标 `unsupported` 并提示用 `deep=true` 确认；目录 GET 的 200 + 预期形状是 valid 证据。普通 500/网关错误不算。
- `deep=true`：仅对四种 LLM 协议，用该协议对应目录中的首个模型发 `max_tokens=1` 的最小请求（Gemini 用 `generationConfig.maxOutputTokens=1`）；成功才标 `usable=true`；目录为空/无法确定模型时返回 `deep_unavailable`，不猜模型名。IMAGE/TTS/VIDEO 不做深度生成。
- 浅探测总请求数 ≤6（3 个协议 POST + 3 个目录 GET）；`deep=true` 额外最多 4 次（每种 LLM 协议 1 次）。单项超时 8s；并发探测（`concurrent.futures`）但总时长 ≤20s；走 `safe_request`，不跟随重定向，错误分类脱敏。

**返回**

```json
{
  "base_url": "https://aggregator.example/api",
  "probes": [
    {"family": "LLM", "protocol": "openai_chat", "endpoint": "/chat/completions", "status": "compatible", "http_status": 400, "evidence": "validation_error:model"},
    {"family": "LLM", "protocol": "gemini_generate", "endpoint": "/v1beta/models", "status": "compatible", "http_status": 200, "evidence": "catalog:models[]"},
    {"family": "LLM", "protocol": "openai_responses", "endpoint": "/responses", "status": "not_found", "http_status": 404}
  ],
  "models": [
    {"model_name": "gemini-2.5-flash", "suggested_model_type": "LLM", "suggested_protocol": "gemini_generate", "model_type_source": "upstream_metadata", "confidence": "high", "capabilities": {}},
    {"model_name": "agnes-2.5-flash", "suggested_model_type": "LLM", "suggested_protocol": "openai_chat", "model_type_source": "name_heuristic", "confidence": "low", "capabilities": {}}
  ],
  "models_source": "openai_catalog|anthropic_catalog|gemini_catalog|none",
  "recommendation": "openai_chat+gemini_generate | custom_openai | manual",
  "warnings": ["probe_partial_auth"]
}
```

- 模型合并：三个目录来源按 `model_name` 去重；Gemini 目录的 `name` 去 `models/` 前缀并建议 LLM+`gemini_generate`；OpenAI 兼容目录按名称/元数据给建议，未知保持 null；Anthropic 目录建议 LLM+`anthropic_messages`。
- 探测结果**只读**：不更新 provider/api_protocol、不创建 AIModel、不覆盖已有配置；导入仍走显式 `models`。
- 全部不匹配：`recommendation="custom_openai"`（若 `/models` 有 OpenAI 形状数据）或 `manual`；前端引导手动选 `custom_openai`/填模型，不自动创建。
- 安全：未保存探测的 `api_key` 仅用于请求头；错误响应体不回显；审计只记 provider/base_url/协议状态，不记 key。

**与已有 discovery 的关系**

- 探测只回答“四种 LLM 协议中哪些可用 + 有哪些 LLM 模型”；`fetch_provider_models` 负责把某个已选协议/类型的模型目录拉全并映射元数据（含 TTS/IMAGE/VIDEO）。两者共用 `model_catalog` 的解析 helper，避免两套解析。
- `GET /providers/{id}/models/` 保持现有契约（按 provider.api_protocol 拉取）；探测响应另加 `suggested_protocol`，导入时落到 `AIModel.api_protocol`。

## 5. 测试矩阵

| 类别 | 用例 |
|---|---|
| 发现 | 混合模态 catalog：建议类型正确/未知保持 null；不静默标 LLM；existing 带类型 |
| 导入 | 显式选择；缺选择 400；legacy model_names 警告；类型冲突报告；幂等；计数准确 |
| 路由 | LLM 链只选 LLM；无匹配返回 `no_model_for_capability`；旧错标数据被跳过并记录事件；不产生 CostRecord |
| 配置 | 四个槽位 + failover + assistant 类型错误 400；PATCH 只校验提交字段；正确类型通过 |
| 生命周期 | 唯一约束；被引用删除 409 带 references；批量 enable/disable/delete；未引用可删 |
| 协议 | 同一协议服务多个厂商；model 协议覆盖优先于 provider；旧 adapter_type 别名归一；协议与能力不匹配报错；聚合 provider 同 base_url 多协议 |
| 协议探测 | 四种 LLM 协议（openai_chat/openai_responses/anthropic_messages/gemini_generate）假端点返回 400/200/404/401；compatible/auth_required/not_found 判定；总请求数/超时上限；零生成零计费；未保存探测不落 key；全不匹配 recommend custom/manual |
| custom_openai | 路径覆盖合法/非法（`..`/`://`）；默认路径回退；仅 OpenAI 线格式 |
| OpenAI Responses | generate 解析 output_text/usage；chat 工具调用映射；`max_tokens→max_output_tokens`、`response_format→text.format`；错误 envelope |
| Gemini generateContent | 请求 contents/systemInstruction/generationConfig 映射；functionCall/tool_use；usageMetadata；finishReason；错误 envelope |
| OpenAI Videos | 创建 `seconds`/`size`/`input_reference` 映射；轮询 completed/failed；content 下载；未声明参数不猜 |
| 参数契约 | LLM supported_parameters/limits/modalities 映射；TTS voice/format；缺失不猜；非法手工 schema 400 |
| 协商 | strict 裁剪/默认/替换；voice_substituted；无契约逐字节兼容；TTS 不补 speed/mp3；tools 不被静默裁剪 |
| 音频 | pcm→wav 头/采样率；RIFF 不二次封装；ffprobe 可读（模拟） |
| 指纹 | 契约摘要变化 → 指纹变化；同契约稳定 |
| 纵向 | fake OpenRouter TTS：发现→导入→配方→TTS；fake LLM 参数裁剪；fake Responses/Gemini 端点 |
| provider test | model_id 指定；默认只选 provider_type 匹配模型；无匹配明确错误；回显协议 |
| 迁移 | 空库/既有库迁移；重复数据迁移失败提示；审计命令输出 |

## 6. 实施顺序

1. P0：路由类型匹配 + 无任意回退 + 配方校验（不改 schema，先止住错误调用）。
2. P1：发现建议 + 显式导入 + existing 扩展（API 契约）。
3. P2：唯一约束/迁移 + 删除保护 + 批量端点 + 审计命令。
4. P3：协议注册表 + `api_protocol`/`protocol_config` 字段/别名 + OpenAI Responses/Videos/Gemini + provider test model_id + 多模态/多协议验证。
5. P4：参数契约（发现映射/静态目录）+ 运行时协商 + PCM 归一 + 纵向 smoke。
6. P5：四种 LLM 协议探测（已保存/未保存）+ 模型目录合并 + custom_openai 兜底 + 零计费/安全测试。
7. 文档、全量回归、门禁。
