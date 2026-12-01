# Design

## 背景与目标

创作首页参数行（即梦范式）：用户先选模型，其余参数（创作类型/画面风格/画面比例/时长/数量）的可选项**由该模型的 `capabilities.gen_params` 决定**。需要后端补三件事：创作者可读的模型列表入口、`gen_params` 结构约定、`Play.gen_params` 落库字段。

## D1：独立端点 vs 放开 AIModelViewSet 权限

**决策：新增 `GET /api/ai-models/creation/`（`IsAuthenticated`），不动 `AIModelViewSet`（保持 `IsAdminOnly`）。**

理由：直接把 `AIModelViewSet` 读权限放开到 `IsAuthenticated` 会向普通创作者暴露 `cost_config`（成本/单价）与 provider 关联——这是管理敏感数据，放开等于泄露定价信息。独立端点配轻量序列化可以精确控制暴露面。路由不挂在 ViewSet 的 `@action` 上（`/ai-models/{id}/creation/` 语义不对），而是独立函数端点挂进 `application/urls.py` 的 `ai_gateway_patterns`（既有函数端点 `ai-gateway/status/` 等都在这里）。`ai_gateway_patterns` 已在 `router.urls` 之前 include（`application/urls.py:89` vs `:92`），`/api/ai-models/creation/` 天然先于 router 的 detail 路由 `ai-models/(?P<pk>[^/.]+)/` 匹配，不会被吞。

## D2：轻量序列化

`AIModelCreationSerializer` fields 仅 `id / display_name / model_type / capabilities`。不暴露 `model_name`（内部标识）、`cost_config`、`provider`。前端只需要"叫什么、什么类型、支持哪些参数选项"。

## D3：gen_params 放 capabilities JSON，不建独立列

**决策：选项声明放 `AIModel.capabilities.gen_params`，不加列、不迁移。**

理由：选项集合本身是"模型能力描述"（与既有 `supports_tools` 同层）；各模型支持哪些风格/比例差异大、枚举值会持续演化，JSON 键缺省即回退，不需要 schema 约束。后端**不校验**结构（管理员在 AIModel 管理界面维护，前端容错），避免为了校验逻辑多写一层。

端点过滤条件：`is_active=True` 且 `capabilities` 含非空 `gen_params`。JSONField 上做 `capabilities__gen_params__isnull=False` 查询可行（SQLite/PG 都支持 key 路径查找）；为稳妥可在 Python 侧再过滤一遍空 dict。

## D4：Play.gen_params 为 JSON，不建独立列

**决策：`Play.gen_params = JSONField(default=dict)`，一次迁移；本期不实现流水线消费。**

理由：五个键中除 count 外都是字符串枚举，且集合会随运营演化；先落数据、不动 Celery 任务（缺省空 dict 完全等价现状，零行为变化）。后续 change 再把 `aspect_ratio/style` 接到图像/视频生成的 style_params（如 `_canvas` 比例、调色风格）。

## 前端对接（已迁至前端 openspec 根）

前端任务见 `shortplayweb/openspec/changes/frontend-play-gen-params`，本仓库不维护前端规划。

## 验证要点

- producer 账号 GET `/api/ai-models/creation/` → 200，无 `cost_config`；未认证 → 401
- 创建 Play 带 `gen_params={"create_type":"文生短剧",...}` → 读回一致；不带 → `{}`，既有流程不受影响
- 迁移后 `makemigrations --check` 干净
