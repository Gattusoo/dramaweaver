"""模型发现：填入 base_url + api_key 后拉取供应商支持的模型列表。

两类来源：
- live：按协议家族实时拉取。openai_compat（含未配置/别名）所有能力走
  `GET {base_url}/models`（可用 protocol_config.models_path 覆盖），OpenRouter
  TTS 优先 `/audio/speech/models`；Responses/Anthropic/Gemini 仅 LLM 走各自目录。
- static：实时拉取失败，或 custom 家族实现（无标准目录端点），用 KNOWN_MODELS
  静态清单兜底。

始终允许手动填 model_name 兜底 —— 本模块只是“可选下拉”，不强制。
"""
import logging
import math
from urllib.parse import urlsplit

from .adapters import get_api_key
from .http import safe_request
from .protocols import (
    MODEL_TYPES,
    custom_openai_path,
    join_api_url,
    normalize_protocol,
    normalize_writable_protocol,
    protocol_for_suggestion,
    protocol_matches_type,
    protocol_uses_model_in_path,
    protocol_write_error,
    resolve_provider_protocol,
    validate_model_name_for_path,
)

logger = logging.getLogger(__name__)

# 单个 provider 实时模型数量上限（防止异常供应商返回超大列表）
_LIVE_MODELS_CAP = 200
# 分页目录每页请求量与最多页数（Anthropic / Gemini）
_LIVE_PAGE_SIZE = 100
_LIVE_MAX_PAGES = 4


# 协议 -> [{model_name, display_name, model_type, capabilities?, cost_config?}]
# 仅 IMAGE / TTS / VIDEO 需要静态目录；LLM 走 live 拉取。
# 仅为官方文档可核实的模型声明参数契约；其余模型保持无契约（不按名称猜）。
_OPENAI_TTS_VOICES = [
    "alloy", "ash", "ballad", "coral", "echo", "fable", "nova", "onyx",
    "sage", "shimmer", "verse",
]
_OPENAI_TTS_PARAMETERS = {
    "schema_version": 1,
    "source": "static",
    "strict": True,
    "fields": {
        "voice_id": {"type": "enum", "values": _OPENAI_TTS_VOICES, "default": "alloy"},
        "response_format": {
            "type": "enum",
            "values": ["mp3", "opus", "aac", "flac", "wav", "pcm"],
            "default": "mp3",
        },
        "speed": {"type": "number", "min": 0.25, "max": 4.0},
    },
}
_DALLE_PARAMETERS = {
    "schema_version": 1,
    "source": "static",
    "strict": True,
    "fields": {
        "size": {
            "type": "enum",
            "values": ["1024x1024", "1024x1792", "1792x1024"],
            "default": "1024x1024",
        },
        "quality": {"type": "enum", "values": ["standard", "hd"], "default": "standard"},
        "style": {"type": "enum", "values": ["vivid", "natural"], "default": "vivid"},
    },
}
_GPT_IMAGE_PARAMETERS = {
    "schema_version": 1,
    "source": "static",
    "strict": True,
    "fields": {
        "size": {
            "type": "enum",
            "values": ["1024x1024", "1536x1024", "1024x1536", "auto"],
            "default": "1024x1024",
        },
        "quality": {"type": "enum", "values": ["low", "medium", "high", "auto"],
                    "default": "auto"},
        "n": {"type": "integer", "min": 1, "max": 10, "default": 1},
    },
}

KNOWN_MODELS = {
    # ── IMAGE ──
    "openai_images": [
        {"model_name": "dall-e-3", "display_name": "DALL·E 3", "model_type": "IMAGE",
         "capabilities": {"parameters": _DALLE_PARAMETERS},
         "cost_config": {"cost_per_image": 0.04}},
        {"model_name": "gpt-image-1", "display_name": "GPT Image 1", "model_type": "IMAGE",
         "capabilities": {"parameters": _GPT_IMAGE_PARAMETERS},
         "cost_config": {"cost_per_image": 0.02}},
    ],
    "comfyui_workflow": [],
    "bfl_async": [
        {"model_name": "flux-pro-1.1", "display_name": "Flux Pro 1.1", "model_type": "IMAGE"},
        {"model_name": "flux-dev", "display_name": "Flux Dev", "model_type": "IMAGE"},
        {"model_name": "flux-schnell", "display_name": "Flux Schnell", "model_type": "IMAGE"},
    ],
    # ── TTS ──
    "openai_audio_speech": [
        {"model_name": "tts-1", "display_name": "TTS-1", "model_type": "TTS",
         "capabilities": {"parameters": _OPENAI_TTS_PARAMETERS}},
        {"model_name": "tts-1-hd", "display_name": "TTS-1 HD", "model_type": "TTS",
         "capabilities": {"parameters": _OPENAI_TTS_PARAMETERS}},
        {"model_name": "gpt-4o-mini-tts", "display_name": "GPT-4o mini TTS",
         "model_type": "TTS", "capabilities": {"parameters": _OPENAI_TTS_PARAMETERS}},
    ],
    "azure_speech": [],
    "cosyvoice_http": [],
    "edge_speech": [],
    "minimax_t2a": [
        {"model_name": "speech-01-hd", "display_name": "海螺 speech-01-hd", "model_type": "TTS"},
        {"model_name": "speech-01-turbo", "display_name": "海螺 speech-01-turbo", "model_type": "TTS"},
        {"model_name": "speech-02-hd", "display_name": "海螺 speech-02-hd", "model_type": "TTS"},
    ],
    # ── VIDEO ──
    "openai_videos": [],
    "kling_async": [
        {"model_name": "kling-v1", "display_name": "可灵 V1", "model_type": "VIDEO"},
        {"model_name": "kling-v1-master", "display_name": "可灵 V1 Master", "model_type": "VIDEO"},
        {"model_name": "kling-v2", "display_name": "可灵 V2", "model_type": "VIDEO"},
    ],
    "hailuo_async": [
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

    约定键（metadata 变更）：context_window / supports_vision / is_free；
    P4 追加：supports_tools / parameters（supported_parameters 等显式参数元数据）。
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

    supported_parameters = item.get("supported_parameters")
    if isinstance(supported_parameters, list):
        names = [p for p in supported_parameters if isinstance(p, str) and p.strip()]
        if "tools" in names:
            caps["supports_tools"] = True
        parameters = _extract_parameter_contract(item, names)
        if parameters:
            caps["parameters"] = parameters

    pricing = item.get("pricing")
    if isinstance(pricing, dict) and "prompt" in pricing and "completion" in pricing:
        prompt = _finite_number(pricing.get("prompt"))
        completion = _finite_number(pricing.get("completion"))
        # 只有两项都显式为 0 才算供应商免费；部分为零不推断。
        if prompt == 0 and completion == 0:
            caps["is_free"] = True

    if item.get("is_free") is True:
        caps["is_free"] = True

    # Gemini 等目录的显式 token 上限（不属于 supported_parameters 契约）
    context_window = _positive_int(item.get("inputTokenLimit"))
    max_output_tokens = _positive_int(item.get("outputTokenLimit"))
    limits = {}
    if context_window is not None:
        limits["context_window"] = context_window
    if max_output_tokens is not None:
        limits["max_output_tokens"] = max_output_tokens
    if limits:
        caps["limits"] = limits

    return caps


def _extract_parameter_contract(item, supported_names):
    """OpenRouter/OpenAI 兼容目录显式参数元数据 → parameters 契约。

    只表达"支持"（type=any）；不做类型猜测。无显式元数据返回 None。
    """
    if not supported_names:
        return None
    fields = {name: {"type": "any"} for name in supported_names}
    limits = {}
    context = _positive_int(item.get("context_length")) \
        or _positive_int(item.get("context_window"))
    if context is not None:
        limits["context_window"] = context
    top_provider = item.get("top_provider")
    if isinstance(top_provider, dict):
        max_completion = _positive_int(top_provider.get("max_completion_tokens"))
        if max_completion is not None:
            limits["max_output_tokens"] = max_completion
    parameters = {
        "schema_version": 1,
        "source": "upstream",
        "strict": True,
        "fields": fields,
    }
    if limits:
        parameters["limits"] = limits
    architecture = item.get("architecture")
    if isinstance(architecture, dict):
        for key in ("input_modalities", "output_modalities"):
            value = architecture.get(key)
            if isinstance(value, list) and all(isinstance(v, str) for v in value):
                parameters[key] = value
    return parameters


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


def _live_openai_models(provider, resolved_protocol=None):
    """OpenAI 兼容目录实时拉取 -> (models, truncated)。

    路径默认 `/models`，仅 openai_compat 家族（含未配置）可由
    protocol_config.models_path 覆盖；openai_responses 即使存在历史路径配置
    也走默认目录（写侧已拒绝非 openai_compat 的非空 protocol_config）。
    响应形状不可识别视为拉取失败（抛错由调用方回退静态），
    不把解析失败当成 live 空列表。

    类型是建议而非推断：上游显式模态元数据 → upstream_metadata/high；
    保守名称启发式 → name_heuristic/low；否则 null/unknown/none。
    """
    base_url = (getattr(provider, "base_url", "") or "").rstrip("/")
    api_key = get_api_key(provider)
    headers = {"Authorization": f"Bearer {api_key}"}
    if resolved_protocol in (None, "openai_compat"):
        models_path = custom_openai_path(
            getattr(provider, "protocol_config", None), "models_path")
    else:
        models_path = "/models"
    url = join_api_url(base_url, "openai_compat", models_path)
    resp = safe_request(provider, "GET", url, headers=headers, timeout=15)
    resp.raise_for_status()
    payload = resp.json()
    if isinstance(payload, list):
        data = payload
    elif isinstance(payload, dict):
        data = payload.get("data")
        if not isinstance(data, list):
            data = payload.get("models")
    else:
        data = None
    if not isinstance(data, list):
        raise TypeError("模型目录响应缺少 data/models 列表")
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
            mid = name.removeprefix("models/")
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


def _tts_parameters_from_item(item):
    """OpenRouter TTS 模型条目 → parameters 契约（voice → voice_id）。

    上游形状容忍：output_modalities[].supported_parameters 可能是对象或数组。
    无任何显式参数返回 None（不猜）。
    """
    output_modalities = item.get("output_modalities")
    if not isinstance(output_modalities, list):
        architecture = item.get("architecture")
        if isinstance(architecture, dict):
            output_modalities = architecture.get("output_modalities")
    if not isinstance(output_modalities, list):
        output_modalities = []
    fields = {}
    modalities = []
    for entry in output_modalities:
        if isinstance(entry, str):
            modalities.append(entry)
            continue
        if not isinstance(entry, dict):
            continue
        modality = entry.get("modality") or entry.get("name")
        if isinstance(modality, str):
            modalities.append(modality)
        supported = entry.get("supported_parameters")
        if isinstance(supported, dict):
            pairs = list(supported.items())
        elif isinstance(supported, list):
            pairs = []
            for parameter in supported:
                if isinstance(parameter, str):
                    pairs.append((parameter, {"type": "any"}))
                elif isinstance(parameter, dict):
                    name = (parameter.get("name") or parameter.get("parameter")
                            or parameter.get("id"))
                    if name:
                        pairs.append((name, parameter))
        else:
            continue
        for raw_name, descriptor in pairs:
            if not isinstance(raw_name, str) or not raw_name:
                continue
            descriptor = descriptor if isinstance(descriptor, dict) else {}
            name = "voice_id" if raw_name in ("voice", "voice_id") else raw_name
            if name in fields:
                continue
            values = descriptor.get("values")
            if values is None:
                values = descriptor.get("enum")
            field = {}
            if isinstance(values, list):
                field["type"] = "enum"
                field["values"] = values
            elif descriptor.get("min") is not None or descriptor.get("max") is not None:
                field["type"] = "number"
            else:
                field["type"] = "any"
            for key in ("min", "max", "default", "required"):
                if descriptor.get(key) is not None:
                    field[key] = descriptor[key]
            fields[name] = field
    if not fields:
        return None
    parameters = {
        "schema_version": 1,
        "source": "upstream",
        "strict": True,
        "fields": fields,
    }
    if modalities:
        parameters["output_modalities"] = modalities
    input_modalities = item.get("input_modalities")
    if isinstance(input_modalities, list) and all(
            isinstance(m, str) for m in input_modalities):
        parameters["input_modalities"] = input_modalities
    return parameters


def _live_openrouter_tts_models(provider):
    """OpenRouter TTS 目录（/audio/speech/models）；不适用/形状不可识别返回 None。"""
    protocol = resolve_provider_protocol(provider)
    if protocol not in (None, "openai_compat"):
        return None
    base_url = (getattr(provider, "base_url", "") or "").rstrip("/")
    try:
        host = (urlsplit(base_url).hostname or "").lower()
    except ValueError:
        return None
    if host not in ("openrouter.ai", "www.openrouter.ai"):
        return None
    api_key = get_api_key(provider)
    url = join_api_url(base_url, "openai_compat", "/audio/speech/models")
    resp = safe_request(provider, "GET", url,
                        headers={"Authorization": f"Bearer {api_key}"}, timeout=15)
    resp.raise_for_status()
    payload = resp.json()
    if isinstance(payload, list):
        items = payload
    elif isinstance(payload, dict):
        items = payload.get("data")
        if not isinstance(items, list):
            items = payload.get("models")
    else:
        items = None
    if not isinstance(items, list):
        # 200 但形状不可识别 → 交给调用方走通用路径/静态，不冒充 live 空目录。
        return None
    out = []
    for item in items:
        if not isinstance(item, dict):
            continue
        mid = item.get("id") or item.get("model_name") or item.get("name")
        if not isinstance(mid, str) or not mid:
            continue
        parameters = _tts_parameters_from_item(item)
        row = {
            "model_name": mid,
            "display_name": item.get("name") or item.get("display_name") or mid,
            "model_type": "TTS",
            "capabilities": {"parameters": parameters} if parameters else {},
            "suggested_model_type": "TTS",
            "suggested_protocol": "openai_compat",
            "model_type_source": "upstream_metadata",
            "confidence": "high",
        }
        out.append(row)
    return out


# openai_compat 家族按供应商默认类型映射到静态清单（发现建议不跨模态猜）。
_OPENAI_COMPAT_STATIC_BY_PROVIDER_TYPE = {
    "LLM": "openai_chat",
    "IMAGE": "openai_images",
    "TTS": "openai_audio_speech",
    "VIDEO": "openai_videos",
}


def _static_models(provider, adapter_type, protocol=None):
    """静态目录：按协议（旧 adapter_type 先归一）给出类型与建议协议。

    五类协议下 openai_compat 按供应商默认类型取对应静态清单（LLM 无静态清单，
    走 live 拉取）；静态清单是人工核实的显式目录。
    """
    resolved = protocol or resolve_provider_protocol(provider) \
        or normalize_protocol((adapter_type or "").strip().lower())
    if resolved is None:
        # 未配置/未知协议按运行时默认 openai_compat 处理，与实时拉取资格一致；
        # 否则未配置的 IMAGE/TTS 供应商 live 失败后会得到空静态清单。
        resolved = "openai_compat"
    if resolved == "openai_compat":
        provider_type = getattr(provider, "provider_type", "") or ""
        static_key = _OPENAI_COMPAT_STATIC_BY_PROVIDER_TYPE.get(
            provider_type, "openai_chat")
        raw_models = KNOWN_MODELS.get(static_key, [])
    else:
        raw_models = KNOWN_MODELS.get(resolved, [])
    models = []
    for raw in raw_models:
        row = dict(raw)
        model_type = row.get("model_type")
        row["suggested_model_type"] = model_type
        row["suggested_protocol"] = (
            protocol_for_suggestion(provider, model_type) if model_type else None
        )
        row["model_type_source"] = "upstream_metadata"
        row["confidence"] = "high"
        capabilities = row.get("capabilities")
        if isinstance(capabilities, dict) and isinstance(capabilities.get("parameters"), dict):
            # 静态目录的参数契约来源固定为 static。
            capabilities = {**capabilities,
                            "parameters": {**capabilities["parameters"], "source": "static"}}
            row["capabilities"] = capabilities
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

    # TTS + OpenRouter 特例目录优先（/audio/speech/models 只对 openrouter.ai
    # 生效；不适用返回 None）。特例失败/不适用再走通用 openai_compat 路径。
    if provider_type == "TTS" and (
            resolved_protocol is None or resolved_protocol == "openai_compat"):
        try:
            tts_models = _live_openrouter_tts_models(provider)
            if tts_models is not None:
                models = tts_models
                source = "live"
                truncated = False
        except Exception as exc:  # noqa: BLE001
            logger.warning("TTS 实时拉取失败（回退通用/静态），provider=%s: %s",
                           getattr(provider, "pk", "?"), exc)
            models = []
            source = "static"

    # 通用实时拉取：按「协议家族」而非供应商类型。openai_compat 家族的所有
    # provider_type 都尝试 GET /models（能力建议三档：上游元数据 / 名称
    # 启发式 / unknown，前端按 confidence 让用户确认）；其余家族是 LLM 线
    # 格式（responses / anthropic / gemini），沿用 LLM 判定。
    if source == "static":
        if resolved_protocol is None or resolved_protocol == "openai_compat":
            can_live = True
        elif resolved_protocol in ("openai_responses", "anthropic_messages",
                                   "gemini_generate"):
            can_live = (provider_type == "LLM"
                        and protocol_matches_type(resolved_protocol, "LLM"))
        else:
            # custom 家族实现无标准目录端点，直接静态清单。
            can_live = False
        if can_live:
            try:
                if resolved_protocol == "anthropic_messages":
                    models, truncated = _live_claude_models(provider)
                elif resolved_protocol == "gemini_generate":
                    models, truncated = _live_gemini_models(provider)
                else:
                    models, truncated = _live_openai_models(provider, resolved_protocol)
                source = "live"
            except Exception as exc:  # noqa: BLE001
                logger.warning("实时拉取模型失败（回退静态/空），provider=%s: %s",
                               getattr(provider, "pk", "?"), exc)
                models = []
                truncated = False
                source = "static"

    if source == "static":
        models = _static_models(provider, adapter_type, resolved_protocol)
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
                # 读侧与 provider/model 序列化器一致：旧按能力协议名归一。
                "api_protocol": normalize_protocol(row["api_protocol"]) or (
                    row["api_protocol"] or None),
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
    else:
        raw_protocol = api_protocol
        write_error = protocol_write_error(raw_protocol)
        if write_error:
            raise ModelImportError("unknown_protocol", write_error)
        api_protocol = (normalize_writable_protocol(api_protocol)
                        if isinstance(api_protocol, str) else None)
        if api_protocol is None:
            raise ModelImportError(
                "unknown_protocol",
                f"models[{index}].api_protocol 不在支持协议集合中: {raw_protocol}")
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
