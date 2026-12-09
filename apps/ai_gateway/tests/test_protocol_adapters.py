"""协议优先适配器测试（P3）：注册表、分发、Responses/Gemini/Videos。"""
import base64
import json
import os
from unittest.mock import patch

import httpx
from django.test import SimpleTestCase

from apps.ai_gateway.adapters import (
    AgnesVideoAdapter,
    ClaudeLLMAdapter,
    CogVideoXVideoAdapter,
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
from apps.ai_gateway.protocols import (
    PROTOCOL_ALIASES,
    PROTOCOL_FAMILIES,
    PROTOCOLS,
    normalize_protocol,
    protocol_matches_type,
)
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
        # 五类协议：openai_compat / openai_responses / anthropic_messages /
        # gemini_generate / custom（厂商专有实现）。
        for protocol in (
            "openai_compat", "openai_responses", "anthropic_messages",
            "gemini_generate", "comfyui_workflow", "bfl_async",
            "azure_speech", "cosyvoice_http",
            "edge_speech", "minimax_t2a", "kling_async",
            "hailuo_async", "agnes_video", "cogvideox",
        ):
            self.assertIn(protocol, PROTOCOLS)
        # 旧按能力拆分的 OpenAI 协议名只作别名，不再进入注册表。
        for legacy in ("openai_chat", "openai_images", "openai_audio_speech",
                       "openai_videos", "custom_openai"):
            self.assertNotIn(legacy, PROTOCOLS)
            self.assertEqual(PROTOCOL_ALIASES[legacy], "openai_compat")
        self.assertEqual(PROTOCOL_ALIASES["gemini"], "openai_compat")
        self.assertEqual(PROTOCOL_ALIASES["claude"], "anthropic_messages")
        # custom 是家族分组键，不是旧别名；读侧不静默归一为 openai_compat。
        self.assertIsNone(normalize_protocol("custom"))
        # 五族分组键；custom 族下每个实现只声明一种能力。
        self.assertEqual(set(PROTOCOL_FAMILIES), {
            "openai_compat", "openai_responses", "anthropic_messages",
            "gemini_generate", "custom"})
        for key, info in PROTOCOLS.items():
            self.assertIn(info["family"], PROTOCOL_FAMILIES, key)
            if info["family"] == "custom":
                self.assertEqual(len(info["types"]), 1, key)
                for other in ("LLM", "IMAGE", "TTS", "VIDEO"):
                    self.assertEqual(
                        protocol_matches_type(key, other),
                        other in info["types"], (key, other))

    def test_provider_openai_compat_serves_mixed_models_without_model_protocol(self):
        # Scenario：provider 级 openai_compat + 模型 api_protocol 为空，
        # 四类能力各自分派到对应适配器，模型无需逐模型指定协议。
        provider = _Provider("https://agg.example/v1", adapter_type="")
        provider.provider_type = "LLM"
        provider.api_protocol = "openai_compat"
        cases = [
            ("LLM", OpenAICompatLLMAdapter),
            ("IMAGE", OpenAICompatImageAdapter),
            ("TTS", OpenAICompatTTSAdapter),
            ("VIDEO", OpenAIVideosAdapter),
        ]
        for model_type, cls in cases:
            model = _Model(f"m-{model_type.lower()}", model_type)  # api_protocol=None
            self.assertIsNone(model.api_protocol)
            self.assertIsInstance(build_adapter(provider, model=model), cls)

    def test_no_protocol_defaults_to_openai_compat_for_all_types(self):
        # Scenario：无显式协议、无 adapter_type 时，四类能力默认均 openai_compat。
        provider = _Provider("https://x.example/v1", adapter_type="")
        cases = [
            ("LLM", OpenAICompatLLMAdapter),
            ("IMAGE", OpenAICompatImageAdapter),
            ("TTS", OpenAICompatTTSAdapter),
            ("VIDEO", OpenAIVideosAdapter),
        ]
        for model_type, cls in cases:
            model = _Model(f"d-{model_type.lower()}", model_type)
            adapter = build_adapter(provider, model=model)
            self.assertIsInstance(adapter, cls, model_type)
            self.assertEqual(adapter.protocol, "openai_compat", model_type)

    def test_same_openai_chat_serves_multiple_vendors(self):
        for adapter_type in ("openai", "deepseek", "qwen", "moonshot", "groq"):
            provider = _Provider("https://x.example/v1", adapter_type=adapter_type)
            provider.provider_type = "LLM"
            adapter = build_adapter(provider)
            self.assertIsInstance(adapter, OpenAICompatLLMAdapter, adapter_type)
            self.assertEqual(adapter.protocol, "openai_compat")

    def test_model_protocol_overrides_provider(self):
        provider = _Provider("https://x.example/v1", adapter_type="openai")
        provider.provider_type = "LLM"
        model = _Model("img-1", "IMAGE", api_protocol="openai_images")
        adapter = build_adapter(provider, model=model)
        self.assertIsInstance(adapter, OpenAICompatImageAdapter)
        self.assertEqual(adapter.protocol, "openai_compat")

    def test_agnes_video_protocol_dispatches_custom_video_adapter(self):
        provider = _Provider("https://api.agnes-ai.cn/v1", adapter_type="")
        provider.provider_type = "VIDEO"
        model = _Model("agnes-video-2.5-flash", "VIDEO",
                       api_protocol="agnes_video")
        adapter = build_adapter(provider, model=model)
        self.assertIsInstance(adapter, AgnesVideoAdapter)
        self.assertEqual(adapter.protocol, "agnes_video")

    def test_cogvideox_protocol_dispatches_custom_video_adapter(self):
        provider = _Provider("https://open.bigmodel.cn/api/paas/v4",
                             adapter_type="")
        provider.provider_type = "VIDEO"
        model = _Model("cogvideox-flash", "VIDEO", api_protocol="cogvideox")
        adapter = build_adapter(provider, model=model)
        self.assertIsInstance(adapter, CogVideoXVideoAdapter)
        self.assertEqual(adapter.protocol, "cogvideox")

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
        # OpenAI 兼容协议服务全部四类能力；用仅支持 LLM 的协议构造 TTS 调用才不匹配。
        provider = _Provider("https://x.example/v1", adapter_type="claude")
        provider.provider_type = "LLM"
        with patch("apps.ai_gateway.adapters.safe_post") as safe_post:
            with self.assertRaises(AIGatewayError) as ctx:
                build_adapter(provider, capability="TTS")
            safe_post.assert_not_called()
        self.assertIn("protocol_capability_mismatch", str(ctx.exception))

    def test_custom_implementations_reject_other_capabilities(self):
        custom = [key for key, info in PROTOCOLS.items()
                  if info["family"] == "custom"]
        self.assertTrue(custom)
        with patch("apps.ai_gateway.adapters.safe_post") as safe_post:
            for key in custom:
                provider = _Provider("https://x.example/v1")
                provider.provider_type = "LLM"
                provider.api_protocol = key
                with self.assertRaises(AIGatewayError, msg=key) as ctx:
                    build_adapter(provider, capability="LLM")
                self.assertIn("protocol_capability_mismatch", str(ctx.exception), key)
            safe_post.assert_not_called()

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


class AgnesVideoAdapterTests(SimpleTestCase):
    def _adapter(self, base_url="https://api.agnes-ai.cn/v1"):
        model = _Model("agnes-video-2.5-flash", "VIDEO", "agnes_video")
        return AgnesVideoAdapter(_Provider(base_url), model=model)

    def test_submit_json_keyframe_whitelist(self):
        seen = {}

        def handler(request):
            seen["path"] = request.url.path
            seen["content_type"] = request.headers.get("content-type", "")
            seen["body"] = json.loads(request.content)
            return _json_response({"id": "task_1", "seconds": "5"})

        with _ClientPatcher(handler):
            result = self._adapter().image_to_video(
                "https://cdn.example/shot.png",
                {"model": "agnes-video-2.5-flash", "prompt": "p", "duration": 4},
                wait=False)
        body = seen["body"]
        self.assertEqual(seen["path"], "/v1/videos")
        self.assertIn("application/json", seen["content_type"])
        self.assertEqual(body["model"], "agnes-video-2.5-flash")
        self.assertEqual(body["prompt"], "p")
        self.assertEqual(body["mode"], "keyframe")
        self.assertEqual(body["first_frame"], "https://cdn.example/shot.png")
        self.assertEqual(body["seconds"], "4")
        self.assertFalse(
            {"input_reference", "image_url", "image_urls", "first_frame_image",
             "size", "quality"} & set(body))
        self.assertTrue(result["pending"])
        self.assertEqual(result["task_id"], "task_1")

    def test_text_mode_without_image(self):
        seen = {}

        def handler(request):
            seen["body"] = json.loads(request.content)
            return _json_response({"id": "task_2"})

        with _ClientPatcher(handler):
            self._adapter().image_to_video(
                "", {"prompt": "p"}, wait=False)
        self.assertEqual(seen["body"]["mode"], "text")
        self.assertNotIn("first_frame", seen["body"])
        self.assertNotIn("last_frame", seen["body"])

    def test_last_frame_mapping(self):
        seen = {}

        def handler(request):
            seen["body"] = json.loads(request.content)
            return _json_response({"id": "task_3"})

        with _ClientPatcher(handler):
            self._adapter().image_to_video(
                "https://cdn.example/shot.png",
                {"prompt": "p", "last_frame_image": "https://cdn.example/end.png"},
                wait=False)
        self.assertEqual(seen["body"]["mode"], "keyframe")
        self.assertEqual(seen["body"]["last_frame"], "https://cdn.example/end.png")

    def test_empty_prompt_default_and_duration_clamp(self):
        seen = []

        def handler(request):
            seen.append(json.loads(request.content))
            return _json_response({"id": f"task_{len(seen)}"})

        with _ClientPatcher(handler):
            adapter = self._adapter()
            result = adapter.image_to_video(
                "https://cdn.example/shot.png",
                {"prompt": "  ", "duration": 3}, wait=False)
            self.assertTrue(seen[-1]["prompt"])
            self.assertEqual(seen[-1]["seconds"], "4")
            warn = result["_param_warnings"][0]
            self.assertEqual((warn["code"], warn["param"], warn["effective"]),
                             ("param_invalid", "duration", 4))

            result = adapter.image_to_video(
                "https://cdn.example/shot.png",
                {"prompt": "p", "duration": 20}, wait=False)
            self.assertEqual(seen[-1]["seconds"], "12")
            self.assertEqual(result["_param_warnings"][0]["effective"], 12)

            for requested in (0, -5):
                result = adapter.image_to_video(
                    "https://cdn.example/shot.png",
                    {"prompt": "p", "duration": requested}, wait=False)
                self.assertEqual(seen[-1]["seconds"], "4")
                self.assertEqual(result["_param_warnings"][0]["effective"], 4)

    def test_duration_missing_or_non_numeric(self):
        seen = []

        def handler(request):
            seen.append(json.loads(request.content))
            return _json_response({"id": f"task_{len(seen)}"})

        with _ClientPatcher(handler):
            adapter = self._adapter()
            result = adapter.image_to_video(
                "https://cdn.example/shot.png", {"prompt": "p"}, wait=False)
            self.assertNotIn("seconds", seen[-1])
            self.assertEqual(result["_param_warnings"], [])

            result = adapter.image_to_video(
                "https://cdn.example/shot.png",
                {"prompt": "p", "duration": "abc"}, wait=False)
            self.assertNotIn("seconds", seen[-1])
            self.assertEqual(result["_param_warnings"][0]["code"], "param_invalid")
            self.assertIsNone(result["_param_warnings"][0]["effective"])

            result = adapter.image_to_video(
                "https://cdn.example/shot.png",
                {"prompt": "p", "duration": 5}, wait=False)
            self.assertEqual(seen[-1]["seconds"], "5")
            self.assertEqual(result["_param_warnings"], [])

    def test_invalid_image_url_rejected_before_upstream(self):
        with (
            patch("apps.ai_gateway.adapters.safe_post") as safe_post,
            self.assertRaises(ValueError),
        ):
            self._adapter().image_to_video(
                "/media/shot.png", {"prompt": "p"}, wait=False)
        safe_post.assert_not_called()

    def test_task_id_fallback_and_unsafe_id(self):
        paths = []

        def handler(request):
            paths.append(request.url.path)
            return _json_response({"task_id": "task_ok"})

        with _ClientPatcher(handler):
            result = self._adapter().image_to_video(
                "https://cdn.example/shot.png", {"prompt": "p"}, wait=False)
        self.assertEqual(result["task_id"], "task_ok")
        self.assertEqual(paths, ["/v1/videos"])

        paths.clear()

        def unsafe_handler(request):
            paths.append(request.url.path)
            return _json_response({"id": "../evil"})

        with _ClientPatcher(unsafe_handler), self.assertRaises(RuntimeError):
            self._adapter().image_to_video(
                "https://cdn.example/shot.png", {"prompt": "p"}, wait=False)
        self.assertEqual(paths, ["/v1/videos"])

    def test_poll_queued_in_progress_completed_downloads_bytes(self):
        states = iter([
            {"status": "queued"},
            {"status": "in_progress"},
            {"status": "completed", "seconds": "5"},
        ])
        paths = []

        def handler(request):
            paths.append(request.url.path)
            if request.method == "POST":
                return _json_response({"id": "task_4"})
            if request.url.path == "/v1/videos/task_4/content":
                return httpx.Response(200, content=b"MP4DATA", request=request)
            return _json_response(next(states))

        with (
            patch.dict(os.environ, {"AGNES_VIDEO_POLL_INTERVAL": "0",
                                    "AGNES_VIDEO_POLL_CEILING": "5"}),
            _ClientPatcher(handler),
        ):
            result = self._adapter().image_to_video(
                "https://cdn.example/shot.png", {"prompt": "p", "duration": 4})
        self.assertEqual(result["video_bytes"], b"MP4DATA")
        self.assertEqual(result["duration_seconds"], 5.0)
        self.assertEqual(result["task_id"], "task_4")
        self.assertEqual(result["url"], "")
        self.assertIn("/v1/videos/task_4/content", paths)

    def test_poll_failed_stops_before_content(self):
        paths = []

        def handler(request):
            paths.append(request.url.path)
            if request.method == "POST":
                return _json_response({"id": "task_5"})
            return _json_response({"status": "failed", "error": {"message": "boom"}})

        with (
            patch.dict(os.environ, {"AGNES_VIDEO_POLL_INTERVAL": "0",
                                    "AGNES_VIDEO_POLL_CEILING": "5"}),
            _ClientPatcher(handler),
            self.assertRaises(RuntimeError) as ctx,
        ):
            self._adapter().image_to_video(
                "https://cdn.example/shot.png", {"prompt": "p"})
        self.assertIn("生成失败", str(ctx.exception))
        self.assertNotIn("/v1/videos/task_5/content", paths)
        self.assertEqual(paths.count("/v1/videos"), 1)

    def test_poll_cancelled_expired_unknown(self):
        for raw_status in ("cancelled", "canceled", "expired"):
            def handler(request, raw=raw_status):
                if request.method == "POST":
                    return _json_response({"id": "task_6"})
                return _json_response({"status": raw})

            with (
                patch.dict(os.environ, {"AGNES_VIDEO_POLL_INTERVAL": "0",
                                        "AGNES_VIDEO_POLL_CEILING": "5"}),
                _ClientPatcher(handler),
                self.assertRaises(RuntimeError, msg=raw_status),
            ):
                self._adapter().image_to_video(
                    "https://cdn.example/shot.png", {"prompt": "p"})

        poll_count = {"n": 0}

        def unknown_then_ok(request):
            if request.method == "POST":
                return _json_response({"id": "task_7"})
            if request.url.path.endswith("/content"):
                return httpx.Response(200, content=b"MP4", request=request)
            poll_count["n"] += 1
            if poll_count["n"] == 1:
                return _json_response({"status": "mystery"})
            return _json_response({"status": "completed", "seconds": "5"})

        with (
            patch.dict(os.environ, {"AGNES_VIDEO_POLL_INTERVAL": "0",
                                    "AGNES_VIDEO_POLL_CEILING": "5"}),
            _ClientPatcher(unknown_then_ok),
        ):
            result = self._adapter().image_to_video(
                "https://cdn.example/shot.png", {"prompt": "p"})
        self.assertEqual(result["video_bytes"], b"MP4")
        self.assertEqual(poll_count["n"], 2)

    def test_missing_invalid_seconds_zero(self):
        def handler(request):
            if request.method == "POST":
                return _json_response({"id": "task_8"})
            if request.url.path.endswith("/content"):
                return httpx.Response(200, content=b"MP4", request=request)
            return _json_response({"status": "completed"})

        with (
            patch.dict(os.environ, {"AGNES_VIDEO_POLL_INTERVAL": "0",
                                    "AGNES_VIDEO_POLL_CEILING": "5"}),
            _ClientPatcher(handler),
        ):
            result = self._adapter().image_to_video(
                "https://cdn.example/shot.png", {"prompt": "p"})
        self.assertEqual(result["duration_seconds"], 0.0)

    def test_seconds_poll_fallback(self):
        def handler(request):
            if request.method == "POST":
                return _json_response({"id": "task_9"})
            if request.url.path.endswith("/content"):
                return httpx.Response(200, content=b"MP4", request=request)
            return _json_response({"status": "completed", "seconds": "8"})

        with (
            patch.dict(os.environ, {"AGNES_VIDEO_POLL_INTERVAL": "0",
                                    "AGNES_VIDEO_POLL_CEILING": "5"}),
            _ClientPatcher(handler),
        ):
            result = self._adapter().image_to_video(
                "https://cdn.example/shot.png", {"prompt": "p"})
        self.assertEqual(result["duration_seconds"], 8.0)

    def test_metadata_url_not_fetched(self):
        urls = []

        def handler(request):
            urls.append(str(request.url))
            if request.method == "POST":
                return _json_response({"id": "task_10"})
            if request.url.path.endswith("/content"):
                return httpx.Response(200, content=b"MP4", request=request)
            return _json_response({
                "status": "completed", "seconds": "5",
                "metadata": {"url": "https://evil.example/steal.mp4"},
            })

        with (
            patch.dict(os.environ, {"AGNES_VIDEO_POLL_INTERVAL": "0",
                                    "AGNES_VIDEO_POLL_CEILING": "5"}),
            _ClientPatcher(handler),
        ):
            result = self._adapter().image_to_video(
                "https://cdn.example/shot.png", {"prompt": "p"})
        self.assertEqual(result["video_bytes"], b"MP4")
        self.assertFalse(any("evil.example" in url for url in urls))

    def test_create_http_error_no_retry(self):
        paths = []

        def handler(request):
            paths.append(request.url.path)
            return _json_response({"error": "boom"}, 500)

        with _ClientPatcher(handler), self.assertRaises(httpx.HTTPStatusError):
            self._adapter().image_to_video(
                "https://cdn.example/shot.png", {"prompt": "p"})
        self.assertEqual(paths, ["/v1/videos"])

    def test_create_429_no_retry(self):
        paths = []

        def handler(request):
            paths.append(request.url.path)
            return _json_response({"error": "rate limited"}, 429)

        with _ClientPatcher(handler), self.assertRaises(httpx.HTTPStatusError):
            self._adapter().image_to_video(
                "https://cdn.example/shot.png", {"prompt": "p"})
        self.assertEqual(paths, ["/v1/videos"])

    def test_poll_429_no_resubmit(self):
        paths = []

        def handler(request):
            paths.append(request.url.path)
            if request.method == "POST":
                return _json_response({"id": "task_11"})
            return _json_response({"error": "rate limited"}, 429)

        with (
            patch.dict(os.environ, {"AGNES_VIDEO_POLL_INTERVAL": "0",
                                    "AGNES_VIDEO_POLL_CEILING": "5"}),
            _ClientPatcher(handler),
            self.assertRaises(httpx.HTTPStatusError),
        ):
            self._adapter().image_to_video(
                "https://cdn.example/shot.png", {"prompt": "p"})
        self.assertEqual(paths.count("/v1/videos"), 1)
        self.assertFalse(any(path.endswith("/content") for path in paths))

    def test_poll_timeout(self):
        paths = []

        def handler(request):
            paths.append(request.url.path)
            if request.method == "POST":
                return _json_response({"id": "task_12"})
            return _json_response({"status": "in_progress"})

        with (
            patch.dict(os.environ, {"AGNES_VIDEO_POLL_INTERVAL": "0",
                                    "AGNES_VIDEO_POLL_CEILING": "-1"}),
            _ClientPatcher(handler),
            self.assertRaises(TimeoutError),
        ):
            self._adapter().image_to_video(
                "https://cdn.example/shot.png", {"prompt": "p"})
        self.assertEqual(paths, ["/v1/videos"])

    def test_wait_false_submit_only(self):
        paths = []

        def handler(request):
            paths.append(request.url.path)
            return _json_response({"id": "task_13"})

        with _ClientPatcher(handler):
            result = self._adapter().image_to_video(
                "https://cdn.example/shot.png", {"prompt": "p"}, wait=False)
        self.assertTrue(result["pending"])
        self.assertEqual(result["task_id"], "task_13")
        self.assertEqual(paths, ["/v1/videos"])


class CogVideoXVideoAdapterTests(SimpleTestCase):
    def _adapter(self, base_url="https://open.bigmodel.cn/api/paas/v4"):
        model = _Model("cogvideox-flash", "VIDEO", "cogvideox")
        return CogVideoXVideoAdapter(_Provider(base_url), model=model)

    def test_submit_poll_download_json_contract(self):
        seen = {"paths": [], "bodies": [], "auth": []}

        def handler(request):
            seen["paths"].append(request.url.path)
            seen["auth"].append((request.url.host,
                                 request.headers.get("Authorization")))
            if request.method == "POST":
                seen["content_type"] = request.headers.get("content-type", "")
                seen["bodies"].append(json.loads(request.content))
                return _json_response({"id": "task_1", "request_id": "task_1",
                                       "task_status": "PROCESSING"})
            if request.url.path.endswith("/async-result/task_1"):
                return _json_response({
                    "task_status": "SUCCESS",
                    "video_result": [{"url": "https://storage.example/v.mp4"}],
                })
            return httpx.Response(200, content=b"mp4-bytes",
                                  request=httpx.Request("GET", str(request.url)))

        with _ClientPatcher(handler):
            result = self._adapter().image_to_video(
                "https://cdn.example/shot.png",
                {"prompt": "p", "duration": 4, "aspect_ratio": "9:16"})
        body = seen["bodies"][0]
        self.assertEqual(seen["paths"][0], "/api/paas/v4/videos/generations")
        self.assertIn("application/json", seen["content_type"])
        self.assertEqual(body["model"], "cogvideox-flash")
        self.assertEqual(body["prompt"], "p")
        self.assertEqual(body["image_url"], "https://cdn.example/shot.png")
        self.assertEqual(body["duration"], 5)
        self.assertEqual(body["size"], "1080x1920")
        self.assertFalse({"fps", "quality", "with_audio", "last_frame_image"} & set(body))
        self.assertEqual(result["video_bytes"], b"mp4-bytes")
        self.assertEqual(result["duration_seconds"], 5.0)
        self.assertEqual(result["task_id"], "task_1")
        self.assertEqual(result["url"], "")
        # 签名存储域不得收到平台 Key
        storage_auth = [auth for host, auth in seen["auth"]
                        if host == "storage.example"]
        self.assertEqual(storage_auth, [None])

    def test_text_mode_without_image(self):
        seen = {}

        def handler(request):
            seen["body"] = json.loads(request.content)
            return _json_response({"id": "task_2"})

        with _ClientPatcher(handler):
            self._adapter().image_to_video("", {"prompt": "p"}, wait=False)
        self.assertNotIn("image_url", seen["body"])

    def test_base64_passthrough(self):
        seen = []
        data_uri = "data:image/jpeg;base64," + "A" * 200
        short_data_uri = "data:image/png;base64," + base64.b64encode(
            b"tiny-image").decode()
        raw_b64 = base64.b64encode(b"x" * 200).decode()

        def handler(request):
            seen.append(json.loads(request.content))
            return _json_response({"id": f"task_{len(seen)}"})

        with _ClientPatcher(handler):
            adapter = self._adapter()
            adapter.image_to_video(data_uri, {"prompt": "p"}, wait=False)
            adapter.image_to_video(short_data_uri, {"prompt": "p"}, wait=False)
            adapter.image_to_video(raw_b64, {"prompt": "p"}, wait=False)
        self.assertEqual(seen[0]["image_url"], data_uri)
        self.assertEqual(seen[1]["image_url"], short_data_uri)
        self.assertEqual(seen[2]["image_url"], raw_b64)

    def test_empty_prompt_default(self):
        seen = []

        def handler(request):
            seen.append(json.loads(request.content))
            return _json_response({"id": f"task_{len(seen)}"})

        with _ClientPatcher(handler):
            adapter = self._adapter()
            for prompt in ("", "   "):
                adapter.image_to_video("https://cdn.example/shot.png",
                                       {"prompt": prompt}, wait=False)
        for body in seen:
            self.assertEqual(body["prompt"], CogVideoXVideoAdapter._DEFAULT_PROMPT)

    def test_last_frame_unsupported_warning(self):
        seen = {}

        def handler(request):
            seen["body"] = json.loads(request.content)
            return _json_response({"id": "task_4"})

        with _ClientPatcher(handler):
            result = self._adapter().image_to_video(
                "https://cdn.example/shot.png",
                {"prompt": "p", "last_frame_image": "https://cdn.example/end.png"},
                wait=False)
        self.assertFalse({"last_frame", "last_frame_image"} & set(seen["body"]))
        warn = result["_param_warnings"][0]
        self.assertEqual((warn["code"], warn["param"]),
                         ("param_unsupported", "last_frame_image"))

    def test_duration_mapping(self):
        seen = []

        def handler(request):
            seen.append(json.loads(request.content))
            return _json_response({"id": f"task_{len(seen)}"})

        with _ClientPatcher(handler):
            adapter = self._adapter()
            result = adapter.image_to_video(
                "https://cdn.example/shot.png", {"prompt": "p", "duration": 5},
                wait=False)
            self.assertEqual(seen[-1]["duration"], 5)
            self.assertEqual(result["_param_warnings"], [])

            result = adapter.image_to_video(
                "https://cdn.example/shot.png", {"prompt": "p", "duration": 8.7},
                wait=False)
            self.assertEqual(seen[-1]["duration"], 10)
            self.assertEqual(result["_param_warnings"][0]["effective"], 10)

            result = adapter.image_to_video(
                "https://cdn.example/shot.png", {"prompt": "p", "duration": 20},
                wait=False)
            self.assertEqual(seen[-1]["duration"], 10)

            result = adapter.image_to_video(
                "https://cdn.example/shot.png", {"prompt": "p", "duration": "abc"},
                wait=False)
            self.assertNotIn("duration", seen[-1])
            self.assertEqual(result["_param_warnings"][0]["code"], "param_invalid")

            for requested in (0, -3):
                result = adapter.image_to_video(
                    "https://cdn.example/shot.png",
                    {"prompt": "p", "duration": requested}, wait=False)
                self.assertEqual(seen[-1]["duration"], 5)
                self.assertEqual(result["_param_warnings"][0]["effective"], 5)

            result = adapter.image_to_video(
                "https://cdn.example/shot.png", {"prompt": "p"}, wait=False)
            self.assertNotIn("duration", seen[-1])
            self.assertEqual(result["_param_warnings"], [])

    def test_size_mapping(self):
        seen = []

        def handler(request):
            seen.append(json.loads(request.content))
            return _json_response({"id": f"task_{len(seen)}"})

        with _ClientPatcher(handler):
            adapter = self._adapter()
            adapter.image_to_video("https://cdn.example/shot.png",
                                   {"prompt": "p"}, wait=False)
            self.assertNotIn("size", seen[-1])
            adapter.image_to_video("https://cdn.example/shot.png",
                                   {"prompt": "p", "aspect_ratio": "16:9"}, wait=False)
            self.assertEqual(seen[-1]["size"], "1920x1080")
            adapter.image_to_video("https://cdn.example/shot.png",
                                   {"prompt": "p", "aspect_ratio": "1:1"}, wait=False)
            self.assertEqual(seen[-1]["size"], "1024x1024")
            adapter.image_to_video("https://cdn.example/shot.png",
                                   {"prompt": "p", "aspect_ratio": "4:3"}, wait=False)
            self.assertNotIn("size", seen[-1])

    def test_poll_fail_stops_before_download(self):
        urls = []

        def handler(request):
            urls.append(str(request.url))
            if request.method == "POST":
                return _json_response({"id": "task_5"})
            return _json_response({
                "task_status": "FAIL",
                "video_result": [{"url": "https://storage.example/v.mp4"}],
                "error": {"code": "1210", "message": "API 调用参数有误"},
            })

        with (
            patch.dict(os.environ, {"COGVIDEOX_POLL_INTERVAL": "0",
                                    "COGVIDEOX_POLL_CEILING": "5"}),
            _ClientPatcher(handler),
            self.assertRaises(RuntimeError) as ctx,
        ):
            self._adapter().image_to_video(
                "https://cdn.example/shot.png", {"prompt": "p"})
        self.assertIn("1210", str(ctx.exception))
        self.assertFalse(any("storage.example" in url for url in urls))

    def test_poll_timeout(self):
        paths = []

        def handler(request):
            paths.append(request.url.path)
            if request.method == "POST":
                return _json_response({"id": "task_6"})
            return _json_response({"task_status": "PROCESSING"})

        with (
            patch.dict(os.environ, {"COGVIDEOX_POLL_INTERVAL": "0",
                                    "COGVIDEOX_POLL_CEILING": "-1"}),
            _ClientPatcher(handler),
            self.assertRaises(TimeoutError),
        ):
            self._adapter().image_to_video(
                "https://cdn.example/shot.png", {"prompt": "p"})
        self.assertEqual(paths, ["/api/paas/v4/videos/generations"])

    def test_unknown_status_keeps_polling(self):
        polls = []

        def handler(request):
            if request.method == "POST":
                return _json_response({"id": "task_7"})
            if "/async-result/" in request.url.path:
                polls.append(request.url.path)
                if len(polls) == 1:
                    return _json_response({"task_status": "QUEUED"})
                return _json_response({"task_status": "success", "video_result": [
                    {"url": "https://storage.example/v.mp4"}]})
            return httpx.Response(200, content=b"mp4",
                                  request=httpx.Request("GET", str(request.url)))

        with (
            patch.dict(os.environ, {"COGVIDEOX_POLL_INTERVAL": "0"}),
            _ClientPatcher(handler),
        ):
            result = self._adapter().image_to_video(
                "https://cdn.example/shot.png", {"prompt": "p"})
        self.assertEqual(len(polls), 2)
        self.assertEqual(result["task_id"], "task_7")

    def test_lowercase_processing_and_duration_seconds_zero(self):
        polls = []

        def handler(request):
            if request.method == "POST":
                return _json_response({"id": "task_70"})
            if "/async-result/" in request.url.path:
                polls.append(request.url.path)
                if len(polls) == 1:
                    return _json_response({"task_status": "processing"})
                return _json_response({"task_status": "success", "video_result": [
                    {"url": "https://storage.example/v.mp4"}]})
            return httpx.Response(200, content=b"mp4",
                                  request=httpx.Request("GET", str(request.url)))

        with (
            patch.dict(os.environ, {"COGVIDEOX_POLL_INTERVAL": "0"}),
            _ClientPatcher(handler),
        ):
            result = self._adapter().image_to_video(
                "https://cdn.example/shot.png", {"prompt": "p"})
        self.assertEqual(len(polls), 2)
        self.assertEqual(result["duration_seconds"], 0.0)

    def test_create_429_no_retry(self):
        paths = []

        def handler(request):
            paths.append(request.url.path)
            return _json_response({"error": {"code": "1302"}}, 429)

        with _ClientPatcher(handler), self.assertRaises(httpx.HTTPStatusError):
            self._adapter().image_to_video(
                "https://cdn.example/shot.png", {"prompt": "p"})
        self.assertEqual(paths, ["/api/paas/v4/videos/generations"])

    def test_wait_false_submit_only(self):
        paths = []

        def handler(request):
            paths.append(request.url.path)
            return _json_response({"id": "task_8"})

        with _ClientPatcher(handler):
            result = self._adapter().image_to_video(
                "https://cdn.example/shot.png", {"prompt": "p"}, wait=False)
        self.assertTrue(result["pending"])
        self.assertEqual(result["task_id"], "task_8")
        self.assertEqual(paths, ["/api/paas/v4/videos/generations"])

    def test_invalid_image_rejected_before_upstream(self):
        with patch("apps.ai_gateway.adapters.safe_post") as safe_post:
            with self.assertRaises(ValueError):
                self._adapter().image_to_video(
                    "media/images/local.png", {"prompt": "p"})
            safe_post.assert_not_called()

    def test_task_id_fallback_and_unsafe_id(self):
        with _ClientPatcher(lambda request: _json_response({"request_id": "r_1"})):
            result = self._adapter().image_to_video(
                "https://cdn.example/shot.png", {"prompt": "p"}, wait=False)
        self.assertEqual(result["task_id"], "r_1")

        for bad in ("a/b", "a\\b", "a?b", "a#b", "a%2Fb", "", ".", ".."):
            urls = []

            def handler(request, _bad=bad):
                urls.append(str(request.url))
                return _json_response({"id": _bad})

            with _ClientPatcher(handler), self.assertRaises(RuntimeError):
                self._adapter().image_to_video(
                    "https://cdn.example/shot.png", {"prompt": "p"})
            self.assertEqual(len(urls), 1, bad)  # 只创建，未发起轮询

    def test_request_id_used_for_poll(self):
        poll_paths = []

        def handler(request):
            if request.method == "POST":
                return _json_response({"request_id": "r_1"})
            if "/async-result/" in request.url.path:
                poll_paths.append(request.url.path)
                return _json_response({"task_status": "SUCCESS", "video_result": [
                    {"url": "https://storage.example/v.mp4"}]})
            return httpx.Response(200, content=b"mp4",
                                  request=httpx.Request("GET", str(request.url)))

        with (
            patch.dict(os.environ, {"COGVIDEOX_POLL_INTERVAL": "0"}),
            _ClientPatcher(handler),
        ):
            result = self._adapter().image_to_video(
                "https://cdn.example/shot.png", {"prompt": "p"})
        self.assertEqual(poll_paths, ["/api/paas/v4/async-result/r_1"])
        self.assertEqual(result["task_id"], "r_1")

    def test_completed_without_result_url_raises(self):
        payloads = (
            {"task_status": "SUCCESS"},
            {"task_status": "SUCCESS", "video_result": []},
            {"task_status": "SUCCESS", "video_result": [{"url": ""}]},
            {"task_status": "SUCCESS", "video_result": {"url": ""}},
            {"task_status": "SUCCESS", "video_result": "oops"},
        )
        for payload in payloads:
            def handler(request, _payload=payload):
                if request.method == "POST":
                    return _json_response({"id": "task_9"})
                return _json_response(_payload)

            with (
                patch.dict(os.environ, {"COGVIDEOX_POLL_INTERVAL": "0"}),
                _ClientPatcher(handler),
                self.assertRaises(RuntimeError, msg=str(payload)),
            ):
                self._adapter().image_to_video(
                    "https://cdn.example/shot.png", {"prompt": "p"})

    def test_video_result_dict_with_url_accepted(self):
        def handler(request):
            if request.method == "POST":
                return _json_response({"id": "task_91"})
            if "/async-result/" in request.url.path:
                return _json_response({"task_status": "SUCCESS", "video_result": {
                    "url": "https://storage.example/v.mp4"}})
            return httpx.Response(200, content=b"mp4-dict",
                                  request=httpx.Request("GET", str(request.url)))

        with (
            patch.dict(os.environ, {"COGVIDEOX_POLL_INTERVAL": "0"}),
            _ClientPatcher(handler),
        ):
            result = self._adapter().image_to_video(
                "https://cdn.example/shot.png", {"prompt": "p"})
        self.assertEqual(result["video_bytes"], b"mp4-dict")

    def test_download_failure_sanitized(self):
        def handler(request):
            if request.method == "POST":
                return _json_response({"id": "task_92"})
            if "/async-result/" in request.url.path:
                return _json_response({"task_status": "SUCCESS", "video_result": [
                    {"url": "https://storage.example/signed?token=secret"}]})
            return httpx.Response(500, content=b"oops",
                                  request=httpx.Request("GET", str(request.url)))

        with (
            patch.dict(os.environ, {"COGVIDEOX_POLL_INTERVAL": "0"}),
            _ClientPatcher(handler),
            self.assertRaises(RuntimeError) as ctx,
        ):
            self._adapter().image_to_video(
                "https://cdn.example/shot.png", {"prompt": "p"})
        message = str(ctx.exception)
        self.assertIn("HTTP 500", message)
        self.assertNotIn("storage.example", message)
        self.assertNotIn("token=secret", message)


class ClaudeJoinUrlTests(SimpleTestCase):
    def test_claude_base_v1_dedup(self):

        adapter = ClaudeLLMAdapter(_Provider("https://api.anthropic.com/v1"),
                                   model=_Model("claude-3"))
        self.assertEqual(adapter._messages_url(), "https://api.anthropic.com/v1/messages")
