"""模型发现测试：fetch_provider_models（live/static）+ 两个端点 + 导入幂等 + 权限。"""
import json
from unittest.mock import patch

from django.test import SimpleTestCase
from rest_framework.test import APITestCase
import httpx

from apps.ai_gateway.model_catalog import fetch_provider_models
from apps.ai_gateway.models import AIModel, AIProvider
from apps.creation.models import AgentConfig
from apps.core.system.models import CustomUser, UserRole


def _json_response(payload):
    return httpx.Response(200, json=payload, request=httpx.Request("GET", "https://example.com"))


class _CatalogClientPatcher:
    """把 model_catalog 里的出站请求替换为带 MockTransport 的 httpx.Client。

    model_catalog 已收口到 apps.ai_gateway.http.safe_request（SSRF 统一出口），
    此处 patch http 层的 httpx.Client 并绕过 check_url/check_peer，
    让模型发现逻辑测试命中 MockTransport。
    """

    def __init__(self, handler):
        self.transport = httpx.MockTransport(handler)
        self._real = httpx.Client

    def _factory(self, *args, **kwargs):
        kwargs.pop("transport", None)
        kwargs.pop("follow_redirects", None)
        return self._real(transport=self.transport, **kwargs)

    def __enter__(self):
        self._p_client = patch("apps.ai_gateway.http.httpx.Client", self._factory)
        self._p_check_url = patch("apps.ai_gateway.http.check_url", lambda url: "")
        self._p_check_peer = patch("apps.ai_gateway.http.check_peer", lambda host, peer: None)
        self._p_client.start()
        self._p_check_url.start()
        self._p_check_peer.start()
        return self

    def __exit__(self, *exc):
        self._p_client.stop()
        self._p_check_url.stop()
        self._p_check_peer.stop()
        return False


class FetchProviderModelsTests(SimpleTestCase):
    def test_live_openai_compat(self):
        provider = AIProvider(adapter_type="openai", provider_type="LLM",
                              base_url="https://api.openai.com/v1", api_key_encrypted="k")

        def handler(request):
            assert request.url.path == "/v1/models"
            return _json_response({"data": [{"id": "gpt-4o"}, {"id": "gpt-4o-mini"}]})

        with _CatalogClientPatcher(handler):
            result = fetch_provider_models(provider)
        self.assertEqual(result["source"], "live")
        names = [m["model_name"] for m in result["models"]]
        self.assertEqual(names, ["gpt-4o", "gpt-4o-mini"])
        self.assertTrue(all(m["model_type"] == "LLM" for m in result["models"]))

    def test_live_claude(self):
        provider = AIProvider(adapter_type="claude", provider_type="LLM",
                              base_url="https://api.anthropic.com", api_key_encrypted="k")

        def handler(request):
            assert request.url.path == "/v1/models"
            return _json_response({"data": [{"id": "claude-3-5-sonnet",
                                             "display_name": "Claude 3.5 Sonnet"}]})

        with _CatalogClientPatcher(handler):
            result = fetch_provider_models(provider)
        self.assertEqual(result["source"], "live")
        self.assertEqual(result["models"][0]["display_name"], "Claude 3.5 Sonnet")

    def test_live_failure_falls_back_to_static(self):
        provider = AIProvider(adapter_type="deepseek", provider_type="LLM",
                              base_url="https://api.deepseek.com/v1", api_key_encrypted="k")

        def handler(request):
            return httpx.Response(401, request=request)

        with _CatalogClientPatcher(handler):
            result = fetch_provider_models(provider)
        # LLM 无静态清单 -> 空，但不抛 500
        self.assertEqual(result["source"], "static")
        self.assertEqual(result["models"], [])

    def test_live_openai_maps_explicit_metadata(self):
        provider = AIProvider(adapter_type="openrouter", provider_type="LLM",
                              base_url="https://openrouter.ai/api/v1", api_key_encrypted="k")

        def handler(request):
            return _json_response({"data": [{
                "id": "openrouter-model",
                "context_length": 128000,
                "architecture": {"input_modalities": ["text", "image"]},
                "pricing": {"prompt": "0", "completion": "0"},
            }]})

        with _CatalogClientPatcher(handler):
            result = fetch_provider_models(provider)
        caps = result["models"][0]["capabilities"]
        self.assertEqual(caps["context_window"], 128000)
        self.assertTrue(caps["supports_vision"])
        self.assertTrue(caps["is_free"])

    def test_live_openai_missing_metadata_not_inferred(self):
        provider = AIProvider(adapter_type="openai", provider_type="LLM",
                              base_url="https://api.openai.com/v1", api_key_encrypted="k")

        def handler(request):
            return _json_response({"data": [{"id": "gpt-4o"}]})

        with _CatalogClientPatcher(handler):
            result = fetch_provider_models(provider)
        self.assertEqual(result["models"][0]["capabilities"], {})

    def test_partial_zero_pricing_not_free(self):
        provider = AIProvider(adapter_type="openrouter", provider_type="LLM",
                              base_url="https://openrouter.ai/api/v1", api_key_encrypted="k")

        def handler(request):
            return _json_response({"data": [{
                "id": "partial-price",
                "pricing": {"prompt": "0", "completion": "0.000001"},
            }]})

        with _CatalogClientPatcher(handler):
            result = fetch_provider_models(provider)
        self.assertNotIn("is_free", result["models"][0]["capabilities"])

    def test_invalid_metadata_types_ignored(self):
        provider = AIProvider(adapter_type="openrouter", provider_type="LLM",
                              base_url="https://openrouter.ai/api/v1", api_key_encrypted="k")

        def handler(request):
            return _json_response({"data": [{
                "id": "bad-metadata",
                "context_length": "128000",
                "architecture": "text->text",
                "pricing": [],
                "is_free": "true",
            }]})

        with _CatalogClientPatcher(handler):
            result = fetch_provider_models(provider)
        self.assertEqual(result["models"][0]["capabilities"], {})

    def test_explicit_is_free_true_mapped(self):
        provider = AIProvider(adapter_type="openrouter", provider_type="LLM",
                              base_url="https://openrouter.ai/api/v1", api_key_encrypted="k")

        def handler(request):
            return _json_response({"data": [{"id": "free-model", "is_free": True}]})

        with _CatalogClientPatcher(handler):
            result = fetch_provider_models(provider)
        self.assertTrue(result["models"][0]["capabilities"]["is_free"])

    def test_live_claude_maps_explicit_metadata(self):
        provider = AIProvider(adapter_type="claude", provider_type="LLM",
                              base_url="https://api.anthropic.com", api_key_encrypted="k")

        def handler(request):
            return _json_response({"data": [{
                "id": "claude-metadata",
                "display_name": "Claude Metadata",
                "context_window": 200000,
            }]})

        with _CatalogClientPatcher(handler):
            result = fetch_provider_models(provider)
        self.assertEqual(result["models"][0]["capabilities"]["context_window"], 200000)

    def test_non_llm_static(self):
        # custom 家族实现（flux/kling/minimax_tts）无标准目录端点，保持静态清单。
        for adapter_type in ("flux", "kling", "minimax_tts"):
            provider = AIProvider(adapter_type=adapter_type,
                                  provider_type={"flux": "IMAGE", "kling": "VIDEO",
                                                 "minimax_tts": "TTS"}[adapter_type],
                                  base_url="https://example.com", api_key_encrypted="k")
            result = fetch_provider_models(provider)
            self.assertEqual(result["source"], "static", adapter_type)
            self.assertTrue(result["models"], adapter_type)
            for m in result["models"]:
                self.assertEqual(m["model_type"], provider.provider_type)

    def test_openai_compat_image_provider_lives(self):
        # openai_compat 家族不按 provider_type 限制实时拉取：IMAGE 供应商
        # 同样 GET /models，类型按建议三档（此处为名称启发式 low）。
        provider = AIProvider(adapter_type="openai", provider_type="IMAGE",
                              base_url="https://agg.example/v1", api_key_encrypted="k")

        def handler(request):
            assert request.url.path == "/v1/models"
            return _json_response({"data": [
                {"id": "agg-image-2.0"},
                {"id": "agg-video-2.5"},
                {"id": "agg-2.5-flash"},
            ]})

        with _CatalogClientPatcher(handler):
            result = fetch_provider_models(provider)
        self.assertEqual(result["source"], "live")
        rows = {m["model_name"]: m for m in result["models"]}
        self.assertEqual(rows["agg-image-2.0"]["suggested_model_type"], "IMAGE")
        self.assertEqual(rows["agg-image-2.0"]["model_type_source"], "name_heuristic")
        self.assertEqual(rows["agg-image-2.0"]["confidence"], "low")
        self.assertEqual(rows["agg-image-2.0"]["suggested_protocol"], "openai_compat")
        self.assertEqual(rows["agg-video-2.5"]["suggested_model_type"], "VIDEO")
        self.assertIsNone(rows["agg-2.5-flash"]["suggested_model_type"])
        self.assertEqual(rows["agg-2.5-flash"]["model_type_source"], "unknown")

    def test_openai_compat_video_provider_live_failure_falls_back(self):
        # VIDEO 供应商实时拉取失败同样回退静态清单（openai_videos 静态为空）。
        provider = AIProvider(adapter_type="openai", provider_type="VIDEO",
                              base_url="https://agg.example/v1", api_key_encrypted="k")
        paths = []

        def handler(request):
            paths.append(request.url.path)
            return httpx.Response(404, request=request)

        with _CatalogClientPatcher(handler):
            result = fetch_provider_models(provider)
        self.assertEqual(result["source"], "static")
        self.assertEqual(result["models"], [])
        # Scenario 的 WHEN 是「GET /models 返回 404」：必须证明确实尝试过实时拉取。
        self.assertEqual(paths, ["/v1/models"])

    def test_openai_compat_video_provider_static_when_custom(self):
        # 显式配置 custom 家族实现的供应商不走实时拉取。
        provider = AIProvider(adapter_type="kling", provider_type="VIDEO",
                              api_protocol="kling_async",
                              base_url="https://agg.example/v1", api_key_encrypted="k")
        paths = []

        def handler(request):
            paths.append(request.url.path)
            return _json_response({"data": [{"id": "should-not-be-requested"}]})

        with _CatalogClientPatcher(handler):
            result = fetch_provider_models(provider)
        self.assertEqual(result["source"], "static")
        self.assertEqual(result["models"][0]["suggested_protocol"], "kling_async")
        # AND 不发起 /models 请求。
        self.assertEqual(paths, [])

    def test_openai_compat_models_path_override(self):
        # openai_compat 的实时目录路径可用 protocol_config.models_path 覆盖。
        provider = AIProvider(adapter_type="custom_openai", provider_type="IMAGE",
                              api_protocol="openai_compat",
                              protocol_config={"models_path": "/custom/models"},
                              base_url="https://agg.example/v1", api_key_encrypted="k")

        def handler(request):
            assert request.url.path == "/v1/custom/models"
            return _json_response({"data": [{"id": "agg-image-3"}]})

        with _CatalogClientPatcher(handler):
            result = fetch_provider_models(provider)
        self.assertEqual(result["source"], "live")
        self.assertEqual(result["models"][0]["model_name"], "agg-image-3")

    def test_live_openai_invalid_shape_falls_back_to_static(self):
        # 200 但 data/models 均非数组 → 视为解析失败，回退静态而非 live 空列表。
        provider = AIProvider(adapter_type="openai", provider_type="IMAGE",
                              base_url="https://agg.example/v1", api_key_encrypted="k")
        paths = []

        def handler(request):
            paths.append(request.url.path)
            return _json_response({"data": {"unexpected": "shape"}})

        with _CatalogClientPatcher(handler):
            result = fetch_provider_models(provider)
        self.assertEqual(result["source"], "static")
        self.assertIn("dall-e-3", [m["model_name"] for m in result["models"]])
        self.assertEqual(paths, ["/v1/models"])

    def test_openai_responses_ignores_legacy_models_path(self):
        # models_path 仅 openai_compat 可用；历史/直写数据挂在 responses 上也不生效。
        provider = AIProvider(adapter_type="openai", provider_type="LLM",
                              api_protocol="openai_responses",
                              protocol_config={"models_path": "/custom/models"},
                              base_url="https://api.openai.com/v1", api_key_encrypted="k")

        def handler(request):
            assert request.url.path == "/v1/models"
            return _json_response({"data": [{"id": "resp-model"}]})

        with _CatalogClientPatcher(handler):
            result = fetch_provider_models(provider)
        self.assertEqual(result["source"], "live")
        self.assertEqual(result["models"][0]["model_name"], "resp-model")

    def test_openrouter_tts_catalog_takes_priority(self):
        # TTS + OpenRouter：特例目录（/audio/speech/models）优先于通用 /models。
        provider = AIProvider(adapter_type="openrouter", provider_type="TTS",
                              api_protocol="openai_compat",
                              base_url="https://openrouter.ai/api/v1", api_key_encrypted="k")
        paths = []

        def handler(request):
            paths.append(request.url.path)
            if request.url.path.endswith("/audio/speech/models"):
                return _json_response({"data": [
                    {"id": "heygen/heygen-voice-1", "voices": []}]})
            return _json_response({"data": [{"id": "some-llm"}]})

        with _CatalogClientPatcher(handler):
            result = fetch_provider_models(provider)
        self.assertEqual(result["source"], "live")
        self.assertEqual(paths, ["/api/v1/audio/speech/models"])
        self.assertEqual(result["models"][0]["model_name"],
                         "heygen/heygen-voice-1")
        self.assertEqual(result["models"][0]["suggested_model_type"], "TTS")

    def test_openrouter_tts_failure_falls_back_to_generic_live(self):
        # 特例目录失败（404）后仍走 openai_compat 通用 /models 路径。
        provider = AIProvider(adapter_type="openrouter", provider_type="TTS",
                              api_protocol="openai_compat",
                              base_url="https://openrouter.ai/api/v1", api_key_encrypted="k")
        paths = []

        def handler(request):
            paths.append(request.url.path)
            if request.url.path.endswith("/audio/speech/models"):
                return httpx.Response(404, request=request)
            return _json_response({"data": [{"id": "generic-model"}]})

        with _CatalogClientPatcher(handler):
            result = fetch_provider_models(provider)
        self.assertEqual(result["source"], "live")
        self.assertEqual(result["models"][0]["model_name"], "generic-model")
        # 证明特例先被请求，失败后才回退通用路径。
        self.assertEqual(paths, ["/api/v1/audio/speech/models", "/api/v1/models"])

    def test_openrouter_tts_invalid_shape_falls_back_to_generic(self):
        # 特例 200 但形状不可识别 → 不冒充 live 空列表，回退通用 /models。
        provider = AIProvider(adapter_type="openrouter", provider_type="TTS",
                              api_protocol="openai_compat",
                              base_url="https://openrouter.ai/api/v1", api_key_encrypted="k")
        paths = []

        def handler(request):
            paths.append(request.url.path)
            if request.url.path.endswith("/audio/speech/models"):
                return _json_response({"data": {"unexpected": "shape"}})
            return _json_response({"data": [{"id": "generic-model"}]})

        with _CatalogClientPatcher(handler):
            result = fetch_provider_models(provider)
        self.assertEqual(result["source"], "live")
        self.assertEqual(result["models"][0]["model_name"], "generic-model")
        self.assertEqual(paths, ["/api/v1/audio/speech/models", "/api/v1/models"])

    def test_openrouter_tts_both_catalogs_fail_falls_back_to_static(self):
        # 特例与通用目录都失败 → 静态 openai_audio_speech 清单兜底。
        provider = AIProvider(adapter_type="openrouter", provider_type="TTS",
                              api_protocol="openai_compat",
                              base_url="https://openrouter.ai/api/v1", api_key_encrypted="k")
        paths = []

        def handler(request):
            paths.append(request.url.path)
            return httpx.Response(404, request=request)

        with _CatalogClientPatcher(handler):
            result = fetch_provider_models(provider)
        self.assertEqual(result["source"], "static")
        names = [m["model_name"] for m in result["models"]]
        self.assertIn("tts-1", names)
        self.assertEqual(paths, ["/api/v1/audio/speech/models", "/api/v1/models"])

    def test_openrouter_tts_unconfigured_protocol_uses_special_catalog(self):
        # 协议未配置（解析为 openai_compat）的 TTS 供应商同样走特例目录。
        provider = AIProvider(adapter_type="nope", provider_type="TTS",
                              base_url="https://openrouter.ai/api/v1", api_key_encrypted="k")
        paths = []

        def handler(request):
            paths.append(request.url.path)
            return _json_response({"data": [{"id": "tts-special-model"}]})

        with _CatalogClientPatcher(handler):
            result = fetch_provider_models(provider)
        self.assertEqual(result["source"], "live")
        self.assertEqual(result["models"][0]["model_name"], "tts-special-model")
        self.assertEqual(paths, ["/api/v1/audio/speech/models"])

    def test_unknown_adapter_type_defaults_to_openai_compat_static(self):
        # 协议未配置按 openai_compat 尝试实时拉取；失败后按供应商类型回退静态清单。
        provider = AIProvider(adapter_type="nope", provider_type="IMAGE",
                              base_url="https://example.com", api_key_encrypted="k")
        paths = []

        def handler(request):
            paths.append(request.url.path)
            return httpx.Response(404, request=request)

        with _CatalogClientPatcher(handler):
            result = fetch_provider_models(provider)
        self.assertEqual(result["source"], "static")
        self.assertIn("dall-e-3", [m["model_name"] for m in result["models"]])
        self.assertEqual(paths, ["/models"])


class DiscoverySuggestionTests(SimpleTestCase):
    def _provider(self, **kwargs):
        defaults = dict(
            provider_type="LLM", adapter_type="openrouter",
            base_url="https://openrouter.ai/api/v1", api_key_encrypted="k")
        defaults.update(kwargs)
        return AIProvider(**defaults)

    def test_mixed_modalities_suggestions(self):
        provider = self._provider()

        def handler(request):
            return _json_response({"data": [
                {"id": "text-model", "architecture": {
                    "input_modalities": ["text", "image"],
                    "output_modalities": ["text"]}},
                {"id": "image-model",
                 "architecture": {"output_modalities": ["image"]}},
                {"id": "video-model",
                 "architecture": {"output_modalities": ["video"]}},
                {"id": "tts-model",
                 "architecture": {"output_modalities": ["speech"]}},
                {"id": "agnes-2.5-flash"},
                {"id": "text-embedding-3-small"},
            ]})

        with _CatalogClientPatcher(handler):
            result = fetch_provider_models(provider)
        rows = {m["model_name"]: m for m in result["models"]}

        self.assertEqual(rows["text-model"]["suggested_model_type"], "LLM")
        self.assertEqual(rows["text-model"]["model_type_source"], "upstream_metadata")
        self.assertEqual(rows["text-model"]["confidence"], "high")
        self.assertEqual(rows["text-model"]["suggested_protocol"], "openai_compat")
        self.assertTrue(rows["text-model"]["capabilities"]["supports_vision"])

        self.assertEqual(rows["image-model"]["suggested_model_type"], "IMAGE")
        self.assertEqual(rows["image-model"]["suggested_protocol"], "openai_compat")
        self.assertEqual(rows["video-model"]["suggested_model_type"], "VIDEO")
        self.assertEqual(rows["video-model"]["suggested_protocol"], "openai_compat")
        self.assertEqual(rows["tts-model"]["suggested_model_type"], "TTS")
        self.assertEqual(rows["tts-model"]["suggested_protocol"], "openai_compat")

        # 无法判断的模型保持 null，不静默填 LLM。
        for name in ("agnes-2.5-flash", "text-embedding-3-small"):
            self.assertIsNone(rows[name]["suggested_model_type"], name)
            self.assertIsNone(rows[name]["model_type"], name)
            self.assertIsNone(rows[name]["suggested_protocol"], name)
            self.assertEqual(rows[name]["model_type_source"], "unknown", name)
            self.assertEqual(rows[name]["confidence"], "none", name)

        self.assertFalse(result["models_truncated"])

    def test_name_heuristic_conservative(self):
        provider = self._provider()

        def handler(request):
            return _json_response({"data": [
                {"id": "gpt-4o"},
                {"id": "gpt-image-1"},
                {"id": "gpt-4o-mini-tts"},
                {"id": "sora-2"},
                {"id": "whisper-1"},
                {"id": "some-random-model"},
            ]})

        with _CatalogClientPatcher(handler):
            result = fetch_provider_models(provider)
        rows = {m["model_name"]: m for m in result["models"]}
        self.assertEqual(rows["gpt-4o"]["suggested_model_type"], "LLM")
        self.assertEqual(rows["gpt-4o"]["model_type_source"], "name_heuristic")
        self.assertEqual(rows["gpt-4o"]["confidence"], "low")
        self.assertEqual(rows["gpt-image-1"]["suggested_model_type"], "IMAGE")
        self.assertEqual(rows["gpt-4o-mini-tts"]["suggested_model_type"], "TTS")
        self.assertEqual(rows["sora-2"]["suggested_model_type"], "VIDEO")
        self.assertIsNone(rows["whisper-1"]["suggested_model_type"])
        self.assertIsNone(rows["some-random-model"]["suggested_model_type"])

    def test_static_suggestions_follow_adapter_protocol(self):
        provider = AIProvider(adapter_type="flux", provider_type="IMAGE",
                              base_url="https://api.bfl.ai", api_key_encrypted="k")
        result = fetch_provider_models(provider)
        self.assertEqual(result["source"], "static")
        for row in result["models"]:
            self.assertEqual(row["suggested_model_type"], "IMAGE")
            self.assertEqual(row["suggested_protocol"], "bfl_async")
            self.assertEqual(row["model_type_source"], "upstream_metadata")
            self.assertEqual(row["confidence"], "high")

    def test_gemini_catalog_maps_limits_and_skips_non_generative(self):
        provider = AIProvider(
            adapter_type="gemini", provider_type="LLM", api_protocol="gemini_generate",
            base_url="https://generativelanguage.googleapis.com/v1beta",
            api_key_encrypted="k")

        def handler(request):
            assert request.url.path == "/v1beta/models"
            assert request.headers["x-goog-api-key"] == "k"
            return _json_response({"models": [
                {"name": "models/gemini-2.5-flash",
                 "displayName": "Gemini 2.5 Flash",
                 "inputTokenLimit": 1048576,
                 "outputTokenLimit": 8192,
                 "supportedGenerationMethods": ["generateContent"]},
                {"name": "models/text-embedding-004",
                 "supportedGenerationMethods": ["embedContent"]},
            ]})

        with _CatalogClientPatcher(handler):
            result = fetch_provider_models(provider)
        self.assertEqual(result["source"], "live")
        self.assertEqual(len(result["models"]), 1)
        row = result["models"][0]
        self.assertEqual(row["model_name"], "gemini-2.5-flash")
        self.assertEqual(row["suggested_model_type"], "LLM")
        self.assertEqual(row["suggested_protocol"], "gemini_generate")
        self.assertEqual(row["model_type_source"], "upstream_metadata")
        self.assertEqual(row["capabilities"]["context_window"], 1048576)
        self.assertEqual(row["capabilities"]["limits"],
                         {"context_window": 1048576, "max_output_tokens": 8192})


class LivePaginationTests(SimpleTestCase):
    def _anthropic_provider(self):
        return AIProvider(
            adapter_type="claude", provider_type="LLM",
            base_url="https://api.anthropic.com/v1", api_key_encrypted="k")

    def _gemini_provider(self):
        return AIProvider(
            adapter_type="gemini", provider_type="LLM", api_protocol="gemini_generate",
            base_url="https://generativelanguage.googleapis.com",
            api_key_encrypted="k")

    def test_anthropic_pagination_and_headers(self):
        provider = self._anthropic_provider()
        calls = []

        def handler(request):
            calls.append(request)
            assert request.url.path == "/v1/models"  # base /v1 去重
            assert request.headers["x-api-key"] == "k"
            assert request.headers["anthropic-version"] == "2023-06-01"
            after_id = request.url.params.get("after_id")
            if not after_id:
                return _json_response({
                    "data": [{"id": "a"}, {"id": "b"}],
                    "has_more": True, "last_id": "b"})
            assert after_id == "b"
            return _json_response({
                "data": [{"id": "c"}], "has_more": False, "last_id": "c"})

        with _CatalogClientPatcher(handler):
            result = fetch_provider_models(provider)
        self.assertEqual([m["model_name"] for m in result["models"]], ["a", "b", "c"])
        self.assertFalse(result["models_truncated"])
        self.assertEqual(len(calls), 2)

    def test_anthropic_stops_at_max_pages_and_marks_truncated(self):
        provider = self._anthropic_provider()
        calls = []

        def handler(request):
            calls.append(request)
            index = len(calls)
            return _json_response({
                "data": [{"id": f"m-{index}"}],
                "has_more": True, "last_id": f"m-{index}"})

        with _CatalogClientPatcher(handler):
            result = fetch_provider_models(provider)
        self.assertEqual(len(calls), 4)
        self.assertEqual(len(result["models"]), 4)
        self.assertTrue(result["models_truncated"])

    def test_anthropic_exact_cap_without_next_page_not_truncated(self):
        provider = self._anthropic_provider()

        def handler(request):
            return _json_response({
                "data": [{"id": f"m-{i}"} for i in range(200)],
                "has_more": False, "last_id": "m-199"})

        with _CatalogClientPatcher(handler):
            result = fetch_provider_models(provider)
        self.assertEqual(len(result["models"]), 200)
        self.assertFalse(result["models_truncated"])

    def test_anthropic_over_cap_marks_truncated(self):
        provider = self._anthropic_provider()

        def handler(request):
            return _json_response({
                "data": [{"id": f"m-{i}"} for i in range(201)],
                "has_more": False, "last_id": "m-200"})

        with _CatalogClientPatcher(handler):
            result = fetch_provider_models(provider)
        self.assertEqual(len(result["models"]), 200)
        self.assertTrue(result["models_truncated"])

    def test_gemini_pagination(self):
        provider = self._gemini_provider()
        calls = []

        def handler(request):
            calls.append(request)
            assert request.url.path == "/v1beta/models"
            assert request.headers["x-goog-api-key"] == "k"
            token = request.url.params.get("pageToken")
            if not token:
                return _json_response({
                    "models": [{"name": "models/gemini-a",
                                "supportedGenerationMethods": ["generateContent"]}],
                    "nextPageToken": "t1"})
            assert token == "t1"
            return _json_response({
                "models": [{"name": "models/gemini-b",
                            "supportedGenerationMethods": ["generateContent"]}]})

        with _CatalogClientPatcher(handler):
            result = fetch_provider_models(provider)
        self.assertEqual([m["model_name"] for m in result["models"]],
                         ["gemini-a", "gemini-b"])
        self.assertFalse(result["models_truncated"])
        self.assertEqual(len(calls), 2)

    def test_gemini_stops_at_max_pages_and_marks_truncated(self):
        provider = self._gemini_provider()
        calls = []

        def handler(request):
            calls.append(request)
            index = len(calls)
            return _json_response({
                "models": [{"name": f"models/gemini-{index}",
                            "supportedGenerationMethods": ["generateContent"]}],
                "nextPageToken": f"t{index}"})

        with _CatalogClientPatcher(handler):
            result = fetch_provider_models(provider)
        self.assertEqual(len(calls), 4)
        self.assertEqual(len(result["models"]), 4)
        self.assertTrue(result["models_truncated"])

    def test_openai_exact_and_over_cap(self):
        provider = AIProvider(adapter_type="openai", provider_type="LLM",
                              base_url="https://api.openai.com/v1", api_key_encrypted="k")

        def exact_handler(request):
            return _json_response({"data": [{"id": f"m-{i}"} for i in range(200)]})

        with _CatalogClientPatcher(exact_handler):
            result = fetch_provider_models(provider)
        self.assertEqual(len(result["models"]), 200)
        self.assertFalse(result["models_truncated"])

        def over_handler(request):
            return _json_response({"data": [{"id": f"m-{i}"} for i in range(201)]})

        with _CatalogClientPatcher(over_handler):
            result = fetch_provider_models(provider)
        self.assertEqual(len(result["models"]), 200)
        self.assertTrue(result["models_truncated"])


class ProviderModelsAPITests(APITestCase):
    def setUp(self):
        self.admin = CustomUser.objects.create_user(
            username="catadmin", password="Passw0rd!123", is_platform_admin=True)
        self.nonadmin = CustomUser.objects.create_user(
            username="catprod", password="Passw0rd!123", role=UserRole.PRODUCER)

    def _kling_provider(self):
        return AIProvider.objects.create(
            name="可灵", provider_type="VIDEO", adapter_type="kling",
            base_url="https://api.klingai.com", api_key_encrypted="ak:sk", priority=1)

    def test_models_endpoint_static(self):
        provider = self._kling_provider()
        self.client.force_authenticate(self.admin)
        resp = self.client.get(f"/api/ai-gateway/providers/{provider.pk}/models/")
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp.data["source"], "static")
        names = [m["model_name"] for m in resp.data["models"]]
        self.assertIn("kling-v1", names)

    def test_models_endpoint_404(self):
        self.client.force_authenticate(self.admin)
        resp = self.client.get("/api/ai-gateway/providers/99999/models/")
        self.assertEqual(resp.status_code, 404)

    def test_models_endpoint_live_failure_returns_200_static(self):
        # 端点级 fail-safe：openai_compat live 失败仍返回 200 + 静态清单。
        provider = AIProvider.objects.create(
            name="聚合图像", provider_type="IMAGE", adapter_type="openai",
            base_url="https://agg.example/v1", api_key_encrypted="k", priority=1)
        self.client.force_authenticate(self.admin)
        paths = []

        def handler(request):
            paths.append(request.url.path)
            return httpx.Response(404, request=request)

        with _CatalogClientPatcher(handler):
            resp = self.client.get(
                f"/api/ai-gateway/providers/{provider.pk}/models/")
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp.data["source"], "static")
        names = [m["model_name"] for m in resp.data["models"]]
        self.assertIn("dall-e-3", names)
        self.assertEqual(paths, ["/v1/models"])

    def test_requires_admin(self):
        provider = self._kling_provider()
        self.client.force_authenticate(self.nonadmin)
        resp = self.client.get(f"/api/ai-gateway/providers/{provider.pk}/models/")
        self.assertEqual(resp.status_code, 403)
        resp = self.client.post(f"/api/ai-gateway/providers/{provider.pk}/models/import/",
                                {"model_names": ["kling-v1"]}, format="json")
        self.assertEqual(resp.status_code, 403)

    def test_requires_authentication(self):
        provider = self._kling_provider()
        self.client.force_authenticate(None)
        resp = self.client.get(f"/api/ai-gateway/providers/{provider.pk}/models/")
        self.assertEqual(resp.status_code, 401)
        resp = self.client.post(f"/api/ai-gateway/providers/{provider.pk}/models/import/",
                                {"model_names": ["kling-v1"]}, format="json")
        self.assertEqual(resp.status_code, 401)

    def test_import_creates_models(self):
        provider = self._kling_provider()
        self.client.force_authenticate(self.admin)
        resp = self.client.post(f"/api/ai-gateway/providers/{provider.pk}/models/import/",
                                {"model_names": ["kling-v1", "kling-v2"]}, format="json")
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(set(resp.data["imported"]), {"kling-v1", "kling-v2"})
        created = AIModel.objects.filter(provider=provider)
        self.assertEqual(created.count(), 2)
        self.assertTrue(all(m.model_type == "VIDEO" for m in created))
        v1 = created.get(model_name="kling-v1")
        self.assertEqual(v1.display_name, "可灵 V1")

    def test_import_preserves_metadata_capabilities(self):
        provider = AIProvider.objects.create(
            name="OpenRouter", provider_type="LLM", adapter_type="openrouter",
            base_url="https://openrouter.ai/api/v1", api_key_encrypted="k", priority=1)
        self.client.force_authenticate(self.admin)

        def handler(request):
            return _json_response({"data": [{
                "id": "meta-model",
                "display_name": "Meta Model",
                "context_length": 64000,
                "architecture": {"input_modalities": ["text", "image"]},
                "pricing": {"prompt": 0, "completion": 0},
            }]})

        with _CatalogClientPatcher(handler):
            resp = self.client.post(
                f"/api/ai-gateway/providers/{provider.pk}/models/import/",
                {"model_names": ["meta-model"]}, format="json")
        self.assertEqual(resp.status_code, 200)
        caps = AIModel.objects.get(provider=provider, model_name="meta-model").capabilities
        self.assertEqual(caps["context_window"], 64000)
        self.assertTrue(caps["supports_vision"])
        self.assertTrue(caps["is_free"])

    def test_import_idempotent(self):
        provider = self._kling_provider()
        self.client.force_authenticate(self.admin)
        body = {"model_names": ["kling-v1"]}
        self.client.post(f"/api/ai-gateway/providers/{provider.pk}/models/import/", body, format="json")
        resp = self.client.post(f"/api/ai-gateway/providers/{provider.pk}/models/import/", body, format="json")
        self.assertEqual(resp.data["imported"], [])
        self.assertEqual(resp.data["skipped"], ["kling-v1"])
        self.assertEqual(AIModel.objects.filter(provider=provider, model_name="kling-v1").count(), 1)

    def test_import_unknown_name_uses_provider_type(self):
        provider = self._kling_provider()
        self.client.force_authenticate(self.admin)
        resp = self.client.post(f"/api/ai-gateway/providers/{provider.pk}/models/import/",
                                {"model_names": ["kling-custom-x"]}, format="json")
        self.assertEqual(resp.status_code, 200)
        m = AIModel.objects.get(provider=provider, model_name="kling-custom-x")
        self.assertEqual(m.model_type, "VIDEO")
        self.assertEqual(m.display_name, "kling-custom-x")

    def test_import_requires_explicit_selection(self):
        provider = self._kling_provider()
        self.client.force_authenticate(self.admin)
        url = f"/api/ai-gateway/providers/{provider.pk}/models/import/"
        for body in ({}, {"models": []}, {"model_names": []}):
            resp = self.client.post(url, body, format="json")
            self.assertEqual(resp.status_code, 400, body)
            self.assertTrue(str(resp.data["detail"]).startswith("selection_required:"), body)
        self.assertEqual(AIModel.objects.filter(provider=provider).count(), 0)

    def test_import_empty_models_channel_shape(self):
        provider = self._kling_provider()
        self.client.force_authenticate(self.admin)
        resp = self.client.post(
            f"/api/ai-gateway/providers/{provider.pk}/models/import/",
            {"models": []}, format="json")
        self.assertEqual(set(resp.data.keys()), {"detail"})
        self.assertNotIn("code", resp.data)

    def test_import_explicit_models_mixed_protocols(self):
        provider = AIProvider.objects.create(
            name="聚合供应商", provider_type="LLM", adapter_type="openrouter",
            base_url="https://openrouter.ai/api/v1", api_key_encrypted="k", priority=1)
        self.client.force_authenticate(self.admin)

        def handler(request):
            return _json_response({"data": [
                {"id": "agnes-2.5-flash"},
                {"id": "agnes-image-2.1-flash",
                 "architecture": {"output_modalities": ["image"]}},
                {"id": "agnes-tts-model",
                 "architecture": {"output_modalities": ["speech"]}},
            ]})

        with _CatalogClientPatcher(handler):
            resp = self.client.post(
                f"/api/ai-gateway/providers/{provider.pk}/models/import/",
                {"models": [
                    {"model_name": "agnes-2.5-flash", "model_type": "LLM",
                     "api_protocol": "openai_chat"},
                    {"model_name": "agnes-image-2.1-flash", "model_type": "IMAGE",
                     "api_protocol": "openai_images"},
                ]},
                format="json")
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(set(resp.data["imported"]),
                         {"agnes-2.5-flash", "agnes-image-2.1-flash"})
        self.assertFalse(AIModel.objects.filter(
            provider=provider, model_name="agnes-tts-model").exists())
        rows = {m.model_name: m for m in AIModel.objects.filter(provider=provider)}
        self.assertEqual(rows["agnes-2.5-flash"].model_type, "LLM")
        self.assertEqual(rows["agnes-2.5-flash"].api_protocol, "openai_compat")
        self.assertEqual(rows["agnes-image-2.1-flash"].model_type, "IMAGE")
        self.assertEqual(rows["agnes-image-2.1-flash"].api_protocol, "openai_compat")

    def test_import_explicit_inherits_provider_protocol(self):
        provider = AIProvider.objects.create(
            name="可灵", provider_type="VIDEO", adapter_type="kling",
            api_protocol="kling_async", base_url="https://api.klingai.com",
            api_key_encrypted="ak:sk", priority=1)
        self.client.force_authenticate(self.admin)
        resp = self.client.post(
            f"/api/ai-gateway/providers/{provider.pk}/models/import/",
            {"models": [{"model_name": "kling-custom", "model_type": "VIDEO"}]},
            format="json")
        self.assertEqual(resp.status_code, 200)
        model = AIModel.objects.get(provider=provider, model_name="kling-custom")
        self.assertIsNone(model.api_protocol)
        from apps.ai_gateway.protocols import resolve_model_protocol
        self.assertEqual(resolve_model_protocol(provider, model), "kling_async")

    def test_import_legacy_warns_default_type(self):
        provider = self._kling_provider()
        self.client.force_authenticate(self.admin)
        resp = self.client.post(
            f"/api/ai-gateway/providers/{provider.pk}/models/import/",
            {"model_names": ["kling-v1"]}, format="json")
        self.assertIn("legacy_default_type", resp.data["warnings"])
        self.assertFalse(resp.data["conflicts"])

    def test_import_conflicts_do_not_overwrite(self):
        provider = self._kling_provider()
        existing = AIModel.objects.create(
            provider=provider, model_name="kling-v1", display_name="可灵 V1",
            model_type="VIDEO", api_protocol=None)
        self.client.force_authenticate(self.admin)
        url = f"/api/ai-gateway/providers/{provider.pk}/models/import/"

        resp = self.client.post(url, {"models": [
            {"model_name": "kling-v1", "model_type": "IMAGE",
             "api_protocol": "openai_images"},
        ]}, format="json")
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp.data["imported"], [])
        self.assertEqual(len(resp.data["conflicts"]), 1)
        self.assertEqual(resp.data["conflicts"][0]["model_name"], "kling-v1")
        existing.refresh_from_db()
        self.assertEqual(existing.model_type, "VIDEO")
        self.assertIsNone(existing.api_protocol)

        # 同为 VIDEO 但协议不同也不静默覆盖。
        resp = self.client.post(url, {"models": [
            {"model_name": "kling-v1", "model_type": "VIDEO",
             "api_protocol": "openai_videos"},
        ]}, format="json")
        self.assertEqual(len(resp.data["conflicts"]), 1)
        existing.refresh_from_db()
        self.assertIsNone(existing.api_protocol)

    def test_import_protocol_capability_mismatch_400(self):
        provider = self._kling_provider()
        self.client.force_authenticate(self.admin)
        resp = self.client.post(
            f"/api/ai-gateway/providers/{provider.pk}/models/import/",
            {"models": [{"model_name": "bad", "model_type": "LLM",
                         "api_protocol": "edge_speech"}]},
            format="json")
        self.assertEqual(resp.status_code, 400)
        self.assertTrue(str(resp.data["detail"]).startswith(
            "protocol_capability_mismatch:"))
        self.assertFalse(AIModel.objects.filter(model_name="bad").exists())

    def test_import_family_key_and_unknown_protocol_400(self):
        provider = self._kling_provider()
        self.client.force_authenticate(self.admin)
        url = f"/api/ai-gateway/providers/{provider.pk}/models/import/"
        for protocol in ("custom", "not-a-protocol"):
            resp = self.client.post(url, {"models": [
                {"model_name": "bad-protocol", "model_type": "IMAGE",
                 "api_protocol": protocol},
            ]}, format="json")
            self.assertEqual(resp.status_code, 400, protocol)
            self.assertTrue(
                str(resp.data["detail"]).startswith("unknown_protocol:"), protocol)
        self.assertEqual(AIModel.objects.filter(provider=provider).count(), 0)

    def test_import_inherited_provider_protocol_family_mismatch_400(self):
        provider = AIProvider.objects.create(
            name="Anthropic 供应商", provider_type="LLM", adapter_type="openrouter",
            api_protocol="anthropic_messages",
            base_url="https://openrouter.ai/api/v1",
            api_key_encrypted="k", priority=1)
        self.client.force_authenticate(self.admin)
        resp = self.client.post(
            f"/api/ai-gateway/providers/{provider.pk}/models/import/",
            {"models": [{"model_name": "gpt-image-1", "model_type": "IMAGE"}]},
            format="json")
        self.assertEqual(resp.status_code, 400)
        self.assertEqual(resp.data["detail"].split(":", 1)[0],
                         "protocol_capability_mismatch")
        self.assertIn("provider 默认协议", resp.data["detail"])
        self.assertFalse(AIModel.objects.filter(model_name="gpt-image-1").exists())

    def test_import_invalid_gemini_model_name_400(self):
        provider = AIProvider.objects.create(
            name="Gemini 原生", provider_type="LLM", adapter_type="gemini",
            api_protocol="gemini_generate",
            base_url="https://generativelanguage.googleapis.com",
            api_key_encrypted="k", priority=1)
        self.client.force_authenticate(self.admin)
        resp = self.client.post(
            f"/api/ai-gateway/providers/{provider.pk}/models/import/",
            {"models": [{"model_name": "../admin", "model_type": "LLM",
                         "api_protocol": "gemini_generate"}]},
            format="json")
        self.assertEqual(resp.status_code, 400)
        self.assertTrue(str(resp.data["detail"]).startswith("invalid_model_name:"))
        self.assertEqual(AIModel.objects.filter(provider=provider).count(), 0)

    def test_import_counts_match_database(self):
        provider = self._kling_provider()
        AIModel.objects.create(
            provider=provider, model_name="kling-v1", display_name="可灵 V1",
            model_type="VIDEO")
        self.client.force_authenticate(self.admin)
        resp = self.client.post(
            f"/api/ai-gateway/providers/{provider.pk}/models/import/",
            {"models": [
                {"model_name": "kling-v1", "model_type": "VIDEO"},
                {"model_name": "kling-v2", "model_type": "VIDEO"},
                {"model_name": "kling-v2", "model_type": "VIDEO"},
            ]},
            format="json")
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp.data["imported"], ["kling-v2"])
        self.assertEqual(resp.data["skipped"], ["kling-v1", "kling-v2"])
        self.assertEqual(resp.data["failed"], [])
        self.assertEqual(resp.data["conflicts"], [])
        self.assertEqual(AIModel.objects.filter(provider=provider).count(), 2)

    def test_models_endpoint_exposes_existing_models(self):
        provider = self._kling_provider()
        AIModel.objects.create(
            provider=provider, model_name="kling-v1", display_name="可灵 V1",
            model_type="VIDEO", api_protocol="kling_async", is_active=False)
        self.client.force_authenticate(self.admin)
        resp = self.client.get(f"/api/ai-gateway/providers/{provider.pk}/models/")
        self.assertEqual(resp.data["existing"], ["kling-v1"])
        self.assertEqual(resp.data["existing_models"], [{
            "model_name": "kling-v1",
            "model_type": "VIDEO",
            "api_protocol": "kling_async",
            "is_active": False,
        }])
        self.assertFalse(resp.data["models_truncated"])


class ProtocolFieldAPITests(APITestCase):
    def setUp(self):
        self.admin = CustomUser.objects.create_user(
            username="protoadmin", password="Passw0rd!123", is_platform_admin=True)
        self.client.force_authenticate(self.admin)

    def test_provider_protocol_family_mismatch_detail_string(self):
        resp = self.client.post("/api/ai-providers/", {
            "name": "错配供应商",
            "provider_type": "LLM",
            "adapter_type": "openai",
            "api_protocol": "edge_speech",
            # 用公网 IP 字面量，避免测试依赖本机 DNS（IPv6 特殊地址会被 SSRF 校验拒绝）。
            "base_url": "https://8.8.8.8/v1",
            "visibility": "platform",
        }, format="json")
        self.assertEqual(resp.status_code, 400)
        self.assertIsInstance(resp.data["detail"], str)
        self.assertTrue(resp.data["detail"].startswith("protocol_capability_mismatch:"))

    def test_provider_type_patch_revalidates_existing_protocol(self):
        provider = AIProvider.objects.create(
            name="LLM 供应商", provider_type="LLM", adapter_type="openai",
            api_protocol="anthropic_messages",
            base_url="https://api.openai.com/v1", api_key_encrypted="k", priority=1)
        resp = self.client.patch(
            f"/api/ai-providers/{provider.pk}/",
            {"provider_type": "IMAGE"}, format="json")
        self.assertEqual(resp.status_code, 400)
        self.assertIsInstance(resp.data["detail"], str)
        self.assertTrue(resp.data["detail"].startswith("protocol_capability_mismatch:"))

    def test_model_protocol_field_read_write_and_mismatch(self):
        provider = AIProvider.objects.create(
            name="聚合", provider_type="IMAGE", adapter_type="dall_e",
            base_url="https://api.openai.com/v1", api_key_encrypted="k", priority=1)
        resp = self.client.post("/api/ai-models/", {
            "provider": provider.pk,
            "model_name": "gpt-image-1",
            "display_name": "GPT Image 1",
            "model_type": "IMAGE",
            "api_protocol": "openai_images",
        }, format="json")
        self.assertEqual(resp.status_code, 201)
        model_id = resp.data["id"]
        detail = self.client.get(f"/api/ai-models/{model_id}/")
        self.assertEqual(detail.data["api_protocol"], "openai_compat")

        resp = self.client.patch(
            f"/api/ai-models/{model_id}/", {"api_protocol": ""}, format="json")
        self.assertEqual(resp.status_code, 200)
        self.assertIsNone(resp.data["api_protocol"])

        resp = self.client.post("/api/ai-models/", {
            "provider": provider.pk,
            "model_name": "bad-image-protocol",
            "display_name": "Bad",
            "model_type": "IMAGE",
            "api_protocol": "edge_speech",
        }, format="json")
        self.assertEqual(resp.status_code, 400)
        self.assertIsInstance(resp.data["detail"], str)
        self.assertTrue(resp.data["detail"].startswith("protocol_capability_mismatch:"))


class GatewayVideoIntegrationTests(SimpleTestCase):
    """确认 VIDEO 走同步返回 {url} 的假适配器时，gateway._invoke 契约不破（无需改动）。"""

    def test_video_sync_contract(self):
        from apps.ai_gateway.gateway import AIGateway
        from apps.ai_gateway.redis_client import MemoryStore, reset_store

        reset_store()

        class FakeVideoAdapter:
            def image_to_video(self, image_url, parameters=None, *, wait=True):
                return {"url": "http://v/x.mp4", "duration_seconds": 5}

        class _Cfg:
            video_model = None
            video_failover = None

        gateway = AIGateway(adapter_factory=lambda p: FakeVideoAdapter(), store=MemoryStore())
        # 无候选时 router 会走全局 fallback（DB 查询）；SimpleTestCase 无 DB，
        # 因此直接验证 _invoke 分发逻辑。
        result = gateway._invoke(FakeVideoAdapter(), _Model(), "VIDEO",
                                 {"image_url": "http://img/1.png", "duration": 5})
        self.assertEqual(result["url"], "http://v/x.mp4")


class _Model:
    model_name = "kling-v1"
