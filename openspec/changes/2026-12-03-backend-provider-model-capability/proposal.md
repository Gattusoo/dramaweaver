# Proposal: 供应商模型能力分型、协议适配与生命周期（protocol-first routing, parameter contracts）

> 状态：P0 已实施（12/61 任务）；P1–P4 规划中。2026-12-03 立项。
> 本变更只定义后端契约与实施任务，不改业务代码；前端模型选择/批量管理界面由 `shortplayweb` 仓库按此契约另立 change。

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

- 实时发现返回 `suggested_model_type`（可空）、`model_type_source`（`upstream_metadata` / `name_heuristic` / `unknown`）、`confidence`（`high` / `low` / `none`）；**SHALL NOT** 把无法判断的模型静默标成 LLM。
- 导入 SHALL 接受显式选择 `models: [{model_name, model_type}]`；未提供任何选择时返回 `400 selection_required`，不再默认导入全部。
- 兼容旧 `model_names`：按 provider 的默认类型导入，并在响应 `warnings` 标注 `legacy_default_type`；新前端必须使用显式类型。
- `GET /providers/{id}/models/` 的 `existing` 扩展为 `{model_name, model_type, is_active}`，供前端按模态分组与标记。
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

- 适配器按**线协议**分型，不按厂商：`openai_chat`（Chat Completions）、`openai_responses`（Responses API）、`anthropic_messages`（Anthropic Messages）、`openai_images`（Images generations）、`openai_audio_speech`（Audio speech），以及线协议本身不同的 `comfyui_workflow` / `bfl_async` / `azure_speech` / `cosyvoice_http` / `edge_speech` / `minimax_t2a` / `kling_async` / `hailuo_async`。
- Provider 只承担连接（base_url / 凭证 / 限额 / 优先级）；`AIProvider.api_protocol` 记录默认协议，`AIModel.api_protocol` 可覆盖。同一聚合 base_url 下的 LLM/TTS/图像模型可分别使用不同协议。
- 兼容：既有 `adapter_type` 的厂商别名（openai/deepseek/qwen/.../custom_openai、dall_e/seedream/jimeng、openai_tts/volcengine_doubao、kling/hailuo 等）保留为**兼容别名**，旧客户端可写、解析层归一为协议；旧数据无需改写即可运行。新增 OpenAI 兼容厂商 SHALL 只需建 provider + model，不新增适配器代码。
- `build_adapter(provider, model=None)` 解析顺序：`model.api_protocol` → `provider.api_protocol` → 兼容 `adapter_type` 别名 → 按请求能力默认；协议必须与请求能力匹配，不匹配抛 `protocol_capability_mismatch`。
- 新增 `openai_responses` 协议适配器：generate / chat / tools / usage 映射；流式可后置。用于 OpenAI Responses 及兼容端点，不再为每个厂商新增适配器类。
- provider 连通性测试支持 `model_id`；未指定时只选与 `provider_type` 匹配的模型，避免再次命中错误类型/遗留模型；响应回显实际协议与模型。

### 6. 迁移与兼容

- 新迁移：新增 `AIProvider.api_protocol`、`AIModel.api_protocol`（均可空）与 `(provider, model_name)` 唯一约束；`adapter_type` 保留为兼容字段，不回写既有 `model_type`，不删除数据。旧 `adapter_type` 值在解析层归一为协议，不要求数据迁移。
- 新增 `python manage.py audit_model_capabilities`：只读报告类型错标、重复模型名、被引用模型、非法协议；支持 `--provider` 与 `--json`。
- 现有误标模型由管理员通过 PATCH 修正或批量下线；在修正前，严格路由保证它们不会被错误能力调用。
- 本次不改变计费、成本、任务类型；`CostRecord.provider_type` 仍按实际调用能力记录。

### 7. 模型参数契约与运行时协商（全模态）

- 在 `AIModel.capabilities.parameters` 中约定统一参数契约（不新增表字段）：`schema_version / source / strict / input_modalities / output_modalities / limits / fields`；`fields` 使用 Gateway 规范名（`voice_id`、`response_format`、`size`、`duration`、`max_tokens` 等），支持 enum / integer / number / boolean / string / any 与 default / min / max / required。协议适配器负责把规范名映射为各自线名（如 Responses 的 `max_tokens` → `max_output_tokens`）。
- 发现层按**协议**选择来源：`openai_chat` / `openai_responses` 走 `/models` 并解析 `supported_parameters`、`architecture.*`、`context_length`、`top_provider.max_completion_tokens`；`anthropic_messages` 走 `/v1/models`；`openai_audio_speech` 在 OpenRouter 主机上走 `/audio/speech/models`，解析 `output_modalities[].supported_parameters`（enum values，`voice` → `voice_id`）；其余协议使用静态目录。上游缺失即为未知，不猜测；无法解析则无契约。
- 静态 `KNOWN_MODELS` 按**协议**分组，仅为官方文档可核实的模型声明参数（IMAGE/VIDEO/TTS）；自定义/未知模型保持无契约。
- 运行时按所选模型协商：`strict=true` 时只下发声明字段；非法/缺席值取默认或首值并产生结构化警告；未声明参数丢弃并记录；`strict` 缺席/false 时保持现状（兼容自定义供应商）。
- TTS：声线不在声明枚举内时用默认/首声线并记录 `voice_substituted`；仅声明 `pcm` 时请求 `pcm` 并封装为 WAV（默认 24kHz/单声道/16-bit，可配置），保证既有 ffprobe 校验与合成链路可用；协商模式下不再补适配器默认 `speed=1`/`mp3`。
- 协商结果 `effective_params` / `warnings` 进入 Asset/TaskRecord metadata 与生成规格指纹；契约变化使旧指纹失效。

## Non-goals

- 不建立通用模型注册表/市场；不引入模型版本、stage、alias 等 ML 平台能力。
- 不按模型名自动推断模态并作为权威结果；名称只作为低置信度建议，必须用户确认。
- 不删除 `AIProvider.provider_type`；保留兼容与展示。
- 不再按厂商扩展适配器别名；兼容别名保留但不得新增，新厂商不得新增厂商专属类。真正的专有协议除外（如 Kling/Hailuo 异步任务），按协议命名。
- 不实现自动协议探测（同一 base_url 无法可靠判断 Chat Completions / Responses / Anthropic），由 provider/model 显式配置。
- 不实现前端界面；不处理自定义供应商 owner 自助发现/测试的权限扩展（见“相邻缺口”）。

## 相邻缺口（不在本变更）

`provider_models` / `provider_test` 仍使用 `get_api_key(provider)`，只读平台 Key；`visibility=custom` 的用户自建供应商没有平台 Key，且这些端点是 `IsAdminOnly`。因此**普通用户的自定义供应商目前无法自助拉取/测试模型**。这与凭证能力（`ai-gateway/credentials`）不一致，建议另立 change 处理：按 `resolve_api_key(request.user, provider)` 取有效凭证，并把 provider 级模型发现/测试/导入开放给 custom 行属主。本变更不扩大权限面，避免与凭证变更交织。

## Capabilities

- MODIFIED `ai-gateway/routing-failover`：能力优先的三层路由与 A+B 降级链。
- MODIFIED `ai-gateway/provider-management`：AIModel 类型校验/生命周期；模型发现与导入的类型契约；模型参数契约。
- MODIFIED `ai-gateway/adapters`：协议注册表（不按厂商分型）、OpenAI Responses 协议、运行时参数协商与音频容器归一。
- MODIFIED `data-model/ai-config`：AIProvider/AIModel 的 `api_protocol`、AIModel 实体字段与约束、A+B 解析、AgentConfig 写入类型校验。

## Impact

- `apps/ai_gateway/models.py`：`AIProvider.api_protocol`、`AIModel.api_protocol`、唯一约束；新迁移。
- `apps/ai_gateway/adapters.py`：协议注册表 / 别名解析 / OpenAI Responses 适配器 / TTS 协商模式拼包 / PCM→WAV。
- `apps/ai_gateway/parameters.py`（新）：参数契约解析、校验、协商与警告码。
- `apps/ai_gateway/model_catalog.py`：协议优先的发现选择、LLM/TTS 参数映射、静态目录。
- `apps/ai_gateway/views.py`：provider_models / import / provider_test / AIModelViewSet bulk + 删除保护；支持协议回显。
- `apps/ai_gateway/serializers.py`：`api_protocol` 读写、`adapter_type` 兼容别名、`parameters` 结构校验。
- `apps/ai_gateway/router.py`：`global_fallback` 与候选链类型匹配；`no_model_for_capability`。
- `apps/ai_gateway/gateway.py`：调用前参数协商与 `_negotiation` 回传。
- `apps/creation/serializers/agent.py`：模型槽位/failover 类型校验。
- `apps/creation/tasks.py`、`pipeline/gen_params.py`、`pipeline/generation.py`：有效参数/警告落 metadata，指纹纳入契约摘要。
- `apps/creation/management/commands/audit_model_capabilities.py`：新增只读审计命令。
- 测试：`test_provider_model_capability.py`（新）、`test_router_model_type.py`（新）、`test_protocol_adapters.py`（新）、`test_model_parameters.py`（新）；相关既有 routing/agent/provider/adapter 测试回归。
- 文档：`docs/API.md`、`docs/harness/decision-log.md`。
- 前端 `shortplayweb`：模型选择按模态分组、协议选择/展示、批量启停/删除、删除影响提示、参数/声线摘要（另立 change）。

## 依赖与协调

- 先完成 `2026-12-03-backend-provider-model-metadata`（当前缺 spec delta，需补齐）；本变更复用其 `capabilities` 映射，不重复实现 context/free/vision 透传。
- 该 change 的 proposal 引用不存在的 `provider-model-discovery` capability；补齐 delta 时应落到 `ai-gateway/provider-management`（与本变更一致），或新建 capability 后统一迁移，避免同一契约两处定义。
- 两者都会修改 `model_catalog.py` 的 live 映射；按 metadata → capability 顺序实施与提交，避免并行冲突。
- 协议改名与参数契约在同一次 P1/P3/P4 实施中完成：先落 `api_protocol` 字段与别名解析（P2/P3），再接发现与协商；避免 `model_catalog.py` 被两次改写。
- 本变更不修改 `creator-mvp-flow` 的模型选择逻辑；其 `creation_models` 端点继续按 `capabilities.gen_params` 过滤，类型修正后自然收敛。

## Acceptance

- 用混合模态的聚合供应商做纵向测试：只导入显式选择的模型；未选择时 400；图像/视频模型不会被 LLM 链选中。
- 配方写入错误类型模型返回 400；运行时旧数据被跳过并产生结构化事件，不产生错误计费。
- 删除被引用模型返回 409 与引用清单；未引用模型可删；批量启停/删除有测试。
- 同一 provider 下 LLM/IMAGE/VIDEO 模型分别使用各自协议调用成功（fake adapter 断言）；同一 OpenAI 兼容协议服务多个厂商，新增厂商不新增适配器类。
- HeyGen TTS 纵向场景（fake 端点）：发现 → 显式导入 TTS → 配方引用 → 生成；请求体声线属于声明枚举、`response_format=pcm`、不含 `speed`；返回 PCM 被封为可被 ffprobe 识别的 WAV。
- LLM 模型声明 `supported_parameters` 不含 temperature 时，调用体不含 temperature；含 tools 时 `supports_tools=true` 且既有工具链不受影响。
- 无 `parameters` 的自定义供应商调用体与现状逐字节一致（回归断言）。
- 管理员写入非法 `parameters` 或非法协议返回 400；协议与请求能力不匹配返回 `protocol_capability_mismatch`。
- `quality_gate --runtime` 0 error；`openspec validate --all --strict` 通过；全量测试记录在 tasks。
