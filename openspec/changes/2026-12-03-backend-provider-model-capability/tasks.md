# Tasks: 供应商模型能力分型、协议适配与生命周期

> P0 先止住错误路由（不改 schema）；P1/P2 补发现/导入与生命周期；
> P3 改为协议优先的适配器（不再按厂商分型）；P4 补全模态参数契约与运行时协商；
> P5 提供 base_url 协议探测与可用模型推荐（只读、默认零计费）。
> 完成定义按 CLAUDE.md R3：`quality_gate --runtime` 0 error、`check`、`makemigrations --check`、
> `openspec validate --all --strict`、全量 `manage.py test apps` 至少一次 exit 0。
> 前端模型选择/管理界面在 `shortplayweb` 另立 change，本仓不代写。

## 1. 能力优先路由与配置校验（P0）

- [x] 1.1 `apps/ai_gateway/router.py::global_fallback`：按 `model_type=provider_type` 选模型；删除“任意 active 模型”回退；无匹配跳过该 provider
- [x] 1.2 `build_candidate_chain`：主模型/failover 候选必须满足 `model_type`；不匹配时跳过并记录 `model_capability_rejected` 事件（含 provider/model/requested_type）
- [x] 1.3 链为空抛 `AIGatewayError("no_model_for_capability")`：消息含请求能力与可用模型摘要；不调用适配器、不写 CostRecord
- [x] 1.4 `apps/creation/serializers/agent.py`：`llm_model_id`/`image_model_id`/`tts_model_id`/`video_model_id`/`assistant_model_id` 校验 `model_type`；四个 `*_failover`/`assistant_failover` 每项校验；400 字段级错误
- [x] 1.5 PATCH 只校验提交字段；未提交字段不因历史错误数据阻塞；读路径保持宽容
- [x] 1.6 回归：既有 routing/agent-config/assistant 套件；新增“LLM 链不会选 IMAGE”“无匹配报错”“错误配置 400”
- [x] 1.7 `docs/API.md` 记录 `no_model_for_capability` 与类型校验错误

> P0 实施注记（2026-12-03）：`clone` 前置校验同步补齐槽位/降级链类型；`assistant_models` 档位查询限定 `model_type=LLM`；
> `global_fallback` 不再按 `provider_type` 过滤 provider，聚合 provider 可按模型能力参与路由（provider_type 仅保留默认/展示语义）。

## 2. 模型发现与导入契约（P1）

- [x] 2.1 `model_catalog.py::_live_openai_models/_live_claude_models`：返回 `suggested_model_type` / `suggested_protocol` / `model_type_source` / `confidence`；未知保持 null，不静默填 LLM
- [x] 2.2 上游显式模态元数据（如 OpenRouter `architecture.modality`）→ `upstream_metadata/high`；保守名称启发式 → `name_heuristic/low`；其余 `unknown/none`
- [x] 2.3 `fetch_provider_models`：`existing` 保持 `[str]` 向后兼容；新增 `existing_models: [{model_name, model_type, api_protocol, is_active}]` 供前端按模态/协议分组；测试同时断言两者
- [x] 2.4 `views.import_provider_models`：接受 `models: [{model_name, model_type, api_protocol?}]`；每项类型/协议族校验；缺选择返回 400 `selection_required`
- [x] 2.5 兼容 `model_names`：按 provider 默认类型导入，响应 `warnings: ["legacy_default_type"]`
- [x] 2.6 已存在 `(provider, model_name)` 跳过；类型或协议不同返回 `conflicts`，不静默改；`imported/skipped/failed/conflicts` 与实际一致
- [x] 2.7 测试：混合模态/混合协议 catalog、显式导入、缺选择 400、legacy 警告、类型/协议冲突、幂等、计数
- [x] 2.8 `docs/API.md` 更新发现/导入响应与错误码（统一通道约定：HTTP 400/409 为 `{"detail": "<标识>: ..."}` 前缀形状，运行时 `protocol_capability_mismatch`/`no_model_for_capability` 经 `AIGatewayError` 消息前缀抛出走任务失败链，不新增 code 字段）
- [x] 2.9 `model_catalog.py` 新增 Gemini 目录：`GET /v1beta/models`，`models[].name` 去 `models/` 前缀，`inputTokenLimit/outputTokenLimit` → `limits`；`suggested_model_type=LLM`、`suggested_protocol=gemini_generate`；`supportedGenerationMethods` 缺 `generateContent` 时跳过
- [x] 2.10 发现目录分页与截断：Anthropic `/v1/models`（`has_more`/`last_id`）与 Gemini `/v1beta/models`（`pageToken`/`nextPageToken`）按上游游标翻页，每目录最多 4 页且总量 ≤`_LIVE_MODELS_CAP`（200）；截断时响应标 `models_truncated=true`（任一目录有未读下一页或达 200 上限；恰 200 且无下一页为 false）；Anthropic 目录带 `x-api-key` + `anthropic-version`；测试 fake 分页端点
- [x] 2.11 行为收紧回归（R9）：既有 import 端点用例中「空 body/仅空 models 默认导入全部」改为断言 400 `selection_required`；扫描 ai_gateway 既有 import/发现相关测试并同步，不静默打红

> P1 实施注记（2026-12-05）：新增 `apps/ai_gateway/protocols.py`（协议族/旧别名/`join_api_url`/`validate_model_name_for_path`）供发现与导入共用；为让 `AIModel.api_protocol` 可落库，提前加入 §3.1 的两个可空字段与迁移（`protocol_config` 仍留 §3.1）。`KNOWN_MODELS` 静态目录无官方可核实的 context/free/vision 条目，按 metadata 2.2 保持为空。导入按「生效协议」（显式值或 provider 默认值）校验与 `model_type` 同族，provider 默认协议不匹配时返回 400 `protocol_capability_mismatch`。测试：`apps.ai_gateway` 226 OK。
> 阶段边界：P1 只完成 `api_protocol` 的存储/读取/发现使用；运行时 `build_adapter` 仍按旧 `adapter_type`，协议优先解析在 P3（4.1–4.3）接线。本 change 不单独归档，P1 完成不改变现有调用路径。

## 3. 生命周期（P2）

- [x] 3.1 `AIProvider` 新增 `api_protocol`、`protocol_config`（JSON，可空）、`AIModel` 新增 `api_protocol`（均可空，默认继承）；新迁移；序列化器暴露并校验协议/路径覆盖合法
- [x] 3.2 新迁移增加 `UniqueConstraint(provider, model_name)`；迁移前审计重复项，失败时输出清单与处理建议（不改名、不自动合并）
- [x] 3.3 `AIModelViewSet.destroy` 引用检查：AgentConfig 五个模型 FK、四个 failover、assistant_failover、assistant_models；被引用返回 409 `model_in_use` + `references`
- [x] 3.4 `POST /api/ai-models/bulk/`：`{ids, action: enable|disable|delete}`；enable/disable 幂等；delete 逐项保护并返回 `deleted/blocked`
- [x] 3.5 序列化器/模型层同时做 `(provider, model_name)` 应用级唯一校验，数据库约束兜底
- [x] 3.6 测试：唯一约束、删除被引用 409、批量启停/删除、未引用可删、disable 不影响引用
- [x] 3.7 `audit_model_capabilities` 管理命令：类型错标、重复名、被引用、非法协议（含旧别名无法归一的）、路径插值协议下的非法模型名；`--provider` / `--json`；只读
- [x] 3.8 `docs/API.md` 更新删除保护、批量端点、审计命令

> P2 实施注记（2026-12-06）：迁移 `0006_aiprovider_protocol_config_and_more` 先 `_assert_no_duplicate_models`（RuntimeError 列出重复清单）再 AddConstraint；本机 dev DB 迁移前审计无重复（4 providers / 3 models，均为 legacy `m`）。唯一约束同时触发 DRF 自动 `UniqueTogetherValidator`（400 non_field_errors）与 `AIModelSerializer.validate` 应用级检查。测试：`test_provider_model_capability.py` 22 OK（唯一/删除 409/bulk/audit/权限/协议写侧）。

## 4. 协议优先的适配器与 provider 测试（P3）

- [x] 4.1 协议注册表：`PROTOCOLS` 为五类家族 + 具体实现（`openai_compat` / `openai_responses` / `anthropic_messages` / `gemini_generate`；`custom` 家族下 `comfyui_workflow` / `bfl_async` / `azure_speech` / `cosyvoice_http` / `edge_speech` / `minimax_t2a` / `kling_async` / `hailuo_async`）；旧按能力名与厂商名进 `PROTOCOL_ALIASES` 只作写入别名归一为五类实现键（`gemini` 归一为 `openai_compat`，原生 Gemini 需显式 `gemini_generate`）；`custom` 是家族分组键，写侧拒绝为 `unknown_protocol`。删除“新增厂商即新增别名”的路径；新增共用 `join_api_url(base, protocol, path)`（anthropic 去重末尾 `/v1`、gemini 去重 `/v1beta`、openai 系不自动补），适配器/发现/探测共用，Claude 适配器改用它；新增 `validate_model_name_for_path`（`^[A-Za-z0-9._-]+$`、≤128、拒绝 `.`/`..`），所有把 `model_name` 拼入 URL path 的协议接入（至少 `gemini_generate`；扫描 `kling_async`/`hailuo_async` 等）
- [x] 4.2 `build_adapter(provider, model=None)`：解析顺序 `model.api_protocol` → `provider.api_protocol` → 旧 `adapter_type` 别名 → 按请求能力默认；协议与请求能力不匹配抛 `protocol_capability_mismatch`；写侧对显式/别名/继承的生效协议同样校验（create 总是；PATCH 仅在提交协议/类型/供应商相关字段时），不匹配 400
- [x] 4.3 `AIGateway._try_provider` 传 `model` 给 `adapter_factory`；兼容只接受单参的测试 fake（必要时适配层）
- [x] 4.4 `provider_test` 接受 `model_id`；未指定时只选 `model_type=provider.provider_type` 的 active 模型；响应回显 `model_id/model_name/model_type/api_protocol`；无匹配返回 `no_model_for_provider_type`
- [x] 4.5 新增 `OpenAIResponsesLLMAdapter`：generate（input/instructions/max_output_tokens/text.format/output_text/usage）、chat+tools（content-block ↔ function_call/function_call_output）、错误 envelope；流式可后置
- [x] 4.6 序列化器/视图：`api_protocol` 可写；`adapter_type` 可写但归一为 `api_protocol`（弃用提示），读取回显两者；两者冲突返回 400 `protocol_conflict`；家族分组键 `custom` 及未知协议写入返回 400 `unknown_protocol`，不落库；`supported_adapters` 端点增加协议分组
- [x] 4.7 测试：同一 `openai_compat` 服务多个厂商零新增代码；聚合 provider 同 base_url 下 LLM/TTS/IMAGE/VIDEO 走不同协议；无显式协议四类默认 `openai_compat`；旧别名归一（含 gemini→openai_compat）；非法/不匹配协议与家族分组键 `custom` 写入报错；继承 provider 协议的能力不匹配在 create/PATCH 被拒且历史错误数据不阻塞无关 PATCH；Responses/Videos/Gemini fake 端点；Gemini 工具 schema 含 `additionalProperties` 时清洗后仍可调用；Videos 参考图以 multipart 文件上传；非法路径模型名（`../admin` 等）抛 `invalid_model_name` 且不发请求；Videos 轮询 `status=failed`/超时抛可重试生成错误，不落资产
- [x] 4.8 用混合模态 fake 端点做纵向 smoke：发现 → 显式导入 → 配方引用 → 调用断言协议正确
- [x] 4.9 新增 `OpenAIVideosAdapter`：创建 `POST /videos` multipart/form-data（`duration→seconds` 仅契约声明且属 4/8/12、`aspect_ratio→size` 按映射表 `9:16→720x1280`/`16:9→1280x720`/`4:7→1024x1792`/`7:4→1792x1024`（契约声明 `fields.size` 时优先其枚举值；无映射不下发并记 `param_unsupported`）、`last_frame_image→input_reference` 经 SSRF 校验下载后作为文件上传，不直接传 URL）、轮询 `GET /videos/{id}`、下载 `/videos/{id}/content`（重定向逐跳校验）；异步失败/超时分类；未声明参数不猜；`seconds` 越界记 `param_invalid`；真实上游（OpenAI Videos 兼容端点）列入待验证项（owner/环境/截止）
- [x] 4.10 新增 `GeminiGenerateAdapter`：`POST /v1beta/models/{model}:generateContent`（contents/systemInstruction/generationConfig/functionDeclarations，`x-goog-api-key` 头）；`functionDeclarations[].parameters` 按 Gemini OpenAPI Schema 子集清洗（剥离 `$schema`/`$ref`/`additionalProperties`/`anyOf` 等，无法表达时警告降级）；解析 candidates parts/functionCall/usageMetadata/finishReason；路径去重；`{model}` 先经 `validate_model_name_for_path`，不合法抛 `invalid_model_name`；真实上游列入待验证项

> P3 实施注记（2026-12-06，2026-12-08 五家族重构后更新）：`PROTOCOLS` 13 项（4 家族 + 9 个 `custom` 实现；2026-12-09 由 MVP 0D 增 `agnes_video`）、`PROTOCOL_ALIASES` 保留旧按能力名与厂商名作写入别名；`build_adapter` 对 MagicMock/非字符串协议值按未配置处理（测试 fake 兼容）。`provider_test` 修正 `resolve_runtime_protocol` 导入来源（adapters 而非 protocols）。测试：`test_protocol_adapters.py` 19 OK + `test_provider_model_capability.py::MixedModalSmokeTests`（发现 4 模型→导入 4→配方引用→四类适配器分发）。真实上游（Responses/Videos/Gemini）列入 `verification-ledger.md`（owner 仓库属主/截止 2026-12-20，未验证）。

## 5. 迁移、兼容与文档（P2/P3）

- [x] 5.1 迁移在 SQLite/local 与 shared 配置下均可应用；`makemigrations --check` 干净
- [x] 5.2 审计现有开发库：Agnes provider 的图像/视频模型、遗留 `m`、重复名；输出报告供人工处置
- [x] 5.3 兼容检查：旧 `model_names` 导入仍可用；旧错标数据运行时被跳过；无新增 CostRecord
- [x] 5.4 `docs/API.md`：能力优先路由、协议字段、发现/导入、test、批量、删除保护、参数契约；补全错误码索引（含通道归类），覆盖 `protocol_capability_mismatch`、`protocol_conflict`、`model_in_use`、`invalid_model_name`、`param_invalid`、`param_defaulted`、`param_unsupported`、`voice_substituted`
- [x] 5.5 `docs/harness/decision-log.md`：新增“能力优先路由”“协议优先适配器”决策；记录“按供应商/按厂商拆分”被拒绝的理由；参数契约而非逐模型硬编码
- [x] 5.6 相邻缺口登记：custom provider owner 自助发现/测试/导入（需 `resolve_api_key(request.user, provider)` 与权限扩展）另立 change

> P2 实施注记（2026-12-06）：`manage.py makemigrations --check --dry-run` → No changes detected；dev SQLite 实际 `migrate` 应用 0005/0006 OK。dev DB 审计：providers=4 / models=3 / issues=3（均为 `model_in_use`，无重复名/非法协议）；本机未见 Agnes 图像/视频 provider（另一环境数据，审计命令可复用）。5.3 由既有 `test_model_discovery.py` legacy 用例 + `test_router_model_type.py` 跳过用例覆盖。5.6 已在 proposal.md「相邻缺口（不在本变更）」登记。

## 6. 测试与门禁

> P0 已实施部分已完成（2026-12-03）：6.2–6.6 已验证；P1–P5 已完成，最终门禁见 8.11 验收记录（2026-12-06）。

- [x] 6.1 新增 `apps/ai_gateway/tests/test_provider_model_capability.py`：发现/导入/生命周期/provider test
- [x] 6.2 新增 `apps/ai_gateway/tests/test_router_model_type.py`：能力路由/无回退/错误事件
- [x] 6.3 回归：routing、agent-config、provider-management、credentials、assistant 相关套件（P0 阶段）
- [x] 6.4 `quality_gate.py --change 2026-12-03-backend-provider-model-capability --runtime` 0 error（P0 阶段）
- [x] 6.5 `openspec validate --all --strict` 通过（P0 阶段）
- [x] 6.6 全量 `manage.py test apps` 至少一次 exit 0；未跑需写明原因与已跑范围（P0 阶段）

> 验证记录（2026-12-03）：全量 2098 tests exit 0（`DEPLOYMENT_MODE=shared CREATION_TASK_BACKEND=celery`）。
> 本机 `conf/env.py` 为 local 配置，按设计禁用 `ENABLE_BILLING_HOLD`；shared 配置是既有测试套件的基线环境。
> 另修正 `DeploymentModeSettingsTests` 未隔离本机 `conf.env.CREATION_TASK_BACKEND` 的测试泄漏（测试隔离问题，非 P0 逻辑）。

## 7. 前端契约（shortplayweb）

> 已迁至 `shortplayweb` 仓库，本仓不代写前端。后端 P1–P5 完成后，前端按本契约另立 change（建议名 `frontend-provider-model-management`），消费发现/导入/探测/参数契约/批量管理/删除保护等端点。

## 8. 模型参数契约与运行时协商（P4，全模态）

- [x] 8.1 新增 `apps/ai_gateway/parameters.py`：schema 结构校验、字段值校验、strict 协商、警告码（param_unsupported/param_invalid/param_defaulted/voice_substituted）；纯函数，无 DB
- [x] 8.2 `model_catalog.py`：LLM `/models` 映射 `supported_parameters`/`architecture.*`/`context_length`/`top_provider.max_completion_tokens`；保留 metadata 变更的 context/free/vision 键，不重复解析
- [x] 8.3 `model_catalog.py`：OpenRouter TTS `/audio/speech/models` 实时发现（voice→voice_id、response_format、input_modalities）；404/失败回退静态；TTS 类型建议
- [x] 8.4 `KNOWN_MODELS` 改为按**协议**分组，为可核实的 IMAGE/VIDEO/TTS 模型补 `capabilities.parameters`；未知/自定义模型保持缺席；不按名称猜
- [x] 8.5 导入/AIModel 序列化：保留 `parameters`；PATCH capabilities 校验结构（schema_version=1、fields 对象、`strict` 必填布尔——缺失/非布尔 400、协议字段名）；落库 `source` 枚举 `upstream/static/manual`，管理员 POST/PATCH 归一为 `manual`（提交值不参与存储，缺失也写 `manual`）；非法 400
- [x] 8.6 gateway：调用前协商并回传 `_negotiation`；TTS 适配器协商模式只发声明字段；voice_id 替换逻辑
- [x] 8.7 TTS PCM→WAV 封装（RIFF 检测、默认 24kHz/mono/16-bit、可配置）；既有 ffprobe 校验通过
- [x] 8.8 创作链路：effective/warnings 落 Asset.metadata；`normalize_spec` 模型标识纳入契约摘要
- [x] 8.9 测试：契约映射/缺失/非法；`source` 写侧归一；协商裁剪/默认/替换；无契约兼容；PCM/WAV；指纹；fake OpenRouter TTS 纵向 smoke
- [x] 8.10 docs/API.md：parameters 结构、strict 语义、警告码、PCM 行为、真实环境待验项
- [x] 8.11 门禁：quality_gate --runtime、openspec validate --all --strict、全量测试；未真实验证项登记 owner/环境/截止

> 验收记录（2026-12-06）：`quality_gate.py --change 2026-12-03-backend-provider-model-capability --runtime --require-complete` → 0 error / 8 warning（逐条确认：SPEC-004 为 metadata → capability 归档顺序已在 proposal 记录；PERM-001 `AIModelViewSet.bulk` 经 fresh-eyes CONFIRMED，类级 IsAdminOnly + 负向测试；其余 5 条为 assistant/play 既有 action，与本变更无关）；RUNTIME-004 ratchet：25 个改动文件 0 新增、87 条存量按 D-023 不阻塞（本次同时把 gate 修正为 HEAD 基线逐文件比较）；`openspec validate --all --strict` 97 passed；`manage.py check` / `makemigrations --check --dry-run` 通过；全量 `DEPLOYMENT_MODE=shared manage.py test apps` → Ran 2234 tests, OK（exit 0，单进程 1459.6s）。真实上游 5 项未验证已登记 `docs/harness/verification-ledger.md`（owner 仓库属主，截止 2026-12-20）。
> 复核记录（2026-12-08）：协议 delta 按 D-034 五族化修订并经 fresh-eyes 复审 PASS（B1–B4/N1–N5 关闭）；`openspec validate --all --strict` 98 passed；`quality_gate.py --change 2026-12-03-backend-provider-model-capability --runtime --require-complete` → 0 error（RUNTIME-004 ratchet 通过；SPEC-004×2 归档顺序已在 proposal 记录，PERM-001 为既有/已确认项，GIT-002 未提交按约束）；全量 `DEPLOYMENT_MODE=shared manage.py test apps` → Ran 2277 tests in 1706.141s，OK（exit 0）。B3 修复补 5 个回归测试（继承协议能力不匹配 create/PATCH、历史错误数据无关 PATCH、provider alias+provider_type、PATCH+继承路径名）。

> P4 实施注记（2026-12-06）：`parameters.py` 纯函数（`validate_parameters_schema`/`contract_of`/`contract_digest`/`negotiate_params`）；strict 模式对未知非内部参数一并裁剪（原实现只裁剪可协商白名单，已修正）。gateway `_invoke` 将 `strict` 标记以 `_negotiation` 传给 TTS 适配器（不进 `effective_params`）。测试：`test_model_parameters.py` 26 OK。PCM→WAV 仅 `wave` 模块验证，ffprobe 真实校验登记为模拟验证（ledger）。

## 9. 协议探测与可用模型推荐（P5）

- [x] 9.1 新增 `apps/ai_gateway/probe.py`：固定四种 LLM 协议探测（`/chat/completions`、`/responses`、`/v1/messages`、`/v1beta/models`）+ 三个目录（`/models`、`/v1/models`、`/v1beta/models`）；复用 4.1 的 `join_api_url`；按协议携带认证头（`Authorization: Bearer` / `x-api-key`+`anthropic-version` / `x-goog-api-key`），目录 `/models` 带 `Authorization: Bearer`、`/v1/models` 带 `x-api-key`+`anthropic-version`、`/v1beta/models` 带 `x-goog-api-key`；输出 `family/protocol/endpoint/status/http_status/evidence`，状态分类 `compatible/auth_required/quota_limited/not_found/unsupported/error`；认证按 401/403 与错误结构（Gemini `API_KEY_INVALID`/`PERMISSION_DENIED`、Anthropic `authentication_error`）判定；402/429（含 `insufficient_quota`）判 `quota_limited`；`/v1/models` 不单独证明 Anthropic；不回显上游响应体；不探测 IMAGE/TTS/VIDEO 专用端点
- [x] 9.2 零计费浅探测：POST 协议默认发送 `{}`/最小非法请求，按特征性 400/422 判 `compatible`；Gemini 以 `GET /v1beta/models` 200 + `models[]` 判定（无 `generateContent` 时 compatible + `probe_no_generative_model` 警告）；POST 200 标 `unsupported`；`deep=true` 仅四种 LLM 且浅探测为 `compatible`，优先使用显式 `deep_model`（非空、≤128、匹配 `^[A-Za-z0-9._-]+$` 且非 `.`/`..`，不要求命中目录），否则按协议过滤模型（Gemini `supportedGenerationMethods` 含 `generateContent`；OpenAI 系排除 embedding/whisper/tts/dall-e/image/video/sora/moderation/transcribe/rerank）发 1-token（`openai_chat`/`anthropic_messages` 用 `max_tokens=1`，`openai_responses` 用 `max_output_tokens=1`，Gemini 用 `generationConfig.maxOutputTokens=1`；Gemini 目录候选先经路径安全校验，不合格跳过）；跳过状态 `deep_skipped_auth`/`deep_skipped_quota`/`deep_skipped_incompatible`；失败 `deep_status=failed`；无覆盖且无候选 `deep_status=unavailable`；浅探测不写 CostRecord；deep 为显式可选且可能产生极小额输入 token 费用
- [x] 9.3 端点接线：`POST /api/ai-gateway/providers/{id}/probe/`（已保存，使用库内 base_url + 平台 Key；取不到平台 Key 返回 400 `no_credential`）与 `POST /api/ai-gateway/providers/probe/`（未保存 `{base_url, api_key, visibility}`，仅 admin；可选 `{deep, deep_model}`（`deep_model` 非空、≤128、匹配 `^[A-Za-z0-9._-]+$` 且非 `.`/`..`，否则 400 `invalid_deep_model`））；未保存临时目标不享受 `SAFE_FETCH_ALLOWED_HOSTS` 豁免（`safe_request`/`safe_stream` 增 `allow_whitelist: bool = True` 参数，未保存探测传 `allow_whitelist=False`；不得靠临时对象绕过或静默命中白名单）；`base_url` 空/非法、`visibility` 非 `platform/custom` → 400 `invalid_probe_target`，`visibility` 不影响安全判定；未保存回显请求值、已保存回显 `provider.visibility`；未保存 key 只用于本次探测，不入库、不回显、不写日志；走 `safe_request`（重定向逐跳校验 ≤3 跳、跳内网拒绝），单项超时 ≤8s、浅探测基础请求数 ≤6（目录翻页每目录额外 ≤3 次，合计 ≤15）、deep 额外最多 4 次、总时长 ≤20s；普通用户 403、匿名 401
- [x] 9.4 探测结果合并模型目录：三个目录按 `model_name` 去重并翻页截断（`models_truncated`：任一目录有未读下一页或达 200 上限为 true；恰 200 且无下一页为 false）；`models_source` 为命中的目录数组（`openai_catalog`/`v1_catalog`/`gemini_catalog`；`v1_catalog` 仅作 Anthropic 目录，OpenAI 兼容目录走带版本段 base 的 `/models`（Bearer），不复用 `/v1/models` 作 OpenAI 证据）；Gemini 建议 LLM+`gemini_generate`（仅 `generateContent` 模型）；`/v1/models` 仅在 `anthropic_messages` 探测为 compatible 时建议 `anthropic_messages`，否则 `suggested_protocol=null`；OpenAI 兼容按名称/元数据给 `openai_compat`；生成 `recommendation` 与 `recommendation_limited`（受限协议列表，如 quota_limited）；全部不匹配时引导 `openai_compat`（`/models` 为 OpenAI 形状，旧 `custom_openai` 别名）或 `manual`
- [x] 9.5 只读保证：探测不改写 `api_protocol/protocol_config`，不创建/修改 AIProvider 与 AIModel，不覆盖已有配置；`openai_compat` 路径覆盖（旧 `custom_openai` 别名）仍经 `protocol_config` 校验规则（`/` 开头、无 `://`、无字面或百分号编码 `..`、无 `?`/`#`/`\`）
- [x] 9.6 测试（`test_protocol_probe.py`）：混合端点 fake（/models + /chat/completions + /v1beta/models，/responses 未实现）；目录请求头断言（`/models` Bearer、`/v1/models` x-api-key + anthropic-version、`/v1beta/models` x-goog-api-key）；Gemini 目录 200 → compatible；401 → `auth_required`；Gemini 400 `API_KEY_INVALID` → `auth_required`；402/429 → `quota_limited` 且不误报 `unsupported`、`recommendation_limited` 含该协议；`/v1/models` 200 + `/v1/messages` 404 → anthropic 不标 compatible；base_url `/v1`、`/v1beta` 去重；分页 fake 与 `models_truncated`；四协议 404 + `/models` OpenAI 形状 → `openai_compat`，全部 404 → `manual`；`base_url_may_miss_version` 仅 chat+models 均 404 时出现；Gemini 仅 embedding → compatible + `probe_no_generative_model`；probes 项 `family` 均为 `LLM`；POST 200 → `unsupported` 且 `warnings` 含 `use_deep_probe`；未保存探测不入库且响应/日志无 key、响应含请求 `visibility`；已保存探测回显 `provider.visibility`；未保存探测不绕过 SSRF 白名单（含"命中白名单的 base_url 走未保存探测仍被公网校验"与"命中白名单的已保存 provider 走已保存探测仍豁免"两侧用例）；`invalid_probe_target`（空/非法 base_url、非法 visibility）；已保存 custom provider 无平台 Key → 400 `no_credential`；探测后 provider/model 不变；deep 过滤（仅 embedding 目录 → `deep_status=unavailable`）、`deep_model` 覆盖目录、Responses 深探测用 `max_output_tokens`、非法 `deep_model`（`../admin`、`a/b`）→ 400 `invalid_deep_model`、`deep_skipped_auth/quota/incompatible`、Gemini 目录恶意模型名跳过；重定向逐跳校验触发时总请求数不超预算；请求数/超时上限；浅探测不产生 CostRecord；普通用户 403、匿名 401
- [x] 9.7 `docs/API.md`：探测端点、四种协议、URL 归一与认证头、状态语义（含 `quota_limited` 与 `recommendation_limited`）、`models_source` 数组、零计费与 deep 成本/限制、`deep_model` 校验（`invalid_deep_model`）与 `visibility` 回显、安全边界；补全错误码索引（含通道归类），覆盖 `no_credential`、`invalid_probe_target`、`invalid_deep_model`；真实上游（OpenAI/Anthropic/Gemini，含 Gemini 无效 key 的 400 形态、OpenRouter 402、Videos multipart）列入待验证项（owner/环境/截止）

> P5 实施注记（2026-12-06）：`probe.py` 浅探测并发 6 个工作项（3 POST + 3 GET，Gemini GET 兼任协议探测）；`_Budget` 统一 min(8s, 剩余 20s)。`http.safe_request/safe_stream` 增 `allow_whitelist: bool = True`，未保存探测传 False 且有专门两侧测试。`views.provider_probe/probe_provider` + `application/urls.py` 两条路由。测试：`test_protocol_probe.py` 28 OK（覆盖 9.6 全部场景类别）。真实上游探测登记 `verification-ledger.md`（未验证，截止 2026-12-20）。

## 依赖与协调

- `2026-12-03-backend-provider-model-metadata`：先完成并补 spec delta；本变更复用其 `capabilities` 映射，不重复 context/free/vision 透传。
- 二者都修改 `model_catalog.py` 的 live 映射；按 metadata → capability 顺序提交。
- §8（参数契约）依赖 §3.1 字段迁移完成（`api_protocol`/`protocol_config`/`capabilities.parameters` 所在表），实施顺序为 §3 → §8；§8.1 可并行设计，但落库/序列化测试须待 §3.1。
- 协议字段（3.1）先于协议注册表（4.1-4.3）与参数发现（8.2-8.4）；避免 `model_catalog.py` 被多次改写。
- 协议探测（P5，9.x）依赖协议注册表（4.1-4.3）与发现映射（2.1-2.2、8.2-8.3）；按 P3 → P5 实施，探测只发只读/最小非法请求，不依赖计费闸。
- `2026-12-01-creator-mvp-flow` 不阻塞；其 `creation_models` 端点继续按 `capabilities.gen_params` 过滤。
