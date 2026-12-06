"""AIModel 生命周期：被 AgentConfig 引用检查（删除保护 / 批量删除共用）。"""
from __future__ import annotations

_FK_FIELDS = (
    ("llm_model", "llm_model"),
    ("tts_model", "tts_model"),
    ("image_model", "image_model"),
    ("video_model", "video_model"),
    ("assistant_model", "assistant_model"),
)
_FAILOVER_FIELDS = (
    "llm_failover",
    "tts_failover",
    "image_failover",
    "video_failover",
    "assistant_failover",
)


def _as_int(value):
    if isinstance(value, bool):
        return None
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


def model_references(model) -> list[dict]:
    """返回引用该 AIModel 的 AgentConfig 清单。

    覆盖主模型（llm/tts/image/video/assistant）、四个 + assistant failover 数组、
    assistant_models 三档。每项：{config_id, config_name, field}。
    """
    from apps.creation.models import AgentConfig

    model_pk = getattr(model, "pk", None)
    if model_pk is None:
        return []
    refs: list[dict] = []
    for config in AgentConfig.objects.all().only(
        "id", "name", "llm_model_id", "tts_model_id", "image_model_id",
        "video_model_id", "assistant_model_id", "llm_failover", "tts_failover",
        "image_failover", "video_failover", "assistant_failover", "assistant_models",
    ):
        for fk_field, label in _FK_FIELDS:
            if getattr(config, f"{fk_field}_id", None) == model_pk:
                refs.append({"config_id": config.pk, "config_name": config.name,
                             "field": label})
        for failover_field in _FAILOVER_FIELDS:
            values = getattr(config, failover_field) or []
            if isinstance(values, list) and any(
                    _as_int(v) == model_pk for v in values):
                refs.append({"config_id": config.pk, "config_name": config.name,
                             "field": failover_field})
        assistant_models = config.assistant_models or {}
        if isinstance(assistant_models, dict):
            for slot, value in assistant_models.items():
                if _as_int(value) == model_pk:
                    refs.append({"config_id": config.pk, "config_name": config.name,
                                 "field": f"assistant_models.{slot}"})
    return refs
