"""4 类 AI 适配器：LLM / Image / TTS / Video。

每类适配器定义统一接口，各家 provider 通过 adapter_type 映射到具体实现。
底层 HTTP 调用使用 httpx；API 密钥从 AIProvider 记录读取。
"""
import asyncio
import base64
import json
import logging
import os
import re
import time
from abc import ABC, abstractmethod
from typing import ClassVar
from urllib.parse import parse_qs, urlparse
from xml.sax.saxutils import escape as xml_escape
from xml.sax.saxutils import quoteattr

import httpx

from .errors import AIGatewayError
from .http import safe_post, safe_request, safe_stream
from .protocols import (
    RUNTIME_DEFAULT_BY_TYPE,
    custom_openai_path,
    join_api_url,
    resolve_model_protocol,
    validate_model_name_for_path,
)

logger = logging.getLogger(__name__)


def get_api_key(provider):
    """Return the decrypted API key for a provider.

    当前按明文读取；后续可接入加密解密。api_key_encrypted 存储密文。
    """
    key = getattr(provider, "api_key_encrypted", "") or ""
    return key.strip()


# ─── LLM ──────────────────────────────────────────────────────────────────────

class LLMAdapter(ABC):
    """统一 LLM 接口。"""

    @abstractmethod
    def generate(self, prompt, system_prompt="", parameters=None):
        """返回 {text, usage: {input_tokens, output_tokens}, model}。"""

    def stream_generate(self, prompt, system_prompt="", parameters=None):
        """返回迭代器 [{text, usage}]。默认降级为一次性 generate。"""
        result = self.generate(prompt, system_prompt, parameters or {})
        yield {"text": result["text"], "usage": result.get("usage", {})}

    def chat(self, messages, system="", tools=None, parameters=None):
        """多轮 + 工具调用（content-block 格式，见 to_openai_messages 说明）。

        返回 {content_blocks, stop_reason: end_turn|tool_use|max_tokens, usage, model}。
        不支持工具调用的适配器保持默认实现（抛 NotImplementedError）。
        """
        raise NotImplementedError(f"{type(self).__name__} 不支持工具调用")


# ─── content-block <-> OpenAI tool_calls 转换（纯函数）────────────────────────
# 内部统一使用 Anthropic 风格：
#   messages: [{"role": "user"|"assistant", "content": str | [block]}]
#   block: {"type": "text", "text"} | {"type": "tool_use", "id", "name", "input"}
#          | {"type": "tool_result", "tool_use_id", "content", "is_error"?}
#   tools: [{"name", "description", "input_schema"}]

_STOP_REASONS = {"tool_calls": "tool_use", "function_call": "tool_use", "length": "max_tokens"}


def _blocks(content):
    if isinstance(content, str):
        return [{"type": "text", "text": content}] if content else []
    return list(content or [])


def _result_text(content):
    if isinstance(content, str):
        return content
    return "".join(b.get("text", "") for b in content or [] if b.get("type") == "text")


def _image_url(block):
    """Anthropic 风格 image block -> OpenAI image_url 值（http(s) 或 data URI）。"""
    if block.get("url"):
        return block["url"]
    source = block.get("source") or {}
    data = source.get("data") or ""
    media_type = source.get("media_type") or "image/png"
    return f"data:{media_type};base64,{data}"


def to_openai_messages(messages, system=""):
    """content-block 消息 -> OpenAI chat messages。tool_result 拆成 role=tool 消息，
    紧跟在含 tool_calls 的 assistant 消息之后（OpenAI 要求的顺序）。

    image block（视觉分析，Phase 2.3）转成 OpenAI 多模态 content 数组。
    """
    out = [{"role": "system", "content": system}] if system else []
    for msg in messages:
        blocks = _blocks(msg.get("content"))
        if msg["role"] == "assistant":
            text = "".join(b.get("text", "") for b in blocks if b.get("type") == "text")
            calls = [{"id": b["id"], "type": "function",
                      "function": {"name": b["name"],
                                   "arguments": json.dumps(b.get("input") or {}, ensure_ascii=False)}}
                     for b in blocks if b.get("type") == "tool_use"]
            item = {"role": "assistant", "content": text or None}
            if calls:
                item["tool_calls"] = calls
            out.append(item)
            continue
        for b in blocks:
            if b.get("type") == "tool_result":
                text = _result_text(b.get("content"))
                if b.get("is_error"):
                    text = f"[error] {text}"
                out.append({"role": "tool", "tool_call_id": b["tool_use_id"], "content": text})
        images = [b for b in blocks if b.get("type") == "image"]
        if images:
            parts = []
            for b in blocks:
                if b.get("type") == "text" and b.get("text"):
                    parts.append({"type": "text", "text": b["text"]})
                elif b.get("type") == "image":
                    parts.append({"type": "image_url", "image_url": {"url": _image_url(b)}})
            out.append({"role": "user", "content": parts})
            continue
        text = "".join(b.get("text", "") for b in blocks if b.get("type") == "text")
        if text:
            out.append({"role": "user", "content": text})
    return out


def to_openai_tools(tools):
    return [{"type": "function", "function": {"name": t["name"], "description": t.get("description", ""),
                                              "parameters": t.get("input_schema") or {"type": "object"}}}
            for t in tools or []]


def raise_on_error_envelope(data):
    """部分兼容实现返回 HTTP 200 但 body 含 error 字段——识别并抛业务错误。

    与 raise_for_status() 互补：那管非 2xx，这管 2xx + error envelope。"""
    err = data.get("error") if isinstance(data, dict) else None
    if err:
        msg = err.get("message") if isinstance(err, dict) else str(err)
        raise RuntimeError(f"Provider 返回业务错误: {msg}")


def from_openai_response(data, model):
    """OpenAI chat completion -> {content_blocks, stop_reason, usage, model}。"""
    raise_on_error_envelope(data)
    choice = (data.get("choices") or [{}])[0]
    message = choice.get("message") or {}
    blocks = []
    if message.get("content"):
        blocks.append({"type": "text", "text": message["content"]})
    for call in message.get("tool_calls") or []:
        fn = call.get("function") or {}
        try:
            args = json.loads(fn.get("arguments") or "{}")
        except ValueError:
            args = {"_raw_arguments": fn.get("arguments")}
        if not isinstance(args, dict):
            args = {"_raw_arguments": args}
        blocks.append({"type": "tool_use", "id": call.get("id", ""), "name": fn.get("name", ""), "input": args})
    reason = choice.get("finish_reason") or "stop"
    stop = _STOP_REASONS.get(reason, "end_turn")
    if any(b["type"] == "tool_use" for b in blocks):
        stop = "tool_use"  # 部分兼容实现 finish_reason 仍为 stop
    usage = data.get("usage") or {}
    return {"content_blocks": blocks, "stop_reason": stop, "model": model,
            "usage": {"input_tokens": usage.get("prompt_tokens", 0),
                      "output_tokens": usage.get("completion_tokens", 0)}}


class OpenAICompatLLMAdapter(LLMAdapter):
    """兼容 OpenAI 格式的 LLM（OpenAI / DeepSeek / Qwen / SenseNova 等）。"""

    def __init__(self, provider, timeout_seconds=60, protocol=None, model=None):
        self.provider = provider
        self.base_url = (getattr(provider, "base_url", "") or "").rstrip("/")
        self.api_key = get_api_key(provider)
        self.timeout = timeout_seconds
        self.protocol = protocol or resolve_model_protocol(provider, model) or "openai_compat"
        self.model = model

    def _endpoint(self):
        # base_url 形如 https://api.deepseek.com/v1 -> /chat/completions
        if self.protocol in ("openai_compat", "custom_openai"):
            path = custom_openai_path(getattr(self.provider, "protocol_config", None),
                                      "chat_path")
            return join_api_url(self.base_url, "openai_compat", path)
        return join_api_url(self.base_url, "openai_compat", "/chat/completions")

    def _headers(self):
        return {"Authorization": f"Bearer {self.api_key}", "Content-Type": "application/json"}

    def generate(self, prompt, system_prompt="", parameters=None):
        parameters = parameters or {}
        model = parameters.get("model", "")
        messages = []
        if system_prompt:
            messages.append({"role": "system", "content": system_prompt})
        messages.append({"role": "user", "content": prompt})
        payload = {"model": model, "messages": messages}
        for key in ("temperature", "max_tokens", "top_p", "response_format"):
            if key in parameters and parameters[key] is not None:
                payload[key] = parameters[key]

        resp = safe_post(self.provider, self._endpoint(), headers=self._headers(), json=payload, timeout=self.timeout)
        resp.raise_for_status()
        data = resp.json()
        raise_on_error_envelope(data)
        # 防御性解析与 from_openai_response/chat 对齐：choices 缺失、content 为 null
        # （如仅含 tool_calls）不抛 KeyError/IndexError/TypeError，降级空串
        choice = (data.get("choices") or [{}])[0]
        message = choice.get("message") or {}
        text = message.get("content") or ""
        usage = data.get("usage", {})
        return {
            "text": text,
            "usage": {
                "input_tokens": usage.get("prompt_tokens", 0),
                "output_tokens": usage.get("completion_tokens", 0),
            },
            "model": model,
        }

    def chat(self, messages, system="", tools=None, parameters=None):
        parameters = parameters or {}
        model = parameters.get("model", "")
        payload = {"model": model, "messages": to_openai_messages(messages, system)}
        if tools:
            payload["tools"] = to_openai_tools(tools)
        for key in ("temperature", "max_tokens", "top_p"):
            if parameters.get(key) is not None:
                payload[key] = parameters[key]
        resp = safe_post(self.provider, self._endpoint(), headers=self._headers(), json=payload, timeout=self.timeout)
        resp.raise_for_status()
        return from_openai_response(resp.json(), model)

    def stream_generate(self, prompt, system_prompt="", parameters=None):
        parameters = parameters or {}
        model = parameters.get("model", "")
        messages = []
        if system_prompt:
            messages.append({"role": "system", "content": system_prompt})
        messages.append({"role": "user", "content": prompt})
        payload = {"model": model, "messages": messages, "stream": True}

        with safe_stream(self.provider, "POST", self._endpoint(),
                         headers=self._headers(), json=payload, timeout=self.timeout) as resp:
            resp.raise_for_status()
            for line in resp.iter_lines():
                if not line or not line.startswith("data:"):
                    continue
                chunk = line[5:].strip()
                if chunk == "[DONE]":
                    break
                try:
                    delta = chunk
                    import json

                    obj = json.loads(delta)
                    content = obj["choices"][0]["delta"].get("content")
                    if content:
                        yield {"text": content, "usage": {}}
                except (ValueError, KeyError, IndexError):
                    continue


def to_responses_input(messages):
    """内部 content-block 消息 → Responses API input 列表。"""
    out = []
    for msg in messages:
        blocks = _blocks(msg.get("content"))
        if msg.get("role") == "assistant":
            for block in blocks:
                if block.get("type") == "text" and block.get("text"):
                    out.append({
                        "type": "message", "role": "assistant",
                        "content": [{"type": "output_text", "text": block["text"]}],
                    })
                elif block.get("type") == "tool_use":
                    out.append({
                        "type": "function_call",
                        "call_id": block.get("id", ""),
                        "name": block.get("name", ""),
                        "arguments": json.dumps(block.get("input") or {}, ensure_ascii=False),
                    })
            continue
        content = []
        for block in blocks:
            if block.get("type") == "text" and block.get("text"):
                content.append({"type": "input_text", "text": block["text"]})
            elif block.get("type") == "image":
                content.append({"type": "input_image", "image_url": _image_url(block)})
            elif block.get("type") == "tool_result":
                out.append({
                    "type": "function_call_output",
                    "call_id": block.get("tool_use_id", ""),
                    "output": _result_text(block.get("content")),
                })
        if content:
            out.append({"type": "message", "role": "user", "content": content})
    return out


def to_responses_tools(tools):
    return [
        {
            "type": "function",
            "name": tool["name"],
            "description": tool.get("description", ""),
            "parameters": tool.get("input_schema") or {"type": "object"},
        }
        for tool in tools or []
    ]


def from_responses_response(data, model):
    """Responses API 响应 → 内部 {content_blocks, stop_reason, usage, model}。"""
    raise_on_error_envelope(data)
    blocks = []
    output_text = data.get("output_text")
    if output_text:
        blocks.append({"type": "text", "text": output_text})
    else:
        for item in data.get("output") or []:
            if not isinstance(item, dict):
                continue
            if item.get("type") == "message":
                for part in item.get("content") or []:
                    if part.get("type") == "output_text" and part.get("text"):
                        blocks.append({"type": "text", "text": part["text"]})
            elif item.get("type") == "function_call":
                try:
                    args = json.loads(item.get("arguments") or "{}")
                except ValueError:
                    args = {"_raw_arguments": item.get("arguments")}
                if not isinstance(args, dict):
                    args = {"_raw_arguments": args}
                blocks.append({
                    "type": "tool_use",
                    "id": item.get("call_id") or item.get("id", ""),
                    "name": item.get("name", ""),
                    "input": args,
                })
    usage = data.get("usage") or {}
    stop = "tool_use" if any(b["type"] == "tool_use" for b in blocks) else "end_turn"
    if (stop != "tool_use" and data.get("status") == "incomplete"
            and (data.get("incomplete_details") or {}).get("reason") == "max_output_tokens"):
        stop = "max_tokens"
    return {
        "content_blocks": blocks,
        "stop_reason": stop,
        "usage": {
            "input_tokens": usage.get("input_tokens", 0),
            "output_tokens": usage.get("output_tokens", 0),
        },
        "model": model,
    }


class OpenAIResponsesLLMAdapter(LLMAdapter):
    """OpenAI Responses API 兼容适配器（generate / chat / tools）。"""

    def __init__(self, provider, timeout_seconds=60, protocol=None, model=None):
        self.provider = provider
        self.base_url = (getattr(provider, "base_url", "") or "").rstrip("/")
        self.api_key = get_api_key(provider)
        self.timeout = timeout_seconds
        self.protocol = protocol or "openai_responses"
        self.model = model

    def _endpoint(self):
        return join_api_url(self.base_url, "openai_responses", "/responses")

    def _headers(self):
        return {"Authorization": f"Bearer {self.api_key}", "Content-Type": "application/json"}

    def _apply_params(self, payload, parameters):
        if parameters.get("max_tokens") is not None:
            payload["max_output_tokens"] = parameters["max_tokens"]
        if parameters.get("temperature") is not None:
            payload["temperature"] = parameters["temperature"]
        if parameters.get("top_p") is not None:
            payload["top_p"] = parameters["top_p"]
        if parameters.get("response_format") is not None:
            payload["text"] = {"format": parameters["response_format"]}
        return payload

    def generate(self, prompt, system_prompt="", parameters=None):
        parameters = parameters or {}
        model = parameters.get("model", "")
        payload = {"model": model, "input": prompt}
        if system_prompt:
            payload["instructions"] = system_prompt
        self._apply_params(payload, parameters)
        resp = safe_post(self.provider, self._endpoint(), headers=self._headers(),
                         json=payload, timeout=self.timeout)
        resp.raise_for_status()
        data = resp.json()
        result = from_responses_response(data, model)
        text = "".join(b.get("text", "") for b in result["content_blocks"]
                       if b.get("type") == "text")
        return {"text": text, "usage": result["usage"], "model": model}

    def chat(self, messages, system="", tools=None, parameters=None):
        parameters = parameters or {}
        model = parameters.get("model", "")
        payload = {"model": model, "input": to_responses_input(messages)}
        if system:
            payload["instructions"] = system
        if tools:
            payload["tools"] = to_responses_tools(tools)
        self._apply_params(payload, parameters)
        resp = safe_post(self.provider, self._endpoint(), headers=self._headers(),
                         json=payload, timeout=self.timeout)
        resp.raise_for_status()
        return from_responses_response(resp.json(), model)


def _anthropic_content(content):
    """image block 归一：{url} → {source: {type: url}}；已有 source 原样保留。"""
    if isinstance(content, str):
        return content
    out = []
    for block in content or []:
        if isinstance(block, dict) and block.get("type") == "image" and "source" not in block:
            out.append({"type": "image", "source": {"type": "url", "url": block.get("url", "")}})
        else:
            out.append(block)
    return out


class ClaudeLLMAdapter(LLMAdapter):
    """Anthropic Claude Messages API 适配器。"""

    def __init__(self, provider, timeout_seconds=60, protocol=None, model=None):
        self.provider = provider
        self.base_url = (getattr(provider, "base_url", "") or "").rstrip("/") or "https://api.anthropic.com"
        self.api_key = get_api_key(provider)
        self.timeout = timeout_seconds
        self.protocol = protocol or "anthropic_messages"
        self.model = model

    def _messages_url(self):
        return join_api_url(self.base_url, "anthropic_messages", "/v1/messages")

    def generate(self, prompt, system_prompt="", parameters=None):
        parameters = parameters or {}
        model = parameters.get("model", "claude-3-5-sonnet-latest")
        system = [{"type": "text", "text": system_prompt}] if system_prompt else []
        payload = {
            "model": model,
            "max_tokens": parameters.get("max_tokens", 4096),
            "system": system,
            "messages": [{"role": "user", "content": prompt}],
        }
        headers = {
            "x-api-key": self.api_key,
            "anthropic-version": "2023-06-01",
            "Content-Type": "application/json",
        }
        resp = safe_post(self.provider, self._messages_url(), headers=headers, json=payload, timeout=self.timeout)
        resp.raise_for_status()
        data = resp.json()
        text = "".join(b.get("text", "") for b in data.get("content", []) if b.get("type") == "text")
        usage = data.get("usage", {})
        return {
            "text": text,
            "usage": {
                "input_tokens": usage.get("input_tokens", 0),
                "output_tokens": usage.get("output_tokens", 0),
            },
            "model": model,
        }

    def chat(self, messages, system="", tools=None, parameters=None):
        """content-block 透传 Messages API；image block 归一为 Anthropic source 结构。"""
        parameters = parameters or {}
        model = parameters.get("model", "claude-3-5-sonnet-latest")
        payload = {
            "model": model,
            "max_tokens": parameters.get("max_tokens", 4096),
            "messages": [{"role": m["role"], "content": _anthropic_content(m["content"])}
                         for m in messages],
        }
        if system:
            payload["system"] = [{"type": "text", "text": system}]
        if tools:
            payload["tools"] = [{"name": t["name"], "description": t.get("description", ""),
                                 "input_schema": t.get("input_schema") or {"type": "object"}} for t in tools]
        if parameters.get("temperature") is not None:
            payload["temperature"] = parameters["temperature"]
        headers = {
            "x-api-key": self.api_key,
            "anthropic-version": "2023-06-01",
            "Content-Type": "application/json",
        }
        resp = safe_post(self.provider, self._messages_url(), headers=headers, json=payload, timeout=self.timeout)
        resp.raise_for_status()
        data = resp.json()
        blocks = [b for b in data.get("content", []) if b.get("type") in ("text", "tool_use")]
        stop = data.get("stop_reason") or "end_turn"
        usage = data.get("usage", {})
        return {
            "content_blocks": blocks,
            "stop_reason": stop if stop in ("tool_use", "max_tokens") else "end_turn",
            "usage": {"input_tokens": usage.get("input_tokens", 0),
                      "output_tokens": usage.get("output_tokens", 0)},
            "model": model,
        }


_GEMINI_UNSUPPORTED_SCHEMA_KEYS = {
    "$schema", "$ref", "additionalProperties", "anyOf", "oneOf", "allOf",
    "definitions", "$defs", "title", "default", "examples", "const",
}


def clean_gemini_schema(schema):
    """按 Gemini OpenAPI Schema 子集清洗工具参数 schema（递归）。

    剥离 $schema/$ref/additionalProperties/anyOf/oneOf 等不支持关键字；
    其余结构保留。返回清洗后的 schema。
    """
    if isinstance(schema, list):
        return [clean_gemini_schema(item) for item in schema]
    if not isinstance(schema, dict):
        return schema
    cleaned = {}
    for key, value in schema.items():
        if key in _GEMINI_UNSUPPORTED_SCHEMA_KEYS:
            continue
        if key == "properties" and isinstance(value, dict):
            cleaned[key] = {name: clean_gemini_schema(subschema)
                            for name, subschema in value.items()}
        elif key == "items":
            cleaned[key] = clean_gemini_schema(value)
        else:
            cleaned[key] = value
    return cleaned


def to_gemini_contents(messages):
    """内部 content-block 消息 → Gemini contents（role user/model + parts）。"""
    tool_names = {}
    for msg in messages:
        for block in _blocks(msg.get("content")):
            if block.get("type") == "tool_use":
                tool_names[block.get("id", "")] = block.get("name", "")

    contents = []
    for msg in messages:
        role = "model" if msg.get("role") == "assistant" else "user"
        parts = []
        for block in _blocks(msg.get("content")):
            kind = block.get("type")
            if kind == "text" and block.get("text"):
                parts.append({"text": block["text"]})
            elif kind == "image":
                source = block.get("source") or {}
                if source.get("data"):
                    parts.append({"inlineData": {
                        "mimeType": source.get("media_type") or "image/png",
                        "data": source["data"],
                    }})
                elif block.get("url"):
                    parts.append({"fileData": {
                        "mimeType": "image/png",
                        "fileUri": block["url"],
                    }})
            elif kind == "tool_use":
                parts.append({"functionCall": {
                    "name": block.get("name", ""),
                    "args": block.get("input") or {},
                }})
            elif kind == "tool_result":
                name = tool_names.get(block.get("tool_use_id", ""), "tool")
                text = _result_text(block.get("content"))
                payload = {"error": text} if block.get("is_error") else {"result": text}
                parts.append({"functionResponse": {"name": name, "response": payload}})
        if parts:
            contents.append({"role": role, "parts": parts})
    return contents


def to_gemini_tools(tools):
    declarations = []
    for tool in tools or []:
        declarations.append({
            "name": tool["name"],
            "description": tool.get("description", ""),
            "parameters": clean_gemini_schema(
                tool.get("input_schema") or {"type": "object"}),
        })
    return [{"functionDeclarations": declarations}] if declarations else []


def from_gemini_response(data, model):
    """Gemini generateContent 响应 → 内部 {content_blocks, stop_reason, usage, model}。"""
    raise_on_error_envelope(data)
    candidates = data.get("candidates") or [{}]
    candidate = candidates[0] if candidates else {}
    parts = ((candidate.get("content") or {}).get("parts") or [])
    blocks = []
    for index, part in enumerate(parts):
        if not isinstance(part, dict):
            continue
        if part.get("text"):
            blocks.append({"type": "text", "text": part["text"]})
        elif isinstance(part.get("functionCall"), dict):
            call = part["functionCall"]
            blocks.append({
                "type": "tool_use",
                "id": f"gemini_call_{index}_{call.get('name', '')}",
                "name": call.get("name", ""),
                "input": call.get("args") or {},
            })
    finish = candidate.get("finishReason") or ""
    if any(b["type"] == "tool_use" for b in blocks):
        stop = "tool_use"
    elif finish == "MAX_TOKENS":
        stop = "max_tokens"
    else:
        stop = "end_turn"
    usage = data.get("usageMetadata") or {}
    return {
        "content_blocks": blocks,
        "stop_reason": stop,
        "usage": {
            "input_tokens": usage.get("promptTokenCount", 0),
            "output_tokens": usage.get("candidatesTokenCount", 0),
        },
        "model": model,
    }


class GeminiGenerateAdapter(LLMAdapter):
    """Gemini原生 generateContent 协议适配器。"""

    def __init__(self, provider, timeout_seconds=60, protocol=None, model=None):
        self.provider = provider
        self.base_url = (getattr(provider, "base_url", "") or "").rstrip("/") \
            or "https://generativelanguage.googleapis.com"
        self.api_key = get_api_key(provider)
        self.timeout = timeout_seconds
        self.protocol = protocol or "gemini_generate"
        self.model = model

    def _endpoint(self, model_name):
        ok, reason = validate_model_name_for_path(model_name)
        if not ok:
            raise AIGatewayError(f"invalid_model_name: {model_name}: {reason}")
        path = f"/v1beta/models/{model_name}:generateContent"
        return join_api_url(self.base_url, "gemini_generate", path)

    def _headers(self):
        return {"x-goog-api-key": self.api_key, "Content-Type": "application/json"}

    def _apply_generation_config(self, payload, parameters):
        config = {}
        if parameters.get("temperature") is not None:
            config["temperature"] = parameters["temperature"]
        if parameters.get("top_p") is not None:
            config["topP"] = parameters["top_p"]
        if parameters.get("max_tokens") is not None:
            config["maxOutputTokens"] = parameters["max_tokens"]
        response_format = parameters.get("response_format")
        if response_format == "json_object" or (
                isinstance(response_format, dict)
                and response_format.get("type") == "json_object"):
            config["responseMimeType"] = "application/json"
        if config:
            payload["generationConfig"] = config

    def generate(self, prompt, system_prompt="", parameters=None):
        parameters = parameters or {}
        model = parameters.get("model", "")
        payload = {"contents": [{"role": "user", "parts": [{"text": prompt}]}]}
        if system_prompt:
            payload["systemInstruction"] = {"parts": [{"text": system_prompt}]}
        self._apply_generation_config(payload, parameters)
        resp = safe_post(self.provider, self._endpoint(model), headers=self._headers(),
                         json=payload, timeout=self.timeout)
        resp.raise_for_status()
        result = from_gemini_response(resp.json(), model)
        text = "".join(b.get("text", "") for b in result["content_blocks"]
                       if b.get("type") == "text")
        return {"text": text, "usage": result["usage"], "model": model}

    def chat(self, messages, system="", tools=None, parameters=None):
        parameters = parameters or {}
        model = parameters.get("model", "")
        payload = {"contents": to_gemini_contents(messages)}
        if system:
            payload["systemInstruction"] = {"parts": [{"text": system}]}
        if tools:
            gemini_tools = to_gemini_tools(tools)
            if gemini_tools:
                payload["tools"] = gemini_tools
        self._apply_generation_config(payload, parameters)
        resp = safe_post(self.provider, self._endpoint(model), headers=self._headers(),
                         json=payload, timeout=self.timeout)
        resp.raise_for_status()
        return from_gemini_response(resp.json(), model)


# ─── Image ────────────────────────────────────────────────────────────────────

class ImageAdapter(ABC):
    """统一图像生成接口。"""

    @abstractmethod
    def generate(self, prompt, reference_images=None, parameters=None):
        """返回 {image_bytes, url, usage: {image_count}}。"""

    def supports_reference(self):
        return False


class OpenAICompatImageAdapter(ImageAdapter):
    """兼容 OpenAI 图像格式的生成（OpenAI DALL·E / gpt-image-1、即梦 Seedream、火山 Ark、
    SiliconFlow 及任意自定义 OpenAI 兼容端点）。

    请求：POST {base_url}/images/generations，Bearer 鉴权，body {model, prompt, size, n}。
    响应：data[0] 优先取 url；若为 b64_json（gpt-image-1 只返回这个）则解码为 image_bytes。
    reference_images 不被消费（OpenAI 图像格式不原生支持参考图）。
    """

    def __init__(self, provider, timeout_seconds=120, protocol=None, model=None):
        self.provider = provider
        self.base_url = (getattr(provider, "base_url", "") or "").rstrip("/")
        self.api_key = get_api_key(provider)
        self.timeout = timeout_seconds
        self.protocol = protocol or resolve_model_protocol(provider, model) or "openai_compat"
        self.model = model

    def _endpoint(self):
        if self.protocol in ("openai_compat", "custom_openai"):
            path = custom_openai_path(getattr(self.provider, "protocol_config", None),
                                      "images_path")
            return join_api_url(self.base_url, "openai_compat", path)
        return join_api_url(self.base_url, "openai_compat", "/images/generations")

    def generate(self, prompt, reference_images=None, parameters=None):
        parameters = parameters or {}
        size = parameters.get("size", "1024x1792" if parameters.get("aspect_ratio") == "9:16" else "1024x1024")
        n = int(parameters.get("n", 1) or 1)
        payload = {"model": parameters.get("model", "dall-e-3"), "prompt": prompt, "size": size, "n": n}
        # 可选参数透传（存在时才加，保持 dall_e 行为不变）
        for key in ("quality", "style", "response_format"):
            if parameters.get(key) is not None:
                payload[key] = parameters[key]
        headers = {"Authorization": f"Bearer {self.api_key}", "Content-Type": "application/json"}
        resp = safe_post(self.provider, self._endpoint(), headers=headers, json=payload, timeout=self.timeout)
        resp.raise_for_status()
        data = resp.json()
        item = (data.get("data") or [{}])[0]
        url = item.get("url", "") or ""
        image_bytes = None
        if not url and item.get("b64_json"):
            image_bytes = base64.b64decode(item["b64_json"])
        return {"image_bytes": image_bytes, "url": url, "usage": {"image_count": n}}


class SDImageAdapter(ImageAdapter):
    """Stable Diffusion（ComfyUI 工作流）。支持参考图（IP-Adapter）。"""

    def __init__(self, provider, timeout_seconds=180, protocol=None, model=None):
        self.provider = provider
        self.base_url = (getattr(provider, "base_url", "") or "").rstrip("/")
        self.timeout = timeout_seconds
        self.protocol = protocol or "comfyui_workflow"
        self.model = model

    def supports_reference(self):
        return True

    def generate(self, prompt, reference_images=None, parameters=None):
        parameters = parameters or {}
        # ComfyUI 工作流提交：上传参考图 -> 排队 -> 轮询 /history -> 取图
        raise NotImplementedError("SDImageAdapter 需配置 ComfyUI 工作流模板")


class FluxImageAdapter(ImageAdapter):
    """Black Forest Labs Flux（api.bfl.ai）。异步提交 + 轮询取图。

    提交：POST {base_url}/v1/{model}，header x-key，body {prompt, width, height, aspect_ratio, ...}
          -> {id}
    轮询：GET {base_url}/v1/get_result?id= 直到 status=="Ready" -> result.sample 为图片 url。
    reference_images 不被消费（BFL 文生图端点无 i2i）。
    """

    POLL_INTERVAL = 1.5  # 秒，可用环境变量 FLUX_POLL_INTERVAL 覆盖（供测试）
    _READY = "Ready"

    def __init__(self, provider, timeout_seconds=120, protocol=None, model=None):
        self.provider = provider
        self.base_url = (getattr(provider, "base_url", "") or "").rstrip("/") or "https://api.bfl.ai"
        self.api_key = get_api_key(provider)
        self.timeout = timeout_seconds
        self.protocol = protocol or "bfl_async"
        self.model = model

    def supports_reference(self):
        return False

    def _dims(self, aspect_ratio):
        # 常见比例 -> (width, height)；未识别则默认 1024x1024
        mapping = {
            "9:16": (768, 1344), "16:9": (1344, 768),
            "1:1": (1024, 1024), "3:4": (896, 1152), "4:3": (1152, 896),
            "9:21": (704, 1536), "21:9": (1536, 704),
        }
        return mapping.get(aspect_ratio, (1024, 1024))

    def _headers(self):
        return {"x-key": self.api_key, "Content-Type": "application/json"}

    def generate(self, prompt, reference_images=None, parameters=None):
        import os

        parameters = parameters or {}
        model = parameters.get("model", "flux-pro-1.1")
        aspect_ratio = parameters.get("aspect_ratio", "1:1")
        width, height = self._dims(aspect_ratio)
        body = {
            "prompt": prompt,
            "width": parameters.get("width", width),
            "height": parameters.get("height", height),
            "aspect_ratio": aspect_ratio,
            "output_format": parameters.get("output_format", "jpeg"),
        }
        if parameters.get("seed") is not None:
            body["seed"] = parameters["seed"]

        headers = self._headers()
        resp = safe_post(self.provider, f"{self.base_url}/v1/{model}",
                         headers=headers, json=body, timeout=self.timeout)
        resp.raise_for_status()
        task_id = resp.json().get("id")
        if not task_id:
            raise RuntimeError("Flux 提交未返回任务 id")

        interval = float(os.environ.get("FLUX_POLL_INTERVAL", self.POLL_INTERVAL))
        ceiling = max(60, self.timeout)
        deadline = time.time() + ceiling
        while True:
            if time.time() > deadline:
                raise TimeoutError(f"Flux 生成超时（>{ceiling}s）")
            poll = safe_request(self.provider, "GET", f"{self.base_url}/v1/get_result",
                                headers=headers, params={"id": task_id}, timeout=self.timeout)
            poll.raise_for_status()
            pdata = poll.json()
            status = pdata.get("status")
            if status == self._READY:
                url = (pdata.get("result") or {}).get("sample", "")
                return {"image_bytes": None, "url": url, "usage": {"image_count": 1}}
            if status == "Error":
                raise RuntimeError(f"Flux 生成失败: {pdata.get('details')}")
            time.sleep(interval)


# ─── TTS ──────────────────────────────────────────────────────────────────────

def _estimate_audio_duration(text, fallback_seconds=0):
    """估算语音时长（秒）：优先用调用方提供的值，否则按 ~4 字/秒估算。

    gateway._invoke 不传 duration_seconds，若不估算则 TTS 成本恒为 0。
    """
    if fallback_seconds:
        return float(fallback_seconds)
    if not text:
        return 0.0
    return max(1.0, len(text) / 4.0)


def _pcm_to_wav(audio: bytes, model=None) -> bytes:
    """裸 PCM → WAV（RIFF 已是容器时原样返回）。

    默认 24kHz / 单声道 / 16-bit little-endian；可由
    ``capabilities.parameters.pcm = {sample_rate, channels, sample_width}`` 覆盖。
    """
    if not audio or audio[:4] == b"RIFF":
        return audio
    import io
    import wave

    pcm_config = {}
    capabilities = getattr(model, "capabilities", None) or {}
    if isinstance(capabilities, dict):
        parameters = capabilities.get("parameters") or {}
        if isinstance(parameters, dict) and isinstance(parameters.get("pcm"), dict):
            pcm_config = parameters["pcm"]
    sample_rate = int(pcm_config.get("sample_rate", 24000) or 24000)
    channels = int(pcm_config.get("channels", 1) or 1)
    sample_width = int(pcm_config.get("sample_width", 2) or 2)
    buffer = io.BytesIO()
    with wave.open(buffer, "wb") as wav:
        wav.setnchannels(channels)
        wav.setsampwidth(sample_width)
        wav.setframerate(sample_rate)
        wav.writeframes(audio)
    return buffer.getvalue()


class TTSAdapter(ABC):
    """统一 TTS 接口。"""

    @abstractmethod
    def synthesize(self, text, voice_id, parameters=None):
        """返回 {audio_bytes, duration_seconds, usage: {audio_seconds}}。"""

    def list_voices(self):
        return []


class CosyVoiceTTSAdapter(TTSAdapter):
    """阿里 CosyVoice（或自建 CosyVoice）API。"""

    def __init__(self, provider, timeout_seconds=120, protocol=None, model=None):
        self.provider = provider
        self.base_url = (getattr(provider, "base_url", "") or "").rstrip("/")
        self.api_key = get_api_key(provider)
        self.timeout = timeout_seconds
        self.protocol = protocol or "cosyvoice_http"
        self.model = model

    def synthesize(self, text, voice_id, parameters=None):
        parameters = parameters or {}
        payload = {"model": "cosyvoice-v2", "voice": voice_id, "text": text, "format": "mp3"}
        headers = {"Authorization": f"Bearer {self.api_key}", "Content-Type": "application/json"}
        resp = safe_post(self.provider, f"{self.base_url}/v1/tts", headers=headers, json=payload, timeout=self.timeout)
        resp.raise_for_status()
        audio = resp.content
        duration = _estimate_audio_duration(text, parameters.get("duration_seconds", 0))
        return {"audio_bytes": audio, "duration_seconds": duration, "usage": {"audio_seconds": duration}}


class AzureTTSAdapter(TTSAdapter):
    """Azure Speech TTS。"""

    def __init__(self, provider, timeout_seconds=120, protocol=None, model=None):
        self.provider = provider
        self.base_url = (getattr(provider, "base_url", "") or "").rstrip("/")
        self.api_key = get_api_key(provider)
        self.timeout = timeout_seconds
        self.protocol = protocol or "azure_speech"
        self.model = model

    def synthesize(self, text, voice_id, parameters=None):
        headers = {
            "Ocp-Apim-Subscription-Key": self.api_key,
            "Content-Type": "application/ssml+xml",
            "X-Microsoft-OutputFormat": "audio-24khz-48kbitrate-mono-mp3",
        }
        # 文本与属性值均做 XML 转义，防止 & < > ' " 破坏 SSML 或注入标签
        ssml = (
            "<speak version='1.0' xmlns='http://www.w3.org/2001/10/synthesis' xml:lang='zh-CN'>"
            f"<voice name={quoteattr(voice_id or '')}>{xml_escape(text or '')}</voice></speak>"
        )
        resp = safe_post(self.provider, f"{self.base_url}/cognitiveservices/v1", headers=headers, content=ssml.encode(), timeout=self.timeout)
        resp.raise_for_status()
        duration = _estimate_audio_duration(text, (parameters or {}).get("duration_seconds", 0))
        return {"audio_bytes": resp.content, "duration_seconds": duration, "usage": {"audio_seconds": duration}}


class EdgeTTSAdapter(TTSAdapter):
    """微软 Edge 在线朗读（edge-tts）：免 API Key，但需要访问外网。

    AIProvider 配置：adapter_type=edge_tts，base_url 为必填 URL 字段但不会被使用
    （可填 https://speech.platform.bing.com），api_key 可为空。
    需要代理时设置环境变量 EDGE_TTS_PROXY（如 http://127.0.0.1:7890）。
    voice_id 为空时用默认中文音色；parameters 支持 rate / volume / pitch（如 "+10%"、"+0Hz"）。
    """

    DEFAULT_VOICE = "zh-CN-XiaoxiaoNeural"
    _TICKS_PER_SECOND = 10_000_000  # edge-tts offset/duration 单位为 100ns

    def __init__(self, provider, timeout_seconds=60, protocol=None, model=None):
        import os
        self.proxy = os.environ.get("EDGE_TTS_PROXY", "").strip() or None
        self.timeout = int(timeout_seconds)
        self.protocol = protocol or "edge_speech"
        self.model = model

    def synthesize(self, text, voice_id, parameters=None):
        parameters = parameters or {}
        if not (text or "").strip():
            raise ValueError("TTS 文本为空")
        audio, end_ticks = self._run_in_thread(
            text, voice_id or self.DEFAULT_VOICE, parameters
        )
        if not audio:
            raise RuntimeError("edge-tts 未返回音频数据")
        duration = end_ticks / self._TICKS_PER_SECOND if end_ticks else 0.0
        if duration <= 0:
            duration = _estimate_audio_duration(text, parameters.get("duration_seconds", 0))
        duration = round(duration, 3)
        return {"audio_bytes": audio, "duration_seconds": duration, "usage": {"audio_seconds": duration}}

    def _run_in_thread(self, text, voice, parameters):
        # 独立线程 + asyncio.run：调用方已有事件循环时也安全；
        # 异常经 future.result() 原样抛出（edge-tts 自带 stream_sync 出错会永久阻塞）
        import concurrent.futures

        with concurrent.futures.ThreadPoolExecutor(max_workers=1) as pool:
            future = pool.submit(asyncio.run, self._collect(text, voice, parameters))
            return future.result(timeout=self.timeout + 30)

    async def _collect(self, text, voice, parameters):
        import edge_tts

        communicate = edge_tts.Communicate(
            text, voice,
            rate=parameters.get("rate", "+0%"),
            volume=parameters.get("volume", "+0%"),
            pitch=parameters.get("pitch", "+0Hz"),
            proxy=self.proxy,
            receive_timeout=self.timeout,
        )
        chunks, end_ticks = [], 0
        async for chunk in communicate.stream():
            if chunk["type"] == "audio":
                chunks.append(chunk["data"])
            elif chunk["type"] in ("WordBoundary", "SentenceBoundary"):
                end_ticks = max(end_ticks, chunk["offset"] + chunk["duration"])
        return b"".join(chunks), end_ticks


class OpenAICompatTTSAdapter(TTSAdapter):
    """兼容 OpenAI 语音格式的 TTS（OpenAI tts-1、火山豆包经 Ark、SiliconFlow 及任意
    自定义 OpenAI 兼容端点）。

    请求：POST {base_url}/audio/speech，Bearer，body {model, input, voice, speed, response_format}。
    响应：原始音频字节（resp.content），非 JSON。
    """

    DEFAULT_VOICE = "alloy"

    def __init__(self, provider, timeout_seconds=120, protocol=None, model=None):
        self.provider = provider
        self.base_url = (getattr(provider, "base_url", "") or "").rstrip("/")
        self.api_key = get_api_key(provider)
        self.timeout = timeout_seconds
        self.protocol = protocol or resolve_model_protocol(provider, model) or "openai_compat"
        self.model = model

    def _endpoint(self):
        if self.protocol in ("openai_compat", "custom_openai"):
            path = custom_openai_path(getattr(self.provider, "protocol_config", None),
                                      "audio_path")
            return join_api_url(self.base_url, "openai_compat", path)
        return join_api_url(self.base_url, "openai_compat", "/audio/speech")

    def _strict_fields(self, parameters):
        negotiation = parameters.get("_negotiation") or {}
        if not negotiation.get("strict"):
            return None
        contract = {}
        capabilities = getattr(self.model, "capabilities", None) or {}
        if isinstance(capabilities, dict):
            contract = capabilities.get("parameters") or {}
        fields = contract.get("fields") if isinstance(contract.get("fields"), dict) else {}
        return fields

    def synthesize(self, text, voice_id, parameters=None):
        parameters = parameters or {}
        fields = self._strict_fields(parameters)
        payload = {
            "model": parameters.get("model", "tts-1"),
            "input": text,
            "voice": voice_id or self.DEFAULT_VOICE,
        }
        if fields is None:
            # 无契约/非严格：保持既有默认行为（向后兼容）。
            payload["response_format"] = parameters.get("response_format", "mp3")
            payload["speed"] = parameters.get("speed", 1)
        else:
            # 严格模式：只发送契约声明且实际存在的参数，不补适配器默认值。
            for canonical, wire in (("response_format", "response_format"),
                                    ("speed", "speed"),
                                    ("instructions", "instructions"),
                                    ("language", "language")):
                if canonical in fields and parameters.get(canonical) is not None:
                    payload[wire] = parameters[canonical]
        headers = {"Authorization": f"Bearer {self.api_key}", "Content-Type": "application/json"}
        resp = safe_post(self.provider, self._endpoint(), headers=headers, json=payload, timeout=self.timeout)
        resp.raise_for_status()
        audio = resp.content
        if payload.get("response_format") == "pcm":
            audio = _pcm_to_wav(audio, self.model)
        duration = _estimate_audio_duration(text, parameters.get("duration_seconds", 0))
        return {"audio_bytes": audio, "duration_seconds": duration, "usage": {"audio_seconds": duration}}


class MiniMaxTTSAdapter(TTSAdapter):
    """MiniMax 海螺 TTS（原生 t2a_v2）。Bearer + GroupId。

    请求：POST {base_url}/v1/t2a_v2?GroupId={gid}，body 含 voice_setting / audio_setting。
    响应：JSON，data.audio 为 hex 编码音频（注意非 base64）；extra_info.audio_duration 为毫秒。
    GroupId 取自 base_url 的 query（如 https://api.minimax.chat?GroupId=xxx）或 parameters["group_id"]。
    """

    DEFAULT_VOICE = "male-qn-qingse"

    def __init__(self, provider, timeout_seconds=120, protocol=None, model=None):
        self.provider = provider
        self.base_url = (getattr(provider, "base_url", "") or "").rstrip("/")
        self.api_key = get_api_key(provider)
        self.timeout = timeout_seconds
        self.protocol = protocol or "minimax_t2a"
        self.model = model

    def _group_id(self, parameters):
        gid = (parameters or {}).get("group_id")
        if gid:
            return gid
        parsed = urlparse(self.base_url)
        qs = parse_qs(parsed.query)
        return (qs.get("GroupId") or [None])[0]

    def _url(self, path, group_id):
        """base_url 可能形如 https://api.minimax.chat?GroupId=xxx：取 scheme+host 拼路径，
        保留其原有 query（合并 GroupId）。"""
        parsed = urlparse(self.base_url)
        root = f"{parsed.scheme}://{parsed.netloc}"
        return httpx.URL(f"{root}{path}", params={"GroupId": group_id})

    def synthesize(self, text, voice_id, parameters=None):
        parameters = parameters or {}
        group_id = self._group_id(parameters)
        if not group_id:
            raise ValueError("MiniMax TTS 需要 GroupId：在 base_url 加 ?GroupId=xxx 或传 parameters['group_id']")
        voice_setting = {
            "voice_id": voice_id or self.DEFAULT_VOICE,
            "speed": parameters.get("speed", 1.0),
            "vol": parameters.get("vol", 1.0),
            "pitch": parameters.get("pitch", 0),
        }
        payload = {
            "model": parameters.get("model", "speech-01-hd"),
            "text": text,
            "stream": False,
            "voice_setting": voice_setting,
            "audio_setting": {
                "sample_rate": parameters.get("sample_rate", 32000),
                "bitrate": parameters.get("bitrate", 128000),
                "format": parameters.get("format", "mp3"),
                "channel": 1,
            },
        }
        headers = {"Authorization": f"Bearer {self.api_key}", "Content-Type": "application/json"}
        resp = safe_post(self.provider, self._url("/v1/t2a_v2", group_id), headers=headers, json=payload, timeout=self.timeout)
        resp.raise_for_status()
        data = resp.json()
        base_resp = data.get("base_resp") or {}
        if base_resp.get("status_code", 0) != 0:
            raise RuntimeError(f"MiniMax TTS 失败: {base_resp.get('status_msg')}")
        inner = data.get("data") or {}
        audio_hex = inner.get("audio", "")
        audio = bytes.fromhex(audio_hex) if audio_hex else b""
        extra = inner.get("extra_info") or {}
        duration_ms = extra.get("audio_duration")
        if duration_ms:
            duration = round(float(duration_ms) / 1000.0, 3)
        else:
            duration = _estimate_audio_duration(text, parameters.get("duration_seconds", 0))
        return {"audio_bytes": audio, "duration_seconds": duration, "usage": {"audio_seconds": duration}}


# ─── Video ────────────────────────────────────────────────────────────────────

# 视频生成普遍耗时 1–5 分钟，远超 AIProvider.timeout_seconds（默认 60，仅作单次 HTTP 超时）。
# 因此轮询总上限用固定值，不用 timeout_seconds。
VIDEO_POLL_INTERVAL = 5          # 秒
VIDEO_POLL_CEILING = 300         # 秒


class VideoAdapter(ABC):
    """统一图生视频接口。

    云端视频生成是异步的（提交任务 -> 轮询状态 -> 取结果），但业务侧
    （gateway._invoke / creation._video_segment）期望同步拿到 {url, duration_seconds}。
    因此 image_to_video 在内部完成 提交 -> 轮询 -> 取 url 并阻塞返回；
    check_status / retrieve_result 是它组合的原语。

    wait=False 时只提交并立即返回（url 置空 + task_id 标记），供管理端连通性测试
    廉价验证提交、不挂起。
    """

    @abstractmethod
    def image_to_video(self, image_url, parameters=None, *, wait=True):
        """提交并（默认）阻塞轮询到完成，返回 {url, duration_seconds, task_id?}。"""

    @abstractmethod
    def _submit(self, image_url, parameters):
        """提交任务，返回 task_id。"""

    @abstractmethod
    def _poll_once(self, task_id):
        """查询一次状态，返回 {status, url?, duration_seconds?, progress?}。
        status ∈ pending/processing/completed/failed。"""


def _poll_video(adapter, task_id, wait, *, interval=VIDEO_POLL_INTERVAL, ceiling=VIDEO_POLL_CEILING):
    """共享轮询循环。wait=False 时立即返回未完成标记；否则轮询到 completed/failed/超时。"""
    if not wait:
        return {"url": "", "duration_seconds": 0, "task_id": task_id, "pending": True}
    import os

    interval = float(os.environ.get("VIDEO_POLL_INTERVAL", interval))
    deadline = time.time() + ceiling
    while True:
        if time.time() > deadline:
            raise TimeoutError(f"视频生成超时（>{ceiling}s），task_id={task_id}")
        state = adapter._poll_once(task_id)
        status = state.get("status")
        if status == "completed":
            return {"url": state.get("url", ""), "duration_seconds": state.get("duration_seconds", 0),
                    "task_id": task_id}
        if status == "failed":
            raise RuntimeError(f"视频生成失败，task_id={task_id}: {state.get('error', 'unknown')}")
        time.sleep(interval)


class KlingVideoAdapter(VideoAdapter):
    """可灵 Kling（api.klingai.com）。JWT 鉴权。

    api_key_encrypted 约定存 `access_key:secret_key`（冒号分隔），用 HS256 签 JWT，
    Authorization: Bearer <jwt>。缺失冒号时抛 ValueError。
    """

    _STATUS_MAP: ClassVar[dict[str, str]] = {"succeed": "completed", "failed": "failed"}

    def __init__(self, provider, timeout_seconds=60, protocol=None, model=None):
        self.provider = provider
        self.base_url = (getattr(provider, "base_url", "") or "").rstrip("/") or "https://api.klingai.com"
        self.api_key = get_api_key(provider)
        self.timeout = timeout_seconds
        self.protocol = protocol or "kling_async"
        self.model = model

    def _token(self):
        if ":" not in self.api_key:
            raise ValueError("可灵 api_key 必须为 'access_key:secret_key'（冒号分隔）")
        import jwt

        ak, sk = self.api_key.split(":", 1)
        now = int(time.time())
        headers = {"alg": "HS256", "typ": "JWT"}
        payload = {"iss": ak, "exp": now + 1800, "nbf": now - 5}
        return jwt.encode(payload, sk, algorithm="HS256", headers=headers)

    def _headers(self):
        return {"Authorization": f"Bearer {self._token()}", "Content-Type": "application/json"}

    def image_to_video(self, image_url, parameters=None, *, wait=True):
        parameters = parameters or {}
        body = {
            "model_name": parameters.get("model", "kling-v1"),
            "image": image_url,
            "prompt": parameters.get("prompt", ""),
            "duration": str(parameters.get("duration", "5")),
            "aspect_ratio": parameters.get("aspect_ratio", "9:16"),
            "mode": parameters.get("mode", "std"),
        }
        if parameters.get("cfg_scale") is not None:
            body["cfg_scale"] = parameters["cfg_scale"]
        resp = safe_post(self.provider, f"{self.base_url}/v1/videos/image2video",
                         headers=self._headers(), json=body, timeout=self.timeout)
        resp.raise_for_status()
        task_id = (resp.json().get("data") or {}).get("task_id")
        if not task_id:
            raise RuntimeError("可灵提交未返回 task_id")
        return _poll_video(self, task_id, wait)

    def _submit(self, image_url, parameters):
        raise NotImplementedError  # 由 image_to_video 内联实现

    def _poll_once(self, task_id):
        resp = safe_request(self.provider, "GET",
                            f"{self.base_url}/v1/videos/image2video/{task_id}",
                            headers=self._headers(), timeout=self.timeout)
        resp.raise_for_status()
        data = resp.json().get("data") or {}
        raw = data.get("task_status", "")
        status = self._STATUS_MAP.get(raw, "processing")
        videos = ((data.get("task_result") or {}).get("videos") or [{}])
        first = videos[0] if videos else {}
        return {"status": status, "url": first.get("url", ""),
                "duration_seconds": first.get("duration", 0), "error": raw}


class HailuoVideoAdapter(VideoAdapter):
    """海螺（MiniMax）视频。Bearer + GroupId。

    GroupId 取自 base_url 的 query（如 https://api.minimax.chat?GroupId=xxx）或
    parameters["group_id"]。
    """

    _STATUS_MAP: ClassVar[dict[str, str]] = {"Success": "completed", "Fail": "failed"}

    def __init__(self, provider, timeout_seconds=60, protocol=None, model=None):
        self.provider = provider
        self.base_url = (getattr(provider, "base_url", "") or "").rstrip("/") or "https://api.minimax.chat"
        self.api_key = get_api_key(provider)
        self.timeout = timeout_seconds
        self.protocol = protocol or "hailuo_async"
        self.model = model

    def _group_id(self, parameters):
        gid = (parameters or {}).get("group_id")
        if gid:
            return gid
        parsed = urlparse(self.base_url)
        qs = parse_qs(parsed.query)
        return (qs.get("GroupId") or [None])[0]

    def _url(self, path, group_id, **extra_params):
        """base_url 可能形如 https://api.minimax.chat?GroupId=xxx：取 scheme+host 拼路径，
        保留其原有 query（合并 GroupId 及额外参数）。"""
        parsed = urlparse(self.base_url)
        root = f"{parsed.scheme}://{parsed.netloc}"
        params = {"GroupId": group_id, **extra_params}
        return httpx.URL(f"{root}{path}", params=params)

    def _headers(self):
        return {"Authorization": f"Bearer {self.api_key}", "Content-Type": "application/json"}

    def image_to_video(self, image_url, parameters=None, *, wait=True):
        parameters = parameters or {}
        group_id = self._group_id(parameters)
        if not group_id:
            raise ValueError("海螺视频需要 GroupId：在 base_url 加 ?GroupId=xxx 或传 parameters['group_id']")
        body = {
            "model": parameters.get("model", "T2V-01"),
            "prompt": parameters.get("prompt", ""),
            "first_frame_image": image_url,
            "duration": parameters.get("duration", 6),
            "prompt_optimizer": True,
        }
        resp = safe_post(self.provider, self._url("/v1/video_generation", group_id),
                         headers=self._headers(), json=body, timeout=self.timeout)
        resp.raise_for_status()
        task_id = resp.json().get("task_id")
        if not task_id:
            raise RuntimeError("海螺提交未返回 task_id")
        return _poll_video(self, task_id, wait)

    def _submit(self, image_url, parameters):
        raise NotImplementedError  # 由 image_to_video 内联实现

    def _poll_once(self, task_id):
        group_id = self._group_id({})
        resp = safe_request(self.provider, "GET",
                            self._url("/v1/query/video_generation", group_id, task_id=task_id),
                            headers=self._headers(), timeout=self.timeout)
        resp.raise_for_status()
        data = resp.json()
        raw = data.get("status", "")
        status = self._STATUS_MAP.get(raw, "processing")
        file_info = data.get("file") or {}
        return {"status": status, "url": file_info.get("download_url", ""),
                "duration_seconds": file_info.get("duration", 0), "error": raw}


class AgnesVideoAdapter(VideoAdapter):
    """Agnes 视频（JSON 创建；资源语义同 OpenAI Videos）。

    上游 `/videos` 仅接受 `application/json`：图生视频用 `mode="keyframe"` +
    `first_frame`（可带 `last_frame`），纯文生视频用 `mode="text"`；
    multipart / `input_reference` / `image_url` 等字段会被拒绝。轮询
    `GET /videos/{id}`（状态 queued/in_progress/completed/failed），完成后
    `GET /videos/{id}/content` 取 mp4 字节。`metadata.url` 仅诊断，不用于下载
    （避免绕过 SSRF 校验）。
    """

    _STATUS_MAP: ClassVar[dict[str, str]] = {
        "queued": "pending",
        "in_progress": "processing",
        "processing": "processing",
        "completed": "completed",
        "failed": "failed",
        "canceled": "failed",
        "cancelled": "failed",
        "expired": "failed",
    }
    _DEFAULT_PROMPT = "自然连贯的微运动，人物自然呼吸与眨眼，保持原有画面构图与角色风格"
    _MIN_SECONDS = 4
    _MAX_SECONDS = 12

    def __init__(self, provider, timeout_seconds=120, protocol=None, model=None):
        self.provider = provider
        self.base_url = (getattr(provider, "base_url", "") or "").rstrip("/")
        self.api_key = get_api_key(provider)
        self.timeout = timeout_seconds
        self.protocol = protocol or "agnes_video"
        self.model = model
        self._param_warnings = []

    def _videos_path(self):
        return "/videos"

    def _create_url(self):
        return join_api_url(self.base_url, self.protocol, self._videos_path())

    def _poll_url(self, task_id):
        return join_api_url(self.base_url, self.protocol,
                            f"{self._videos_path()}/{task_id}")

    def _content_url(self, task_id):
        return join_api_url(self.base_url, self.protocol,
                            f"{self._videos_path()}/{task_id}/content")

    def _headers(self):
        return {"Authorization": f"Bearer {self.api_key}",
                "Content-Type": "application/json"}

    @staticmethod
    def _task_id(payload):
        """取任务标识：优先 id，缺失回退 task_id；拒绝空值/路径分隔符。"""
        task_id = payload.get("id") or payload.get("task_id")
        if not isinstance(task_id, str) or not task_id.strip():
            raise RuntimeError("Agnes 视频提交未返回任务 id")
        task_id = task_id.strip()
        if "/" in task_id or "\\" in task_id:
            raise RuntimeError(f"Agnes 视频任务 id 非法: {task_id!r}")
        return task_id

    @staticmethod
    def _parse_seconds(value):
        """秒数字符串/数值 → float；缺失或非法返回 None。"""
        if value in (None, ""):
            return None
        try:
            seconds = float(value)
        except (TypeError, ValueError):
            return None
        return seconds if seconds > 0 else None

    def _validate_image_url(self, image_url):
        parsed = urlparse(image_url)
        if parsed.scheme not in ("http", "https") or not parsed.netloc:
            raise ValueError(
                "agnes_video 需要绝对 http(s) 图片 URL（本地路径/data URI 不支持）")

    def _duration_seconds(self, parameters):
        """duration → (seconds 字符串或 None, 警告或 None)。"""
        if "duration" not in parameters or parameters.get("duration") is None:
            return None, None
        requested = parameters.get("duration")
        if isinstance(requested, bool):
            return None, self._duration_warning(requested, None)
        try:
            value = float(requested)
        except (TypeError, ValueError):
            return None, self._duration_warning(requested, None)
        seconds = round(value)
        clamped = min(self._MAX_SECONDS, max(self._MIN_SECONDS, seconds))
        if clamped != value:
            return str(clamped), self._duration_warning(requested, clamped)
        return str(clamped), None

    def _duration_warning(self, requested, effective):
        return {"code": "param_invalid", "param": "duration",
                "requested": requested, "effective": effective,
                "model": getattr(self.model, "model_name", "")}

    def image_to_video(self, image_url, parameters=None, *, wait=True):
        parameters = parameters or {}
        if image_url:
            self._validate_image_url(image_url)
        self._param_warnings = []
        prompt = str(parameters.get("prompt") or "").strip() or self._DEFAULT_PROMPT
        body = {
            "model": parameters.get("model") or getattr(self.model, "model_name", ""),
            "prompt": prompt,
        }
        if image_url:
            body["mode"] = "keyframe"
            body["first_frame"] = image_url
            last_frame = parameters.get("last_frame_image")
            if last_frame:
                self._validate_image_url(last_frame)
                body["last_frame"] = last_frame
        else:
            body["mode"] = "text"
        seconds, warning = self._duration_seconds(parameters)
        if seconds:
            body["seconds"] = seconds
        if warning:
            self._param_warnings.append(warning)

        resp = safe_post(self.provider, self._create_url(), headers=self._headers(),
                         json=body, timeout=self.timeout)
        resp.raise_for_status()
        payload = resp.json()
        if not isinstance(payload, dict):
            raise TypeError("Agnes 视频提交响应格式非法")
        task_id = self._task_id(payload)
        return self._poll(task_id, wait, parameters,
                          create_seconds=payload.get("seconds"))

    def _poll(self, task_id, wait, parameters, *, create_seconds=None):
        if not wait:
            return {"url": "", "duration_seconds": 0, "task_id": task_id,
                    "pending": True, "_param_warnings": self._param_warnings}
        interval = float(os.environ.get("AGNES_VIDEO_POLL_INTERVAL", VIDEO_POLL_INTERVAL))
        ceiling = float(os.environ.get("AGNES_VIDEO_POLL_CEILING", VIDEO_POLL_CEILING))
        deadline = time.time() + ceiling
        while True:
            if time.time() > deadline:
                raise TimeoutError(f"Agnes 视频生成超时（>{ceiling}s），task_id={task_id}")
            poll = safe_request(self.provider, "GET", self._poll_url(task_id),
                                headers=self._headers(), timeout=self.timeout)
            poll.raise_for_status()
            state = poll.json()
            if not isinstance(state, dict):
                raise TypeError("Agnes 视频轮询响应格式非法")
            raw = str(state.get("status") or "")
            status = self._STATUS_MAP.get(raw, "processing")
            if status == "completed":
                content = safe_request(self.provider, "GET",
                                       self._content_url(task_id),
                                       headers=self._headers(), timeout=self.timeout)
                content.raise_for_status()
                duration = (self._parse_seconds(create_seconds)
                            or self._parse_seconds(state.get("seconds"))
                            or 0.0)
                return {"url": "", "video_bytes": content.content,
                        "duration_seconds": duration, "task_id": task_id,
                        "_param_warnings": self._param_warnings}
            if status == "failed":
                error = state.get("error") or state.get("message") or raw or "unknown"
                if isinstance(error, dict):
                    error = error.get("message") or str(error)
                raise RuntimeError(f"Agnes 视频生成失败，task_id={task_id}: {error}")
            time.sleep(interval)

    def _submit(self, image_url, parameters):
        raise NotImplementedError  # 由 image_to_video 内联实现

    def _poll_once(self, task_id):
        raise NotImplementedError  # 由 _poll 内联实现


class CogVideoXVideoAdapter(VideoAdapter):
    """智谱 CogVideoX（JSON 创建 + async-result 轮询 + 签名 URL 下载）。

    上游 `POST {base}/videos/generations`（JSON：model/prompt/image_url/
    size/duration）返回 `{id, request_id, task_status="PROCESSING"}`；轮询
    `GET {base}/async-result/{id}`（`PROCESSING`/`SUCCESS`/`FAIL`），成功后
    `video_result[0].url` 为签名 mp4 地址（即时下载，不带上游 Authorization
    头，避免把平台 Key 发给第三方存储域）。仅支持首帧：`image_url` 可为绝对
    http(s) URL 或 Base64（原样透传）；不支持尾帧，`last_frame_image` 记
    `param_unsupported` 警告并忽略。`duration` 仅支持 5/10 秒（≤5→5、>5→10），
    发生映射记 `param_invalid` 警告。`aspect_ratio` 命中已知比例时映射为
    `size`；缺失时不发送（上游按输入图/默认）。
    """

    _STATUS_MAP: ClassVar[dict[str, str]] = {
        "PROCESSING": "processing",
        "SUCCESS": "completed",
        "FAIL": "failed",
    }
    _DEFAULT_PROMPT = "自然连贯的微运动，人物自然呼吸与眨眼，保持原有画面构图与角色风格"
    _DURATION_STEPS: ClassVar[tuple[int, ...]] = (5, 10)
    _ASPECT_SIZE_MAP: ClassVar[dict[str, str]] = {
        "9:16": "1080x1920",
        "16:9": "1920x1080",
        "1:1": "1024x1024",
    }

    def __init__(self, provider, timeout_seconds=120, protocol=None, model=None):
        self.provider = provider
        self.base_url = (getattr(provider, "base_url", "") or "").rstrip("/")
        self.api_key = get_api_key(provider)
        self.timeout = timeout_seconds
        self.protocol = protocol or "cogvideox"
        self.model = model
        self._param_warnings = []

    def _create_url(self):
        return join_api_url(self.base_url, self.protocol, "/videos/generations")

    def _poll_url(self, task_id):
        return join_api_url(self.base_url, self.protocol, f"/async-result/{task_id}")

    def _headers(self):
        return {"Authorization": f"Bearer {self.api_key}",
                "Content-Type": "application/json"}

    def _warning(self, code, param, requested, effective):
        return {"code": code, "param": param, "requested": requested,
                "effective": effective,
                "model": getattr(self.model, "model_name", "")}

    @staticmethod
    def _task_id(payload):
        """取任务标识：优先 id，缺失回退 request_id；只接受 URL 安全字符。"""
        task_id = payload.get("id") or payload.get("request_id")
        if not isinstance(task_id, str) or not task_id.strip():
            raise RuntimeError("CogVideoX 视频提交未返回任务 id")
        task_id = task_id.strip()
        if task_id in (".", "..") or not re.fullmatch(r"[A-Za-z0-9._-]+", task_id):
            raise RuntimeError(f"CogVideoX 视频任务 id 非法: {task_id!r}")
        return task_id

    @staticmethod
    def _valid_image_input(value):
        """image_url 可为绝对 http(s) URL、data URI 或纯 Base64。"""
        if not isinstance(value, str) or not value.strip():
            return False
        text = value.strip()
        if text.startswith(("http://", "https://")):
            parsed = urlparse(text)
            return bool(parsed.netloc)
        if text.startswith("data:image/"):
            if ";base64," not in text:
                return False
            text = text.split(";base64,", 1)[1]
        elif len(text) <= 100:
            # 纯 Base64 下限：避免把短的本地路径误判为图片数据。
            return False
        try:
            base64.b64decode(text, validate=True)
        except (ValueError, TypeError):
            return False
        return True

    def _duration_seconds(self, parameters):
        """duration → (发送值或 None, 警告或 None)；上游仅接受 5/10 秒。"""
        if "duration" not in parameters or parameters.get("duration") is None:
            return None, None
        requested = parameters.get("duration")
        if isinstance(requested, bool):
            return None, self._warning("param_invalid", "duration", requested, None)
        try:
            value = float(requested)
        except (TypeError, ValueError):
            return None, self._warning("param_invalid", "duration", requested, None)
        seconds = self._DURATION_STEPS[-1]
        for step in self._DURATION_STEPS:
            if value <= step:
                seconds = step
                break
        if seconds != value:
            return seconds, self._warning("param_invalid", "duration", requested, seconds)
        return seconds, None

    def _size(self, parameters):
        aspect = parameters.get("aspect_ratio")
        if not aspect:
            return None
        return self._ASPECT_SIZE_MAP.get(str(aspect).strip())

    def image_to_video(self, image_url, parameters=None, *, wait=True):
        parameters = parameters or {}
        self._param_warnings = []
        prompt = str(parameters.get("prompt") or "").strip() or self._DEFAULT_PROMPT
        body = {
            "model": parameters.get("model") or getattr(self.model, "model_name", ""),
            "prompt": prompt,
        }
        if image_url:
            image = str(image_url).strip()
            if not self._valid_image_input(image):
                raise ValueError(
                    "cogvideox 需要绝对 http(s) 图片 URL 或 Base64 图片数据")
            body["image_url"] = image
        if parameters.get("last_frame_image"):
            # 上游不支持尾帧：忽略而不是伪装成支持，交给调用方降级/提示。
            self._param_warnings.append(
                self._warning("param_unsupported", "last_frame_image", True, None))
        seconds, warning = self._duration_seconds(parameters)
        if seconds:
            body["duration"] = seconds
        if warning:
            self._param_warnings.append(warning)
        size = self._size(parameters)
        if size:
            body["size"] = size

        resp = safe_post(self.provider, self._create_url(), headers=self._headers(),
                         json=body, timeout=self.timeout)
        resp.raise_for_status()
        payload = resp.json()
        if not isinstance(payload, dict):
            raise TypeError("CogVideoX 视频提交响应格式非法")
        task_id = self._task_id(payload)
        return self._poll(task_id, wait, effective_seconds=seconds)

    def _poll(self, task_id, wait, *, effective_seconds=None):
        if not wait:
            return {"url": "", "duration_seconds": 0, "task_id": task_id,
                    "pending": True, "_param_warnings": self._param_warnings}
        interval = float(os.environ.get("COGVIDEOX_POLL_INTERVAL", VIDEO_POLL_INTERVAL))
        ceiling = float(os.environ.get("COGVIDEOX_POLL_CEILING", VIDEO_POLL_CEILING))
        deadline = time.time() + ceiling
        while True:
            if time.time() > deadline:
                raise TimeoutError(f"CogVideoX 视频生成超时（>{ceiling}s），task_id={task_id}")
            poll = safe_request(self.provider, "GET", self._poll_url(task_id),
                                headers=self._headers(), timeout=self.timeout)
            poll.raise_for_status()
            state = poll.json()
            if not isinstance(state, dict):
                raise TypeError("CogVideoX 视频轮询响应格式非法")
            raw = str(state.get("task_status") or "").upper()
            status = self._STATUS_MAP.get(raw, "processing")
            if status == "completed":
                results = state.get("video_result")
                if isinstance(results, dict):
                    results = [results]
                if not isinstance(results, list):
                    results = []
                url = ""
                if results and isinstance(results[0], dict):
                    url = results[0].get("url") or ""
                if not url:
                    raise RuntimeError(
                        f"CogVideoX 视频结果缺少下载地址，task_id={task_id}")
                # 签名存储 URL 不带上游鉴权头，避免把平台 Key 发给第三方域。
                content = safe_request(self.provider, "GET", url, timeout=self.timeout)
                try:
                    content.raise_for_status()
                except httpx.HTTPStatusError as exc:
                    # 异常默认带完整签名 URL；换成不含 URL 的错误再抛。
                    raise RuntimeError(
                        "CogVideoX 视频下载失败（HTTP "
                        f"{exc.response.status_code}），task_id={task_id}") from None
                return {"url": "", "video_bytes": content.content,
                        "duration_seconds": float(effective_seconds or 0),
                        "task_id": task_id,
                        "_param_warnings": self._param_warnings}
            if status == "failed":
                error = state.get("error") or state.get("message") or raw or "unknown"
                if isinstance(error, dict):
                    code = error.get("code")
                    message = error.get("message") or str(error)
                    error = f"{code}: {message}" if code else message
                raise RuntimeError(f"CogVideoX 视频生成失败，task_id={task_id}: {error}")
            time.sleep(interval)

    def _submit(self, image_url, parameters):
        raise NotImplementedError  # 由 image_to_video 内联实现

    def _poll_once(self, task_id):
        raise NotImplementedError  # 由 _poll 内联实现


class OpenAIVideosAdapter(VideoAdapter):
    """OpenAI Videos 兼容协议（POST /videos multipart → 轮询 → 下载内容）。"""

    _ASPECT_SIZE_MAP: ClassVar[dict[str, str]] = {
        "9:16": "720x1280",
        "16:9": "1280x720",
        "4:7": "1024x1792",
        "7:4": "1792x1024",
    }
    _LEGAL_SECONDS: ClassVar[set[int]] = {4, 8, 12}

    def __init__(self, provider, timeout_seconds=120, protocol=None, model=None):
        self.provider = provider
        self.base_url = (getattr(provider, "base_url", "") or "").rstrip("/")
        self.api_key = get_api_key(provider)
        self.timeout = timeout_seconds
        self.protocol = protocol or "openai_compat"
        self.model = model
        self._param_warnings = []

    def _videos_path(self):
        if self.protocol in ("openai_compat", "custom_openai"):
            return custom_openai_path(getattr(self.provider, "protocol_config", None),
                                      "videos_path")
        return "/videos"

    def _create_url(self):
        return join_api_url(self.base_url, self.protocol, self._videos_path())

    def _poll_url(self, task_id):
        return join_api_url(self.base_url, self.protocol,
                            f"{self._videos_path()}/{task_id}")

    def _content_url(self, task_id):
        return join_api_url(self.base_url, self.protocol,
                            f"{self._videos_path()}/{task_id}/content")

    def _headers(self):
        return {"Authorization": f"Bearer {self.api_key}"}

    def _contract_fields(self):
        capabilities = getattr(self.model, "capabilities", None) or {}
        if not isinstance(capabilities, dict):
            return {}
        parameters = capabilities.get("parameters") or {}
        if not isinstance(parameters, dict):
            return {}
        fields = parameters.get("fields") or {}
        return fields if isinstance(fields, dict) else {}

    def _reference_file(self, url):
        """参考图 → (filename, bytes, content_type)；支持 http(s)/data URI/本地 MEDIA。"""
        if not url or not isinstance(url, str):
            return None
        if url.startswith("data:"):
            header, _, data = url.partition(",")
            media_type = header[5:].split(";")[0] or "image/png"
            try:
                raw = base64.b64decode(data)
            except Exception:  # noqa: BLE001
                return None
            return ("input_reference.png", raw, media_type)
        if url.startswith(("http://", "https://")):
            resp = safe_request(self.provider, "GET", url, timeout=self.timeout)
            resp.raise_for_status()
            content_type = resp.headers.get("content-type", "image/png").split(";")[0]
            return ("input_reference.png", resp.content, content_type or "image/png")
        # 本地 MEDIA 路径
        from pathlib import Path

        from django.conf import settings

        media_url = (settings.MEDIA_URL or "/media/").rstrip("/")
        rel = url[len(media_url):].lstrip("/") if url.startswith(media_url) else url.lstrip("/")
        path = Path(settings.MEDIA_ROOT) / rel
        if not path.is_file():
            return None
        content_type = "image/png" if path.suffix.lower() == ".png" else "image/jpeg"
        return (path.name, path.read_bytes(), content_type)

    def image_to_video(self, image_url, parameters=None, *, wait=True):
        parameters = parameters or {}
        fields = self._contract_fields()
        data = {
            "model": parameters.get("model", ""),
            "prompt": parameters.get("prompt", ""),
        }
        self._param_warnings = []
        duration = parameters.get("duration")
        if duration is not None:
            duration_field = fields.get("duration")
            if isinstance(duration_field, dict):
                allowed_values = duration_field.get("values") or list(self._LEGAL_SECONDS)
                try:
                    seconds = int(duration)
                except (TypeError, ValueError):
                    seconds = None
                allowed = {int(v) for v in allowed_values
                           if isinstance(v, (int, float)) and not isinstance(v, bool)}
                if seconds in allowed:
                    data["seconds"] = str(seconds)
                else:
                    self._param_warnings.append({
                        "code": "param_invalid", "param": "duration",
                        "requested": duration, "effective": None,
                        "model": getattr(self.model, "model_name", ""),
                    })
            else:
                self._param_warnings.append({
                    "code": "param_unsupported", "param": "duration",
                    "requested": duration, "effective": None,
                    "model": getattr(self.model, "model_name", ""),
                })
        aspect_ratio = parameters.get("aspect_ratio")
        size = None
        size_field = fields.get("size")
        if isinstance(size_field, dict):
            values = size_field.get("values") or []
            requested_size = parameters.get("size")
            if requested_size in values:
                size = requested_size
            elif size_field.get("default") in values:
                size = size_field["default"]
            elif values:
                size = values[0]
        elif aspect_ratio:
            size = self._ASPECT_SIZE_MAP.get(aspect_ratio)
            if size is None:
                self._param_warnings.append({
                    "code": "param_unsupported", "param": "aspect_ratio",
                    "requested": aspect_ratio, "effective": None,
                    "model": getattr(self.model, "model_name", ""),
                })
        if size:
            data["size"] = size

        reference_url = parameters.get("last_frame_image") or image_url
        files = None
        reference = self._reference_file(reference_url)
        if reference is not None:
            filename, content, content_type = reference
            files = {"input_reference": (filename, content, content_type)}

        resp = safe_post(self.provider, self._create_url(), headers=self._headers(),
                         data=data, files=files, timeout=self.timeout)
        resp.raise_for_status()
        payload = resp.json()
        task_id = payload.get("id") or payload.get("task_id")
        if not task_id:
            raise RuntimeError("OpenAI Videos 提交未返回任务 id")
        return self._poll_openai_video(task_id, wait, parameters)

    def _poll_openai_video(self, task_id, wait, parameters):
        if not wait:
            return {"url": "", "duration_seconds": 0, "task_id": task_id,
                    "pending": True, "_param_warnings": self._param_warnings}
        interval = float(os.environ.get("OPENAI_VIDEO_POLL_INTERVAL", VIDEO_POLL_INTERVAL))
        ceiling = float(os.environ.get("OPENAI_VIDEO_POLL_CEILING", VIDEO_POLL_CEILING))
        deadline = time.time() + ceiling
        while True:
            if time.time() > deadline:
                raise TimeoutError(f"OpenAI Videos 生成超时（>{ceiling}s），task_id={task_id}")
            poll = safe_request(self.provider, "GET", self._poll_url(task_id),
                                headers=self._headers(), timeout=self.timeout)
            poll.raise_for_status()
            state = poll.json()
            status = state.get("status")
            if status == "completed":
                content = safe_request(self.provider, "GET", self._content_url(task_id),
                                       headers=self._headers(), timeout=self.timeout)
                content.raise_for_status()
                duration = state.get("duration") or state.get("seconds") \
                    or parameters.get("duration") or 0
                return {
                    "url": "",
                    "video_bytes": content.content,
                    "duration_seconds": duration,
                    "task_id": task_id,
                    "_param_warnings": self._param_warnings,
                }
            if status == "failed":
                error = state.get("error") or {}
                message = error.get("message") if isinstance(error, dict) else str(error)
                raise RuntimeError(f"OpenAI Videos 生成失败，task_id={task_id}: {message}")
            time.sleep(interval)

    def _submit(self, image_url, parameters):
        raise NotImplementedError  # 由 image_to_video 内联实现

    def _poll_once(self, task_id):
        raise NotImplementedError  # 由 _poll_openai_video 内联实现


# ─── Factory ──────────────────────────────────────────────────────────────────

# 热门供应商 + 自定义第三方接入。
# LLM 供应商绝大多数是 OpenAI 兼容格式（base_url + api_key + model 即可接入），
# 因此统一映射到 OpenAICompatLLMAdapter，无需重复实现。
_ADAPTER_MAP = {
    # ── LLM：OpenAI 兼容（只需 base_url + api_key + model）──
    "openai": OpenAICompatLLMAdapter,        # OpenAI
    "deepseek": OpenAICompatLLMAdapter,      # 深度求索
    "qwen": OpenAICompatLLMAdapter,          # 阿里通义千问
    "sensenova": OpenAICompatLLMAdapter,     # 商汤日日新
    "zhipu": OpenAICompatLLMAdapter,         # 智谱 GLM
    "kimi": OpenAICompatLLMAdapter,          # 月之暗面 Kimi
    "moonshot": OpenAICompatLLMAdapter,      # Moonshot（同 Kimi）
    "wenxin": OpenAICompatLLMAdapter,        # 百度文心一言
    "doubao": OpenAICompatLLMAdapter,        # 字节火山豆包
    "hunyuan": OpenAICompatLLMAdapter,       # 腾讯混元
    "minimax": OpenAICompatLLMAdapter,       # MiniMax
    "gemini": OpenAICompatLLMAdapter,        # Google Gemini（OpenAI 兼容端点）
    "ollama": OpenAICompatLLMAdapter,        # 本地 Ollama（http://localhost:11434/v1）
    "siliconflow": OpenAICompatLLMAdapter,   # 硅基流动
    "openrouter": OpenAICompatLLMAdapter,    # OpenRouter 聚合
    "groq": OpenAICompatLLMAdapter,          # Groq
    # 自定义第三方：任意 OpenAI 兼容端点
    "custom_openai": OpenAICompatLLMAdapter,
    # ── LLM：专有协议 ──
    "claude": ClaudeLLMAdapter,              # Anthropic
    # ── IMAGE ── OpenAI 兼容（DALL·E / Seedream / 火山 Ark / 自定义）
    "dall_e": OpenAICompatImageAdapter,      # OpenAI DALL-E 3 / gpt-image-1
    "seedream": OpenAICompatImageAdapter,    # 即梦 Seedream（火山 Ark，OpenAI 兼容）
    "jimeng": OpenAICompatImageAdapter,      # 即梦（同 Seedream）
    "custom_openai_image": OpenAICompatImageAdapter,  # 自定义 OpenAI 兼容图像端点
    "sd_comfyui": SDImageAdapter,            # Stable Diffusion (ComfyUI，占位)
    "flux": FluxImageAdapter,                # BFL Flux（异步提交+轮询）
    # ── TTS ──
    "cosyvoice": CosyVoiceTTSAdapter,        # 阿里 CosyVoice
    "azure_tts": AzureTTSAdapter,            # Azure Speech
    "edge_tts": EdgeTTSAdapter,              # 微软 Edge 在线朗读（免 Key）
    "openai_tts": OpenAICompatTTSAdapter,    # OpenAI tts-1（OpenAI 兼容 /audio/speech）
    "volcengine_doubao": OpenAICompatTTSAdapter,  # 火山豆包（经 Ark /audio/speech）
    "minimax_tts": MiniMaxTTSAdapter,        # MiniMax 海螺（原生 t2a_v2）
    "custom_openai_tts": OpenAICompatTTSAdapter,  # 自定义 OpenAI 兼容语音端点
    # ── VIDEO ──
    "kling": KlingVideoAdapter,              # 可灵 Kling（JWT，异步轮询）
    "hailuo": HailuoVideoAdapter,            # 海螺 MiniMax（异步轮询）
}

# 热门供应商元数据（adapter_type -> 说明），供文档/管理界面展示。
SUPPORTED_ADAPTERS = {
    "openai": "OpenAI",
    "deepseek": "DeepSeek 深度求索",
    "qwen": "阿里通义千问",
    "sensenova": "商汤日日新",
    "zhipu": "智谱 GLM",
    "kimi": "月之暗面 Kimi",
    "moonshot": "Moonshot",
    "wenxin": "百度文心一言",
    "doubao": "字节火山豆包",
    "hunyuan": "腾讯混元",
    "minimax": "MiniMax",
    "gemini": "Google Gemini",
    "ollama": "本地 Ollama",
    "siliconflow": "硅基流动",
    "openrouter": "OpenRouter 聚合",
    "groq": "Groq",
    "custom_openai": "自定义第三方（OpenAI 兼容 LLM）",
    "claude": "Anthropic Claude",
    "dall_e": "OpenAI DALL-E 3 / gpt-image-1",
    "seedream": "即梦 Seedream（火山 Ark）",
    "jimeng": "即梦（火山 Ark）",
    "custom_openai_image": "自定义第三方（OpenAI 兼容图像）",
    "sd_comfyui": "Stable Diffusion (ComfyUI)",
    "flux": "BFL Flux",
    "cosyvoice": "阿里 CosyVoice",
    "azure_tts": "Azure Speech",
    "edge_tts": "微软 Edge TTS（免 Key，需外网）",
    "openai_tts": "OpenAI TTS",
    "volcengine_doubao": "火山豆包 TTS",
    "minimax_tts": "MiniMax 海螺 TTS",
    "custom_openai_tts": "自定义第三方（OpenAI 兼容语音）",
    "kling": "可灵 Kling",
    "hailuo": "海螺 MiniMax 视频",
}


# 协议注册表：五类协议家族实现（不按厂商、不按模态拆协议）。
# openai_compat 一个协议服务四类能力（按请求能力分派），其余为单协议实现。
PROTOCOL_ADAPTERS = {
    "openai_responses": OpenAIResponsesLLMAdapter,
    "anthropic_messages": ClaudeLLMAdapter,
    "gemini_generate": GeminiGenerateAdapter,
    "comfyui_workflow": SDImageAdapter,
    "bfl_async": FluxImageAdapter,
    "azure_speech": AzureTTSAdapter,
    "cosyvoice_http": CosyVoiceTTSAdapter,
    "edge_speech": EdgeTTSAdapter,
    "minimax_t2a": MiniMaxTTSAdapter,
    "kling_async": KlingVideoAdapter,
    "hailuo_async": HailuoVideoAdapter,
    "agnes_video": AgnesVideoAdapter,
    "cogvideox": CogVideoXVideoAdapter,
}

# openai_compat 按请求能力选择同一线格式的适配器实现。
_OPENAI_COMPAT_BY_CAPABILITY = {
    "LLM": OpenAICompatLLMAdapter,
    "IMAGE": OpenAICompatImageAdapter,
    "TTS": OpenAICompatTTSAdapter,
    "VIDEO": OpenAIVideosAdapter,
}

# 协议解析失败时按请求能力回退；与 protocols.RUNTIME_DEFAULT_BY_TYPE 同一来源。
_RUNTIME_DEFAULTS = RUNTIME_DEFAULT_BY_TYPE


def _requested_capability(provider, model, capability):
    """请求能力：显式 capability（CHAT 按 LLM）→ model.model_type → provider_type。"""
    if capability:
        value = str(capability).upper()
        if value in ("CHAT", "LLM"):
            return "LLM"
        if value in _RUNTIME_DEFAULTS:
            return value
    if model is not None and getattr(model, "model_type", None):
        return model.model_type
    return getattr(provider, "provider_type", "LLM")


def resolve_runtime_protocol(provider, model=None, capability=None):
    """解析运行期协议：model.api_protocol → provider.api_protocol → 旧别名 → 能力默认。

    旧名/厂商别名统一归一为五类协议实现键；显式配置了未知协议时抛
    AIGatewayError（不回退到任意协议）。
    """
    from .protocols import PROTOCOLS, normalize_protocol

    def _explicit(value, source):
        if value in (None, ""):
            return None
        # 非字符串视为未配置：测试 fake/MagicMock 的自动属性不参与协议解析
        # （真实字段为 CharField，落库值必为 str 或 None）。
        if not isinstance(value, str):
            return None
        value = value.strip()
        if not value:
            return None
        normalized = normalize_protocol(value)
        if normalized is None:
            raise AIGatewayError(
                f"unknown_protocol: {source} 配置了未知协议 {value}；"
                f"支持: {', '.join(sorted(PROTOCOLS))}"
            )
        return normalized

    protocol = None
    if model is not None:
        protocol = _explicit(getattr(model, "api_protocol", None), "model.api_protocol")
    if protocol is None:
        protocol = _explicit(getattr(provider, "api_protocol", None), "provider.api_protocol")
    if protocol is None:
        alias = (getattr(provider, "adapter_type", "") or "").strip().lower()
        protocol = normalize_protocol(alias)
    if protocol is None:
        protocol = _RUNTIME_DEFAULTS.get(_requested_capability(provider, model, capability),
                                         "openai_compat")
    return protocol


def build_adapter(provider, model=None, capability=None):
    """按协议构造适配器（协议优先，厂商别名只做兼容归一）。

    - 协议解析：model.api_protocol → provider.api_protocol → 旧 adapter_type
      别名 → 请求能力默认。
    - 协议必须支持请求能力（五类协议各自声明支持的能力集合），否则抛
      AIGatewayError（前缀 protocol_capability_mismatch）。
    - 旧调用方式 `build_adapter(provider)` 仍可用（按 provider_type 推断能力）。
    """
    from .protocols import protocol_matches_type

    requested = _requested_capability(provider, model, capability)
    protocol = resolve_runtime_protocol(provider, model=model, capability=requested)
    if not protocol_matches_type(protocol, requested):
        raise AIGatewayError(
            f"protocol_capability_mismatch: {protocol} 不支持 {requested} 能力；"
            "不发起调用"
        )
    if protocol == "openai_compat":
        cls = _OPENAI_COMPAT_BY_CAPABILITY.get(requested)
        if cls is None:
            raise AIGatewayError(
                f"protocol_capability_mismatch: openai_compat 无法服务 {requested} 能力")
    else:
        cls = PROTOCOL_ADAPTERS.get(protocol)
    if cls is None:
        raise AIGatewayError(
            f"unknown_protocol: {protocol} 没有适配器实现；"
            f"支持: {', '.join(sorted(PROTOCOL_ADAPTERS))}"
        )
    # 管理员显式配置的超时优先；仍为字段默认值时保留各适配器自己的默认（视频 180s 等）
    timeout = getattr(provider, "timeout_seconds", None)
    field_default = provider._meta.get_field("timeout_seconds").default if hasattr(provider, "_meta") else None
    kwargs = {"protocol": protocol, "model": model}
    if timeout and timeout != field_default:
        return cls(provider, timeout_seconds=timeout, **kwargs)
    return cls(provider, **kwargs)
