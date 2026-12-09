"""ai_gateway serializers。"""
from django.db import IntegrityError, transaction
from rest_framework import serializers
from rest_framework.exceptions import APIException

from .models import (
    AIModel,
    AIProvider,
    CostRecord,
    ProviderVisibility,
    UserProviderCredential,
)
from .security import validate_base_url


class ProtocolContractError(APIException):
    """协议写入错误：走 400 {"detail": "<标识>: ..."} 统一通道。"""

    status_code = 400
    default_detail = "protocol_capability_mismatch"
    default_code = "protocol_capability_mismatch"


class AIModelSerializer(serializers.ModelSerializer):
    # 兼容字段：旧客户端可用 adapter_type 写协议；读取回显归一后的协议（不落库）。
    adapter_type = serializers.CharField(
        required=False, allow_blank=True, write_only=False,
        help_text="已弃用；写侧按旧别名归一为 api_protocol。",
    )

    class Meta:
        model = AIModel
        fields = [
            "id", "provider", "model_name", "display_name", "model_type",
            "api_protocol", "adapter_type", "capabilities", "cost_config",
            "is_active", "created_at",
        ]
        read_only_fields = ["created_at"]

    def to_representation(self, instance):
        data = super().to_representation(instance)
        # 读侧回显：模型协议优先，否则继承 provider 解析结果（adapter_type 已弃用）。
        from .protocols import normalize_protocol, resolve_model_protocol
        data["adapter_type"] = resolve_model_protocol(
            getattr(instance, "provider", None), instance) or ""
        # 旧按能力拆分的协议名（openai_chat/openai_images/...）归一为五类协议。
        if data.get("api_protocol"):
            data["api_protocol"] = normalize_protocol(data["api_protocol"])
        return data

    def validate(self, attrs):
        from .protocols import (
            PROTOCOLS,
            normalize_protocol,
            normalize_writable_protocol,
            protocol_matches_type,
            protocol_write_error,
            resolve_provider_protocol,
        )

        model_type = attrs.get("model_type") or getattr(self.instance, "model_type", None)
        adapter_submitted = "adapter_type" in attrs
        submitted_adapter = attrs.pop("adapter_type", None)
        submitted_adapter = (submitted_adapter or "").strip().lower()
        if "api_protocol" in attrs:
            raw_protocol = attrs.get("api_protocol") or None
            write_error = protocol_write_error(raw_protocol) if raw_protocol else None
            if write_error:
                raise ProtocolContractError(f"unknown_protocol: {write_error}")
            api_protocol = (
                normalize_writable_protocol(raw_protocol) if raw_protocol else None)
            if raw_protocol and api_protocol is None:
                raise ProtocolContractError(
                    f"unknown_protocol: 未知的 api_protocol: {raw_protocol}")
            attrs["api_protocol"] = api_protocol
        else:
            api_protocol = normalize_protocol(
                getattr(self.instance, "api_protocol", None))
        if submitted_adapter:
            write_error = protocol_write_error(submitted_adapter)
            if write_error:
                raise ProtocolContractError(
                    f"unknown_protocol: adapter_type {write_error}")
            alias_protocol = normalize_writable_protocol(submitted_adapter)
            if alias_protocol is None:
                raise ProtocolContractError(
                    f"unknown_protocol: 未知的 adapter_type: {submitted_adapter}")
            if api_protocol and api_protocol != alias_protocol:
                raise ProtocolContractError(
                    f"protocol_conflict: api_protocol={api_protocol} 与 "
                    f"adapter_type={submitted_adapter}（归一为 {alias_protocol}）不一致")
            if not api_protocol:
                attrs["api_protocol"] = alias_protocol
                api_protocol = alias_protocol
        # 生效协议（显式或继承 provider 默认）都必须支持 model_type：
        # create 总是校验；PATCH 仅在提交协议/类型/供应商相关字段时校验，
        # 避免历史错误数据阻塞无关字段更新（如只改 display_name）。
        provider = attrs.get("provider") or getattr(self.instance, "provider", None)
        effective_protocol = api_protocol or resolve_provider_protocol(provider)
        protocol_relevant = (
            self.instance is None
            or "model_type" in attrs
            or "provider" in attrs
            or "api_protocol" in attrs
            or adapter_submitted
        )
        if effective_protocol and protocol_relevant:
            if effective_protocol not in PROTOCOLS:
                raise ProtocolContractError(
                    f"未知的 api_protocol: {effective_protocol}")
            if model_type and not protocol_matches_type(effective_protocol, model_type):
                raise ProtocolContractError(
                    f"protocol_capability_mismatch: {effective_protocol} 不支持 {model_type} 能力")
        # 路径插值协议（如 gemini_generate）的模型名在保存侧同样校验：
        # 导入链与运行时适配器之外，直接 POST/PATCH 也不得落库 ../admin 等名字。
        from .protocols import (
            protocol_uses_model_in_path,
            validate_model_name_for_path,
        )
        model_name = attrs.get("model_name") or getattr(self.instance, "model_name", "")
        if protocol_uses_model_in_path(effective_protocol):
            ok, reason = validate_model_name_for_path(model_name)
            if not ok:
                raise ProtocolContractError(f"invalid_model_name: {reason}")
        # capabilities.parameters 结构校验与 source 归一（管理员写侧一律 manual）。
        if "capabilities" in attrs:
            capabilities = attrs.get("capabilities")
            if not isinstance(capabilities, dict):
                raise serializers.ValidationError(
                    {"capabilities": ["capabilities 必须是对象。"]})
            parameters = capabilities.get("parameters")
            if parameters is not None:
                from .parameters import validate_parameters_schema
                ok, reason = validate_parameters_schema(parameters)
                if not ok:
                    raise serializers.ValidationError(
                        {"capabilities": [f"parameters 非法: {reason}"]})
                capabilities = {**capabilities,
                                "parameters": {**parameters, "source": "manual"}}
                attrs["capabilities"] = capabilities

        # 应用层 (provider, model_name) 唯一校验（数据库约束兜底）。
        provider = attrs.get("provider") or getattr(self.instance, "provider", None)
        model_name = attrs.get("model_name") or getattr(self.instance, "model_name", None)
        if provider is not None and model_name:
            qs = AIModel.objects.filter(provider=provider, model_name=model_name)
            if self.instance is not None:
                qs = qs.exclude(pk=self.instance.pk)
            if qs.exists():
                raise serializers.ValidationError(
                    {"model_name": ["该供应商下已存在同名模型。"]})
        return attrs


class AIModelCreationSerializer(serializers.ModelSerializer):
    """创作者可读的创作模型轻量视图。

    只暴露 id / display_name / model_type / capabilities（含 gen_params）；
    不含 cost_config / model_name / provider —— 定价与内部标识属管理敏感数据。
    """

    class Meta:
        model = AIModel
        fields = ["id", "display_name", "model_type", "capabilities"]


class AIProviderSerializer(serializers.ModelSerializer):
    models = AIModelSerializer(many=True, read_only=True)
    has_key = serializers.SerializerMethodField()
    # 只读费率披露：custom 行每次调用向属主收取的固定服务费（分）；platform 行为 null
    service_fee_per_call = serializers.SerializerMethodField()

    class Meta:
        model = AIProvider
        fields = [
            "id", "name", "provider_type", "adapter_type", "api_protocol",
            "protocol_config", "base_url", "api_key_encrypted",
            "has_key", "visibility", "created_by", "is_active", "priority",
            "rate_limit", "timeout_seconds", "retry_count", "models", "created_at",
            "service_fee_per_call",
        ]
        read_only_fields = ["created_at", "created_by"]
        extra_kwargs = {
            "adapter_type": {
                "help_text": (
                    "已弃用：写侧按旧别名归一为五类协议（openai_compat / "
                    "openai_responses / anthropic_messages / gemini_generate / custom），"
                    "读取回显归一后的协议。旧值如 openai / deepseek / claude / dall_e / "
                    "seedream / flux / cosyvoice / openai_tts / volcengine_doubao / "
                    "minimax_tts / edge_tts / kling / hailuo，或自定义 custom_openai。"
                ),
            },
            "base_url": {
                "help_text": (
                    "API 地址。MiniMax（海螺 TTS / 视频）需在 query 带 GroupId，"
                    "如 https://api.minimax.chat?GroupId=xxx；其余为标准根地址"
                    "（如 https://api.deepseek.com/v1、https://api.klingai.com）。"
                    "仅允许 http/https 公网地址；本地模型（Ollama/ComfyUI）需设"
                    " AI_GATEWAY_ALLOW_LOCAL_BASE_URL=True（仅管理员可配 platform 行内网）。"
                ),
            },
            "api_key_encrypted": {
                "write_only": True,  # GET 不回显明文 key，只透出 has_key
                "help_text": (
                    "API 密钥（仅 platform 行可写）。可灵（kling）约定存 'access_key:secret_key'"
                    "（冒号分隔）用于签 JWT；其余供应商为普通 api_key。custom 行不应携带。"
                ),
            },
            "visibility": {
                "help_text": (
                    "platform=平台内置（仅管理员可创建/修改，可指内网，可携带平台 Key）；"
                    "custom=用户自建（任何已认证用户可创建，强制公网 HTTPS，Key 走"
                    " UserProviderCredential，本字段必须为空）。"
                ),
            },
        }

    def to_representation(self, instance):
        data = super().to_representation(instance)
        # 旧按能力拆分的协议名归一为五类协议（只改回显，不写库）。
        if data.get("api_protocol"):
            from .protocols import normalize_protocol
            data["api_protocol"] = normalize_protocol(data["api_protocol"])
        return data

    def validate_base_url(self, value):
        ok, reason = validate_base_url(value)
        if not ok:
            raise serializers.ValidationError(reason)
        return value

    def validate(self, attrs):
        visibility = attrs.get("visibility") or getattr(self.instance, "visibility", ProviderVisibility.PLATFORM)
        api_key = attrs.get("api_key_encrypted")
        base_url = attrs.get("base_url") or getattr(self.instance, "base_url", "")
        request = self.context.get("request")
        user = getattr(request, "user", None) if request else None
        # 平台管理员标记：项目用 CustomUser.is_platform_admin（非 Django is_staff）
        is_admin = bool(user and getattr(user, "is_platform_admin", False))

        # visibility=custom 行不允许携带平台 Key（Key 走 UserProviderCredential）
        if visibility == ProviderVisibility.CUSTOM and api_key:
            raise serializers.ValidationError({
                "api_key_encrypted": "custom 行不携带平台 Key；请使用 UserProviderCredential。"
            })

        # visibility=platform 行仅管理员可写；普通用户创建/修改 platform 行一律拒绝
        if visibility == ProviderVisibility.PLATFORM and not is_admin:
            raise serializers.ValidationError({
                "visibility": "platform 行仅平台管理员可创建/修改。"
            })

        # custom 行强制公网 HTTPS（user 自建不可指内网，即便设了 AI_GATEWAY_ALLOW_LOCAL_BASE_URL）
        if visibility == ProviderVisibility.CUSTOM and base_url:
            from urllib.parse import urlsplit
            parts = urlsplit(str(base_url))
            if parts.scheme != "https":
                raise serializers.ValidationError({
                    "base_url": "custom 行仅允许 https 公网地址（http 与内网均不允许）。"
                })

        from .protocols import (
            PROTOCOLS,
            normalize_protocol,
            normalize_writable_protocol,
            protocol_matches_type,
            protocol_write_error,
            resolve_provider_protocol_from_values,
            validate_protocol_config,
        )

        if "api_protocol" in attrs:
            raw_protocol = attrs.get("api_protocol") or None
            write_error = protocol_write_error(raw_protocol) if raw_protocol else None
            if write_error:
                raise ProtocolContractError(f"unknown_protocol: {write_error}")
            api_protocol = (
                normalize_writable_protocol(raw_protocol) if raw_protocol else None)
            if raw_protocol and api_protocol is None:
                raise ProtocolContractError(
                    f"unknown_protocol: 未知的 api_protocol: {raw_protocol}")
            attrs["api_protocol"] = api_protocol
        else:
            api_protocol = normalize_protocol(
                getattr(self.instance, "api_protocol", None)
                if self.instance is not None else None)

        # adapter_type 兼容写：归一为 api_protocol；同时提交且归一后不一致 → protocol_conflict
        submitted_adapter = attrs.get("adapter_type")
        conflict = None
        if submitted_adapter is not None:
            submitted_adapter = (submitted_adapter or "").strip().lower()
            if submitted_adapter:
                write_error = protocol_write_error(submitted_adapter)
                if write_error:
                    raise ProtocolContractError(
                        f"unknown_protocol: adapter_type {write_error}")
                alias_protocol = normalize_writable_protocol(submitted_adapter)
                if alias_protocol is None:
                    raise ProtocolContractError(
                        f"unknown_protocol: 未知的 adapter_type: {submitted_adapter}")
                if api_protocol and api_protocol != alias_protocol:
                    conflict = (api_protocol, submitted_adapter, alias_protocol)
                if not api_protocol:
                    attrs["api_protocol"] = alias_protocol
                    api_protocol = alias_protocol

        # 协议能力校验先于冲突上报：显式、别名或继承的生效协议都必须支持 provider_type。
        provider_type = (attrs.get("provider_type")
                         or getattr(self.instance, "provider_type", None))
        effective_protocol = api_protocol or resolve_provider_protocol_from_values(
            attrs.get("api_protocol") if "api_protocol" in attrs
            else (getattr(self.instance, "api_protocol", None) if self.instance else None),
            attrs.get("adapter_type") if "adapter_type" in attrs
            else (getattr(self.instance, "adapter_type", "") if self.instance else ""),
        )
        protocol_relevant = self.instance is None or any(
            key in attrs for key in ("api_protocol", "adapter_type", "provider_type"))
        if effective_protocol and protocol_relevant:
            if effective_protocol not in PROTOCOLS:
                raise ProtocolContractError(
                    f"未知的 api_protocol: {effective_protocol}")
            if provider_type and not protocol_matches_type(effective_protocol, provider_type):
                raise ProtocolContractError(
                    f"protocol_capability_mismatch: {effective_protocol} "
                    f"不支持 {provider_type} 能力")
        if conflict:
            api, adapter, alias = conflict
            raise ProtocolContractError(
                f"protocol_conflict: api_protocol={api} 与 "
                f"adapter_type={adapter}（归一为 {alias}）不一致")

        # protocol_config 仅 openai_compat（OpenAI 兼容家族）支持路径覆盖。
        # 状态不变量：切换协议时若未显式清空存量配置，也按非 openai_compat 拒绝；
        # 旧 adapter_type 别名（openai / custom_openai）按运行期解析结果参与判定。
        protocol_touched = any(
            key in attrs for key in ("api_protocol", "adapter_type", "protocol_config"))
        if protocol_touched:
            if "protocol_config" in attrs:
                protocol_config = attrs.get("protocol_config") or {}
                ok, reason = validate_protocol_config(protocol_config)
                if not ok:
                    raise serializers.ValidationError({"protocol_config": [reason]})
            else:
                protocol_config = (
                    getattr(self.instance, "protocol_config", None) or {}
                    if self.instance is not None else {}
                )
            effective = resolve_provider_protocol_from_values(
                attrs.get("api_protocol") if "api_protocol" in attrs
                else getattr(self.instance, "api_protocol", None),
                attrs.get("adapter_type") if "adapter_type" in attrs
                else getattr(self.instance, "adapter_type", ""),
            )
            if protocol_config and effective != "openai_compat":
                raise serializers.ValidationError({
                    "protocol_config": [
                        "仅 OpenAI 兼容（openai_compat）协议支持路径覆盖；切换协议前请先清空 protocol_config。"
                    ]
                })
            if "protocol_config" in attrs:
                attrs["protocol_config"] = protocol_config

        return attrs

    def create(self, validated_data):
        # custom 行 created_by 自动落当前用户；platform 行 created_by 留空
        visibility = validated_data.get("visibility", ProviderVisibility.PLATFORM)
        request = self.context.get("request")
        if visibility == ProviderVisibility.CUSTOM and request and request.user.is_authenticated:
            validated_data["created_by"] = request.user
        return super().create(validated_data)

    def get_has_key(self, obj) -> bool:
        return bool(obj.api_key_encrypted)

    def get_service_fee_per_call(self, obj):
        """platform 行按用量计价无固定服务费 → null；custom 行暴露部署配置费率。"""
        if obj.visibility != ProviderVisibility.CUSTOM:
            return None
        from django.conf import settings as dj_settings
        return int(getattr(dj_settings, "SERVICE_FEE_PER_CALL", 0) or 0)


class UserProviderCredentialSerializer(serializers.ModelSerializer):
    """用户凭证序列化器：写接收明文（api_key 字段），读只回 key_last4 + label。

    - 永远不回显明文 Key（含 platform 管理员，决策 6）
    - 属主私有：queryset 在 view 层按 request.user 过滤；他人不可见
    - verify 动作见 UserProviderCredentialViewSet.verify()
    """

    api_key = serializers.CharField(
        write_only=True, required=False, allow_blank=False, trim_whitespace=True,
        help_text="API 密钥（write-only，仅创建/更新时提交；读取只回 key_last4）。",
    )
    key_last4 = serializers.SerializerMethodField()
    provider_name = serializers.CharField(source="provider.name", read_only=True)

    class Meta:
        model = UserProviderCredential
        fields = [
            "id", "user", "provider", "provider_name", "label",
            "api_key", "key_last4", "is_active",
            "last_verified_at", "created_at", "updated_at",
        ]
        read_only_fields = ["user", "key_last4", "last_verified_at", "created_at", "updated_at"]

    def get_key_last4(self, obj) -> str:
        return obj.key_last4

    def validate_provider(self, provider):
        # 只能给 visibility=custom 的供应商配凭证（platform 行走平台 Key，无需用户凭证）
        if provider.visibility != ProviderVisibility.CUSTOM:
            raise serializers.ValidationError(
                "仅 visibility=custom 的供应商支持用户凭证；"
                "platform 行的 Key 由平台维护。"
            )
        # 属主绑定：凭证只能配在本人创建的自定义供应商上（管理员不豁免，
        # 平台 Key 走 AIProvider.api_key_encrypted，无用户凭证概念）
        request = self.context.get("request")
        user = getattr(request, "user", None)
        if user is None or not user.is_authenticated or provider.created_by_id != user.id:
            raise serializers.ValidationError("只能为自己的自定义供应商配置凭证")
        return provider

    def validate(self, attrs):
        """重复 (user, provider) 预查：返回 400 字段错误而非落库撞唯一约束 500。"""
        provider = attrs.get("provider") or getattr(self.instance, "provider", None)
        request = self.context.get("request")
        user = getattr(request, "user", None)
        if provider is not None and user is not None and user.is_authenticated:
            from .models import UserProviderCredential
            qs = UserProviderCredential.objects.filter(user=user, provider=provider)
            if self.instance is not None:
                qs = qs.exclude(pk=self.instance.pk)
            if qs.exists():
                raise serializers.ValidationError({"provider": ["该供应商已存在凭证。"]})
        return attrs

    def create(self, validated_data):
        plain = validated_data.pop("api_key", None)
        if not plain:
            raise serializers.ValidationError({"api_key": ["创建凭证必须提供 api_key。"]})
        request = self.context["request"]
        validated_data["user"] = request.user
        instance = UserProviderCredential(**validated_data)
        instance.set_key(plain)
        try:
            with transaction.atomic():
                instance.save()
        except IntegrityError as exc:
            # 区分 (user, provider) 唯一冲突与其它完整性错误（如 provider
            # 已被并发删除的 FK 违约）：只有确认重复行存在才翻译成 400。
            if UserProviderCredential.objects.filter(
                user_id=request.user.pk, provider_id=validated_data["provider"].pk,
            ).exists():
                raise serializers.ValidationError(
                    {"provider": ["该供应商已存在凭证。"]}
                ) from exc
            raise
        return instance

    def update(self, instance, validated_data):
        plain = validated_data.pop("api_key", None)
        provider = validated_data.get("provider")
        provider_changed = (
            provider is not None and provider.pk != instance.provider_id
        )
        if provider_changed and not plain:
            raise serializers.ValidationError(
                {"api_key": ["更换供应商时必须重新提供 api_key。"]}
            )
        for attr, value in validated_data.items():
            setattr(instance, attr, value)
        if plain:
            instance.set_key(plain)
        if plain or provider_changed:
            # 换 Key / 换供应商后旧验证结论失效，避免回显「已验证」。
            instance.last_verified_at = None
        try:
            with transaction.atomic():
                instance.save()
        except IntegrityError as exc:
            conflict = UserProviderCredential.objects.filter(
                user_id=instance.user_id, provider_id=instance.provider_id,
            ).exclude(pk=instance.pk).exists()
            if conflict:
                raise serializers.ValidationError(
                    {"provider": ["该供应商已存在凭证。"]}
                ) from exc
            raise
        return instance


class UserProviderCredentialVerifySerializer(serializers.Serializer):
    """verify 端点的响应序列化（不发请求体；POST 空 body 触发一次最小验证）。"""

    ok = serializers.BooleanField(read_only=True)
    reason = serializers.CharField(read_only=True)
    last_verified_at = serializers.DateTimeField(read_only=True)


class CostRecordSerializer(serializers.ModelSerializer):
    class Meta:
        model = CostRecord
        fields = [
            "id", "play", "task_record", "provider", "model", "provider_type",
            "usage", "unit_cost", "total_cost", "currency", "created_at",
        ]
        read_only_fields = ["created_at"]
