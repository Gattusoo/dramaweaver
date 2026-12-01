# Design: 用户凭证消费缺口补齐

## 1. 凭证属主绑定

`UserProviderCredentialSerializer.validate_provider(provider)`：

```python
if provider.visibility != ProviderVisibility.CUSTOM:
    raise ValidationError("仅 visibility=custom 的供应商支持用户凭证；platform 行的 Key 由平台维护。")
request = self.context.get("request")
user = getattr(request, "user", None)
if user is None or not user.is_authenticated or provider.created_by_id != user.id:
    raise ValidationError("只能为自己的自定义供应商配置凭证")
return provider
```

- 平台管理员不豁免：custom 行本身就是个人资源；管理员管理平台 Key 用 `AIProvider.api_key_encrypted`。
- 失败返回 400，`data.errors.provider[0]` 为上述中文；前端字段错误优先展示。
- 读取不变：queryset 仍按 `user=request.user` 过滤，他人凭证 detail/PATCH/DELETE 均 404（见 §5 规范修正）。
- 运行期兜底：`credentials.resolve_credential` 同样要求 `provider.created_by_id == user.id`，本变更前可能存在的跨属主凭证行不再参与路由（无迁移，按行惰性失效）。

## 2. 重复凭证 400

两个可选实现，推荐 B：

- A. `Meta.validators = [UniqueTogetherValidator(queryset=..., fields=("user", "provider"))]`。难点：`user` 为 read-only 且由 create 注入，DRF 需在 `validate()` 前补 `attrs["user"]`；否则校验器取不到 user。若采用，需在 `validate()` 中注入请求用户，并排除 `self.instance`（更新场景 provider 可变）。
- B. 显式预查（与现有 `create` 注入逻辑一致）：

```python
def validate(self, attrs):
    provider = attrs.get("provider") or getattr(self.instance, "provider", None)
    request = self.context["request"]
    qs = UserProviderCredential.objects.filter(user=request.user, provider=provider)
    if self.instance is not None:
        qs = qs.exclude(pk=self.instance.pk)
    if provider is not None and qs.exists():
        raise serializers.ValidationError({"provider": "该供应商已存在凭证。"})
    return attrs
```

响应：

```json
HTTP 400
{"code":4000,"msg":"参数校验失败","data":{"errors":{"provider":["该供应商已存在凭证。"]}}}
```

- 并发兜底：保留 DB 唯一约束；`perform_create` 捕获 `IntegrityError` 并转 400 同文案（防止预查与插入之间的竞态落到 500）。可选 `transaction.atomic` 包裹。
- 测试须断言重复 POST 后行数不变、无 500。

## 3. platform 行对象权限 403

现状调用顺序：DRF `partial_update` → `serializer.is_valid()`（`AIProviderSerializer.validate` 对 platform+非管理员抛 400）→ `perform_update` 的 `_check_row_permission`（403）。修复：

```python
def update(self, request, *args, **kwargs):
    self._check_row_permission(self.get_object())
    return super().update(request, *args, **kwargs)

def partial_update(self, request, *args, **kwargs):
    self._check_row_permission(self.get_object())
    return super().partial_update(request, *args, **kwargs)
```

- 创建仍无对象：普通用户 POST platform 行由 serializer 给 400（`visibility` 字段错误），保持现契约。
- 普通用户 PATCH 他人 custom 行：`get_object()` 已因 queryset 过滤返回 404；自己的 custom 行正常。
- 保留 `perform_update` 的检查作为纵深防御（幂等）。
- serializer 中的 platform 非管理员校验保留（覆盖 POST/PUT 无对象场景与直接调用 serializer 的路径）。

## 4. AgentConfig 模型可用性

### 4.1 接线点

`AgentConfigSerializer` 已是 ModelSerializer；新增统一的字段校验：

```python
MODEL_FIELDS = ("llm_model_id", "tts_model_id", "image_model_id", "video_model_id", "assistant_model_id")

def validate(self, attrs):
    user = self.context["request"].user
    for field in MODEL_FIELDS:
        model = attrs.get(field)
        if model is not None:
            self._assert_usable(user, model, field)
    for field in ("llm_failover", "tts_failover", "image_failover", "video_failover", "assistant_failover"):
        for mid in attrs.get(field) or []:
            ...查找 AIModel，不存在给「模型不存在」；_assert_usable(..., field)
    return attrs

def _assert_usable(self, user, model, field):
    ok, reason = is_model_usable_for_user(user, model)
    if not ok:
        raise serializers.ValidationError({field: [reason]})
```

注意：

- `assistant_failover` 现有 `validate_assistant_failover` 只校验存在性 + supports_tools；保留并叠加可用性（或在其内部复用 helper）。
- `assistant_models` 三档由 `2026-11-24-backend-agentconfig-assistant-models-wiring` 接线，本变更要求该字段落地时同样调用 helper（在对应 change 的 tasks 中交叉引用；避免两变更同时改同一段代码时遗漏）。
- `llm_failover` 等 JSON 列表当前无类型校验；本变更只增加模型存在性/可用性，不改变既有允许空数组语义。字段级错误文案使用 helper 原文（含模型名/供应商名）。
- `is_model_usable_for_user` 已检查 provider/model `is_active` 与属主+启用凭证，无需重复实现。

### 4.2 克隆

`AgentConfigViewSet.clone` 直接复制模型/降级链。修改：复制前对新属主（request.user）逐个校验源配方引用的全部模型（含 failover 与 assistant 字段）；不可用则 400（文案「源配方包含当前用户不可用的模型：…」），不创建副本。模板（is_template=true）通常只应引用 platform 模型；若历史数据含 custom 模型，此校验会阻止跨用户克隆，符合属主隔离。

### 4.3 读取

不变：嵌套 `llm_model` 等仍用 `AIModelSerializer` 回显；不新增 `source`/`price_points`（见 Non-goals）。

## 5. 规范修正：他人凭证 404

现主 spec `ai-gateway/credentials` 写「他人（含平台管理员）请求读取用户 A 的凭证列表 → 403」；实际实现与前端任务均为 404（queryset 过滤，DRF `get_object` 抛 NotFound）。取舍：

- 403 会泄露「该 id 存在/属于他人」；404 更符合隐私与前端「不属于我 = 不存在」的处理。
- 本变更将 spec 改为 404，并明确 list 只含本人；PATCH/DELETE/verify 他人凭证同样 404。

## 6. 凭证列表排序

`UserProviderCredentialViewSet.get_queryset` 增加 `.order_by("-created_at", "-id")`，消除 `UnorderedObjectListWarning`，保证分页稳定。无迁移。

## 7. 验收与回归

复用前端 `tests/smoke_credentials.py` + `tests/credentials_backend_smoke.mjs` 的隔离后端（临时 sqlite、fake 200/401 供应商端点、`SAFE_FETCH_ALLOWED_HOSTS=127.0.0.1`）：

- 现有 51 项应保持通过；其中 3 项「缺口复现」在修复后改为断言正确拒绝：
  - 他人私有 provider 建凭证 → 400 `errors.provider`
  - 重复凭证 → 400 `errors.provider`，行数不变
  - AgentConfig 引用他人私有模型 → 400 `errors.llm_model_id`（或 `llm_failover`）
- 新增：platform 行 PATCH 403；无凭证 custom 模型建配方 400；本人有凭证 custom 模型建配方 201；克隆含不可用模型 400；凭证列表分页有序（两次请求 id 序列一致）。
- 后端单测：`apps/ai_gateway/tests/`、`apps/creation/tests/test_agent_config*.py`。

## 8. 兼容与风险

- 更严格校验会拒绝历史配方中「保存时能过、运行时被跳过」的 custom 模型引用；属预期，需在 `docs/API.md` 迁移说明中提示。
- 平台管理员同样不能为他人 custom 行建凭证；如未来需要代管，另立需求并加审计。
- `update/partial_update` 前置权限只改变错误码（400→403），不改变允许集合。
