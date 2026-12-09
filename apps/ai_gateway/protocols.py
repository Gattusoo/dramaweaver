"""协议注册表与共用 URL/模型名校验。

P1 先提供发现与导入所需的协议元数据、旧 adapter_type 别名归一、
URL 拼接与路径插值模型名校验；P3 的适配器分发复用同一份定义。
"""
import re
from urllib.parse import unquote

MODEL_TYPES = ("LLM", "IMAGE", "TTS", "VIDEO")

# 五类线协议家族（协议 = API 家族；与能力 model_type 正交，不按模态拆协议）：
# - openai_compat：一个协议服务四类能力，端点由 model_type 选择
#   （chat/completions、images/generations、audio/speech、videos），
#   路径可用 AIProvider.protocol_config 覆盖（吸收原 custom_openai 兜底）。
# - openai_responses / anthropic_messages / gemini_generate：LLM 线格式。
# - custom：厂商专有实现（单能力），按实现登记。
# protocol -> {family, label, types, path_uses_model}
PROTOCOLS = {
    "openai_compat": {
        "family": "openai_compat",
        "label": "OpenAI 兼容（Chat/Images/Audio/Videos）",
        "types": ("LLM", "IMAGE", "TTS", "VIDEO"),
        "path_uses_model": False,
    },
    "openai_responses": {"family": "openai_responses", "label": "OpenAI Responses",
                         "types": ("LLM",), "path_uses_model": False},
    "anthropic_messages": {"family": "anthropic_messages",
                           "label": "Anthropic 兼容（Messages）",
                           "types": ("LLM",), "path_uses_model": False},
    "gemini_generate": {"family": "gemini_generate",
                        "label": "Gemini 兼容（generateContent）",
                        "types": ("LLM",), "path_uses_model": True},
    # 自定义协议（厂商专有实现，单能力）
    "comfyui_workflow": {"family": "custom", "label": "ComfyUI Workflow",
                         "types": ("IMAGE",), "path_uses_model": False},
    "bfl_async": {"family": "custom", "label": "BFL Async",
                  "types": ("IMAGE",), "path_uses_model": False},
    "azure_speech": {"family": "custom", "label": "Azure Speech",
                     "types": ("TTS",), "path_uses_model": False},
    "cosyvoice_http": {"family": "custom", "label": "CosyVoice HTTP",
                       "types": ("TTS",), "path_uses_model": False},
    "edge_speech": {"family": "custom", "label": "Edge Speech",
                    "types": ("TTS",), "path_uses_model": False},
    "minimax_t2a": {"family": "custom", "label": "MiniMax T2A",
                    "types": ("TTS",), "path_uses_model": False},
    "kling_async": {"family": "custom", "label": "Kling Async",
                    "types": ("VIDEO",), "path_uses_model": False},
    "hailuo_async": {"family": "custom", "label": "Hailuo Async",
                     "types": ("VIDEO",), "path_uses_model": False},
    "agnes_video": {"family": "custom", "label": "Agnes Video（JSON）",
                    "types": ("VIDEO",), "path_uses_model": False},
    "cogvideox": {"family": "custom", "label": "CogVideoX（智谱）",
                  "types": ("VIDEO",), "path_uses_model": False},
}

# 五类协议家族（UI 分组/契约）；custom 下挂厂商专有实现。
PROTOCOL_FAMILIES = {
    "openai_compat": "OpenAI 兼容",
    "openai_responses": "OpenAI Responses",
    "anthropic_messages": "Anthropic 兼容",
    "gemini_generate": "Gemini 兼容",
    "custom": "自定义协议",
}

# 旧协议名 / 厂商名 -> 五类协议（只保留既有别名，不新增厂商路径）。
# 原按能力拆分的 OpenAI 系协议名统一归一为 openai_compat（读侧兼容旧数据）。
PROTOCOL_ALIASES = {
    # 旧 OpenAI 系协议名（按能力拆分）→ 统一家族
    "openai_chat": "openai_compat",
    "openai_completions": "openai_compat",
    "openai_images": "openai_compat",
    "openai_audio_speech": "openai_compat",
    "openai_videos": "openai_compat",
    "custom_openai": "openai_compat",
    # 厂商别名（OpenAI 兼容）
    "openai": "openai_compat",
    "deepseek": "openai_compat",
    "qwen": "openai_compat",
    "sensenova": "openai_compat",
    "zhipu": "openai_compat",
    "kimi": "openai_compat",
    "moonshot": "openai_compat",
    "wenxin": "openai_compat",
    "doubao": "openai_compat",
    "hunyuan": "openai_compat",
    "minimax": "openai_compat",
    "gemini": "openai_compat",  # 旧 Gemini 走 OpenAI 兼容端点
    "ollama": "openai_compat",
    "siliconflow": "openai_compat",
    "openrouter": "openai_compat",
    "groq": "openai_compat",
    # 厂商别名（其他家族实现）
    "claude": "anthropic_messages",
    "dall_e": "openai_compat",
    "seedream": "openai_compat",
    "jimeng": "openai_compat",
    "custom_openai_image": "openai_compat",
    "sd_comfyui": "comfyui_workflow",
    "comfyui": "comfyui_workflow",
    "flux": "bfl_async",
    "openai_tts": "openai_compat",
    "volcengine_doubao": "openai_compat",
    "custom_openai_tts": "openai_compat",
    "azure_tts": "azure_speech",
    "cosyvoice": "cosyvoice_http",
    "edge_tts": "edge_speech",
    "edge": "edge_speech",
    "minimax_tts": "minimax_t2a",
    "kling": "kling_async",
    "hailuo": "hailuo_async",
}

# 协议解析失败时按请求能力回退（五类家族默认均为 OpenAI 兼容）。
RUNTIME_DEFAULT_BY_TYPE = {
    "LLM": "openai_compat",
    "IMAGE": "openai_compat",
    "TTS": "openai_compat",
    "VIDEO": "openai_compat",
}

# OpenAI 兼容目录里的模型按类型建议的协议（统一家族，端点由类型选择）。
OPENAI_COMPAT_BY_TYPE = {
    "LLM": "openai_compat",
    "IMAGE": "openai_compat",
    "TTS": "openai_compat",
    "VIDEO": "openai_compat",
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


def normalize_protocol(protocol):
    """协议标识归一：旧名/厂商别名 → 五类协议实现键；未知返回 None。"""
    if not isinstance(protocol, str):
        return None
    value = protocol.strip().lower()
    if not value:
        return None
    if value in PROTOCOLS:
        return value
    return PROTOCOL_ALIASES.get(value)


def protocol_write_error(protocol):
    """写侧协议校验：返回拒绝原因，None 表示可写。

    ``custom`` 是家族分组键而非协议实现，直接写会与具体实现产生歧义；
    必须选择实现（comfyui_workflow / azure_speech / ...）。旧按能力名仍可写。
    """
    if not isinstance(protocol, str):
        return None
    value = protocol.strip().lower()
    if not value:
        return None
    if value in PROTOCOL_FAMILIES and value not in PROTOCOLS:
        implementations = sorted(
            key for key, info in PROTOCOLS.items() if info["family"] == value)
        return (f"{value} 是协议家族分组，不是可写协议；"
                f"请选择具体实现: {', '.join(implementations)}")
    return None


def normalize_writable_protocol(protocol):
    """写侧归一：未知协议或家族分组键返回 None；其余走 normalize_protocol。"""
    if protocol_write_error(protocol):
        return None
    return normalize_protocol(protocol)


def is_supported_protocol(protocol):
    return normalize_protocol(protocol) is not None


def protocol_family(protocol):
    info = PROTOCOLS.get(normalize_protocol(protocol))
    return info["family"] if info else None


def protocol_matches_type(protocol, model_type):
    """协议家族声明的能力集合是否包含该模型类型（协议与能力正交）。"""
    info = PROTOCOLS.get(normalize_protocol(protocol))
    return bool(info and model_type in info["types"])


def resolve_provider_protocol_from_values(api_protocol, adapter_type):
    """按 provider 级字段值解析协议（写侧校验不依赖模型实例）。"""
    configured = api_protocol.strip() if isinstance(api_protocol, str) else ""
    if configured:
        return normalize_protocol(configured)
    alias = adapter_type.strip() if isinstance(adapter_type, str) else ""
    return normalize_protocol(alias)


def resolve_provider_protocol(provider):
    """provider.api_protocol → 旧 adapter_type 别名；无配置返回 None。

    显式写了非法协议时不静默回退别名，返回 None（写入路径应已拒绝）。
    旧名/厂商别名统一归一为五类协议实现键。
    """
    return resolve_provider_protocol_from_values(
        getattr(provider, "api_protocol", None),
        getattr(provider, "adapter_type", ""),
    )


def resolve_model_protocol(provider, model=None):
    """模型级 api_protocol 优先，其次 provider 默认/别名（归一为五类协议）。"""
    if model is not None:
        configured = getattr(model, "api_protocol", None)
        if configured:
            configured = str(configured).strip()
            if configured:
                return normalize_protocol(configured)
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
    info = PROTOCOLS.get(normalize_protocol(protocol))
    return bool(info and info.get("path_uses_model"))