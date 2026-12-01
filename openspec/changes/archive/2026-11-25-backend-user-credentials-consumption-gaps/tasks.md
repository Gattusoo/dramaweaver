# Tasks

## 1. 凭证属主与唯一约束

- [x] 1.1 `UserProviderCredentialSerializer.validate_provider` 要求 `provider.visibility=custom` 且 `provider.created_by_id == request.user.id`，否则 400 `errors.provider=["只能为自己的自定义供应商配置凭证"]`；平台管理员不豁免
  - 验证：owner 为 other 的 custom provider POST 凭证 → 400；owner 为自己的 custom → 201
- [x] 1.2 重复 `(user, provider)` 预查（更新时排除 instance 自身）→ 400 `errors.provider=["该供应商已存在凭证。"]`；`perform_create` 捕获并发 `IntegrityError` 转同形 400，不再 500
  - 验证：重复 POST 返回 400 且凭证行数不变；并发/直接 IntegrityError 路径有单测
- [x] 1.3 `UserProviderCredentialViewSet.get_queryset` 增加 `.order_by("-created_at", "-id")`
  - 验证：分页两次请求 id 序列一致；无 `UnorderedObjectListWarning`

## 2. platform 行对象权限

- [x] 2.1 `AIProviderViewSet.update/partial_update` 在 serializer 前调用 `_check_row_permission(self.get_object())`，普通用户改 platform 行返回 403（不是 400）
  - 验证：PATCH platform 行 → 403；PATCH 自己的 custom → 200；PATCH 他人 custom → 404
- [x] 2.2 保留创建路径的 serializer 400（普通用户 POST platform → 400 `errors.visibility`），并补回归防回退

## 3. AgentConfig 模型可用性

- [x] 3.1 `AgentConfigSerializer` 对 `llm/tts/image/video/assistant_model_id` 调用 `is_model_usable_for_user(request.user, model)`；不可用 → 400 对应字段，文案用 helper 的 reason
  - 验证：platform 模型 201；他人 custom 模型 400；本人无凭证 custom 400；本人有启用凭证 custom 201
- [x] 3.2 对 `llm_failover/tts_failover/image_failover/video_failover/assistant_failover` 的每个 id 做存在性 + 可用性校验；字段级错误指出不可用模型
  - 验证：failover 含他人 custom / 本人无凭证 custom → 400；含 platform / 本人有凭证 custom → 201
- [x] 3.3 `assistant_failover` 与既有 `validate_assistant_failover`（supports_tools）叠加可用性校验；`assistant_models` 三档在 `2026-11-24-backend-agentconfig-assistant-models-wiring` 落地时同样调用 helper
- [x] 3.4 `AgentConfigViewSet.clone` 在复制前校验全部模型引用对 `request.user` 可用；不可用 → 400 且不创建副本
  - 验证：克隆含他人 custom 模型的模板 → 400；纯 platform 模型模板 → 201

## 4. 规范与文档

- [x] 4.1 `ai-gateway/credentials` delta：他人凭证 list/detail/写/verify 一律 404（修正现 spec 的 403）；凭证只能绑定本人 custom 供应商；(user, provider) 重复 400；列表稳定排序
- [x] 4.2 `ai-gateway/provider-management` delta：AIProvider CRUD 需求改为「platform 行仅管理员可写；custom 行属主可写；他人 custom 不可见；对象级越权 403」；CREATED 仍 400
- [x] 4.3 `data-model/ai-config` delta：AgentConfig 模型引用必须通过 `is_model_usable_for_user`，含主模型、降级链、助手字段与克隆
- [x] 4.4 `docs/API.md`：补 400 字段错误示例（凭证重复/属主、配方模型不可用）、platform PATCH 403、他人凭证 404；提示历史配方可能因更严格校验在更新时被拒

## 5. 回归与验收

- [x] 5.1 后端单测：凭证（属主/重复/404/排序）、provider 403、AgentConfig 全模型字段与 failover/clone；`apps/ai_gateway/tests/` + `apps/creation/tests/` 全绿
- [ ] 5.2 前端隔离验收脚本改为断言正确拒绝后重跑：`tests/smoke_credentials.py` + `tests/credentials_backend_smoke.mjs` 全部通过（原 51 项中 3 项缺口复现翻转为 PASS 的「正确拒绝」）
  - 说明：脚本位于 `shortplayweb` 前端仓库，按双端分工由前端 agent 执行（后端不跨端编码/运行）。
- [x] 5.3 与 `2026-11-25-backend-billing-error-contract-alignment` 联调：`annotate_chain_with_source` 的 source/price 不变；AIProvider `service_fee_per_call` 与本变更无冲突
