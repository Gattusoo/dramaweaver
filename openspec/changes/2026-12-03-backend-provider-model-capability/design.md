# Design: 供应商模型能力分型、协议适配与生命周期

> 审查注记（2026-12-04）：本设计经三轮作者自审修正（探测认证头、Responses 参数名、路径注入、existing 兼容性、source 归一、quota/deep/截断语义）后，又经 fresh-eyes 独立审查（fresh agent，无编写上下文，含 7 行探测契约覆盖矩阵，矩阵无 gap），查出 5 个 blocking 并全部修复：B1 tasks 4.1 注册表补 `custom_openai`；B2 未保存探测白名单豁免补实现接缝 `safe_request(allow_whitelist=False)` + `invalid_probe_target` 校验；B3 请求预算改为按逻辑探测请求计（重定向跳不计入项数但消耗超时）；B4 新增「错误契约通道」requirement 统一错误形状（400 detail 前缀 + AIGatewayError 消息前缀）；B5 tasks 2.11 补 selection_required 行为收紧的既有测试回归。non-blocking 中 N1（示例 warning 悬空）、N2（目录非 200 分类）、N3（deep_model 回显规则）同步修正。修复后 spec 冻结，进入 P1+ 实施前不再开作者自审轮次。
>
> 复查注记（2026-12-05）：归档前复查由 spec-reviewer 完成（fresh-eyes），查出 5 个 blocking 已修复：B1 proposal.md 计数口径由 12/74 更正为 12/75（与 TASK-002 一致）；B2 tasks §7 前端契约按仓库边界迁移至 shortplayweb；B3 §6.3–6.6 门禁勾选明确标注为 P0 阶段验证，P1–P5 完成后需重跑；B4 错误契约通道文档化任务在 §5.4 与 §9.7 拆为错误码索引子任务；B5 `2026-12-03-backend-provider-model-metadata` proposal 补归档顺序声明。非阻塞 N1–N6（计数口径、URL 拼接收口、POST 200 测试、§3/§8 依赖、Videos 失败测试、重定向预算测试）记入 P1 启动前修订清单。
>
> 协议命名注记（2026-12-08）：按 D-034，协议已收敛为五类家族（`openai_compat` / `openai_responses` / `anthropic_messages` / `gemini_generate` / `custom`）；本设计下文出现的 `openai_chat` / `openai_images` / `openai_audio_speech` / `openai_videos` / `custom_openai` 均应按「旧别名（写入归一为 `openai_compat`）或线格式诊断标签」理解。契约以本 change 的 adapters/provider-management/data-model delta 与 MVP change 的 `ai-gateway/adapters` delta 为准。

## 1. 目标与边界

把“一个供应商只能是一种能力”的隐式假设，改成“**连接归 Provider，能力归 Model，路由按能力匹配**”：

```text
Provider = base_url / 凭证 / 超时 / 优先级 / 默认协议
Protocol = 线协议（请求/响应/工具/音频容器）
Model    = model_name / model_type / capabilities / 协议覆盖 / 计价
路由     = 请求能力（LLM/IMAGE/TTS/VIDEO/CHAT） ∩ Model 能力
```

不变：计费、任务类型、生产流水线、AgentConfig 的字段名与既有 API 路径、错误信封形状（`{"detail": "..."}`）。
新增：模型类型/能力校验、显式导入、生命周期保护、协议优先调用、参数契约与协商。本变更所有具名错误标识统一经两条既有通道传递：HTTP 400/409 时 detail 字符串以标识为前缀；运行时网关错误（`protocol_capability_mismatch`、`no_model_for_capability`）作为 `AIGatewayError` 消息前缀抛出，走既有任务失败处理链。不新增 `code` 字段或第三种错误信封。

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

- 协议注册表 `PROTOCOLS`（五类协议家族；family 分组）：
  - `openai_compat`：OpenAI 兼容家族，服务 LLM（/chat/completions）、IMAGE（/images/generations）、TTS（/audio/speech）、VIDEO（/videos）；路径可经 `protocol_config` 覆盖。
  - `openai_responses`（/responses）、`anthropic_messages`（/v1/messages）、`gemini_generate`（/v1beta/models/{model}:generateContent）：仅 LLM。
  - `custom`：厂商专有单能力实现：`comfyui_workflow`、`bfl_async`（IMAGE）；`azure_speech`、`cosyvoice_http`、`edge_speech`、`minimax_t2a`（TTS）；`kling_async`、`hailuo_async`（VIDEO）。
  - 旧按能力协议名与旧厂商名仅作写入别名归一为五类实现键；`custom` 是家族分组键，不可写。
- `AIProvider.api_protocol` 为默认协议，`AIModel.api_protocol` 为模型级覆盖（聚合供应商必需）；解析顺序：
  1. `model.api_protocol`
  2. `provider.api_protocol`
  3. 兼容旧 `provider.adapter_type` 别名
  4. 按请求能力默认（LLM/IMAGE/TTS/VIDEO 均为 `openai_compat`，按 `model_type` 分派端点）
- 协议必须支持请求能力；不匹配抛 `protocol_capability_mismatch`，不发起调用。
- `openai_compat` 的路径覆盖存于 `AIProvider.protocol_config`（JSON）：
  - 允许键：`models_path` / `chat_path` / `images_path` / `audio_path` / `videos_path`；值必须是 `/` 开头的相对路径（不得含 `://`、字面或百分号编码的 `..`、`?`、`#`、`\`；校验前先 `unquote` 并归一化，拼接后 path 必须仍以配置路径开头）。
  - 未配置时使用协议默认路径；`openai_compat` 的线格式仍须 OpenAI 兼容，不支持任意请求体/脚本映射。
  - 路径只拼接到已通过 SSRF 校验的 `base_url`；不得用配置覆盖 host/scheme。
- 标准协议都不匹配时，`openai_compat`（旧 `custom_openai` 别名）是**手动兜底**；完全专有 wire format 需在 `custom` 家族实现新协议（另立 change）。
- 旧 `adapter_type="custom_openai"` 归一为 `openai_compat`：`protocol_config` 为空时默认路径与旧 OpenAI 兼容行为一致；显式 `api_protocol="custom_openai"` 为写入别名，同样归一，不构成 `protocol_conflict`。
- 兼容别名（旧客户端可写，归一为协议；只保留既有别名，不新增）：

| 旧 `adapter_type` | 协议 |
|---|---|
| openai / deepseek / qwen / sensenova / zhipu / kimi / moonshot / wenxin / doubao / hunyuan / minimax / gemini / ollama / siliconflow / openrouter / groq | `openai_compat` |
| custom_openai（旧别名） | `openai_compat`（默认路径，行为与旧 OpenAI 兼容一致） |
| claude | `anthropic_messages` |
| dall_e / seedream / jimeng / custom_openai_image | `openai_compat` |
| sd_comfyui / comfyui | `comfyui_workflow` |
| flux | `bfl_async` |
| openai_tts / volcengine_doubao / custom_openai_tts | `openai_compat` |
| azure_tts | `azure_speech` |
| cosyvoice | `cosyvoice_http` |
| edge_tts / edge | `edge_speech` |
| minimax_tts | `minimax_t2a` |
| kling | `kling_async` |
| hailuo | `hailuo_async` |

- 新增 OpenAI 兼容厂商（DeepSeek/Qwen/OpenRouter/Agnes/自定义端点）SHALL 只需 provider + model 两行数据，不新增代码。
- 聚合供应商同一 `base_url` 下：LLM / IMAGE / TTS / VIDEO 默认均用 `openai_compat`（按 `model_type` 分派端点），需要时由 `AIModel.api_protocol` 覆盖为 `openai_responses`/`anthropic_messages`/`gemini_generate` 或 `custom` 实现；provider 默认协议只作为未覆盖时的兜底。
- Gemini generateContent 适配器：
  - 请求：`contents`（内部消息 → role user/model + parts；tool_result → functionResponse）、`systemInstruction`、`generationConfig`（`temperature`、`topP`←`top_p`、`maxOutputTokens`←`max_tokens`、`responseMimeType`←`response_format=json_object`）、`tools.functionDeclarations`；`parameters` 须按 Gemini OpenAPI Schema 子集清洗（剥离 `$schema`/`$ref`/`additionalProperties`/`anyOf` 等不支持关键字，项目内置工具即含 `additionalProperties`），无法表达时记警告并降级，不原样透传；API Key 走 `x-goog-api-key` 头，不放 URL 查询串。
  - 响应：拼接 `candidates[].content.parts[].text`；`functionCall` 转内部 `tool_use`；`finishReason=MAX_TOKENS` → `stop_reason=max_tokens`；`usageMetadata.promptTokenCount/candidatesTokenCount` → 统一 usage。
  - 路径：`POST /v1beta/models/{model}:generateContent`；`base_url` 已含 `/v1beta` 时由 resolver 去重，不重复拼接。`{model}` 在拼入路径前 SHALL 经共用 `validate_model_name_for_path`（`^[A-Za-z0-9._-]+$`，长度 ≤128，拒绝 `.`/`..`）；不合法时抛 `invalid_model_name`，不发起请求。
  - 旧 `adapter_type="gemini"` 保持 `openai_compat`（既有 OpenAI 兼容端点）；原生 Gemini 只在显式 `api_protocol="gemini_generate"` 时使用。
- OpenAI Responses 适配器：
  - 请求：`input`（由内部 content-block 消息转换；user→input_text/input_image，assistant 文本→output_text，tool_use→function_call，tool_result→function_call_output）、`instructions`（system）、`max_output_tokens`（规范名 `max_tokens`）、`text.format`（规范名 `response_format`）、`tools`、`temperature`、`top_p`。
  - 响应：优先 `output_text`，否则拼接 `output[].content[].type=output_text`；`function_call` 项转 `tool_use` block；`usage.input_tokens/output_tokens`；`status=incomplete` 且 `incomplete_details.reason=max_output_tokens` → `stop_reason=max_tokens`。
  - `chat` 必须支持工具调用（创作助手依赖）；`generate` 支持单轮；流式可后置，默认降级为一次性 `generate`。
  - 测试用隔离 fake `/responses` 端点覆盖 generate、工具调用、错误 envelope、usage。
- OpenAI Videos 适配器：
  - 创建 `POST /videos` 为 **multipart/form-data**：`prompt`、`model`、`seconds`←`duration`、`size`←按契约映射 `aspect_ratio`、`input_reference`←参考图**文件**（先经 SSRF 校验的安全下载/读取转 multipart 文件，不是直接传 URL）；返回任务 id；轮询 `GET /videos/{id}` 至 completed/failed；`GET /videos/{id}/content` 下载字节（重定向逐跳校验）。
  - `seconds` 仅发送契约声明且属上游合法集合（官方为 4/8/12）的值；越界/未声明按协商记 `param_invalid`/`param_unsupported`，不猜测。`size` 取值优先级：契约直接声明 `fields.size` 时用其枚举值；否则仅按官方可核实映射表 `9:16 → 720x1280`、`16:9 → 1280x720`、`4:7 → 1024x1792`、`7:4 → 1792x1024` 映射 `aspect_ratio`；无映射不下发并记 `param_unsupported`，未声明不下发。
  - 异步语义与 `kling_async`/`hailuo_async` 对齐（提交→轮询→下载），复用任务超时/重试与失败分类；不在请求内同步等待。
  - 未在契约声明的 `seconds`/`size` 不下发，不猜测上游合法值；真实上游验证列为待办。

被否决的替代：
- **继续按厂商加别名**（现状）：20 个别名指向同一实现，接新厂商仍改代码，且协议错误无法在配置层发现。
- **同一端点建多个 provider（每种模态/协议一个）**：把耦合藏到运维步骤，凭证/限流/熔断重复配置；仅在无法指定模型级协议时作为临时方案。
- **provider 级 `adapters` map**：可行但配置面更大；模型级协议覆盖更精确，模型本来就是调用单位。
- **探测结果自动回写/自动切换协议**：同一 base_url 的端点形态无法靠探测权威区分，误判会静默改写配置；探测只作建议、由用户显式确认（见 D14）。

### D3 发现：类型是建议，不是推断

`fetch_provider_models()` 的 `models[]` 增加：

```json
{
  "model_name": "agnes-image-2.1-flash",
  "display_name": "agnes-image-2.1-flash",
  "suggested_model_type": "IMAGE",
  "suggested_protocol": "openai_compat",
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
    {"model_name": "agnes-2.5-flash", "model_type": "LLM", "api_protocol": "openai_compat"},
    {"model_name": "agnes-image-2.1-flash", "model_type": "IMAGE", "api_protocol": "openai_compat"},
    {"model_name": "heygen-voice-1-turbo", "model_type": "TTS", "api_protocol": "openai_compat"}
  ]
}
```

- `models` 优先；每项 `model_type` 必须是 `LLM/IMAGE/TTS/VIDEO`，可选 `api_protocol` 必须存在且与类型同能力族；缺省继承 `provider.api_protocol`。
- 兼容 `model_names: [...]`：按 provider 默认类型导入，响应 `warnings` 含 `legacy_default_type`，并建议前端迁移到 `models`。
- 两者都缺失：`400 selection_required`，**不再默认导入全部**。
- 已存在的 `(provider, model_name)` 跳过；若已有类型或协议与新请求不同，返回 `conflicts: [{model_name, existing, requested}]`，不静默改类型/协议。
- `existing` 保持字符串数组（向后兼容）；新增 `existing_models` 返回 `{model_name, model_type, api_protocol, is_active}`，供前端按模态/协议分组、标记已导入/已下线。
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
  - 将真实图像/视频模型 PATCH 为对应 `model_type`，并设置模型级 `api_protocol`（如 `openai_compat` / `kling_async`）；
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
  - `manual`：管理员 PATCH/AIModel 写入，`strict` 必须显式给出（不提供隐式默认），关闭需写 `strict=false`。
  - 写侧：落库的 `source` SHALL 属于上述三值；管理员写入（POST/PATCH）由服务端归一为 `manual`（提交值不参与存储，缺失也写 `manual`），客户端 SHALL NOT 伪造系统来源；发现/导入由系统按来源写入。
- `strict` 在 `schema_version=1` 中为**必填布尔**：导入与 PATCH 时缺失或非布尔返回 400；无 `parameters` 的模型不要求该键。
- 兼容底线：没有 `parameters` 的模型，调用路径与现在完全一致；`strict=false` 同理。

### D11 发现：按协议选择来源，缺字段不猜

| 协议 | 发现来源 | 映射 |
|---|---|---|
| `openai_compat`（LLM，诊断标签 `openai_chat`）/ `openai_responses` | `GET {base_url}/models` | `supported_parameters[]` → `fields[name]={type:any}`；`tools` → `supports_tools=true`；`architecture.input_modalities` 含 image → `supports_vision=true`；`context_length` / `top_provider.max_completion_tokens` → `limits` |
| `anthropic_messages` | `GET {base_url}/v1/models` | 无参数元数据 → 无 `parameters`（旧行为） |
| `gemini_generate` | `GET {base_url}/v1beta/models` | `models[].name` 去 `models/` 前缀；`displayName`/`inputTokenLimit`/`outputTokenLimit`/`supportedGenerationMethods`；`inputTokenLimit`→`limits.context_window`、`outputTokenLimit`→`limits.max_output_tokens`；无 `supported_parameters` 时不猜 |
| `openai_compat`（TTS） | OpenRouter 主机：`GET {base_url}/audio/speech/models`；否则静态 | `output_modalities[].supported_parameters` → `fields`；`voice`→`voice_id`；`input_modalities` 原样 |
| `openai_compat`（IMAGE） | 静态目录 | 按模型声明 `size/n/quality/style/response_format` |
| 其他专有协议 | 静态目录 | 按适配器实际消费字段声明 |

- TTS live 仅当生效协议为 `openai_compat`（TTS 能力）且 base_url host 为 `openrouter.ai` 时尝试；404/解析失败回退静态，不影响整体发现。
- 目录分页：Anthropic `/v1/models`（`has_more`/`last_id`）与 Gemini `/v1beta/models`（`pageToken`/`nextPageToken`）按上游游标翻页，每目录最多 4 页、总量 ≤`_LIVE_MODELS_CAP`（200）；截断时发现响应标 `models_truncated=true`（任一目录存在未读取的下一页或达到 200 条上限；恰好 200 且无下一页为 false），不静默丢模型。Anthropic 目录请求必须带 `x-api-key` 与 `anthropic-version: 2023-06-01`（与现有 `_live_claude_models` 一致）。
- `base_url` 版本段约定与适配器一致：`openai_compat`（LLM/IMAGE/TTS/VIDEO）与 `openai_responses` 的 base_url 含版本段（如 `.../v1`）；`anthropic_messages` 的 base_url 为 host 根，适配器/发现拼 `/v1/...`；`gemini_generate` 的 base_url 已以 `/v1beta` 结尾时去重。**适配器、发现与探测** SHALL 共用同一个 `join_api_url(base, protocol, path)` helper（含 Claude 适配器），禁止各自字符串拼接；探测对已保存 provider 使用同一归一，避免"探测通过、运行失败"。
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

- `POST /api/ai-gateway/providers/{id}/probe/`：已保存 provider，使用其平台 Key 与库内 `base_url`（忽略请求体 `base_url`）；custom 属主凭证解析另立 change，取不到平台 Key 时返回 400 `no_credential`，不发起无凭证探测（避免把缺凭证误判为上游鉴权失败）。
- `POST /api/ai-gateway/providers/probe/`：未保存，body `{base_url, api_key, visibility}`；仅 admin；key 仅用于本次探测，不入库、不回显、不写日志。未保存探测使用临时目标对象，且 SHALL NOT 享受 `SAFE_FETCH_ALLOWED_HOSTS` 白名单豁免（白名单只绑定已保存 provider）：`safe_request`/`safe_stream` SHALL 增加 `allow_whitelist: bool = True` 关键字参数，白名单判定改为 `allow_whitelist and _provider_whitelisted(provider)`，未保存探测传 `allow_whitelist=False`（临时对象无论 host 是否命中白名单一律走公网校验）；已保存探测与其余调用方不传该参数，行为不变。`visibility` 仅用于返回建议/前端预填语义，不影响 SSRF 与权限判定；`base_url` 为空/非法 URL、`visibility` 非 `platform/custom` 时 SHALL 返回 400（400 `invalid_probe_target`）。
- 请求可选 `{deep: bool, deep_model?: str}`；`deep` 默认 `false`；`deep_model` 必须是非空字符串、长度 ≤128 且匹配 `^[A-Za-z0-9._-]+$`（且不等于 `.`/`..`；类型/空值/非法字符 400 `invalid_deep_model`），提供时直接作为深探测模型，不要求命中目录；含 `/` 的聚合模型名不能用作显式 `deep_model`，自动选择仍可使用目录中的模型名。未保存探测响应回显请求 `visibility`；已保存探测回显 `provider.visibility`；均仅用于前端预填/展示，不影响 SSRF 与权限判定。

**URL 归一**

探测与发现、适配器共用 `join_api_url(base, protocol, path)`（禁止各自字符串拼接）：

- `openai_chat` / `openai_responses`：`base_url` 按既有适配器约定视为含版本段（如 `.../v1`），直接拼 `/chat/completions`、`/responses`；探测不自动补版本段，避免与调用期行为不一致。若 `openai_chat` 与 `GET /models` 均 404（`/responses` 单独 404 不触发，该端点在很多聚合商本就缺失），响应附 `warnings:["base_url_may_miss_version"]` 提示检查 base 是否缺版本段。
- `anthropic_messages`：base 末尾为 `/v1` 时先剥离，再拼 `/v1/messages`、`/v1/models`，避免 `/v1/v1/...`。
- `gemini_generate`：base 已以 `/v1beta` 结尾时去重，否则拼 `/v1beta/models`。
- 已保存与未保存探测使用同一套归一；若 Anthropic base 存成 `.../v1`，探测、发现与调用都去重，不出现 `/v1/v1/`。

**探测矩阵**

| 协议 | 探测请求 | 判定 compatible 的证据 |
|---|---|---|
| `openai_chat` | `POST {base}/chat/completions` body `{}` + `Authorization: Bearer` | 400/422 且错误含 model/messages |
| `openai_responses` | `POST {base}/responses` body `{}` + `Authorization: Bearer` | 400/422 且错误含 model/input |
| `anthropic_messages` | `POST {base}/v1/messages` body `{}` + `x-api-key` + `anthropic-version` | 400/422 且 Anthropic 错误 envelope（含 model/messages/max_tokens） |
| `gemini_generate` | `GET {base}/v1beta/models` + `x-goog-api-key` | 200 且 JSON 含 `models[]`；每个 model 有 `name` |
| 目录 | `GET {base}/models` + `Authorization: Bearer` | 200 且 JSON 含 `data[]`；解析 model id 与可选元数据 |
| 目录 | `GET {base}/v1/models` + `x-api-key` + `anthropic-version` | 200 且 `data[]`；仅作模型目录，**不单独作为** `anthropic_messages` 证据（OpenAI 兼容网关同样提供该目录） |

- `status`：`compatible` / `auth_required` / `quota_limited` / `not_found`（404/405）/ `unsupported`（其它 4xx/5xx 或无法判定）/ `error`（网络/超时）。目录行（3 个 GET）与协议 POST 行复用同一状态分类函数，目录请求的非 200 响应同样按 401/403→auth_required、402/429→quota_limited、404/405→not_found、其余 4xx/5xx→unsupported 归类，不设独立目录状态枚举。
- 认证分类按证据（只读取错误结构，不回显响应体）：401/403；或 400 且错误含 Gemini `API_KEY_INVALID` / `PERMISSION_DENIED`（Gemini 对无效 key 常返 400）→ `auth_required`。
- 额度/限流分类：402（如 OpenRouter 余额不足）或 429（含 `insufficient_quota`）→ `quota_limited`，evidence 区分 `insufficient_quota` / `rate_limited`；该协议计入 `recommendation`（可与 compatible 并列），同时在 `recommendation_limited` 中列出；不标 `usable`，不误报 `unsupported`。
- 默认 `{}`/最小非法请求：**不产生生成内容、不计费**；POST 协议只有特征性 400/422 校验错误才算 compatible；POST 返回 200 表示空请求被接受（无法证明协议且可能已有副作用），标 `unsupported` 并提示用 `deep=true` 确认；目录 GET 的 200 + 预期形状是 valid 证据。普通 500/网关错误不算。
- `deep=true`：仅对四种 LLM 协议，且只对浅探测为 `compatible` 的协议执行（`auth_required` 记 `deep_skipped_auth`、`quota_limited` 记 `deep_skipped_quota`、其它非 compatible 记 `deep_skipped_incompatible`）；模型选择优先使用显式 `deep_model`（admin-only，不要求命中目录），否则按协议过滤后取首个可用 chat 模型：Gemini 要求目录项 `supportedGenerationMethods` 含 `generateContent`；OpenAI 系目录排除名称含 embedding/whisper/tts/dall-e/image/video/sora/moderation/transcribe/rerank 的项；Anthropic 目录首项；Gemini 候选在拼入路径前须通过 `validate_model_name_for_path`，不合格则跳过，不降级为任意字符串。1-token 请求参数按协议：`openai_chat`/`anthropic_messages` 用 `max_tokens=1`，`openai_responses` 用 `max_output_tokens=1`，Gemini 用 `generationConfig.maxOutputTokens=1`。成功标 `usable=true`（`deep_status=usable`）；失败标 `usable=false`（`deep_status=failed`）；未提供 `deep_model` 且目录为空/无候选时 `deep_status=unavailable`（兼容既有 `deep_unavailable` 文案），不猜模型名。每项 `usable` 仅在 deep 实际执行时给布尔值，跳过/未执行时省略；`deep_status` 仅在 `deep=true` 时出现；`deep_model` 仅在该项实际发起深探测请求时回显所用模型名，unavailable/skipped 时不回显。IMAGE/TTS/VIDEO 不做深度生成。deep 会发送真实 1-token 请求，可能产生极小额输入 token 费用，必须由调用方显式开启。
- 浅探测基础请求数 ≤6（3 个协议 POST + 3 个目录 GET）；目录翻页额外最多 3 次/目录（每目录 ≤4 页，合计 ≤15 逻辑请求），计入总时长；`deep=true` 额外最多 4 次（每种 LLM 协议 1 次）。请求预算按**逻辑探测请求**计（每项从首跳到拿到非 3xx 最终响应为一次）；重定向逐跳校验（≤3 跳，`safe_request` 内部实现）产生的额外出站请求 SHALL NOT 计入该预算，但每一跳都消耗同一单项超时（8s）与总时长（≤20s）预算——即预算上限约束探测项数与上游调用规模，`safe_request` 的逐跳机制保证安全校验不被预算压缩省略。单项超时 8s；并发探测（`concurrent.futures`）但总时长 ≤20s；走 `safe_request`（重定向逐跳校验，≤3 跳，跳内网拒绝），错误分类脱敏。

**返回**

```json
{
  "base_url": "https://aggregator.example/api/v1",
  "visibility": "platform",
  "probes": [
    {"family": "LLM", "protocol": "openai_chat", "endpoint": "/chat/completions", "status": "compatible", "http_status": 400, "evidence": "validation_error:model"},
    {"family": "LLM", "protocol": "gemini_generate", "endpoint": "/v1beta/models", "status": "compatible", "http_status": 200, "evidence": "catalog:models[]"},
    {"family": "LLM", "protocol": "openai_responses", "endpoint": "/responses", "status": "not_found", "http_status": 404}
  ],
  "models": [
    {"model_name": "gemini-2.5-flash", "suggested_model_type": "LLM", "suggested_protocol": "gemini_generate", "model_type_source": "upstream_metadata", "confidence": "high", "capabilities": {}},
    {"model_name": "agnes-2.5-flash", "suggested_model_type": "LLM", "suggested_protocol": "openai_compat", "model_type_source": "name_heuristic", "confidence": "low", "capabilities": {}}
  ],
  "models_source": ["openai_catalog", "gemini_catalog"],
  "models_truncated": false,
  "recommendation": "openai_compat+gemini_generate | openai_compat | manual",
  "recommendation_limited": [],
  "warnings": ["probe_no_generative_model"]
}
```

deep=true 时每项追加（仅实际执行的协议）：
```json
{"protocol": "openai_chat", "usable": true, "deep_status": "usable", "deep_model": "gpt-4o-mini"}
```

- 模型合并：三个目录来源按 `model_name` 去重；Gemini 目录的 `name` 去 `models/` 前缀并建议 LLM+`gemini_generate`（`supportedGenerationMethods` 含 `generateContent` 才建议可生成）；OpenAI 兼容目录按名称/元数据给建议，未知保持 null；`GET /v1/models` 目录仅在 `anthropic_messages` 探测为 compatible 时建议 LLM+`anthropic_messages`，否则 `suggested_protocol=null`（该目录不单独证明协议）。
- `models_source` 为数组，元素取值 `openai_catalog`（`/models`）/ `v1_catalog`（`/v1/models`）/ `gemini_catalog`（`/v1beta/models`），按命中目录去重列出（可能为空数组）；`v1_catalog` 仅作 Anthropic 目录，OpenAI 兼容目录由带版本段的 base 通过 `/models`（Bearer）获取，不复用 `/v1/models` 作为 OpenAI 证据。`models_truncated` 为 true 当且仅当任一目录存在未读取的下一页（上游游标非空）或达到 200 条总量上限；恰好 200 条且上游已无下一页时为 false；多目录取并集。
- Gemini 目录 200 但无含 `generateContent` 的模型时，gemini_generate 仍为 `compatible`（协议存在）并附 `warnings:["probe_no_generative_model"]`；该目录不产生可生成建议。
- 探测结果**只读**：不更新 provider/api_protocol、不创建 AIModel、不覆盖已有配置；导入仍走显式 `models`。
- 全部不匹配：`recommendation="openai_compat"`（若 `/models` 有 OpenAI 形状数据；旧 `custom_openai` 别名）或 `manual`；前端引导手动选 `openai_compat` 实现/填模型，不自动创建。
- 安全：未保存探测的 `api_key` 仅用于请求头；错误响应体不回显；审计只记 provider/base_url/协议状态，不记 key；未保存探测不受 `SAFE_FETCH_ALLOWED_HOSTS` 白名单豁免。

**与已有 discovery 的关系**

- 探测只回答“四种 LLM 协议中哪些可用 + 有哪些 LLM 模型”；`fetch_provider_models` 负责把某个已选协议/类型的模型目录拉全并映射元数据（含 TTS/IMAGE/VIDEO）。两者共用 `model_catalog` 的解析 helper，避免两套解析。
- `GET /providers/{id}/models/` 保持现有契约（按 provider.api_protocol 拉取）；探测响应另加 `suggested_protocol`，导入时落到 `AIModel.api_protocol`。

## 5. 测试矩阵

| 类别 | 用例 |
|---|---|
| 发现 | 混合模态 catalog：建议类型正确/未知保持 null；不静默标 LLM；existing_models 带类型且 existing 字符串数组兼容 |
| 导入 | 显式选择；缺选择 400；legacy model_names 警告；类型冲突报告；幂等；计数准确 |
| 路由 | LLM 链只选 LLM；无匹配返回 `no_model_for_capability`；旧错标数据被跳过并记录事件；不产生 CostRecord |
| 配置 | 四个槽位 + failover + assistant 类型错误 400；PATCH 只校验提交字段；正确类型通过 |
| 生命周期 | 唯一约束；被引用删除 409 带 references；批量 enable/disable/delete；未引用可删 |
| 协议 | 同一协议服务多个厂商；model 协议覆盖优先于 provider；旧 adapter_type 别名归一；协议与能力不匹配报错；聚合 provider 同 base_url 多协议 |
| 协议探测 | 四种 LLM 线格式（诊断标签 openai_chat/openai_responses/anthropic_messages/gemini_generate）假端点返回 400/200/404/401/402；compatible/auth_required/quota_limited/not_found 判定；Gemini 400 `API_KEY_INVALID`；`/v1/models` 不单独证明 Anthropic；目录认证头（`/models` Bearer、`/v1/models` x-api-key + anthropic-version）；base_url 版本段归一与分页截断；deep 过滤、`deep_model` 覆盖与跳过状态（Responses 用 `max_output_tokens`）、非法 `deep_model` 400；`recommendation_limited`/`models_source` 数组；`probe_no_generative_model`；`base_url_may_miss_version`；`use_deep_probe`；总请求数/超时上限；浅探测零生成零计费；未保存探测不落 key、不绕 SSRF 白名单；403/401；全不匹配 recommend openai_compat/manual |
| openai_compat 路径覆盖（旧 custom_openai 别名） | 路径覆盖合法/非法（`..`/`://`/`#`/`\`/百分号编码）；默认路径回退；仅 OpenAI 线格式 |
| OpenAI Responses | generate 解析 output_text/usage；chat 工具调用映射；`max_tokens→max_output_tokens`、`response_format→text.format`；错误 envelope |
| Gemini generateContent | 请求 contents/systemInstruction/generationConfig 映射；functionCall/tool_use；usageMetadata；finishReason；工具 schema 清洗；错误 envelope |
| OpenAI Videos | 创建 multipart `seconds`/`size`（映射表含 9:16→720x1280 等；未知比例不下发）/`input_reference` 文件映射；轮询 completed/failed；content 下载；未声明参数不猜 |
| 参数契约 | LLM supported_parameters/limits/modalities 映射；TTS voice/format；缺失不猜；非法手工 schema 400 |
| 协商 | strict 裁剪/默认/替换；voice_substituted；无契约逐字节兼容；TTS 不补 speed/mp3；tools 不被静默裁剪 |
| 音频 | pcm→wav 头/采样率；RIFF 不二次封装；ffprobe 可读（模拟） |
| 指纹 | 契约摘要变化 → 指纹变化；同契约稳定 |
| 纵向 | fake OpenRouter TTS：发现→导入→配方→TTS；fake LLM 参数裁剪；fake Responses/Gemini 端点 |
| provider test | model_id 指定；默认只选 provider_type 匹配模型；无匹配明确错误；回显协议 |
| 迁移 | 空库/既有库迁移；重复数据迁移失败提示；审计命令输出 |

## 6. 实施顺序

1. P0：路由类型匹配 + 无任意回退 + 配方校验（不改 schema，先止住错误调用）。
2. P1：发现建议 + 显式导入 + `existing_models` 兼容扩展（API 契约）。
3. P2：唯一约束/迁移 + 删除保护 + 批量端点 + 审计命令。
4. P3：协议注册表 + `api_protocol`/`protocol_config` 字段/别名 + OpenAI Responses/Videos/Gemini + provider test model_id + 多模态/多协议验证。
5. P4：参数契约（发现映射/静态目录）+ 运行时协商 + PCM 归一 + 纵向 smoke。
6. P5：四种 LLM 线格式探测（已保存/未保存）+ 模型目录合并 + `openai_compat` 兜底 + 零计费/安全测试。
7. 文档、全量回归、门禁。
