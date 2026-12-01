# Proposal: 用户凭证消费缺口补齐（属主校验 / 唯一约束 / 配方模型可用性）

> 由前端会话在 `shortplayweb` 的 `frontend-user-credentials-consumption` 第 6 节真实后端验收（隔离 Django + 临时 sqlite + 本机 fake 供应商端点，2026-11-25，API + 浏览器共 51 项）中发现，按「后端改动落后端 openspec，由后端实现」惯例立项：**只写规划文档，不改 .py / 迁移 / 配置**。前端对应变更：`shortplayweb/openspec/changes/frontend-user-credentials-consumption`。

## Why

凭证只写不读、属主隔离、platform/custom 分流与 verify 分类文案已按 spec 工作：普通用户 CRUD 自己的凭证只见 `key_last4`；管理员读他人凭证 404；`verify` 对 200/401 fake 端点分别返回 `ok=true` 与「鉴权失败」并回写 `last_verified_at`；custom 非 HTTPS 400；platform 行普通用户不可见写；`annotate_chain_with_source` 对 platform/custom+凭证/无凭证节点分别给出 `platform` / `credential`+服务费 / 剔除。但有 4 个消费方可见的缺口：

1. **配方可引用他人私有供应商模型（安全/多租户漏洞）。**
   `is_model_usable_for_user`（`apps/ai_gateway/credentials.py:52-69`）已实现「platform 可用；custom 必须 provider.created_by == user 且有启用凭证」，但 `AgentConfigSerializer`（`apps/creation/serializers/agent.py`）对 `llm/tts/image/video/assistant_model_id` 与四个 `*_failover` 只校验 pk 存在/工具调用，未调用该 helper。真实验收：owner 用他人私有 custom 模型创建配方返回 201；运行期该节点会被凭证链剔除，但配置层已把不可用配置固化，前端/用户无从得知。
2. **凭证可绑定他人私有供应商（越权绑定）。**
   `UserProviderCredentialSerializer.validate_provider`（`apps/ai_gateway/serializers.py:154-162`）只校验 `visibility=custom`，未校验 `provider.created_by == request.user`。真实验收：owner 为 other 的 custom 供应商 POST 凭证返回 201；随后 `annotate_chain_with_source(user=owner)` 把 other 的私有节点标成 `source=credential` 并参与降级——属主隔离被绕过。前端虽只列出自己的供应商，但 API 必须自证。
3. **重复凭证返回 500。**
   `UserProviderCredential` 有 `UNIQUE(user, provider)`，但 serializer 无 `UniqueTogetherValidator`/预查，`create` 直接落库。真实验收：同一 (user, provider) 第二次 POST 触发 `IntegrityError` → HTTP 500 `{code:5000}`（request_id `eb16b0e2...`），而前端/契约期望 400 字段级「该供应商已存在凭证」。这会让前端把可纠正的输入错误显示成服务器故障。
4. **platform 行普通用户 PATCH 返回 400 而非 403。**
   `AIProviderViewSet.perform_update`（`apps/ai_gateway/views.py:70-72`）的行级权限在 serializer 之后执行；`AIProviderSerializer.validate`（`apps/ai_gateway/serializers.py:83-104`）先以「platform 行仅平台管理员可创建/修改」抛 400。拒绝发生了，但对象级权限语义应为 403，且前端「无权限」提示分支依赖状态码。读取侧他人 custom 已正确 404。

另有一个小问题：凭证 queryset 无排序（`UserProviderCredentialViewSet.get_queryset`），分页时出现 `UnorderedObjectListWarning`，翻页可能不稳定；应按 `-created_at, -id` 排序。

影响：前端「我的凭证 / 自定义供应商 / 配方降级链」页面已按「平台目录只读 + 自己的 custom 可管 + 无凭证节点不可用」实现；缺口 1/2 让 UI 约束可被 API 绕过，缺口 3 把 400 变成 500，缺口 4 影响错误分类。修复后前端无需改代码即可获得正确语义。

## What Changes

- **凭证属主校验**：`UserProviderCredentialSerializer.validate_provider` 在 visibility=custom 之外，要求 `provider.created_by_id == request.user.id`；否则 400 `errors.provider`（文案：只能为自己的自定义供应商配置凭证）。平台管理员同样只能绑定自己创建的 custom 行（platform 行继续走平台 Key）。
- **重复凭证 400**：在 serializer `validate()` 中按 `(request.user, provider)` 预查（排除 instance 自身），或声明 `UniqueTogetherValidator`；返回 400 `errors.provider=["该供应商已存在凭证。"]`，不得落库、不得 500。同步给 queryset 加稳定排序。
- **platform 行写操作先做对象权限**：`AIProviderViewSet.update/partial_update/destroy` 在 serializer 校验前检查行权限（destroy 已走 `perform_destroy`，update/partial_update 需前置），普通用户对 platform 行返回 403；创建仍由 serializer 返回 400（无对象）。
- **AgentConfig 模型可用性接线**：`AgentConfigSerializer` 对所有模型引用（llm/tts/image/video/assistant 主模型、四个 `*_failover`、`assistant_failover`）调用 `is_model_usable_for_user(request.user, model)`；不可用时 400 字段级错误并带 helper 的中文 reason。`clone` 复制前同样校验目标用户可用性，避免克隆模板带入不可用 custom 模型（模板若含他人私有模型应拒绝克隆并提示）。
- **规范对齐**：`ai-gateway/credentials` 明确他人凭证读写 404（避免存在性泄露；修正现 spec 的 403 表述）、凭证属主绑定、(user, provider) 重复 400；`ai-gateway/provider-management` 明确 custom 行创建/修改权限与 platform 行对象权限 403、更新 CRUD 需求中「仅 admin」的旧表述；`data-model/ai-config` 明确配方模型引用必须通过 `is_model_usable_for_user`。

## Non-goals

- 不改凭证加密、`key_last4` 回显、verify 探测逻辑与分类文案。
- 不改 `annotate_chain_with_source` 的运行期解析与 source/price 语义；消费端点暴露 `source`/`price_points` 与 AIProvider 的 `service_fee_per_call` 已在 `2026-11-25-backend-billing-error-contract-alignment` 立项，本变更不重复。
- 不改 `/ai-models/` 管理员专属与 `/ai-models/creation/` 的 gen_params 契约；前端已改为从 `/ai-providers/` 的嵌套 `models` 派生可见模型（平台 + 自己的 custom），无需后端新增模型列表端点。
- 不做凭证共享、团队凭证或管理员代管。
- 不新增迁移（唯一约束已存在）。

## Capabilities

- `ai-gateway/credentials`（MODIFIED：用户凭证表——属主绑定、重复 400、他人 404、稳定排序）
- `ai-gateway/provider-management`（MODIFIED：AIProvider CRUD——platform 行对象权限 403、custom 行权限与旧「仅 admin」表述对齐）
- `data-model/ai-config`（MODIFIED：AgentConfig 智能体配方——模型引用可用性校验）

## Impact

- **代码**：`apps/ai_gateway/serializers.py`（凭证 validate/预查；AIProvider 对象权限可在 view 前置）、`apps/ai_gateway/views.py`（credentials queryset 排序；provider update/partial_update 前置权限）、`apps/creation/serializers/agent.py`（模型可用性校验，复用 `apps/ai_gateway/credentials.py:is_model_usable_for_user`）、`apps/creation/views/agent.py`（clone 校验）。
- **测试**：新增/补齐——他人私有 provider 建凭证 400；重复凭证 400 且不落库；platform 行 PATCH 403；AgentConfig 各模型字段/降级链引用他人 custom / 本人无凭证 custom → 400，platform / 本人有凭证 custom → 201；克隆含不可用模型 → 400；既有凭证/配方用例保持绿。
- **兼容性**：更严格校验可能拒绝历史上「能保存但运行期被跳过」的配方；属预期（配置应显式）。前端已按同一规则禁用/提示，正常 UI 路径不受影响。
- **文档**：`docs/API.md` 凭证错误码/字段错误、provider 403、AgentConfig 模型校验；`openspec/specs/*` 由本变更 delta 合并。
