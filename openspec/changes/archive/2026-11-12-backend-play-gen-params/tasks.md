# Tasks

> 分工：**1–2 由后端实现**；前端对接任务已迁至前端 openspec 根 `shortplayweb/openspec/changes/frontend-play-gen-params`（前端 3.1–3.3 已完成，前端 2.1 待本变更 1.x 完成后启用）。

## 1. 数据模型（Play.gen_params）

- [x] 1.1 `apps/creation/models.py` Play 新增 `gen_params = models.JSONField("创作参数", default=dict)`；生成迁移；验证：`makemigrations --check` 无待生成迁移、迁移成功
- [x] 1.2 `apps/creation/serializers.py` Play 序列化器 fields 加 `gen_params`（create/update 可写、read 返回）；验证：创建 Play 带 `gen_params={"create_type":"文生短剧","aspect_ratio":"9:16"}` → 读回一致；不带 → `{}`，既有流程不受影响

## 2. 创作者可读的创作模型端点（GET /api/ai-models/creation/）

- [x] 2.1 `apps/ai_gateway/serializers.py` 新增 `AIModelCreationSerializer`（fields: id, display_name, model_type, capabilities）；验证：序列化输出不含 cost_config / model_name / provider
- [x] 2.2 `apps/ai_gateway/views.py` 新增 `creation_models(request)`：`@api_view(["GET"])` + `@permission_classes([IsAuthenticated])`，过滤 `is_active=True` 且 `capabilities.gen_params` 非空（JSON key 查找 + Python 侧再滤空 dict），`AIModelCreationSerializer` + `CustomPagination`；验证：producer 账号 GET 200 返回带 gen_params 的模型且无 cost_config；未认证 401；capabilities 为空 dict 的模型不报错且不出现在结果中
- [x] 2.3 `application/urls.py` 的 `ai_gateway_patterns` 列表加 `path("ai-models/creation/", ai_gateway_views.creation_models, name="ai-model-creation")`（`ai_gateway_patterns` 已在 `router.urls` 之前 include，天然先于 detail 路由匹配，不会 `/creation/` 被吞）；验证：路由可达、`/ai-models/1/` 仍正常
- [x] 2.4 既有 `AIModelViewSet`（IsAdminOnly）行为回归确认：管理员 `/ai-models/` 读写不变

## 3. 前端对接（已迁出）

前端任务（原 3.1–3.4）已迁至前端 openspec 根：`shortplayweb/openspec/changes/frontend-play-gen-params`。本变更仅保留后端 1.x/2.x；前端 2.1（创建 payload 带 `gen_params`）待本变更 1.x 完成后启用。
