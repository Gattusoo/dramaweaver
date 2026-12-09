"""AI Gateway 管理端点与配置 ViewSet。"""
import logging
import time
from datetime import timedelta

from django.db import models as dj_models
from django.db.models import Avg, DurationField, ExpressionWrapper, F, Sum
from django.utils import timezone
from rest_framework import status, viewsets
from rest_framework.decorators import action, api_view, permission_classes
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response

from apps.core.system.permissions import IsAdminOnly
from apps.core.utils.pagination import CustomPagination
from apps.creation.models import TaskRecord
from apps.creation.views.base import PlayScopedViewSet

from .adapters import build_adapter
from .circuit_breaker import OPEN, CircuitBreaker
from .gateway import read_failover_events
from .http import safe_request
from .models import AIModel, AIProvider, CostRecord
from .rate_limiter import RateLimiter
from .redis_client import get_store
from .router import supports_tools
from .security import classify_test_error
from .serializers import (
    AIModelCreationSerializer,
    AIModelSerializer,
    AIProviderSerializer,
    CostRecordSerializer,
)

logger = logging.getLogger(__name__)


# ─── 配置 ViewSet ────────────────────────────────────────────────────────────

class AIProviderViewSet(viewsets.ModelViewSet):
    """AIProvider 行级权限视图：

    - list/retrieve：管理员看全部；普通用户看 platform 行 + 自己创建的 custom 行
    - create：管理员可创建 platform/custom；普通用户仅可创建 custom（serializer 校验）
    - update/partial_update/destroy：管理员任意；普通用户仅限自己创建的 custom 行
    """

    serializer_class = AIProviderSerializer
    permission_classes = [IsAuthenticated]
    queryset = AIProvider.objects.all()  # 供 router basename 推导；实际过滤在 get_queryset

    def get_queryset(self):
        user = self.request.user
        qs = AIProvider.objects.all()
        if user and getattr(user, "is_platform_admin", False):
            return qs
        # 普通用户：platform 行（可读目录）+ 自己的 custom 行
        return qs.filter(
            dj_models.Q(visibility="platform") | dj_models.Q(created_by=user)
        )

    def _check_row_permission(self, instance):
        user = self.request.user
        if user and getattr(user, "is_platform_admin", False):
            return
        # 普通用户只能改自己的 custom 行
        if instance.visibility != "custom" or instance.created_by_id != user.id:
            from rest_framework.exceptions import PermissionDenied
            raise PermissionDenied("仅可管理自己创建的 custom 供应商；platform 行由平台管理员维护。")

    def update(self, request, *args, **kwargs):
        # 对象级权限先于请求体校验：普通用户改 platform 行返回 403 而非 400。
        # 单次取对象：partial_update 继承实现会回调本方法，权限判定与保存
        # 使用同一实例快照（避免重复 SELECT 与 TOCTOU）。
        instance = self.get_object()
        self._check_row_permission(instance)
        partial = kwargs.pop("partial", False)
        serializer = self.get_serializer(instance, data=request.data, partial=partial)
        serializer.is_valid(raise_exception=True)
        serializer.save()
        return Response(serializer.data)

    def perform_destroy(self, instance):
        self._check_row_permission(instance)
        instance.delete()


class UserProviderCredentialViewSet(viewsets.ModelViewSet):
    """用户凭证 CRUD + verify。

    - queryset 按 request.user 过滤（属主私有，他人不可见）
    - GET 永不回显明文 Key（serializer 仅回 key_last4）
    - POST /api/user-credentials/{id}/verify/ 触发一次最小请求验证凭证可用性，
      并回写 last_verified_at（无论成败）
    """

    serializer_class = None  # 延迟到 get_serializer_class
    permission_classes = [IsAuthenticated]
    http_method_names = ["get", "post", "put", "patch", "delete", "head", "options"]

    def get_serializer_class(self):
        from .serializers import UserProviderCredentialSerializer
        return UserProviderCredentialSerializer

    def get_queryset(self):
        from .models import UserProviderCredential
        return (
            UserProviderCredential.objects
            .filter(user=self.request.user)
            .select_related("provider")
            .order_by("-created_at", "-id")  # 稳定分页：避免 UnorderedObjectListWarning 与页间漂移
        )

    def perform_create(self, serializer):
        serializer.save()  # user 在 serializer.create 内自 request.user 取

    @action(detail=True, methods=["post"])
    def verify(self, request, pk=None):
        """对该凭证做一次最小请求（默认 GET provider.base_url）验证可用性。

        无论成败都回写 last_verified_at；失败文案脱敏（不回显响应体/异常串）。
        """
        from django.utils import timezone

        cred = self.get_object()
        ok = False
        reason = ""
        try:
            plain = cred.get_key()
            if not plain:
                reason = "凭证为空或解密失败"
            else:
                # 最小请求：对 base_url 发 GET，超时 10s
                # 401/403 视为"凭证无效"；其他 4xx/5xx 视为"端点可达但业务异常"
                resp = safe_request(cred.provider, "GET", cred.provider.base_url, timeout=10,
                                    headers={"Authorization": f"Bearer {plain}"})
                if resp.status_code in (401, 403):
                    reason = "鉴权失败（API Key 无效或无权限）"
                elif resp.status_code >= 500:
                    reason = f"目标服务返回 HTTP {resp.status_code}"
                else:
                    ok = True
                    reason = "ok"
        except Exception as exc:  # noqa: BLE001 — 脱敏后返回
            reason = classify_test_error(exc)

        cred.last_verified_at = timezone.now()
        cred.save(update_fields=["last_verified_at", "updated_at"])
        return Response({
            "ok": ok,
            "reason": reason,
            "last_verified_at": cred.last_verified_at,
        })


class AIModelViewSet(viewsets.ModelViewSet):
    serializer_class = AIModelSerializer
    queryset = AIModel.objects.all()
    permission_classes = [IsAdminOnly]

    def destroy(self, request, *args, **kwargs):
        instance = self.get_object()
        from .lifecycle import model_references
        references = model_references(instance)
        if references:
            return Response(
                {
                    "detail": "model_in_use: 模型被智能体配方引用，请先解除引用",
                    "references": references,
                },
                status=status.HTTP_409_CONFLICT,
            )
        instance.delete()
        return Response(status=status.HTTP_204_NO_CONTENT)

    @action(detail=False, methods=["post"], url_path="bulk")
    def bulk(self, request):
        """批量启停/删除：enable/disable 幂等；delete 逐项引用保护。"""
        from .lifecycle import model_references

        raw_ids = request.data.get("ids")
        action = request.data.get("action")
        if action not in ("enable", "disable", "delete"):
            return Response(
                {"detail": "action 必须是 enable/disable/delete"},
                status=status.HTTP_400_BAD_REQUEST,
            )
        if not isinstance(raw_ids, list) or not raw_ids:
            return Response(
                {"detail": "ids 必须是非空数组"},
                status=status.HTTP_400_BAD_REQUEST,
            )
        ids = []
        for value in raw_ids:
            try:
                ids.append(int(value))
            except (TypeError, ValueError):
                return Response(
                    {"detail": f"非法模型 id: {value}"},
                    status=status.HTTP_400_BAD_REQUEST,
                )
        models = {m.pk: m for m in AIModel.objects.filter(pk__in=ids)}
        updated, deleted, blocked = [], [], []
        for model_id in ids:
            instance = models.get(model_id)
            if instance is None:
                blocked.append({"id": model_id, "reason": "not_found"})
                continue
            if action == "delete":
                references = model_references(instance)
                if references:
                    blocked.append({"id": model_id, "references": references})
                else:
                    instance.delete()
                    deleted.append(model_id)
            else:
                target = action == "enable"
                if instance.is_active != target:
                    instance.is_active = target
                    instance.save(update_fields=["is_active"])
                updated.append(model_id)
        return Response(
            {"action": action, "updated": updated, "deleted": deleted,
             "blocked": blocked}
        )


class CostRecordViewSet(PlayScopedViewSet):
    serializer_class = CostRecordSerializer
    queryset = CostRecord.objects.all()
    http_method_names = ["get", "head", "options"]


# ─── 看板端点 ────────────────────────────────────────────────────────────────

def _provider_status(provider, breaker, limiter):
    state = breaker.state(provider.pk)
    healthy = state != OPEN
    since = timezone.now() - timedelta(hours=24)

    tasks = TaskRecord.objects.filter(
        ai_provider=provider, created_at__gte=since
    )
    total_calls = tasks.count()
    success_calls = tasks.filter(status="SUCCESS").count()
    latency_expr = ExpressionWrapper(
        F("completed_at") - F("started_at"), output_field=DurationField()
    )
    avg_latency = tasks.filter(
        started_at__isnull=False, completed_at__isnull=False
    ).aggregate(avg=Avg(latency_expr))["avg"]
    avg_latency_ms = int(avg_latency.total_seconds() * 1000) if avg_latency else 0
    total_cost = CostRecord.objects.filter(
        provider=provider, created_at__gte=since
    ).aggregate(total=Sum("total_cost"))["total"] or 0

    rate_limit = provider.rate_limit or {}
    tool_models = [m.model_name for m in provider.models.filter(is_active=True) if supports_tools(m)]
    return {
        "id": provider.pk,
        "name": provider.name,
        "type": provider.provider_type,
        "state": state,
        "healthy": healthy,
        "supports_tools": bool(tool_models),
        "tool_models": tool_models,
        "stats": {
            "total_calls": total_calls,
            "success_rate": round(success_calls / total_calls, 4) if total_calls else 0,
            "avg_latency_ms": avg_latency_ms,
            "total_cost": float(total_cost),
        },
        "rate_limit": {
            "current_rpm": limiter.current_rpm(provider.pk),
            "max_rpm": rate_limit.get("max_rpm", 0),
            "current_concurrent": limiter.current_concurrent(provider.pk),
            "max_concurrent": rate_limit.get("max_concurrent", 0),
        },
    }


@api_view(["GET"])
@permission_classes([IsAdminOnly])
def supported_adapters(request):
    """GET /api/ai-gateway/adapters/ — 五类协议家族 + 兼容的能力分组视图。

    协议 = API 家族（openai_compat / openai_responses / anthropic_messages /
    gemini_generate / custom），与能力 model_type 正交；OpenAI 兼容家族一个
    协议服务 LLM/IMAGE/TTS/VIDEO，端点由模型类型选择。旧前端可继续读
    `protocols` 能力分组（值已归一为五类实现键）。
    """
    from .protocols import MODEL_TYPES, PROTOCOL_FAMILIES, PROTOCOLS

    families = []
    for family, label in PROTOCOL_FAMILIES.items():
        implementations = []
        supported = set()
        for key, info in PROTOCOLS.items():
            if info["family"] != family:
                continue
            implementations.append({
                "protocol": key,
                "label": info["label"],
                "types": list(info["types"]),
            })
            supported.update(info["types"])
        families.append({
            "family": family,
            "label": label,
            "types": [t for t in MODEL_TYPES if t in supported],
            "protocols": implementations,
        })

    # 兼容视图：仍按能力分组（旧前端），协议值已归一为五类实现键。
    groups = {"LLM": [], "IMAGE": [], "TTS": [], "VIDEO": [], "CUSTOM": []}
    for family in families:
        for impl in family["protocols"]:
            if family["family"] == "custom":
                groups["CUSTOM"].append(
                    {"protocol": impl["protocol"], "label": impl["label"]})
                continue
            for model_type in impl["types"]:
                groups[model_type].append(
                    {"protocol": impl["protocol"], "label": impl["label"]})
    return Response({
        "count": len(families),
        "families": families,
        "protocols": groups,
    })


@api_view(["GET"])
@permission_classes([IsAuthenticated])
def creation_models(request):
    """GET /api/ai-models/creation/ — 创作者可读的创作模型列表。

    仅返回 is_active=True 且 capabilities.gen_params 非空的模型（声明了创作参数
    选项的生成类模型），轻量序列化不含 cost_config / provider。管理端点
    AIModelViewSet（IsAdminOnly）保持不变。
    """
    qs = (
        AIModel.objects.filter(is_active=True, capabilities__has_key="gen_params")
        .order_by("id")
    )
    # JSON key 查询在各 DB 上对空 dict / 非 dict 的语义不完全一致，Python 侧再滤一遍。
    models = [
        m for m in qs
        if isinstance(m.capabilities.get("gen_params"), dict) and m.capabilities["gen_params"]
    ]
    paginator = CustomPagination()
    page = paginator.paginate_queryset(models, request)
    serializer = AIModelCreationSerializer(page, many=True)
    return paginator.get_paginated_response(serializer.data)


@api_view(["GET"])
@permission_classes([IsAdminOnly])
def ai_gateway_status(request):
    """GET /api/ai-gateway/status/ — Provider 健康看板。"""
    breaker = CircuitBreaker(store=get_store())
    limiter = RateLimiter(store=get_store())
    providers = AIProvider.objects.filter(is_active=True).order_by("provider_type", "priority")
    payload = [_provider_status(p, breaker, limiter) for p in providers]
    since_ts = time.time() - 24 * 3600
    events = read_failover_events(store=get_store(), since=since_ts)
    return Response({"providers": payload, "failover_events_24h": events})


@api_view(["POST"])
@permission_classes([IsAdminOnly])
def provider_test(request, pk):
    """POST /api/ai-gateway/providers/{id}/test/ — 连通性测试。

    发起请求前先复验 base_url（防存量 SSRF），错误回显为分类文案不透出原始异常。"""
    from .security import classify_test_error, validate_base_url

    try:
        provider = AIProvider.objects.get(pk=pk)
    except AIProvider.DoesNotExist:
        return Response({"detail": "provider 不存在"}, status=status.HTTP_404_NOT_FOUND)

    ok, reason = validate_base_url(provider.base_url)
    if not ok:
        return Response({"detail": f"base_url 校验失败: {reason}"},
                        status=status.HTTP_400_BAD_REQUEST)

    start = time.time()
    tools_mode = request.data.get("mode") == "tools"
    model_id = request.data.get("model_id")
    try:
        from .adapters import resolve_runtime_protocol
        if model_id not in (None, ""):
            try:
                model_id = int(model_id)
            except (TypeError, ValueError):
                return Response({"detail": f"model_not_found: 非法 model_id {model_id}"},
                                status=status.HTTP_400_BAD_REQUEST)
            model = provider.models.filter(pk=model_id, is_active=True).first()
            if model is None:
                return Response(
                    {"detail": "model_not_found: 模型不属于该供应商、不存在或已下线"},
                    status=status.HTTP_400_BAD_REQUEST)
        else:
            model = provider.models.filter(
                is_active=True, model_type=provider.provider_type
            ).order_by("id").first()
            if model is None:
                return Response(
                    {"success": False, "latency_ms": 0,
                     "error": "no_model_for_provider_type: 该供应商没有与默认类型匹配的启用模型"}
                )
        test_type = model.model_type
        api_protocol = resolve_runtime_protocol(provider, model, test_type)
        adapter = build_adapter(provider, model=model, capability=test_type)
        echo = {
            "model_id": model.pk,
            "model_name": model.model_name,
            "model_type": model.model_type,
            "api_protocol": api_protocol,
        }
        if test_type == "LLM" and tools_mode:
            if not supports_tools(model):
                return Response({"success": False, "latency_ms": 0, "supports_tools": False,
                                 "error": "该模型未标记 supports_tools", **echo})
            result = adapter.chat(
                [{"role": "user", "content": "调用 ping 工具"}], "You are a test.",
                [{"name": "ping", "description": "连通性测试", "input_schema": {"type": "object", "properties": {}}}],
                {"model": model.model_name, "max_tokens": 64},
            )
            return Response({"success": True, "latency_ms": int((time.time() - start) * 1000),
                             "error": None, "supports_tools": True,
                             "stop_reason": result.get("stop_reason"), **echo})
        if test_type in ("IMAGE", "VIDEO") and not request.data.get("confirm_cost"):
            return Response({"success": False, "latency_ms": 0, "requires_confirm": True,
                             "error": "图像/视频连通性测试会产生一次真实生成费用，请传 confirm_cost=true 确认",
                             **echo})
        if test_type == "LLM":
            adapter.generate("ping", "You are a test.", {"model": model.model_name, "max_tokens": 5})
        elif test_type == "TTS":
            adapter.synthesize("测试", "test_voice", {"duration_seconds": 0})
        elif test_type == "IMAGE":
            adapter.generate("ping", [], {"model": model.model_name})
        elif test_type == "VIDEO":
            adapter.image_to_video("https://example.com/ping.png", {"duration": 1}, wait=False)
        latency_ms = int((time.time() - start) * 1000)
        return Response({"success": True, "latency_ms": latency_ms, "error": None, **echo})
    except Exception as exc:
        logger.exception("provider_test provider=%s 失败", pk)
        return Response(
            {"success": False, "latency_ms": int((time.time() - start) * 1000),
             "error": classify_test_error(exc)},
            status=status.HTTP_200_OK,
        )


# ─── 协议探测 ────────────────────────────────────────────────────────────────

def _probe_options(data):
    """解析 deep/deep_model 选项；返回 (deep, deep_model, error_response)。"""
    deep = data.get("deep", False)
    if not isinstance(deep, bool):
        return False, None, Response(
            {"detail": "invalid_probe_target: deep 必须是布尔值"},
            status=status.HTTP_400_BAD_REQUEST)
    deep_model = None
    if "deep_model" in data:
        from .probe import validate_deep_model

        value = data.get("deep_model")
        ok, _reason = validate_deep_model(value)
        if not ok:
            return False, None, Response(
                {"detail": "invalid_deep_model: deep_model 必须是非空字符串、长度 ≤128、"
                           "仅允许字母/数字/点/下划线/连字符且不能是 . 或 .."},
                status=status.HTTP_400_BAD_REQUEST)
        deep_model = value
    return deep, deep_model, None


@api_view(["POST"])
@permission_classes([IsAdminOnly])
def provider_probe(request, pk):
    """POST /api/ai-gateway/providers/{id}/probe/ — 已保存供应商协议探测。

    使用库内 base_url 与平台 Key（忽略请求体 base_url）；custom 属主凭证解析
    另立 change，取不到平台 Key 返回 400 no_credential。只读、默认零计费。
    """
    from .probe import run_probe

    try:
        provider = AIProvider.objects.get(pk=pk)
    except AIProvider.DoesNotExist:
        return Response({"detail": "provider 不存在"}, status=status.HTTP_404_NOT_FOUND)
    api_key = (provider.api_key_encrypted or "").strip()
    if not api_key:
        return Response(
            {"detail": "no_credential: 该供应商没有平台 Key，无法发起探测"},
            status=status.HTTP_400_BAD_REQUEST,
        )
    deep, deep_model, error = _probe_options(request.data)
    if error is not None:
        return error
    result = run_probe(
        provider.base_url, api_key, visibility=provider.visibility,
        provider=provider, deep=deep, deep_model=deep_model,
    )
    return Response(result)


@api_view(["POST"])
@permission_classes([IsAdminOnly])
def probe_provider(request):
    """POST /api/ai-gateway/providers/probe/ — 未保存目标探测（admin）。

    body: {base_url, api_key, visibility, deep?, deep_model?}。key 仅用于本次
    请求（不入库、不回显、不写日志）；未保存目标不享受 SAFE_FETCH_ALLOWED_HOSTS
    白名单豁免。
    """
    from .probe import run_probe
    from .security import validate_base_url

    base_url = request.data.get("base_url")
    if not isinstance(base_url, str) or not base_url.strip():
        return Response(
            {"detail": "invalid_probe_target: base_url 不能为空"},
            status=status.HTTP_400_BAD_REQUEST,
        )
    base_url = base_url.strip()
    ok, reason = validate_base_url(base_url)
    if not ok:
        return Response(
            {"detail": f"invalid_probe_target: {reason}"},
            status=status.HTTP_400_BAD_REQUEST,
        )
    visibility = request.data.get("visibility")
    if visibility not in ("platform", "custom"):
        return Response(
            {"detail": "invalid_probe_target: visibility 必须是 platform/custom"},
            status=status.HTTP_400_BAD_REQUEST,
        )
    api_key = request.data.get("api_key") or ""
    if not isinstance(api_key, str):
        return Response(
            {"detail": "invalid_probe_target: api_key 必须是字符串"},
            status=status.HTTP_400_BAD_REQUEST,
        )
    deep, deep_model, error = _probe_options(request.data)
    if error is not None:
        return error
    result = run_probe(
        base_url, api_key, visibility=visibility, provider=None,
        deep=deep, deep_model=deep_model, allow_whitelist=False,
    )
    return Response(result)


# ─── 模型发现 ────────────────────────────────────────────────────────────────

@api_view(["GET"])
@permission_classes([IsAdminOnly])
def provider_models(request, pk):
    """GET /api/ai-gateway/providers/{id}/models/ — 拉取该供应商可用模型。

    LLM（OpenAI 兼容 / Claude / Gemini）实时拉取；IMAGE/TTS/VIDEO 返回静态已知清单。
    始终可手动填 model_name 兜底。返回 {source, models, existing, existing_models, models_truncated}。
    """
    try:
        provider = AIProvider.objects.get(pk=pk)
    except AIProvider.DoesNotExist:
        return Response({"detail": "provider 不存在"}, status=status.HTTP_404_NOT_FOUND)

    from .model_catalog import fetch_provider_models
    return Response(fetch_provider_models(provider))


@api_view(["POST"])
@permission_classes([IsAdminOnly])
def import_provider_models(request, pk):
    """POST /api/ai-gateway/providers/{id}/models/import/ — 按显式选择导入模型。

    body 二选一：
    - models: [{model_name, model_type, api_protocol?}]（推荐）
    - model_names: [...]（兼容；按 provider 默认类型导入，warnings 含 legacy_default_type）
    两者都缺失/为空返回 400 selection_required；已存在同名模型按类型/协议跳过或报冲突。
    """
    try:
        provider = AIProvider.objects.get(pk=pk)
    except AIProvider.DoesNotExist:
        return Response({"detail": "provider 不存在"}, status=status.HTTP_404_NOT_FOUND)

    data = request.data if isinstance(request.data, dict) else {}
    from .model_catalog import ModelImportError
    from .model_catalog import import_provider_models as _import
    try:
        result = _import(
            provider,
            model_names=data.get("model_names"),
            models=data.get("models"),
        )
    except ModelImportError as exc:
        return Response({"detail": str(exc)}, status=status.HTTP_400_BAD_REQUEST)
    return Response(result)
