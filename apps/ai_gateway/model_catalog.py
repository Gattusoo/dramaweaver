"""模型发现：填入 base_url + api_key 后拉取供应商支持的模型列表。

两类来源：
- live：LLM（OpenAI 兼容 / Claude）通过 GET {base_url}/models 实时拉取。
- static：IMAGE / TTS / VIDEO 多数供应商无标准列表端点，用 KNOWN_MODELS 静态清单。

始终允许手动填 model_name 兜底 —— 本模块只是“可选下拉”，不强制。
"""
import logging
import math

from .adapters import get_api_key
from .http import safe_request
from .protocols import (
    MODEL_TYPES,
    PROTOCOLS,
    join_api_url,
    protocol_for_suggestion,
    protocol_matches_type,
    protocol_uses_model_in_path,
    resolve_provider_protocol,
    validate_model_name_for_path,
)

logger = logging.getLogger(__name__)

# 单个 provider 实时模型数量上限（防止异常供应商返回超大列表）
_LIVE_MODELS_CAP = 200
# 分页目录每页请求量与最多页数（Anthropic / Gemini）
_LIVE_PAGE_SIZE = 100
_LIVE_MAX_PAGES = 4


# adapter_type -> [{model_name, display_name, model_type, capabilities?, cost_config?}]
# 仅 IMAGE / TTS / VIDEO 需要；LLM 走 live 拉取。
KNOWN_MODELS = {
    # ── IMAGE ──
    "dall_e": [
        {"model_name": "dall-e-3", "display_name": "DALL·E 3", "model_type": "IMAGE",
         "cost_config": {"cost_per_image": 0.04}},
        {"model_name": "gpt-image-1", "display_name": "GPT Image 1", "model_type": "IMAGE",
         "cost_config": {"cost_per_image": 0.02}},
    ],
    "seedream": [
        {"model_name": "doubao-seedream-3-0-t2i", "display_name": "即梦 Seedream 3.0（文生图）",
         "model_type": "IMAGE"},
    ],
    "jimeng": [
        {"model_name": "doubao-seedream-3-0-t2i", "display_name": "即梦 Seedream 3.0（文生图）",
         "model_type": "IMAGE"},
    ],
    "custom_openai_image": [],
    "flux": [
        {"model_name": "flux-pro-1.1", "display_name": "Flux Pro 1.1", "model_type": "IMAGE"},
        {"model_name": "flux-dev", "display_name": "Flux Dev", "model_type": "IMAGE"},
        {"model_name": "flux-schnell", "display_name": "Flux Schnell", "model_type": "IMAGE"},
    ],
    # ── TTS ──
    "openai_tts": [
        {"model_name": "tts-1", "display_name": "TTS-1", "model_type": "TTS"},
        {"model_name": "tts-1-hd", "display_name": "TTS-1 HD", "model_type": "TTS"},
        {"model_name": "gpt-4o-mini-tts", "display_name": "GPT-4o mini TTS", "model_type": "TTS"},
    ],
    "volcengine_doubao": [
        {"model_name": "tts-1", "display_name": "火山豆包 TTS", "model_type": "TTS"},
    ],
    "minimax_tts": [
        {"model_name": "speech-01-hd", "display_name": "海螺 speech-01-hd", "model_type": "TTS"},
        {"model_name": "speech-01-turbo", "display_name": "海螺 speech-01-turbo", "model_type": "TTS"},
        {"model_name": "speech-02-hd", "display_name": "海螺 speech-02-hd", "model_type": "TTS"},
    ],
    "cosyvoice": [],
    "azure_tts": [],
    "edge_tts": [],
    "custom_openai_tts": [],
    # ── VIDEO ──
    "kling": [
        {"model_name": "kling-v1", "display_name": "可灵 V1", "model_type": "VIDEO"},
        {"model_name": "kling-v1-master", "display_name": "可灵 V1 Master", "model_type": "VIDEO"},
        {"model_name": "kling-v2", "display_name": "可灵 V2", "model_type": "VIDEO"},
    ],
    "hailuo": [
        {"model_name": "T2V-01", "display_name": "海螺 T2V-01", "model_type": "VIDEO"},
        {"model_name": "I2V-01-live", "display_name": "海螺 I2V-01-live", "model_type": "VIDEO"},
        {"model_name": "I2V-01", "display_name": "海螺 I2V-01", "model_type": "VIDEO"},
    ],
}


def _normalize_adapter_type(provider):
    return (getattr(provider, "adapter_type", "") or "").strip().lower()


def _positive_int(value):
    """只接受显式正整数；bool/字符串/0/负数一律忽略。"""
    if isinstance(value, bool) or not isinstance(value, int):
        return None
    return value if value > 0 else None


def _finite_number(value):
    """把上游显式数值（含数字字符串）归一为 float；非法/非有限值返回 None。"""
    if isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        number = float(value)
    elif isinstance(value, str):
        try:
            number = float(value)
        except ValueError:
            return None
    else:
        return None
    return number if math.isfinite(number) else None


def _extract_capabilities(item):
    """把上游显式元数据映射为 capabilities；缺失/类型异常不推断、不写键。

    约定键（metadata 变更）：context_window / supports_vision / is_free。
    """
    caps = {}
    if not isinstance(item, dict):
        return caps

    context = _positive_int(item.get("context_length"))
    if context is None:
        context = _positive_int(item.get("context_window"))
    if context is not None:
        caps["context_window"] = context

    architecture = item.get("architecture")
    if isinstance(architecture, dict):
        modalities = architecture.get("input_modalities")
        if isinstance(modalities, list):
            if any(
                isinstance(m, str) and m.strip().lower() == "image"
                for m in modalities
            ):
                caps["supports_vision"] = True
        else:
            # OpenRouter 旧形状："text+image->text"
            modality = architecture.get("modality")
            if isinstance(modality, str):
                inputs = {part.strip().lower()
                          for part in modality.split("->", 1)[0].split("+")}
                if "image" in inputs:
                    caps["supports_vision"] = True

    pricing = item.get("pricing")
    if isinstance(pricing, dict) and "prompt" in pricing and "completion" in pricing:
        prompt = _finite_number(pricing.get("prompt"))
        completion = _finite_number(pricing.get("completion"))
        # 只有两项都显式为 0 才算供应商免费；部分为零不推断。
        if prompt == 0 and completion == 0:
            caps["is_free"] = True

    if item.get("is_free") is True:
        caps["is_free"] = True

    return caps


def _modality_tokens(value):
    if isinstance(value, str):
        return {part.strip().lower() for part in value.split("+") if part.strip()}
    if isinstance(value, list):
        return {
            part.strip().lower()
            for part in value
            if isinstance(part, str) and part.strip()
        }
    return None


def _upstream_model_type(item):
    """从上游显式模态元数据判断类型；无法判断返回 None。"""
    architecture = item.get("architecture")
    if not isinstance(architecture, dict):
        return None
    inputs = _modality_tokens(architecture.get("input_modalities"))
    outputs = _modality_tokens(architecture.get("output_modalities"))
    if not outputs:
        modality = architecture.get("modality")
        if isinstance(modality, str) and "->" in modality:
            left, right = modality.split("->", 1)
            inputs = _modality_tokens(left)
            outputs = _modality_tokens(right)
    if not outputs:
        return None
    if "video" in outputs:
        return "VIDEO"
    if "image" in outputs:
        return "IMAGE"
    if outputs & {"speech", "audio"}:
        return "TTS"
    if "text" in outputs:
        # audio->text 是语音转写（STT），不属于 LLM/TTS/IMAGE/VIDEO 路由能力。
        if inputs and "audio" in inputs and "text" not in inputs:
            return None
        return "LLM"
    return None


_UNSUPPORTED_NAME_MARKERS = (
    "embed", "moderation", "rerank", "transcribe", "whisper",
)
_TTS_NAME_MARKERS = (
    "tts", "text-to-speech", "speech-", "speech_", "voice-", "voice_",
)
_VIDEO_NAME_MARKERS = (
    "video", "sora", "veo", "kling", "hailuo", "runway", "pika", "luma",
    "cogvideo", "t2v", "i2v",
)
_IMAGE_NAME_MARKERS = (
    "image", "dall-e", "dalle", "flux", "stable-diffusion", "stable_diffusion",
    "sdxl", "midjourney", "seedream", "seededit", "imagen",
)
_LLM_NAME_MARKERS = (
    "gpt", "claude", "gemini", "llama", "mistral", "mixtral", "qwen",
    "deepseek", "kimi", "moonshot", "glm", "ernie", "hunyuan", "doubao",
    "command-r", "phi-", "gemma", "yi-",
)


def _name_heuristic(model_name):
    """保守名称启发式；只用于 UI 预选，不能覆盖上游显式元数据。"""
    name = (model_name or "").strip().lower()
    if not name:
        return None
    if any(marker in name for marker in _UNSUPPORTED_NAME_MARKERS):
        return None
    if any(marker in name for marker in _TTS_NAME_MARKERS):
        return "TTS"
    if any(marker in name for marker in _VIDEO_NAME_MARKERS):
        return "VIDEO"
    if any(marker in name for marker in _IMAGE_NAME_MARKERS):
        return "IMAGE"
    if any(marker in name for marker in _LLM_NAME_MARKERS):
        return "LLM"
    if name in ("o1", "o3", "o4") or name.startswith(("o1-", "o3-", "o4-")):
        return "LLM"
    return None


def _suggest_model_type(item):
    """返回 (suggested_model_type, model_type_source, confidence)。"""
    upstream_type = _upstream_model_type(item)
    if upstream_type:
        return upstream_type, "upstream_metadata", "high"
    heuristic = _name_heuristic(item.get("id") or item.get("name") or "")
    if heuristic:
        return heuristic, "name_heuristic", "low"
    return None, "unknown", "none"


def _live_openai_models(provider):
    """OpenAI 兼容 GET {base_url}/models -> (models, truncated)。

    类型是建议而非推断：上游显式模态元数据 → upstream_metadata/high；
    保守名称启发式 → name_heuristic/low；否则 null/unknown/none。
    """
    base_url = (getattr(provider, "base_url", "") or "").rstrip("/")
    api_key = get_api_key(provider)
    headers = {"Authorization": f"Bearer {api_key}"}
    resp = safe_request(provider, "GET", f"{base_url}/models", headers=headers, timeout=15)
    resp.raise_for_status()
    data = resp.json().get("data") or []
    out = []
    for item in data:
        if not isinstance(item, dict):
            continue
        mid = item.get("id")
        if not isinstance(mid, str) or not mid:
            continue
        model_type, model_type_source, confidence = _suggest_model_type(item)
        row = {
            "model_name": mid,
            "display_name": mid,
            "model_type": model_type,
            "capabilities": _extract_capabilities(item),
            "suggested_model_type": model_type,
            "suggested_protocol": (
                protocol_for_suggestion(provider, model_type, openai_catalog=True)
                if model_type else None
            ),
            "model_type_source": model_type_source,
            "confidence": confidence,
        }
        out.append(row)
    out.sort(key=lambda m: m["model_name"])
    truncated = len(out) > _LIVE_MODELS_CAP
    return out[:_LIVE_MODELS_CAP], truncated


def _live_claude_models(provider):
    """Claude GET {base_url}/v1/models，按 has_more/last_id 翻页 -> (models, truncated)。"""
    base_url = (getattr(provider, "base_url", "") or "").rstrip("/") or "https://api.anthropic.com"
    api_key = get_api_key(provider)
    headers = {"x-api-key": api_key, "anthropic-version": "2023-06-01"}
    url = join_api_url(base_url, "anthropic_messages", "/v1/models")
    out, seen = [], set()
    truncated = False
    after_id = None
    last_has_more = False
    for _page in range(_LIVE_MAX_PAGES):
        params = {"limit": _LIVE_PAGE_SIZE}
        if after_id:
            params["after_id"] = after_id
        resp = safe_request(provider, "GET", url, headers=headers, params=params, timeout=15)
        resp.raise_for_status()
        payload = resp.json()
        data = payload.get("data") or []
        for item in data:
            if not isinstance(item, dict):
                continue
            mid = item.get("id")
            if not isinstance(mid, str) or not mid or mid in seen:
                continue
            seen.add(mid)
            out.append({
                "model_name": mid,
                "display_name": item.get("display_name") or mid,
                "model_type": "LLM",
                "capabilities": _extract_capabilities(item),
                "suggested_model_type": "LLM",
                "suggested_protocol": "anthropic_messages",
                "model_type_source": "upstream_metadata",
                "confidence": "high",
            })
        last_has_more = bool(payload.get("has_more"))
        last_id = payload.get("last_id")
        if len(out) >= _LIVE_MODELS_CAP:
            truncated = last_has_more or len(out) > _LIVE_MODELS_CAP
            out = out[:_LIVE_MODELS_CAP]
            break
        if not last_has_more:
            break
        if not isinstance(last_id, str) or not last_id or last_id == after_id:
            truncated = True
            break
        after_id = last_id
    else:
        truncated = last_has_more
    return out, truncated


def _live_gemini_models(provider):
    """原生 Gemini GET {base_url}/v1beta/models，按 nextPageToken 翻页。

    只保留 supportedGenerationMethods 含 generateContent 的模型；
    名称为 models/<id>，去前缀后作为 model_name。
    """
    base_url = (getattr(provider, "base_url", "") or "").rstrip("/") \
        or "https://generativelanguage.googleapis.com"
    api_key = get_api_key(provider)
    headers = {"x-goog-api-key": api_key}
    url = join_api_url(base_url, "gemini_generate", "/v1beta/models")
    out, seen = [], set()
    truncated = False
    page_token = None
    last_has_more = False
    for _page in range(_LIVE_MAX_PAGES):
        params = {"pageSize": _LIVE_PAGE_SIZE}
        if page_token:
            params["pageToken"] = page_token
        resp = safe_request(provider, "GET", url, headers=headers, params=params, timeout=15)
        resp.raise_for_status()
        payload = resp.json()
        for item in payload.get("models") or []:
            if not isinstance(item, dict):
                continue
            name = item.get("name")
            if not isinstance(name, str) or not name:
                continue
            mid = name[len("models/"):] if name.startswith("models/") else name
            if not mid or mid in seen:
                continue
            methods = item.get("supportedGenerationMethods")
            if not isinstance(methods, list) or "generateContent" not in methods:
                continue
            seen.add(mid)
            capabilities = _extract_capabilities(item)
            context_window = _positive_int(item.get("inputTokenLimit"))
            if context_window is not None:
                capabilities["context_window"] = context_window
            max_output_tokens = _positive_int(item.get("outputTokenLimit"))
            limits = {}
            if context_window is not None:
                limits["context_window"] = context_window
            if max_output_tokens is not None:
                limits["max_output_tokens"] = max_output_tokens
            if limits:
                capabilities["limits"] = limits
            out.append({
                "model_name": mid,
                "display_name": item.get("displayName") or mid,
                "model_type": "LLM",
                "capabilities": capabilities,
                "suggested_model_type": "LLM",
                "suggested_protocol": "gemini_generate",
                "model_type_source": "upstream_metadata",
                "confidence": "high",
            })
        page_token = payload.get("nextPageToken")
        last_has_more = bool(page_token)
        if len(out) >= _LIVE_MODELS_CAP:
            truncated = last_has_more or len(out) > _LIVE_MODELS_CAP
            out = out[:_LIVE_MODELS_CAP]
            break
        if not last_has_more:
            break
    else:
        truncated = last_has_more
    return out, truncated


def _static_models(provider, adapter_type):
    """静态目录：按协议/适配器给出类型与建议协议。

    静态清单是人工核实的显式目录；合同枚举没有 static 来源，
    因此按「显式元数据」语义使用 upstream_metadata/high。
    """
    models = []
    for raw in KNOWN_MODELS.get(adapter_type, []):
        row = dict(raw)
        model_type = row.get("model_type")
        row["suggested_model_type"] = model_type
        row["suggested_protocol"] = (
            protocol_for_suggestion(provider, model_type) if model_type else None
        )
        row["model_type_source"] = "upstream_metadata"
        row["confidence"] = "high"
        models.append(row)
    return models


def fetch_provider_models(provider):
    """返回 {source, models, existing, existing_models, models_truncated}。

    source: "live"（实时拉取成功）| "static"（静态清单 / live 失败回退）。
    models: [{model_name, display_name, model_type, capabilities?, cost_config?,
              suggested_model_type, suggested_protocol, model_type_source, confidence}]。
    existing: 已导入 model_name 字符串数组（向后兼容）。
    existing_models: 已导入模型的类型/协议/启用状态，供前端分组。
    live 失败（网络/鉴权/不支持）一律回退 static，绝不抛 500。
    """
    adapter_type = _normalize_adapter_type(provider)
    provider_type = getattr(provider, "provider_type", "")
    resolved_protocol = resolve_provider_protocol(provider)
    source = "static"
    models = []
    truncated = False

    can_live = (
        provider_type == "LLM"
        and (resolved_protocol is None
             or protocol_matches_type(resolved_protocol, "LLM"))
    )
    if can_live:
        try:
            if resolved_protocol == "anthropic_messages":
                models, truncated = _live_claude_models(provider)
            elif resolved_protocol == "gemini_generate":
                models, truncated = _live_gemini_models(provider)
            else:
                models, truncated = _live_openai_models(provider)
            source = "live"
        except Exception as exc:  # noqa: BLE001
            logger.warning("实时拉取模型失败（回退静态/空），provider=%s: %s",
                           getattr(provider, "pk", "?"), exc)
            models = []
            truncated = False
            source = "static"

    if source == "static":
        models = _static_models(provider, adapter_type)
        truncated = False

    existing_models = _existing_models(provider)
    return {
        "source": source,
        "models": models,
        "existing": [m["model_name"] for m in existing_models],
        "existing_models": existing_models,
        "models_truncated": truncated,
    }


def _existing_models(provider):
    """已导入模型的 {model_name, model_type, api_protocol, is_active}。"""
    pk = getattr(provider, "pk", None)
    if pk is None or not hasattr(provider, "models"):
        return []
    try:
        rows = (
            provider.models.order_by("id")
            .values("model_name", "model_type", "api_protocol", "is_active")
        )
        return [
            {
                "model_name": row["model_name"],
                "model_type": row["model_type"],
                "api_protocol": row["api_protocol"] or None,
                "is_active": row["is_active"],
            }
            for row in rows
        ]
    except Exception:  # noqa: BLE001
        return []


class ModelImportError(ValueError):
    """导入请求校验失败；view 层转 400 {"detail": "<code>: ..."}。"""

    def __init__(self, code, message):
        self.code = code
        self.message = message
        super().__init__(f"{code}: {message}" if code else message)


def _effective_protocol(provider, explicit):
    return explicit or resolve_provider_protocol(provider)


def _validate_import_item(item, index, provider):
    if not isinstance(item, dict):
        raise ModelImportError("", f"models[{index}] 必须是对象")
    name = item.get("model_name")
    if not isinstance(name, str) or not name.strip():
        raise ModelImportError("", f"models[{index}].model_name 必须是非空字符串")
    name = name.strip()
    if len(name) > 200:
        raise ModelImportError("", f"models[{index}].model_name 长度超过 200")
    model_type = item.get("model_type")
    if model_type not in MODEL_TYPES:
        raise ModelImportError(
            "", f"models[{index}].model_type 必须是 {'/'.join(MODEL_TYPES)}")
    api_protocol = item.get("api_protocol")
    if api_protocol in (None, ""):
        api_protocol = None
    elif not isinstance(api_protocol, str) or api_protocol not in PROTOCOLS:
        raise ModelImportError(
            "", f"models[{index}].api_protocol 不在支持协议集合中: {api_protocol}")
    effective = _effective_protocol(provider, api_protocol)
    if effective and not protocol_matches_type(effective, model_type):
        if api_protocol:
            reason = f"{api_protocol} 不属于 {model_type} 能力族"
        else:
            reason = (
                f"provider 默认协议 {effective} 不匹配 {model_type}；"
                "请显式指定 api_protocol"
            )
        raise ModelImportError("protocol_capability_mismatch", reason)
    if effective and protocol_uses_model_in_path(effective):
        ok, reason = validate_model_name_for_path(name)
        if not ok:
            raise ModelImportError("invalid_model_name", f"{name}: {reason}")
    return {"model_name": name, "model_type": model_type, "api_protocol": api_protocol}


def _legacy_import_items(model_names, provider):
    default_type = getattr(provider, "provider_type", None)
    if default_type not in MODEL_TYPES:
        raise ModelImportError(
            "", "provider.provider_type 不是有效模型类型，无法按 legacy 默认类型导入")
    items = []
    for index, name in enumerate(model_names):
        if not isinstance(name, str) or not name.strip():
            raise ModelImportError(
                "", f"model_names[{index}] 必须是非空字符串")
        items.append(_validate_import_item(
            {"model_name": name, "model_type": default_type}, index, provider))
    return items


def import_provider_models(provider, model_names=None, models=None):
    """按显式选择批量创建 AIModel。返回
    {imported, skipped, failed, conflicts, warnings}。

    - models 优先：每项 {model_name, model_type, api_protocol?}；类型/协议族校验。
    - 兼容 model_names：按 provider 默认类型导入，warnings 含 legacy_default_type。
    - 两者都缺失/为空：400 selection_required，不再默认导入全部。
    - 已存在同名模型：类型/协议一致跳过；不同进入 conflicts，不静默改。
    """
    from .models import AIModel

    warnings = []
    if models is not None:
        if not isinstance(models, list):
            raise ModelImportError("", "models 必须是列表")
        if not models:
            raise ModelImportError(
                "selection_required", "models 不能为空；请显式选择要导入的模型")
        items = [
            _validate_import_item(item, index, provider)
            for index, item in enumerate(models)
        ]
    elif model_names is not None:
        if not isinstance(model_names, list):
            raise ModelImportError("", "model_names 必须是列表")
        if not model_names:
            raise ModelImportError(
                "selection_required", "model_names 不能为空；请显式选择要导入的模型")
        items = _legacy_import_items(model_names, provider)
        warnings.append("legacy_default_type")
    else:
        raise ModelImportError(
            "selection_required",
            "必须显式提供 models 或兼容字段 model_names；不再默认导入全部",
        )

    # 请求内去重：完全相同的重复项计入 skipped；同名不同选择视为请求冲突。
    unique_items = []
    duplicates = []
    seen = {}
    for item in items:
        key = (item["model_type"], item["api_protocol"])
        previous = seen.get(item["model_name"])
        if previous is None:
            seen[item["model_name"]] = key
            unique_items.append(item)
        elif previous == key:
            duplicates.append(item["model_name"])
        else:
            raise ModelImportError(
                "", f"models 内重复 model_name 且类型/协议不一致: {item['model_name']}")

    info = fetch_provider_models(provider)
    known = {m["model_name"]: m for m in info["models"]}
    existing = {
        m["model_name"]: m for m in info["existing_models"]
    }

    imported, skipped, failed, conflicts = [], [], [], []
    for item in unique_items:
        name = item["model_name"]
        requested_protocol = _effective_protocol(provider, item["api_protocol"])
        row = existing.get(name)
        if row is not None:
            existing_protocol = _effective_protocol(provider, row.get("api_protocol"))
            if (row.get("model_type") == item["model_type"]
                    and existing_protocol == requested_protocol):
                skipped.append(name)
            else:
                conflicts.append({
                    "model_name": name,
                    "existing": {
                        "model_type": row.get("model_type"),
                        "api_protocol": existing_protocol,
                    },
                    "requested": {
                        "model_type": item["model_type"],
                        "api_protocol": requested_protocol,
                    },
                })
            continue

        meta = known.get(name, {})
        # 未显式指定时保持 null，由 model → provider 解析链动态继承默认协议。
        stored_protocol = item["api_protocol"]
        defaults = {
            "display_name": meta.get("display_name") or name,
            "model_type": item["model_type"],
            "api_protocol": stored_protocol,
            "capabilities": meta.get("capabilities") or {},
            "cost_config": meta.get("cost_config") or {},
            "is_active": True,
        }
        try:
            obj, created = AIModel.objects.get_or_create(
                provider=provider, model_name=name, defaults=defaults)
        except AIModel.MultipleObjectsReturned:
            logger.warning("导入模型失败：同一 provider 下存在重复 model_name=%s", name)
            failed.append(name)
            continue
        except Exception as exc:  # noqa: BLE001 — 单行失败不影响其他项
            logger.warning("导入模型失败 provider=%s model=%s: %s",
                           getattr(provider, "pk", "?"), name, exc)
            failed.append(name)
            continue

        if created:
            imported.append(name)
            existing[name] = {
                "model_name": name,
                "model_type": obj.model_type,
                "api_protocol": obj.api_protocol or None,
                "is_active": obj.is_active,
            }
        else:
            # 并发导入：按数据库实际行重新判定，不虚增 imported。
            existing_protocol = _effective_protocol(provider, obj.api_protocol)
            if (obj.model_type == item["model_type"]
                    and existing_protocol == requested_protocol):
                skipped.append(name)
            else:
                conflicts.append({
                    "model_name": name,
                    "existing": {
                        "model_type": obj.model_type,
                        "api_protocol": existing_protocol,
                    },
                    "requested": {
                        "model_type": item["model_type"],
                        "api_protocol": requested_protocol,
                    },
                })

    return {
        "imported": imported,
        "skipped": skipped + duplicates,
        "failed": failed,
        "conflicts": conflicts,
        "warnings": warnings,
    }
