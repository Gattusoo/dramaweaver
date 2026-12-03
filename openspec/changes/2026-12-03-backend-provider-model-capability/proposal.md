# Proposal: 供应商模型能力分型与生命周期（capability-first routing）

> 状态：规划中（0 任务）。2026-12-03 立项。
> 本变更只定义后端契约与实施任务，不改业务代码；前端模型选择/批量管理界面由 `shortplayweb` 仓库按此契约另立 change。

## Why

2026-12-03 接入 Agnes 聚合供应商时暴露的不是单点故障，而是四层耦合：

1. **发现层**：`_live_openai_models()` 把 `/models` 返回的每一项硬编码为 `model_type="LLM"`。聚合端点同时返回 `agnes-image-*`、`agnes-video-*`，导入后全部变成 LLM 模型。
2. **路由层**：`global_fallback()` 先按 `provider_type` 选供应商、按 `model_type` 选模型，选不到时回退到该供应商任意 active 模型。误标模型会进入真实 LLM 调用链。
3. **配置层**：`AgentConfigSerializer` 的 `llm_model_id` / `image_model_id` / `tts_model_id` / `video_model_id` 使用 `AIModel.objects.all()`，不校验模型类型；可以把图像模型配成 LLM 主模型。
4. **生命周期层**：`AIModel` 没有 `(provider, model_name)` 唯一约束；被 `AgentConfig` 引用的模型删除时 FK 为 `SET_NULL`，会静默清空配方字段，不报错、不提示。

现有 `2026-12-03-backend-provider-model-metadata` 只负责展示元数据（context/free/vision）透传，并明确不推断模态；它不能解决类型错标、错误路由和模型管理问题。

真正要解决的是：**接入一个多模态聚合供应商后，系统能按能力挑选、正确标注、安全路由并管理模型全生命周期。**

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

### 5. 多模态 Provider 与 per-model adapter

- `AIModel` 增加可选 `adapter_type`（模型级覆盖）；解析顺序：`model.adapter_type` → `provider.adapter_type` → 按请求能力取内置默认。
- `build_adapter(provider, model=None)`；Gateway 与 provider 测试均传入具体模型。
- provider 连通性测试支持 `model_id`；未指定时只选与 `provider_type` 匹配的模型，避免再次命中错误类型/遗留模型。

### 6. 迁移与兼容

- 新迁移仅新增 `AIModel.adapter_type` 与唯一约束；不自动改任何既有 `model_type`，不删除数据。
- 新增 `python manage.py audit_model_capabilities`：只读报告类型错标、重复模型名、被引用模型、非法 adapter；支持 `--provider` 与 `--json`。
- 现有误标模型由管理员通过 PATCH 修正或批量下线；在修正前，严格路由保证它们不会被错误能力调用。
- 本次不改变计费、成本、任务类型；`CostRecord.provider_type` 仍按实际调用能力记录。

## Non-goals

- 不建立通用模型注册表/市场；不引入模型版本、stage、alias 等 ML 平台能力。
- 不按模型名自动推断模态并作为权威结果；名称只作为低置信度建议，必须用户确认。
- 不删除 `AIProvider.provider_type`；保留兼容与展示。
- 不实现前端界面；不处理自定义供应商 owner 自助发现/测试的权限扩展（见“相邻缺口”）。

## 相邻缺口（不在本变更）

`provider_models` / `provider_test` 仍使用 `get_api_key(provider)`，只读平台 Key；`visibility=custom` 的用户自建供应商没有平台 Key，且这些端点是 `IsAdminOnly`。因此**普通用户的自定义供应商目前无法自助拉取/测试模型**。这与凭证能力（`ai-gateway/credentials`）不一致，建议另立 change 处理：按 `resolve_api_key(request.user, provider)` 取有效凭证，并把 provider 级模型发现/测试/导入开放给 custom 行属主。本变更不扩大权限面，避免与凭证变更交织。

## Capabilities

- MODIFIED `ai-gateway/routing-failover`：能力优先的三层路由与 A+B 降级链。
- MODIFIED `ai-gateway/provider-management`：AIModel 类型校验/生命周期；新增模型发现与导入的类型契约。
- MODIFIED `data-model/ai-config`：AIModel 实体字段与约束、A+B 解析、AgentConfig 写入类型校验。

## Impact

- `apps/ai_gateway/models.py`：`AIModel.adapter_type`、唯一约束；新迁移。
- `apps/ai_gateway/model_catalog.py`：发现结果类型建议、显式导入选择、existing 扩展。
- `apps/ai_gateway/views.py`：provider_models / import / provider_test / AIModelViewSet bulk + 删除保护。
- `apps/ai_gateway/router.py`：`global_fallback` 与候选链类型匹配；`no_model_for_capability`。
- `apps/ai_gateway/adapters.py`、`apps/ai_gateway/gateway.py`：per-model adapter 解析。
- `apps/creation/serializers/agent.py`：模型槽位/failover 类型校验。
- `apps/creation/management/commands/audit_model_capabilities.py`：新增只读审计命令。
- 测试：`test_provider_model_capability.py`（新）、`test_router_model_type.py`（新）、相关既有 routing/agent/provider 测试回归。
- 文档：`docs/API.md`、`docs/harness/decision-log.md`。
- 前端 `shortplayweb`：模型选择按模态分组、批量启停/删除、删除影响提示（另立 change）。

## 依赖与协调

- 先完成 `2026-12-03-backend-provider-model-metadata`（当前缺 spec delta，需补齐）；本变更复用其 `capabilities` 映射，不重复实现 context/free/vision 透传。
- 该 change 的 proposal 引用不存在的 `provider-model-discovery` capability；补齐 delta 时应落到 `ai-gateway/provider-management`（与本变更一致），或新建 capability 后统一迁移，避免同一契约两处定义。
- 两者都会修改 `model_catalog.py` 的 live 映射；按 metadata → capability 顺序实施与提交，避免并行冲突。
- 本变更不修改 `creator-mvp-flow` 的模型选择逻辑；其 `creation_models` 端点继续按 `capabilities.gen_params` 过滤，类型修正后自然收敛。

## Acceptance

- 用混合模态的聚合供应商做纵向测试：只导入显式选择的模型；未选择时 400；图像/视频模型不会被 LLM 链选中。
- 配方写入错误类型模型返回 400；运行时旧数据被跳过并产生结构化事件，不产生错误计费。
- 删除被引用模型返回 409 与引用清单；未引用模型可删；批量启停/删除有测试。
- 同一 provider 下 LLM/IMAGE/VIDEO 模型分别使用各自 adapter 调用成功（fake adapter 断言）。
- `quality_gate --runtime` 0 error；`openspec validate --all --strict` 通过；全量测试记录在 tasks。
