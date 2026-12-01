# Proposal

## Why

创作首页的输入区要参照即梦，把「创作类型 / 画面风格 / 画面比例 / 时长 / 数量」做成首屏可选参数（不再是纯提示词推断，也不是写死的静态列表）。关键约束是：**这些参数的可选项不该通用，而应由选中的模型决定**——选不同模型，可选项不同（即梦范式）。当前后端有三处缺口：① `Play` 没有承接这些创作偏好的字段，前端只能作 UI 态、无法落到流水线；② `AIModel.capabilities` 虽是 JSON，但没有约定承载「该模型支持哪些创作参数选项」的结构，前端无法按模型驱动选项；③ 既有 `AIModelViewSet` 是 `IsAdminOnly`（`apps/ai_gateway/views.py`），普通创作者读不到模型列表——创作首页参数行需要创作者可读的独立入口。

前端对接任务在前端 openspec 根独立跟踪：`shortplayweb/openspec/changes/frontend-play-gen-params`（参数行按模型 `capabilities.gen_params` 渲染、端点未实现时降级占位——已实现；创建 payload 带 `gen_params` 待本变更 1.x 完成后启用）。**本变更由后端完成后，前端已有部分无需再改动即自然生效。**

## What Changes

- **Play 级创作参数**（新字段）：`Play` 新增 `gen_params` JSON 字段，承接创作时选定的 `create_type`（创作类型）、`style`（画面风格）、`aspect_ratio`（画面比例）、`duration`（时长）、`count`（数量）。缺省时流水线回退到模型/配方的默认值，**不改变既有生成行为**。
- **模型驱动的选项**（新约定）：约定 `AIModel.capabilities.gen_params` 的结构——每个模型声明它支持的 `create_types / styles / aspects / durations / count`，前端据此渲染可选项；切模型时选项集合与当前值随之收敛。
- **创作者可读的创作模型端点**（新端点）：新增 `GET /api/ai-models/creation/`（权限 `IsAuthenticated`，非 admin-only），返回带 `capabilities.gen_params` 的生成类模型轻量视图（仅 `id / display_name / model_type / capabilities.gen_params`，**不含 `cost_config` / provider 凭据**）。现有 `AIModelViewSet`（`IsAdminOnly`）保持不变——创作首页参数行需要普通创作者可见的模型列表，不能复用管理员端点。
- **不做的**：不改任何 Celery 任务的生成逻辑（这些参数先落到 `Play.gen_params` 供流水线读取，任务如何消费留待后续 change）；不改 `AIModelViewSet` 权限与既有 AIModel 管理界面。

## Capabilities

### New Capabilities

- `ai-gateway/creation-models`: 创作者可读的创作模型列表端点（`GET /ai-models/creation/`，`IsAuthenticated`，轻量序列化无 cost_config，仅返带 `gen_params` 的模型）+ `AIModel.capabilities.gen_params` 创作参数选项声明约定

### Modified Capabilities

- `data-model/play-structure`: `Play` 新增 `gen_params` JSON 字段（创作参数偏好），创建/更新可写、读取返回

## Impact

- **数据模型**: `Play.gen_params` JSONField(default=dict)，一次迁移
- **序列化**: Play create/update/read 透出 `gen_params`；新增 `AIModelCreationSerializer`（轻量 fields）；AIModel read 的 `capabilities` 透出 `gen_params`
- **端点**: `apps/ai_gateway/views.py` 新增 `creation_models` 列表端点（`@api_view GET`，`IsAuthenticated`），路由挂 `/api/ai-models/creation/`
- **代码**: `apps/creation/models.py`（Play 加字段）、`apps/creation/serializers.py`（fields 加 gen_params）、`apps/ai_gateway/serializers.py`（AIModelCreationSerializer）、`apps/ai_gateway/views.py`（creation_models）、`application/urls.py`（`ai_gateway_patterns` 加路由，先于 router include）
- **前端**（已迁至前端根 `shortplayweb/openspec/changes/frontend-play-gen-params`）: 前端任务不在本仓库跟踪
- **非目标**: 不实现流水线对 `gen_params` 的实际消费（画面比例/风格真正影响出图留待后续 change）；不改 AIModel 管理界面与既有 admin 端点权限
