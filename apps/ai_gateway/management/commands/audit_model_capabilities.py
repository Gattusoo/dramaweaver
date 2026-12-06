"""只读审计 AIModel 能力/协议/引用数据（spec: provider-management 生命周期）。"""
from __future__ import annotations

import json

from django.core.management.base import BaseCommand
from django.db.models import Count

from apps.ai_gateway.lifecycle import model_references
from apps.ai_gateway.models import AIModel, AIProvider, ModelType
from apps.ai_gateway.protocols import (
    PROTOCOLS,
    protocol_matches_type,
    protocol_uses_model_in_path,
    resolve_provider_protocol,
    validate_model_name_for_path,
)


class Command(BaseCommand):
    help = "只读审计模型类型错标、重复名、被引用、非法协议与路径插值非法模型名"

    def add_arguments(self, parser):
        parser.add_argument("--provider", type=int, default=None, help="仅审计指定 provider id")
        parser.add_argument("--json", action="store_true", help="以 JSON 输出")

    def handle(self, *args, **options):
        models_qs = AIModel.objects.select_related("provider").order_by("provider_id", "id")
        providers_qs = AIProvider.objects.order_by("id")
        if options["provider"] is not None:
            models_qs = models_qs.filter(provider_id=options["provider"])
            providers_qs = providers_qs.filter(pk=options["provider"])

        issues = []

        # 1) 类型错标：model_type 与 provider 默认类型不同（仅供参考，聚合供应商合法）
        for model in models_qs:
            if model.model_type != model.provider.provider_type:
                issues.append({
                    "code": "provider_type_mismatch",
                    "model_id": model.pk,
                    "provider_id": model.provider_id,
                    "model_name": model.model_name,
                    "model_type": model.model_type,
                    "provider_type": model.provider.provider_type,
                    "note": "聚合供应商可合法多模态；请确认非聚合场景是否误标",
                })

        # 2) 重复 (provider, model_name)
        duplicates = (
            AIModel.objects.values("provider_id", "model_name")
            .annotate(total=Count("id"))
            .filter(total__gt=1)
        )
        if options["provider"] is not None:
            duplicates = duplicates.filter(provider_id=options["provider"])
        for row in duplicates:
            issues.append({
                "code": "duplicate_model_name",
                "provider_id": row["provider_id"],
                "model_name": row["model_name"],
                "count": row["total"],
            })

        # 3) 被引用的模型（删除前需先解除引用）
        for model in models_qs:
            references = model_references(model)
            if references:
                issues.append({
                    "code": "model_in_use",
                    "model_id": model.pk,
                    "provider_id": model.provider_id,
                    "model_name": model.model_name,
                    "references": references,
                })

        # 4) 非法协议（无法归一的旧别名 / 未知协议 / 与模型类型不匹配）
        for model in models_qs:
            configured = (model.api_protocol or "").strip()
            provider_protocol = resolve_provider_protocol(model.provider)
            adapter_type = (model.provider.adapter_type or "").strip().lower()
            if configured:
                if configured not in PROTOCOLS:
                    issues.append({
                        "code": "invalid_protocol",
                        "model_id": model.pk,
                        "provider_id": model.provider_id,
                        "model_name": model.model_name,
                        "api_protocol": configured,
                    })
                    continue
                if not protocol_matches_type(configured, model.model_type):
                    issues.append({
                        "code": "protocol_capability_mismatch",
                        "model_id": model.pk,
                        "provider_id": model.provider_id,
                        "model_name": model.model_name,
                        "api_protocol": configured,
                        "model_type": model.model_type,
                    })
            elif provider_protocol is None and adapter_type:
                issues.append({
                    "code": "invalid_adapter_type",
                    "model_id": model.pk,
                    "provider_id": model.provider_id,
                    "model_name": model.model_name,
                    "adapter_type": adapter_type,
                })
            elif provider_protocol and not protocol_matches_type(provider_protocol, model.model_type):
                issues.append({
                    "code": "protocol_capability_mismatch",
                    "model_id": model.pk,
                    "provider_id": model.provider_id,
                    "model_name": model.model_name,
                    "api_protocol": provider_protocol,
                    "model_type": model.model_type,
                    "source": "provider_default",
                })

        # 5) 路径插值协议下的非法模型名
        for model in models_qs:
            protocol = (model.api_protocol or "").strip() or resolve_provider_protocol(model.provider)
            if protocol and protocol_uses_model_in_path(protocol):
                ok, reason = validate_model_name_for_path(model.model_name)
                if not ok:
                    issues.append({
                        "code": "invalid_model_name",
                        "model_id": model.pk,
                        "provider_id": model.provider_id,
                        "model_name": model.model_name,
                        "api_protocol": protocol,
                        "reason": reason,
                    })

        # 6) 未知模型类型
        for model in models_qs:
            if model.model_type not in ModelType.values:
                issues.append({
                    "code": "unknown_model_type",
                    "model_id": model.pk,
                    "provider_id": model.provider_id,
                    "model_name": model.model_name,
                    "model_type": model.model_type,
                })

        payload = {
            "providers": providers_qs.count(),
            "models": models_qs.count(),
            "issues": issues,
            "counts": {
                code: sum(1 for issue in issues if issue["code"] == code)
                for code in sorted({issue["code"] for issue in issues})
            },
        }
        if options["json"]:
            self.stdout.write(json.dumps(payload, ensure_ascii=False, indent=2))
            return
        self.stdout.write(f"providers={payload['providers']} models={payload['models']} "
                          f"issues={len(issues)}")
        for issue in issues:
            self.stdout.write(json.dumps(issue, ensure_ascii=False))
