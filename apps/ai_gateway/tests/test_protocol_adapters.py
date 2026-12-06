"""协议优先适配器测试（P3）：注册表、分发、Responses/Gemini/Videos。"""
import json
import os
from unittest.mock import patch

import httpx
from django.test import SimpleTestCase

from apps.ai_gateway.adapters import (
    ClaudeLLMAdapter,
    GeminiGenerateAdapter,
    OpenAICompatImageAdapter,
    OpenAICompatLLMAdapter,
    OpenAICompatTTSAdapter,
    OpenAIResponsesLLMAdapter,
    OpenAIVideosAdapter,
    build_adapter,
    clean_gemini_schema,
)
from apps.ai_gateway.errors import AIGatewayError
from apps.ai_gateway.protocols import PROTOCOL_ALIASES, PROTOCOLS
from apps.ai_gateway.tests.test_adapter_real import (
    _ClientPatcher,
    _json_response,
    _Provider,
)


class _Model:
    def __init__(self, model_name="m", model_type="LLM", api_protocol=None,
                 capabilities=None):
        self.pk = 1
        self.model_name = model_name
        self.model_type = model_type
        self.api_protocol = api_protocol
        self.capabilities = capabilities or {}


class ProtocolRegistryTests(SimpleTestCase):
    def test_protocols_and_aliases(self):
        for protocol in (
            "openai_chat", "openai_responses", "anthropic_messages",
            "gemini_generate", "openai_images", "comfyui_workflow", "bfl_async",
            "openai_audio_speech", "azure_speech", "cosyvoice_http",
            "edge_speech", "minimax_t2a", "openai_videos", "kling_async",
            "hailuo_async", "custom_openai",
        ):
            self.assertIn(protocol, PROTOCOLS)
        self.assertEqual(PROTOCOL_ALIASES["gemini"], "openai_chat")
        self.assertEqual(PROTOCOL_ALIASES["claude"], "anthropic_messages")

    def test_same_openai_chat_serves_multiple_vendors(self):
        for adapter_type in ("openai", "deepseek", "qwen", "moonshot", "groq"):
            provider = _Provider("https://x.example/v1", adapter_type=adapter_type)
            provider.provider_type = "LLM"
            adapter = build_adapter(provider)
            self.assertIsInstance(adapter, OpenAICompatLLMAdapter, adapter_type)
            self.assertEqual(adapter.protocol, "openai_chat")

    def test_model_protocol_overrides_provider(self):
        provider = _Provider("https://x.example/v1", adapter_type="openai")
        provider.provider_type = "LLM"
        model = _Model("img-1", "IMAGE", api_protocol="openai_images")
        adapter = build_adapter(provider, model=model)
        self.assertIsInstance(adapter, OpenAICompatImageAdapter)
        self.assertEqual(adapter.protocol, "openai_images")

    def test_aggregator_mixed_modal_protocols(self):
        provider = _Provider("https://agg.example/v1", adapter_type="openai")
        provider.provider_type = "LLM"
        cases = [
            (_Model("llm", "LLM", "openai_chat"), OpenAICompatLLMAdapter),
            (_Model("img", "IMAGE", "openai_images"), OpenAICompatImageAdapter),
            (_Model("tts", "TTS", "openai_audio_speech"), OpenAICompatTTSAdapter),
            (_Model("vid", "VIDEO", "openai_videos"), OpenAIVideosAdapter),
        ]
        for model, cls in cases:
            self.assertIsInstance(build_adapter(provider, model=model), cls)

    def test_capability_mismatch_rejected(self):
        provider = _Provider("https://x.example/v1", adapter_type="openai")
        provider.provider_type = "LLM"
        with self.assertRaises(AIGatewayError) as ctx:
            build_adapter(provider, capability="TTS")
        self.assertIn("protocol_capability_mismatch", str(ctx.exception))

    def test_unknown_protocol_rejected(self):
        provider = _Provider("https://x.example/v1", adapter_type="openai")
        provider.provider_type = "LLM"
        provider.api_protocol = "not-a-protocol"
        with self.assertRaises(AIGatewayError) as ctx:
            build_adapter(provider)
        self.assertIn("unknown_protocol", str(ctx.exception))

    def test_custom_openai_path_override(self):
        provider = _Provider("https://x.example/v1", adapter_type="custom_openai")
        provider.provider_type = "LLM"
        provider.protocol_config = {"chat_path": "/v2/chat", "images_path": "/v2/images"}
        llm = _Model("m", "LLM", "custom_openai")
        adapter = build_adapter(provider, model=llm)
        self.assertEqual(adapter._endpoint(), "https://x.example/v1/v2/chat")
        img = _Model("i", "IMAGE", "custom_openai")
        image_adapter = build_adapter(provider, model=img)
        self.assertEqual(image_adapter._endpoint(), "https://x.example/v1/v2/images")


class OpenAIResponsesAdapterTests(SimpleTestCase):
    def _adapter(self, base_url="https://api.openai.com/v1", model=None):
        return OpenAIResponsesLLMAdapter(_Provider(base_url), model=model or _Model("gpt-4o"))

    def test_generate_and_params_mapping(self):
        seen = {}

        def handler(request):
            seen["path"] = request.url.path
            seen["auth"] = request.headers.get("Authorization")
            seen["body"] = json.loads(request.content)
            return _json_response({
                "output": [{"type": "message", "content": [
                    {"type": "output_text", "text": "hi there"}]}],
                "usage": {"input_tokens": 3, "output_tokens": 2},
            })

        with _ClientPatcher(handler):
            result = self._adapter().generate("hello", "sys", {
                "model": "gpt-4o", "max_tokens": 5, "temperature": 0.2})
        self.assertEqual(seen["path"], "/v1/responses")
        self.assertEqual(seen["auth"], "Bearer test-key")
        self.assertEqual(seen["body"]["input"], "hello")
        self.assertEqual(seen["body"]["instructions"], "sys")
        self.assertEqual(seen["body"]["max_output_tokens"], 5)
        self.assertEqual(result["text"], "hi there")
        self.assertEqual(result["usage"]["input_tokens"], 3)

    def test_chat_tools_roundtrip(self):
        seen = {}

        def handler(request):
            seen["body"] = json.loads(request.content)
            return _json_response({
                "output": [{"type": "function_call", "call_id": "call_1",
                            "name": "lookup", "arguments": "{\"q\": \"x\"}"}],
            })

        messages = [
            {"role": "user", "content": "weather?"},
            {"role": "assistant", "content": [
                {"type": "tool_use", "id": "call_0", "name": "lookup",
                 "input": {"q": "y"}},
            ]},
            {"role": "user", "content": [
                {"type": "tool_result", "tool_use_id": "call_0", "content": "ok"},
            ]},
        ]
        with _ClientPatcher(handler):
            result = self._adapter().chat(
                messages, "sys",
                [{"name": "lookup", "description": "d",
                  "input_schema": {"type": "object", "properties": {}}}],
                {"model": "gpt-4o", "max_tokens": 8})
        types = [item["type"] for item in seen["body"]["input"]]
        self.assertIn("function_call", types)
        self.assertIn("function_call_output", types)
        self.assertEqual(seen["body"]["tools"][0]["name"], "lookup")
        self.assertEqual(result["stop_reason"], "tool_use")
        self.assertEqual(result["content_blocks"][0]["input"], {"q": "x"})


class GeminiAdapterTests(SimpleTestCase):
    def _adapter(self, base_url="https://generativelanguage.googleapis.com",
                 model=None):
        return GeminiGenerateAdapter(_Provider(base_url), model=model or _Model("gemini-2.5-flash"))

    def test_generate_response_mapping(self):
        seen = {}

        def handler(request):
            seen["path"] = request.url.path
            seen["key"] = request.headers.get("x-goog-api-key")
            seen["body"] = json.loads(request.content)
            return _json_response({
                "candidates": [{"content": {"parts": [{"text": "hello"}]},
                                "finishReason": "STOP"}],
                "usageMetadata": {"promptTokenCount": 4, "candidatesTokenCount": 2},
            })

        with _ClientPatcher(handler):
            result = self._adapter().generate("hi", "sys", {"model": "gemini-2.5-flash"})
        self.assertEqual(seen["path"], "/v1beta/models/gemini-2.5-flash:generateContent")
        self.assertEqual(seen["key"], "test-key")
        self.assertEqual(seen["body"]["systemInstruction"]["parts"][0]["text"], "sys")
        self.assertEqual(result["text"], "hello")
        self.assertEqual(result["usage"]["input_tokens"], 4)

    def test_base_url_v1beta_dedup(self):
        seen = {}

        def handler(request):
            seen["path"] = request.url.path
            return _json_response({"candidates": [{"content": {"parts": [{"text": "x"}]}}]})

        with _ClientPatcher(handler):
            self._adapter("https://generativelanguage.googleapis.com/v1beta").generate(
                "hi", "", {"model": "gemini-2.5-flash"})
        self.assertEqual(seen["path"], "/v1beta/models/gemini-2.5-flash:generateContent")

    def test_tools_schema_sanitized(self):
        seen = {}

        def handler(request):
            seen["body"] = json.loads(request.content)
            return _json_response({"candidates": [{"content": {"parts": [{"text": "ok"}]}}]})

        schema = {
            "$schema": "http://json-schema.org/draft-07/schema#",
            "type": "object",
            "additionalProperties": False,
            "properties": {
                "query": {"type": "string", "anyOf": [{"type": "string"}]},
            },
        }
        with _ClientPatcher(handler):
            self._adapter().chat(
                [{"role": "user", "content": "hi"}], "",
                [{"name": "search", "description": "d", "input_schema": schema}],
                {"model": "gemini-2.5-flash"})
        params = seen["body"]["tools"][0]["functionDeclarations"][0]["parameters"]
        self.assertNotIn("$schema", params)
        self.assertNotIn("additionalProperties", params)
        self.assertNotIn("anyOf", params["properties"]["query"])
        self.assertEqual(params["properties"]["query"]["type"], "string")

    def test_invalid_model_name_raises_without_request(self):
        calls = []

        def handler(request):
            calls.append(request)
            return _json_response({})

        with _ClientPatcher(handler), self.assertRaises(AIGatewayError) as ctx:
            self._adapter().generate("hi", "", {"model": "../admin"})
        self.assertIn("invalid_model_name", str(ctx.exception))
        self.assertEqual(calls, [])

    def test_clean_gemini_schema_keeps_supported(self):
        cleaned = clean_gemini_schema({
            "type": "object",
            "properties": {"n": {"type": "integer", "minimum": 1}},
            "required": ["n"],
        })
        self.assertEqual(cleaned["properties"]["n"]["minimum"], 1)
        self.assertEqual(cleaned["required"], ["n"])


class OpenAIVideosAdapterTests(SimpleTestCase):
    def _adapter(self, capabilities=None, base_url="https://api.openai.com/v1"):
        model = _Model("sora-2", "VIDEO", "openai_videos", capabilities)
        return OpenAIVideosAdapter(_Provider(base_url), model=model)

    def test_submit_multipart_with_aspect_mapping(self):
        seen = {}

        def handler(request):
            seen["path"] = request.url.path
            seen["content_type"] = request.headers.get("content-type", "")
            seen["body"] = request.content
            return _json_response({"id": "vid-1"})

        with _ClientPatcher(handler):
            result = self._adapter().image_to_video(
                "data:image/png;base64,aGVsbG8=",
                {"model": "sora-2", "prompt": "p", "duration": 4,
                 "aspect_ratio": "9:16"},
                wait=False)
        self.assertEqual(seen["path"], "/v1/videos")
        self.assertIn("multipart/form-data", seen["content_type"])
        self.assertIn(b'name="size"', seen["body"])
        self.assertIn(b"720x1280", seen["body"])
        self.assertIn(b'name="input_reference"', seen["body"])
        self.assertTrue(result["pending"])
        self.assertEqual(result["task_id"], "vid-1")
        # 无契约时 duration 不下发，记 param_unsupported
        self.assertNotIn(b'name="seconds"', seen["body"])
        self.assertEqual(result["_param_warnings"][0]["code"], "param_unsupported")

    def test_contract_declared_duration_and_invalid_value(self):
        capabilities = {"parameters": {
            "schema_version": 1, "strict": True,
            "fields": {"duration": {"type": "enum", "values": [4, 8, 12]}},
        }}
        seen = {}

        def handler(request):
            seen["body"] = request.content
            return _json_response({"id": "vid-2"})

        with _ClientPatcher(handler):
            adapter = self._adapter(capabilities)
            result = adapter.image_to_video(
                "data:image/png;base64,aGVsbG8=",
                {"model": "sora-2", "prompt": "p", "duration": 4}, wait=False)
        self.assertIn(b'name="seconds"', seen["body"])
        self.assertIn(b"4", seen["body"])
        self.assertEqual(result["_param_warnings"], [])

        with _ClientPatcher(handler):
            adapter = self._adapter(capabilities)
            result = adapter.image_to_video(
                "data:image/png;base64,aGVsbG8=",
                {"model": "sora-2", "prompt": "p", "duration": 5}, wait=False)
        self.assertEqual(result["_param_warnings"][0]["code"], "param_invalid")
        self.assertNotIn(b'name="seconds"', seen["body"])

    def test_poll_failure_classified(self):
        def handler(request):
            if request.method == "POST":
                return _json_response({"id": "vid-3"})
            if request.url.path == "/v1/videos/vid-3":
                return _json_response({"status": "failed",
                                       "error": {"message": "boom"}})
            return _json_response({}, 404)

        with (
            patch.dict(os.environ, {"OPENAI_VIDEO_POLL_INTERVAL": "0",
                                    "OPENAI_VIDEO_POLL_CEILING": "5"}),
            _ClientPatcher(handler),
            self.assertRaises(RuntimeError) as ctx,
        ):
            self._adapter().image_to_video(
                "data:image/png;base64,aGVsbG8=",
                {"model": "sora-2", "prompt": "p"}, wait=True)
        self.assertIn("生成失败", str(ctx.exception))

    def test_poll_completed_downloads_bytes(self):
        def handler(request):
            if request.method == "POST":
                return _json_response({"id": "vid-4"})
            if request.url.path == "/v1/videos/vid-4":
                return _json_response({"status": "completed", "duration": 4})
            if request.url.path == "/v1/videos/vid-4/content":
                return httpx.Response(200, content=b"MP4DATA",
                                      request=request)
            return _json_response({}, 404)

        with (
            patch.dict(os.environ, {"OPENAI_VIDEO_POLL_INTERVAL": "0",
                                    "OPENAI_VIDEO_POLL_CEILING": "5"}),
            _ClientPatcher(handler),
        ):
            result = self._adapter().image_to_video(
                "data:image/png;base64,aGVsbG8=",
                {"model": "sora-2", "prompt": "p"}, wait=True)
        self.assertEqual(result["video_bytes"], b"MP4DATA")
        self.assertEqual(result["duration_seconds"], 4)


class ClaudeJoinUrlTests(SimpleTestCase):
    def test_claude_base_v1_dedup(self):

        adapter = ClaudeLLMAdapter(_Provider("https://api.anthropic.com/v1"),
                                   model=_Model("claude-3"))
        self.assertEqual(adapter._messages_url(), "https://api.anthropic.com/v1/messages")
