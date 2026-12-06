"""模型参数契约：结构校验、运行时协商与警告（纯函数，无 DB）。

契约存于 ``AIModel.capabilities.parameters``（schema_version=1）：
- ``strict`` 为必填布尔；缺失/非布尔即非法。
- ``strict=true`` 时运行时只下发 ``fields`` 声明的可协商参数；
  非法/缺席值取默认或首值并产生结构化警告。
- ``strict=false`` 或契约缺席时保持既有调用行为。
"""
from __future__ import annotations

import hashlib
import json

VALID_FIELD_TYPES = ("enum", "integer", "number", "boolean", "string", "any")
VALID_SOURCES = ("upstream", "static", "manual")

# 内部键永不裁剪（含创作上下文键）。
_INTERNAL_KEYS = {
    "model", "prompt", "system_prompt", "messages", "system", "tools", "text",
    "voice_id", "reference_images", "image_url", "last_frame_image",
    "duration_seconds", "play", "task_record", "shot", "asset", "group_id",
    "store", "user",
}

# 可协商 API 参数白名单（按能力族）。
NEGOTIABLE_BY_CAPABILITY = {
    "LLM": {"temperature", "max_tokens", "top_p", "response_format", "seed", "stop",
            "presence_penalty", "frequency_penalty"},
    "TTS": {"voice_id", "response_format", "speed", "instructions", "language"},
    "IMAGE": {"size", "aspect_ratio", "n", "quality", "style", "seed", "response_format"},
    "VIDEO": {"duration", "aspect_ratio", "mode", "prompt", "last_frame_image"},
}


class ParameterContractError(ValueError):
    """参数契约结构非法（写入端点转 400）。"""


def _is_number(value):
    return isinstance(value, (int, float)) and not isinstance(value, bool)


def validate_parameters_schema(parameters):
    """校验 schema_version=1 参数契约；返回 (ok, reason)。"""
    if parameters is None:
        return True, ""
    if not isinstance(parameters, dict):
        return False, "parameters 必须是对象"
    if parameters.get("schema_version") != 1:
        return False, "parameters.schema_version 必须为 1"
    if "strict" not in parameters or not isinstance(parameters.get("strict"), bool):
        return False, "parameters.strict 必须是布尔且必填"
    fields = parameters.get("fields")
    if not isinstance(fields, dict):
        return False, "parameters.fields 必须是对象"
    source = parameters.get("source")
    if source is not None and source not in VALID_SOURCES:
        return False, "parameters.source 必须是 upstream/static/manual"
    limits = parameters.get("limits")
    if limits is not None and not isinstance(limits, dict):
        return False, "parameters.limits 必须是对象"
    modalities = ("input_modalities", "output_modalities")
    for key in modalities:
        value = parameters.get(key)
        if value is not None and not (
                isinstance(value, list) and all(isinstance(v, str) for v in value)):
            return False, f"parameters.{key} 必须是字符串数组"
    for name, descriptor in fields.items():
        if not isinstance(name, str) or not name:
            return False, "parameters.fields 的键必须是非空字符串"
        if not isinstance(descriptor, dict):
            return False, f"parameters.fields.{name} 必须是对象"
        field_type = descriptor.get("type")
        if field_type not in VALID_FIELD_TYPES:
            return False, f"parameters.fields.{name}.type 非法"
        values = descriptor.get("values")
        if values is not None and not isinstance(values, list):
            return False, f"parameters.fields.{name}.values 必须是数组"
        for bound in ("min", "max"):
            if descriptor.get(bound) is not None and not _is_number(descriptor[bound]):
                return False, f"parameters.fields.{name}.{bound} 必须是数字"
        if "required" in descriptor and not isinstance(descriptor["required"], bool):
            return False, f"parameters.fields.{name}.required 必须是布尔"
    pcm = parameters.get("pcm")
    if pcm is not None and not isinstance(pcm, dict):
        return False, "parameters.pcm 必须是对象"
    return True, ""


def contract_of(model):
    capabilities = getattr(model, "capabilities", None) or {}
    if not isinstance(capabilities, dict):
        return None
    parameters = capabilities.get("parameters")
    if not isinstance(parameters, dict):
        return None
    return parameters


def contract_digest(model) -> str:
    """契约规范化 JSON 的 SHA-256 前 16 位；无契约返回空串。"""
    parameters = contract_of(model)
    if not parameters:
        return ""
    canonical = json.dumps(parameters, ensure_ascii=False, sort_keys=True,
                           separators=(",", ":"))
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()[:16]


def _warning(code, param, requested, effective, model):
    return {
        "code": code,
        "param": param,
        "requested": requested,
        "effective": effective,
        "model": getattr(model, "model_name", "") or "",
    }


def _coerce_value(name, descriptor, value):
    """返回 (ok, effective_or_original)。非法时返回 (False, fallback)。"""
    field_type = descriptor.get("type")
    values = descriptor.get("values") or []
    default = descriptor.get("default", values[0] if values else None)
    if field_type == "enum":
        if value in values:
            return True, value
        return False, default if default is not None else (values[0] if values else None)
    if field_type == "integer":
        if isinstance(value, bool) or not isinstance(value, int):
            return False, default
        minimum, maximum = descriptor.get("min"), descriptor.get("max")
        if minimum is not None and value < minimum:
            return False, default
        if maximum is not None and value > maximum:
            return False, default
        return True, value
    if field_type == "number":
        if not _is_number(value):
            return False, default
        minimum, maximum = descriptor.get("min"), descriptor.get("max")
        if minimum is not None and value < minimum:
            return False, default
        if maximum is not None and value > maximum:
            return False, default
        return True, value
    if field_type == "boolean":
        if not isinstance(value, bool):
            return False, default
        return True, value
    if field_type == "string":
        if not isinstance(value, str):
            return False, default
        return True, value
    return True, value  # any


def public_effective(params):
    """去掉网关内部传参，保留可落库/回显的业务参数。

    `voice_id` 虽是内部传参键，但同时是 TTS 契约字段，保留给 Asset.parameters。
    """
    return {
        key: value for key, value in (params or {}).items()
        if key not in _INTERNAL_KEYS or key == "voice_id"
    }


def negotiate_params(model, capability, payload):
    """按模型参数契约协商有效参数。

    返回 ``{effective, warnings, strict}``；无契约 / strict=false 时原样返回。
    capability：LLM / IMAGE / TTS / VIDEO（CHAT 按 LLM）。
    """
    effective = dict(payload or {})
    parameters = contract_of(model)
    if not parameters or not parameters.get("strict"):
        return {"effective": effective, "warnings": [], "strict": False}
    capability = "LLM" if str(capability).upper() == "CHAT" else str(capability).upper()
    fields = parameters.get("fields") or {}
    negotiable = NEGOTIABLE_BY_CAPABILITY.get(capability, set())
    warnings = []

    # TTS 声线特殊处理（voice_id 同时是内部键与契约字段）。
    if capability == "TTS" and "voice_id" in fields:
        descriptor = fields["voice_id"]
        values = descriptor.get("values") or []
        requested = effective.get("voice_id")
        default = descriptor.get("default")
        if default not in values:
            default = values[0] if values else default
        if requested not in values:
            effective["voice_id"] = default
            warnings.append(_warning("voice_substituted", "voice_id", requested,
                                     default, model))
        else:
            effective["voice_id"] = requested

    for key, value in list(effective.items()):
        if key in _INTERNAL_KEYS:
            continue
        if key not in negotiable:
            # strict 契约下只下发声明的可协商参数；其余显式参数记警告并裁剪
            # （适配器私有键须在契约 fields 中声明后才可透传）。
            effective.pop(key, None)
            warnings.append(_warning("param_unsupported", key, value, None, model))
            continue
        descriptor = fields.get(key)
        if not isinstance(descriptor, dict):
            effective.pop(key, None)
            warnings.append(_warning("param_unsupported", key, value, None, model))
            continue
        ok, coerced = _coerce_value(key, descriptor, value)
        if not ok:
            effective[key] = coerced
            warnings.append(_warning("param_invalid", key, value, coerced, model))
        else:
            effective[key] = coerced

    # required 缺席 → 默认值 + param_defaulted
    for key, descriptor in fields.items():
        if not isinstance(descriptor, dict) or not descriptor.get("required"):
            continue
        if key in _INTERNAL_KEYS and key != "voice_id":
            continue
        if effective.get(key) is not None:
            continue
        values = descriptor.get("values") or []
        default = descriptor.get("default", values[0] if values else None)
        effective[key] = default
        warnings.append(_warning("param_defaulted", key, None, default, model))

    return {"effective": effective, "warnings": warnings, "strict": True}
