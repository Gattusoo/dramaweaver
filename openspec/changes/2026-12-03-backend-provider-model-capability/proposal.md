# Proposal: 供应商模型能力分型、协议适配与生命周期（protocol-first routing, parameter contracts）

> ❄️ **冻结（2026-12-07）**：MVP 期间暂停归档推进；P0–P5 已全部实施（66/66），协议 delta 已按 D-034 五族化修订，剩真实上游验证台账（截止 12-20）；metadata 前置已于 2026-12-08 归档。待 `2026-12-07-backend-shortplay-agent-mvp` 结论落地后恢复评估。见 D-032/D-034。五族化修订已于 2026-12-08 通过 fresh-eyes 复审（PASS，B1–B4/N1–N5 关闭）。

> 状态：P0–P5 已实施（66/66 任务，2026-12-06 验收）；**未归档**（metadata 已于 2026-12-08 归档；仍待 MVP 结论；delta 已按 D-034 五类协议家族修订）。2026-12-03 立项。
> 本变更定义后端契约与实施任务；前端模型选择/批量管理界面由 `shortplayweb` 仓库按此契约另立 change。

## Why

2026-12-03 接入 Agnes 聚合供应商与 OpenRouter/HeyGen TTS 时暴露的不是单点故障，而是五层耦合：

1. **发现层**：`_live_openai_models()` 把 `/models` 返回的每一项硬编码为 `model_type="LLM"`。聚合端点同时返回 `agnes-image-*`、`agnes-video-*`，导入后全部变成 LLM 模型。
2. **路由层**：`global_fallback()` 先按 `provider_type` 选供应商、按 `model_type` 选模型，选不到时回退到该供应商任意 active 模型。误标模型会进入真实 LLM 调用链。
3. **配置层**：`AgentConfigSerializer` 的 `llm_model_id` / `image_model_id` / `tts_model_id` / `video_model_id` 使用 `AIModel.objects.all()`，不校验模型类型；可以把图像模型配成 LLM 主模型。
4. **生命周期层**：`AIModel` 没有 `(provider, model_name)` 唯一约束；被 `AgentConfig` 引用的模型删除时 FK 为 `SET_NULL`，会静默清空配方字段，不报错、不提示。
5. **适配器层**：适配器按**厂商**分型而不是按**协议**分型。`_ADAPTER_MAP` 里约 20 个厂商名（openai/deepseek/qwen/zhipu/kimi/gemini/openrouter/...）全部指向同一个 OpenAI 兼容实现，每接一个兼容厂商仍要新增别名；TTS/IMAGE 同样把厂商与协议混在一起。适配器又按固定默认值拼请求（TTS 恒发 `response_format=mp3`、`speed=1`），没有模型级参数契约。结果是：新增 OpenAI 兼容厂商要改代码；接入只支持 `pcm` 的模型时格式不匹配；错误协议配置（如把 OpenRouter TTS 配成 `custom_openai` 的 LLM 适配器）无法在协议层发现。

现有 `2026-12-03-backend-provider-model-metadata` 只负责展示元数据（context/free/vision）透传，并明确不推断模态；它不能解决类型错标、错误路由、模型管理和参数适配问题。

真正要解决的是：**接入一个多模态聚合供应商后，系统能按能力挑选、正确标注、按协议调用、安全路由、管理模型全生命周期，并按模型声明的参数契约发起调用。**

## What Changes

### 1. 能力优先路由（capability-first routing）

- 路由候选 SHALL 以 `AIModel.model_type` + `capabilities` 为匹配键，而不是 `AIProvider.provider_type`。
- `provider_type` 保留为默认值/历史提示/展示字段，不再作为模型能力过滤条件；一个 provider 下可以存在多种 `model_type` 的模型。
- 删除 `global_fallback()` 的“任意 active 模型”回退：没有匹配类型的模型时跳过该 provider，整条链为空时返回 `no_model_for_capability`（带 requested type 与可用模型摘要）。
- 主模型/配方 failover 中类型不匹配的模型：运行时跳过并记录 `model_capability_rejected` 事件；保存配置时由序列化器拒绝。

### 2. 模型发现与导入契约

- 实时发现返回 `suggested_model_type`（可空）、`suggested_protocol`（可空，协议族须匹配类型）、`model_type_source`（`upstream_metadata` / `name_heuristic` / `unknown`）、`confidence`（`high` / `low` / `none`）；**SHALL NOT** 把无法判断的模型静默标成 LLM。
- 导入 SHALL 接受显式选择 `models: [{model_name, model_type, api_protocol?}]`；未提供任何选择时返回 `400 selection_required`，不再默认导入全部。`api_protocol` 缺省继承 provider，非空时校验协议族与 `model_type` 匹配。
- 兼容旧 `model_names`：按 provider 的默认类型导入，并在响应 `warnings` 标注 `legacy_default_type`；新前端必须使用显式类型。
- `GET /providers/{id}/models/` 保持 `existing: [str]` 兼容，新增 `existing_models: [{model_name, model_type, api_protocol, is_active}]`，供前端按模态/协议分组与标记。
- 目录（发现结果）与启用（AIModel）保持两层，不在发现阶段写库。

### 3. 配置期类型校验

- `AgentConfig` 写入时校验：`llm_model_id` / `image_model_id` / `tts_model_id` / `video_model_id` / `assistant_model_id` 必须分别匹配 `model_type=LLM/IMAGE/TTS/VIDEO/LLM`；四个 `*_failover` 与 `assistant_failover` 中的每个模型必须与对应类型一致。
- 校验失败返回 400 字段级错误，带模型名与期望类型；沿用既有 `is_model_usable_for_user` 的权限/启用检查。
- `assistant_models` 已有 `model_type=LLM` 校验，保持并补 failover 覆盖。

### 4. 模型生命周期

- `AIModel` 增加 `(provider, model_name)` 唯一约束；应用层先校验，数据库约束兜底。
- 删除被引用模型时：检查 `AgentConfig` 主模型、四个 failover、`assistant_model` / `assistant_failover` / `assistant_models`；被引用返回 `409 model_in_use` + `references`，要求先解除引用；**SHALL NOT** 静默 `SET_NULL`。
- 新增批量操作 `POST /api/ai-models/bulk/`：`{ids, action: enable|disable|delete}`；delete 复用引用保护，enable/disable 幂等。
- `is_active=false` 是常规下线路经；硬删仅用于未被引用的错误导入数据。

### 5. 协议优先的适配器与 Provider 配置

- 适配器按**五类协议家族**分型，不按厂商或能力：`openai_compat`（OpenAI 兼容，服务 LLM / IMAGE / TTS / VIDEO，按能力分派 chat/images/audio/videos 端点，路径可经 `protocol_config` 覆盖）、`openai_responses`、`anthropic_messages`、`gemini_generate`（三者仅 LLM）、`custom`（厂商专有单能力实现：`comfyui_workflow` / `bfl_async` / `azure_speech` / `cosyvoice_http` / `edge_speech` / `minimax_t2a` / `kling_async` / `hailuo_async`）。
- 协议与能力**正交**：`openai_compat` 一族服务四类能力；旧按能力协议名（`openai_chat` / `openai_images` / `openai_audio_speech` / `openai_videos` / `custom_openai`）仅作写入别名归一为 `openai_compat`；`custom` 是家族分组键，不可写（`unknown_protocol`）。协议不支持请求能力时返回 `protocol_capability_mismatch`。
- 旧 `adapter_type="gemini"` 仍归一为 `openai_compat`（既有的 Gemini OpenAI 兼容端点行为）；原生 Gemini generateContent 需显式 `api_protocol="gemini_generate"`，不静默切换。
- Provider 只承担连接（base_url / 凭证 / 限额 / 优先级 / 默认协议）；`AIProvider.api_protocol` 记录默认协议，`AIModel.api_protocol` 可覆盖。同一聚合 base_url 下混合模态模型默认共享 `openai_compat`，无需逐模型指定协议；仅当某模型使用 `custom` 实现（如 `edge_speech`）时显式覆盖。`AIProvider.protocol_config`（JSON，可空）仅承载 `openai_compat` 的路径覆盖（models/chat/images/audio/videos），不引入任意 wire-format 脚本。
- 兼容：既有 `adapter_type` 的厂商别名（openai/deepseek/qwen/.../custom_openai、dall_e/seedream/jimeng、openai_tts/volcengine_doubao、kling/hailuo 等）保留为**兼容别名**，旧客户端可写、解析层归一为五类协议；旧数据无需改写即可运行。新增 OpenAI 兼容厂商 SHALL 只需建 provider + model，不新增适配器代码。
- 新增协议探测：保存/填写 base_url 后，可探测该端点实际支持四种 LLM 线格式中的哪些（诊断标签 `openai_chat` / `openai_responses` / `anthropic_messages` / `gemini_generate`）并拉取可用模型；`recommendation` 输出五族标识。探测默认零计费（用 `{}`/最小非法请求，按 400/422 校验错误确认端点存在；Gemini 以模型目录确认），可选对 LLM 做 1-token 深度探测；结果只作建议，不回写配置、不自动导入。IMAGE/TTS/VIDEO 专用端点不参与探测。
- `build_adapter(provider, model=None)` 解析顺序：`model.api_protocol` → `provider.api_protocol` → 兼容 `adapter_type` 别名 → 按请求能力默认；协议必须与请求能力匹配，不匹配抛 `protocol_capability_mismatch`。
- 新增 `openai_responses` 协议适配器：generate / chat / tools / usage 映射；流式可后置。用于 OpenAI Responses 及兼容端点，不再为每个厂商新增适配器类。
- provider 连通性测试支持 `model_id`；未指定时只选与 `provider_type` 匹配的模型，避免再次命中错误类型/遗留模型；响应回显实际协议与模型。

### 6. 迁移与兼容

- 新迁移：新增 `AIProvider.api_protocol`、`AIProvider.protocol_config`、`AIModel.api_protocol`（均可空/默认空）与 `(provider, model_name)` 唯一约束；`adapter_type` 保留为兼容字段，不回写既有 `model_type`，不删除数据。旧 `adapter_type` 值在解析层归一为协议，不要求数据迁移。
- 新增 `python manage.py audit_model_capabilities`：只读报告类型错标、重复模型名、被引用模型、非法协议；支持 `--provider` 与 `--json`。
- 现有误标模型由管理员通过 PATCH 修正或批量下线；在修正前，严格路由保证它们不会被错误能力调用。
- 本次不改变计费、成本、任务类型；`CostRecord.provider_type` 仍按实际调用能力记录。

### 7. 模型参数契约与运行时协商（全模态）

- 在 `AIModel.capabilities.parameters` 中约定统一参数契约（不新增表字段）：`schema_version / source / strict / input_modalities / output_modalities / limits / fields`；`fields` 使用 Gateway 规范名（`voice_id`、`response_format`、`size`、`duration`、`max_tokens` 等），支持 enum / integer / number / boolean / string / any 与 default / min / max / required。协议适配器负责把规范名映射为各自线名（如 Responses 的 `max_tokens` → `max_output_tokens`、TTS 的 `voice_id` → `voice`、Videos 的 `duration` → `seconds` 与 `aspect_ratio` → `size`；Videos 的 `size` 优先取契约声明的 `fields.size`，否则仅按官方映射表 `9:16→720x1280`、`16:9→1280x720`、`4:7→1024x1792`、`7:4→1792x1024`，无映射不下发）。
- 发现层按**协议家族 × 能力**选择来源：`openai_compat`（LLM 能力）/ `openai_responses` 走 `/models` 并解析 `supported_parameters`、`architecture.*`、`context_length`、`top_provider.max_completion_tokens`；`anthropic_messages` 走 `/v1/models`；`openai_compat`（TTS 能力，OpenRouter 主机）走 `/audio/speech/models`，解析 `output_modalities[].supported_parameters`（enum values，`voice` → `voice_id`）；其余协议使用静态目录。上游缺失即为未知，不猜测；无法解析则无契约。
- 静态 `KNOWN_MODELS` 按协议家族/能力分组，仅为官方文档可核实的模型声明参数（IMAGE/VIDEO/TTS）；自定义/未知模型保持无契约。
- 运行时按所选模型协商：`schema_version=1` 契约中 `strict` 为**必填布尔**（缺失或非布尔写入即 400），严格性显式、无隐式默认；落库的 `source` 属于 `upstream/static/manual`，管理员写入（POST/PATCH）由服务端归一为 `manual`（提交值不参与存储，缺失也写 `manual`），发现/导入由系统写入；`strict=true` 时只下发声明字段，非法/缺席值取默认或首值并产生结构化警告，未声明参数丢弃并记录；`strict=false` 或 `parameters` 缺席时保持现状（兼容自定义供应商）。
- TTS：声线不在声明枚举内时用默认/首声线并记录 `voice_substituted`；仅声明 `pcm` 时请求 `pcm` 并封装为 WAV（默认 24kHz/单声道/16-bit，可配置），保证既有 ffprobe 校验与合成链路可用；协商模式下不再补适配器默认 `speed=1`/`mp3`。
- 协商结果 `effective_params` / `warnings` 进入 Asset/TaskRecord metadata 与生成规格指纹；契约变化使旧指纹失效。

### 8. 协议探测与可用模型拉取

- 新增 `POST /api/ai-gateway/providers/{id}/probe/`（已保存 provider）与 `POST /api/ai-gateway/providers/probe/`（未保存：`{base_url, api_key, visibility}`，仅 admin，key 只用于本次探测、不落库、不回显）。填入 base_url 后即可检测，不要求先猜协议。
- 探测范围固定为四种 LLM 线格式：OpenAI 兼容（诊断标签 `openai_chat`，`POST /chat/completions`）、`openai_responses`（`POST /responses`）、`anthropic_messages`（`POST /v1/messages`）、`gemini_generate`（`GET /v1beta/models` 返回 `models[]` 即证明 Gemini 协议可用）；每种协议按约定携带认证头（OpenAI 系 `Authorization: Bearer`、Anthropic `x-api-key` + `anthropic-version`、Gemini `x-goog-api-key`）；目录请求同样携带认证头（`/models` Bearer、`/v1/models` x-api-key + anthropic-version、`/v1beta/models` x-goog-api-key）。`base_url` 按协议做确定性版本段归一（OpenAI 系沿用既有"base 含版本段"约定、不自动补；Anthropic 剥离末尾 `/v1` 后拼 `/v1/messages`；Gemini 去重 `/v1beta`），不靠多发请求试错。默认发送 `{}`/最小非法请求，按协议特征性 400/422 确认端点存在，**浅探测零生成、零计费**；可选 `deep=true` 仅对 LLM 用目录中按协议过滤后的 chat 模型（或显式 `deep_model`，须非空、≤128 且匹配 `^[A-Za-z0-9._-]+$`，否则 400 `invalid_deep_model`）发 1-token 请求（OpenAI 兼容（诊断标签 `openai_chat`）/`anthropic_messages` 用 `max_tokens`，`openai_responses` 用 `max_output_tokens`，Gemini 用 `maxOutputTokens`）验证真实可用（可能产生极小额输入 token 费用）。IMAGE/TTS/VIDEO 专用端点不在探测范围，仍按显式协议配置，并由既有模型发现接口拉取目录。
- 目录拉取：`GET /models`（OpenAI 兼容，带 `Authorization: Bearer`）、`GET /v1/models`（Anthropic，带 `x-api-key` + `anthropic-version`；仅作 Anthropic 目录，不复用为 OpenAI 证据）、`GET /v1beta/models`（Gemini，带 `x-goog-api-key`）；每目录按上游分页参数（`pageToken`/`nextPageToken`、`has_more`/`last_id`）最多取 4 页且总量 ≤200，截断时标 `models_truncated`（任一目录有未读下一页或达 200 上限；恰 200 且无下一页为 false）；结果按 `model_name` 合并去重，并给每项 `suggested_model_type` / `suggested_protocol` / `model_type_source` / `confidence`。
- 每项返回 `status`（`compatible` / `auth_required` / `quota_limited` / `not_found` / `unsupported` / `error`）、`http_status`、`endpoint`、`evidence`（分类文案，不回显响应体）。认证与额度按证据分类：401/403 或 Gemini `API_KEY_INVALID`/`PERMISSION_DENIED` → `auth_required`；402/429（含 `insufficient_quota`）→ `quota_limited`（端点已存在，不误报"不支持"；计入 `recommendation` 并在 `recommendation_limited` 标注）。
- 探测结果只作建议：不自动写 `api_protocol`、不自动导入模型；前端据此预选并走既有显式导入。若四种 LLM 线格式均不匹配，前端可引导选择 `openai_compat`（可配置路径）或手动填模型；任意 wire-format 的脚本化协议不在本变更。
- 安全：探测走 `safe_request`（SSRF/DNS rebinding 防护，重定向逐跳校验 ≤3 跳），每项超时 8s、浅探测基础请求数 ≤6（3 个协议 POST + 3 个目录 GET），目录翻页每目录额外 ≤3 次（合计 ≤15 逻辑请求）、总时长 ≤20s，`deep=true` 额外最多 4 次（每协议 1 次）；请求预算按逻辑探测请求计（每项含首跳至最终响应），重定向逐跳产生的额外出站请求不计入项数预算但消耗同一单项超时/总时长预算；未保存探测不享受 `SAFE_FETCH_ALLOWED_HOSTS` 豁免（`safe_request` 增 `allow_whitelist=False` 参数显式关闭），`visibility` 不影响安全决策；不记录 key 与响应体；探测端点仅 admin，普通用户/匿名负向用例必测；custom 用户自助探测另立 change（相邻缺口）。

## Non-goals

- 不建立通用模型注册表/市场；不引入模型版本、stage、alias 等 ML 平台能力。
- 不按模型名自动推断模态并作为权威结果；名称只作为低置信度建议，必须用户确认。
- 不删除 `AIProvider.provider_type`；保留兼容与展示。
- 不再按厂商扩展适配器别名；兼容别名保留但不得新增，新厂商不得新增厂商专属类。真正的专有协议除外（如 Kling/Hailuo 异步任务），按协议命名。
- 探测 SHALL NOT 自动改写 provider/model 配置，SHALL NOT 发送有效生成请求（默认零计费）；`deep=true` 仅限 LLM 1-token 探测。协议探测仅覆盖四种 LLM 线格式，不探测 IMAGE/TTS/VIDEO 专用端点。
- 不实现任意 wire-format 的用户脚本/DSL；`openai_compat` 只允许覆盖路径与少量头部，线格式仍须 OpenAI 兼容。完全专有协议需在 `custom` 家族用代码实现（另立 change）。
- 不实现前端界面；不处理自定义供应商 owner 自助发现/测试的权限扩展（见“相邻缺口”）。

## 相邻缺口（不在本变更）

`provider_models` / `provider_test` 仍使用 `get_api_key(provider)`，只读平台 Key；`visibility=custom` 的用户自建供应商没有平台 Key，且这些端点是 `IsAdminOnly`。因此**普通用户的自定义供应商目前无法自助拉取/测试模型**。这与凭证能力（`ai-gateway/credentials`）不一致，建议另立 change 处理：按 `resolve_api_key(request.user, provider)` 取有效凭证，并把 provider 级模型发现/测试/导入开放给 custom 行属主。本变更不扩大权限面，避免与凭证变更交织。

## Capabilities

- MODIFIED `ai-gateway/routing-failover`：能力优先的三层路由与 A+B 降级链。
- MODIFIED `ai-gateway/provider-management`：AIModel 类型校验/生命周期；模型发现与导入的类型契约；模型参数契约；协议探测与可用模型推荐。
- MODIFIED `ai-gateway/adapters`：五类协议注册表（不按厂商/能力分型）、`openai_compat` 路径覆盖（旧 `custom_openai` 别名）、OpenAI Responses / OpenAI 兼容 Videos 能力 / Gemini generateContent 适配、运行时参数协商与音频容器归一。
- MODIFIED `data-model/ai-config`：AIProvider/AIModel 的 `api_protocol`、AIModel 实体字段与约束、A+B 解析、AgentConfig 写入类型校验。

## Impact

- `apps/ai_gateway/models.py`：`AIProvider.api_protocol`、`AIProvider.protocol_config`、`AIModel.api_protocol`、唯一约束；新迁移。
- `apps/ai_gateway/adapters.py`：五类协议注册表 / 别名解析 / `openai_compat` 路径覆盖 / OpenAI Responses、OpenAI 兼容 Videos 与 Gemini generateContent 适配器 / TTS 协商模式拼包 / PCM→WAV。
- `apps/ai_gateway/probe.py`（新）：协议探测（候选端点、零计费证据判定、模型目录合并、超时/请求数上限）。
- `apps/ai_gateway/parameters.py`（新）：参数契约解析、校验、协商与警告码。
- `apps/ai_gateway/model_catalog.py`：协议优先的发现选择、LLM/TTS 参数映射、静态目录。
- `apps/ai_gateway/views.py`：provider_models / import / provider_test / provider 探测端点 / AIModelViewSet bulk + 删除保护；支持协议回显。
- `apps/ai_gateway/serializers.py`：`api_protocol` / `protocol_config` 读写、`adapter_type` 兼容别名、`parameters` 结构校验。
- `apps/ai_gateway/router.py`：`global_fallback` 与候选链类型匹配；`no_model_for_capability`。
- `apps/ai_gateway/gateway.py`：调用前参数协商与 `_negotiation` 回传。
- `apps/creation/serializers/agent.py`：模型槽位/failover 类型校验。
- `apps/creation/tasks.py`、`pipeline/gen_params.py`、`pipeline/generation.py`：有效参数/警告落 metadata，指纹纳入契约摘要。
- `apps/creation/management/commands/audit_model_capabilities.py`：新增只读审计命令。
- 测试：`test_provider_model_capability.py`（新）、`test_router_model_type.py`（新）、`test_protocol_adapters.py`（新）、`test_protocol_probe.py`（新）、`test_model_parameters.py`（新）；相关既有 routing/agent/provider/adapter 测试回归。
- 文档：`docs/API.md`、`docs/harness/decision-log.md`。
- 前端 `shortplayweb`：模型选择按模态分组、协议选择/展示、base_url 协议探测入口、批量启停/删除、删除影响提示、参数/声线摘要（另立 change，建议名 `frontend-provider-model-management`）。

## 依赖与协调

- 先完成并归档 `2026-12-03-backend-provider-model-metadata`（后端 9/10 完成，仅剩前端 4.3 跨仓验收）；本变更复用其 `capabilities` 映射，不重复实现 context/free/vision 透传。
- （已处置）`provider-model-metadata` 早期 proposal 曾引用不存在的 `provider-model-discovery` capability；其 delta 已落到 `ai-gateway/provider-management`（与本变更一致），避免同一契约两处定义。
- 两者都会修改 `model_catalog.py` 的 live 映射；实施与提交顺序为 metadata → capability；归档顺序同为先按 `2026-12-03-backend-provider-model-metadata` 归档、再归档本变更，避免同 capability 的 spec delta 互相覆盖。
- `2026-12-07-backend-shortplay-agent-mvp` 的 `ai-gateway/adapters` delta 与本变更同为 ADDED 需求且 requirement 名称不重叠（MVP 为「五类协议家族与能力正交」等，本变更为「协议注册表与解析」等）；本变更受 D-032 冻结，待 MVP 结论落地后恢复。恢复归档时若两者同 capability 出现同名 requirement，以先归档者为准，归档前 diff 核对；建议 MVP 先归档、本变更随后。
- 协议改名与参数契约在同一次 P1/P3/P4 实施中完成：先落 `api_protocol`/`protocol_config` 字段与别名解析（P2/P3），再接发现、探测与协商；避免 `model_catalog.py` 被多次改写。
- 协议探测（P5）依赖协议注册表（P3）与发现映射（P1/P4），按 P3 → P5 实施；probe 只调用只读/最小非法请求，不依赖计费闸。
- 本变更不修改 `creator-mvp-flow` 的模型选择逻辑；其 `creation_models` 端点继续按 `capabilities.gen_params` 过滤，类型修正后自然收敛。

## Acceptance

- 用混合模态的聚合供应商做纵向测试：只导入显式选择的模型；未选择时 400；图像/视频模型不会被 LLM 链选中。
- 配方写入错误类型模型返回 400；运行时旧数据被跳过并产生结构化事件，不产生错误计费。
- 删除被引用模型返回 409 与引用清单；未引用模型可删；批量启停/删除有测试。
- 同一 provider 下 LLM/IMAGE/VIDEO 模型共享 `openai_compat` 家族并分派到各自端点（fake adapter 断言）；同一协议家族服务多个厂商，新增厂商不新增适配器类。
- HeyGen TTS 纵向场景（fake 端点）：发现 → 显式导入 TTS → 配方引用 → 生成；请求体声线属于声明枚举、`response_format=pcm`、不含 `speed`；返回 PCM 被封为可被 ffprobe 识别的 WAV。
- LLM 模型声明 `supported_parameters` 不含 temperature 时，调用体不含 temperature；含 tools 时 `supports_tools=true` 且既有工具链不受影响。
- 无 `parameters` 的自定义供应商调用体与现状逐字节一致（回归断言）。
- 管理员写入非法 `parameters` 或非法协议返回 400；协议与请求能力不匹配返回 `protocol_capability_mismatch`。
- 填入 base_url 即可探测：假端点同时实现 `/models` + `/chat/completions` + `/v1beta/models`，探测返回 OpenAI 兼容与 gemini_generate 为 `compatible` 并带模型列表，`recommendation` 输出五族标识；未实现 `/responses` 返回 `not_found`；401 返回 `auth_required`；目录请求携带协议对应认证头；探测不发有效生成请求、不产生计费。
- 端点返回 402/429 时对应协议为 `quota_limited`，`recommendation_limited` 列出该协议，不误报 `unsupported`；`deep=true` 可用显式 `deep_model`（路径安全字符串）验证，跳过状态按 auth/quota/incompatible 分类，非法 `deep_model` 返回 400。
- 全不匹配时返回 `openai_compat`（仅当 `/models` 为 OpenAI 形状）或 `manual` 建议，允许手动填模型；不自动写配置、不自动导入。
- 导入请求支持每项 `api_protocol`（五类协议实现键）：同一 provider 下混合模态模型均可使用 `openai_compat`，无需逐条指定；提交旧按能力别名（`openai_chat` / `openai_audio_speech`）归一为 `openai_compat`；类型/协议不匹配 400。
- `quality_gate --runtime` 0 error；`openspec validate --all --strict` 通过；全量测试记录在 tasks。
