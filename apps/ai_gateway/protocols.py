"""协议注册表与共用 URL/模型名校验。

P1 先提供发现与导入所需的协议元数据、旧 adapter_type 别名归一、
URL 拼接与路径插值模型名校验；P3 的适配器分发复用同一份定义。
"""
import re
from urllib.parse import unquote

MODEL_TYPES = ("LLM", "IMAGE", "TTS", "VIDEO")

# protocol -> {family, label, path_uses_model}
# family=None 表示可跨能力族的 OpenAI 兼容兜底（按请求能力映射路径）。
PROTOCOLS = {
    # LLM
    "openai_chat": {"family": "LLM", "label": "OpenAI Chat Completions",
                    "path_uses_model": False},
    "openai_responses": {"family": "LLM", "label": "OpenAI Responses",
                         "path_uses_model": False},
    "anthropic_messages": {"family": "LLM", "label": "Anthropic Messages",
                           "path_uses_model": False},
    "gemini_generate": {"family": "LLM", "label": "Gemini generateContent",
                        "path_uses_model": True},
    # IMAGE
    "openai_images": {"family": "IMAGE", "label": "OpenAI Images",
                      "path_uses_model": False},
    "comfyui_workflow": {"family": "IMAGE", "label": "ComfyUI Workflow",
                         "path_uses_model": False},
    "bfl_async": {"family": "IMAGE", "label": "BFL Async",
                  "path_uses_model": False},
    # TTS
    "openai_audio_speech": {"family": "TTS", "label": "OpenAI Audio Speech",
                            "path_uses_model": False},
    "azure_speech": {"family": "TTS", "label": "Azure Speech",
                     "path_uses_model": False},
    "cosyvoice_http": {"family": "TTS", "label": "CosyVoice HTTP",
                       "path_uses_model": False},
    "edge_speech": {"family": "TTS", "label": "Edge Speech",
                    "path_uses_model": False},
    "minimax_t2a": {"family": "TTS", "label": "MiniMax T2A",
                    "path_uses_model": False},
    # VIDEO
    "openai_videos": {"family": "VIDEO", "label": "OpenAI Videos",
                      "path_uses_model": False},
    "kling_async": {"family": "VIDEO", "label": "Kling Async",
                    "path_uses_model": False},
    "hailuo_async": {"family": "VIDEO", "label": "Hailuo Async",
                     "path_uses_model": False},
    # 兜底
    "custom_openai": {"family": None, "label": "Custom OpenAI-compatible",
                      "path_uses_model": False},
}

# 旧 adapter_type -> 协议（只保留既有别名，不新增）。
PROTOCOL_ALIASES = {
    "openai": "openai_chat",
    "deepseek": "openai_chat",
    "qwen": "openai_chat",
    "sensenova": "openai_chat",
    "zhipu": "openai_chat",
    "kimi": "openai_chat",
    "moonshot": "openai_chat",
    "wenxin": "openai_chat",
    "doubao": "openai_chat",
    "hunyuan": "openai_chat",
    "minimax": "openai_chat",
    "gemini": "openai_chat",  # 旧 Gemini 走 OpenAI 兼容端点
    "ollama": "openai_chat",
    "siliconflow": "openai_chat",
    "openrouter": "openai_chat",
    "groq": "openai_chat",
    "custom_openai": "custom_openai",
    "claude": "anthropic_messages",
    "dall_e": "openai_images",
    "seedream": "openai_images",
    "jimeng": "openai_images",
    "custom_openai_image": "openai_images",
    "sd_comfyui": "comfyui_workflow",
    "comfyui": "comfyui_workflow",
    "flux": "bfl_async",
    "openai_tts": "openai_audio_speech",
    "volcengine_doubao": "openai_audio_speech",
    "custom_openai_tts": "openai_audio_speech",
    "azure_tts": "azure_speech",
    "cosyvoice": "cosyvoice_http",
    "edge_tts": "edge_speech",
    "edge": "edge_speech",
    "minimax_tts": "minimax_t2a",
    "kling": "kling_async",
    "hailuo": "hailuo_async",
}

# 协议解析失败时按请求能力回退（与改造前适配器默认一致）。
RUNTIME_DEFAULT_BY_TYPE = {
    "LLM": "openai_chat",
    "IMAGE": "openai_images",
    "TTS": "cosyvoice_http",
    "VIDEO": "kling_async",
}

# OpenAI 兼容目录里的模型按类型建议的协议（聚合供应商同 base_url）。
OPENAI_COMPAT_BY_TYPE = {
    "LLM": "openai_chat",
    "IMAGE": "openai_images",
    "TTS": "openai_audio_speech",
    "VIDEO": "openai_videos",
}

_PATH_MODEL_RE = re.compile(r"^[A-Za-z0-9._-]+$")

# custom_openai 允许覆盖的路径键及协议默认路径（未配置时使用）。
PROTOCOL_CONFIG_KEYS = (
    "models_path", "chat_path", "images_path", "audio_path", "videos_path",
)
CUSTOM_OPENAI_DEFAULT_PATHS = {
    "models_path": "/models",
    "chat_path": "/chat/completions",
    "images_path": "/images/generations",
    "audio_path": "/audio/speech",
    "videos_path": "/videos",
}


def validate_protocol_config(value):
    """校验 AIProvider.protocol_config（custom_openai 路径覆盖）。

    返回 (ok, reason)。规则：对象；仅允许五个已知键；值为以 / 开头的相对路径，
    不含 ``://``、字面或百分号编码的 ``..``、``?``、``#``、``\\``；unquote 并
    归一后仍须以原配置路径开头（防 /a/../b 类越界）。
    """
    if value in (None, ""):
        return True, ""
    if not isinstance(value, dict):
        return False, "protocol_config 必须是对象"
    unknown = [k for k in value if k not in PROTOCOL_CONFIG_KEYS]
    if unknown:
        return False, f"protocol_config 含未知键: {', '.join(sorted(unknown))}"
    for key in PROTOCOL_CONFIG_KEYS:
        if key not in value:
            continue
        path = value[key]
        if not isinstance(path, str) or not path:
            return False, f"protocol_config.{key} 必须是非空字符串"
        if not path.startswith("/"):
            return False, f"protocol_config.{key} 必须以 / 开头"
        decoded = unquote(path)
        if "://" in decoded:
            return False, f"protocol_config.{key} 不得包含 ://"
        if ".." in decoded:
            return False, f"protocol_config.{key} 不得包含 .."
        if any(ch in decoded for ch in ("?", "#", "\\")):
            return False, f"protocol_config.{key} 不得包含 ?、# 或 \\"
        normalized = re.sub(r"/{2,}", "/", decoded)
        # 逐段归一，若归一后不再以配置路径开头则说明存在穿越。
        parts = []
        for segment in normalized.split("/"):
            if segment in ("", "."):
                continue
            if segment == "..":
                return False, f"protocol_config.{key} 不得包含 .."
            parts.append(segment)
        rebuilt = "/" + "/".join(parts)
        if not rebuilt.startswith(normalized):
            return False, f"protocol_config.{key} 归一化后越界"
    return True, ""


def custom_openai_path(protocol_config, key):
    """custom_openai 的路径覆盖读取；未配置/非法时回退协议默认路径。"""
    if isinstance(protocol_config, dict):
        value = protocol_config.get(key)
        if isinstance(value, str) and value.startswith("/"):
            ok, _ = validate_protocol_config({key: value})
            if ok:
                return value
    return CUSTOM_OPENAI_DEFAULT_PATHS[key]


def is_supported_protocol(protocol):
    return isinstance(protocol, str) and protocol in PROTOCOLS


def protocol_family(protocol):
    info = PROTOCOLS.get(protocol)
    return info["family"] if info else None


def protocol_matches_type(protocol, model_type):
    """协议是否属于该模型能力族；custom_openai 为跨族兜底。"""
    info = PROTOCOLS.get(protocol)
    if info is None:
        return False
    family = info["family"]
    return family is None or family == model_type


def resolve_provider_protocol(provider):
    """provider.api_protocol → 旧 adapter_type 别名；无配置返回 None。

    显式写了非法协议时不静默回退别名，返回 None（写入路径应已拒绝）。
    """
    configured = getattr(provider, "api_protocol", None)
    if configured:
        configured = str(configured).strip()
        if configured:
            return configured if configured in PROTOCOLS else None
    adapter_type = (getattr(provider, "adapter_type", "") or "").strip().lower()
    return PROTOCOL_ALIASES.get(adapter_type)


def resolve_model_protocol(provider, model=None):
    """模型级 api_protocol 优先，其次 provider 默认/别名。"""
    if model is not None:
        configured = getattr(model, "api_protocol", None)
        if configured:
            configured = str(configured).strip()
            if configured:
                return configured if configured in PROTOCOLS else None
    return resolve_provider_protocol(provider)


def default_protocol_for_type(model_type):
    return RUNTIME_DEFAULT_BY_TYPE.get(model_type)


def protocol_for_suggestion(provider, model_type, *, openai_catalog=False):
    """给发现结果选一个同能力族的建议协议。

    - provider 已配置且同族 → 用 provider 协议（如聚合供应商的 openai_images）
    - 否则 OpenAI 兼容目录按 openai_* 协议；静态/其他目录按运行时默认
    """
    resolved = resolve_provider_protocol(provider)
    if resolved and protocol_matches_type(resolved, model_type):
        return resolved
    if openai_catalog:
        return OPENAI_COMPAT_BY_TYPE.get(model_type)
    return RUNTIME_DEFAULT_BY_TYPE.get(model_type)


def join_api_url(base, protocol, path):
    """按协议归一 base 与路径，避免 /v1/v1 或 /v1beta/v1beta。

    - anthropic_messages：base 末尾的 /v1 去掉后拼 /v1/...
    - gemini_generate：base 末尾的 /v1beta 去掉后拼 /v1beta/...
    - 其余：base 视为已含版本段，仅去重末尾斜杠
    """
    base = (base or "").rstrip("/")
    if not path.startswith("/"):
        path = "/" + path
    if protocol == "anthropic_messages" and base.endswith("/v1"):
        base = base[:-3]
    elif protocol == "gemini_generate" and base.endswith("/v1beta"):
        base = base[:-7]
    return f"{base}{path}"


def validate_model_name_for_path(model_name):
    """路径插值协议的模型名校验；返回 (ok, reason)。"""
    if not isinstance(model_name, str) or not model_name.strip():
        return False, "模型名不能为空"
    if len(model_name) > 128:
        return False, "模型名长度超过 128"
    if model_name in (".", ".."):
        return False, "模型名不能是 . 或 .."
    if not _PATH_MODEL_RE.fullmatch(model_name):
        return False, "模型名只允许字母、数字、点、下划线与连字符"
    return True, ""


def protocol_uses_model_in_path(protocol):
    info = PROTOCOLS.get(protocol)
    return bool(info and info.get("path_uses_model"))