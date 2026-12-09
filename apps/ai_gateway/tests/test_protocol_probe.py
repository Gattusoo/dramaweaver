"""协议探测测试（P5）：四种 LLM 协议 + 三个目录 + 深探测 + 安全边界。"""
import json
from unittest.mock import patch

import httpx
from django.test import SimpleTestCase, override_settings
from rest_framework.test import APITestCase

from apps.ai_gateway.models import AIModel, AIProvider
from apps.ai_gateway.probe import run_probe
from apps.core.system.models import CustomUser, UserRole


def _json_response(payload, status_code=200, request=None):
    return httpx.Response(status_code, json=payload,
                          request=request or httpx.Request("GET", "https://example.com"))


class _ProbeClientPatcher:
    """patch http 层 httpx.Client 为 MockTransport；记录 check_url/请求。"""

    def __init__(self, handler, record_check_url=None):
        self.transport = httpx.MockTransport(handler)
        self._real = httpx.Client
        self.checked = [] if record_check_url is None else record_check_url

    def _factory(self, *args, **kwargs):
        kwargs.pop("transport", None)
        kwargs.pop("follow_redirects", None)
        return self._real(transport=self.transport, **kwargs)

    def _check_url(self, url):
        self.checked.append(url)

    def __enter__(self):
        self._p_client = patch("apps.ai_gateway.http.httpx.Client", self._factory)
        self._p_check_url = patch("apps.ai_gateway.http.check_url", self._check_url)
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


def _default_handler(*, chat=None, responses=None, messages=None, models=None,
                     v1_models=None, gemini=None):
    """按请求路径/认证头路由的通用 fake 端点。"""
    def handler(request):
        path = request.url.path
        headers = request.headers
        if path.endswith("/chat/completions"):
            return chat(request) if callable(chat) else (
                chat if chat is not None else _json_response({}, 404, request))
        if path.endswith("/responses"):
            return responses(request) if callable(responses) else (
                responses if responses is not None else _json_response({}, 404, request))
        if path.endswith("/v1/messages"):
            return messages(request) if callable(messages) else (
                messages if messages is not None else _json_response({}, 404, request))
        if path.endswith("/v1beta/models"):
            return gemini(request) if callable(gemini) else (
                gemini if gemini is not None else _json_response({}, 404, request))
        if path.endswith("/models"):
            if "x-api-key" in headers:
                return v1_models(request) if callable(v1_models) else (
                    v1_models if v1_models is not None else _json_response({"data": []}, 200, request))
            return models(request) if callable(models) else (
                models if models is not None else _json_response({"data": []}, 200, request))
        return _json_response({}, 404, request)
    return handler


class ProbeCoreTests(SimpleTestCase):
    def test_mixed_endpoint_probe(self):
        def chat(request):
            return _json_response(
                {"error": {"message": "you must provide a model parameter",
                           "type": "invalid_request_error"}}, 400, request)

        def gemini(request):
            return _json_response({"models": [{
                "name": "models/gemini-2.5-flash",
                "displayName": "Gemini 2.5 Flash",
                "inputTokenLimit": 1000000,
                "outputTokenLimit": 8192,
                "supportedGenerationMethods": ["generateContent"],
            }]}, 200, request)

        handler = _default_handler(
            chat=chat, gemini=gemini,
            models=lambda r: _json_response({"data": [{"id": "gpt-4o-mini"}]}, 200, r),
            v1_models=lambda r: _json_response({}, 404, r),
        )
        with _ProbeClientPatcher(handler):
            result = run_probe("https://aggregator.example/v1", "sk-x", visibility="platform")
        statuses = {p["protocol"]: p["status"] for p in result["probes"]}
        self.assertEqual(statuses["openai_chat"], "compatible")
        self.assertEqual(statuses["openai_responses"], "not_found")
        self.assertEqual(statuses["anthropic_messages"], "not_found")
        self.assertEqual(statuses["gemini_generate"], "compatible")
        self.assertEqual({p["family"] for p in result["probes"]}, {"LLM"})
        names = {m["model_name"] for m in result["models"]}
        self.assertEqual(names, {"gpt-4o-mini", "gemini-2.5-flash"})
        self.assertEqual(result["models_source"], ["openai_catalog", "gemini_catalog"])
        self.assertIn("openai_compat", result["recommendation"])
        self.assertIn("gemini_generate", result["recommendation"])

    def test_catalog_auth_headers(self):
        seen = []

        def handler(request):
            path = request.url.path
            headers = request.headers
            if path.endswith("/chat/completions"):
                seen.append(("chat", headers.get("authorization")))
                return _json_response({"error": {"message": "model required"}}, 400, request)
            if path.endswith("/v1/messages"):
                seen.append(("messages", headers.get("x-api-key"),
                             headers.get("anthropic-version")))
                return _json_response({}, 404, request)
            if path.endswith("/v1beta/models"):
                seen.append(("gemini", headers.get("x-goog-api-key")))
                return _json_response({"models": []}, 200, request)
            if path.endswith("/models"):
                if "x-api-key" in headers:
                    seen.append(("v1_models", headers.get("x-api-key"),
                                 headers.get("anthropic-version")))
                    return _json_response({"data": [{"id": "claude-3"}]}, 200, request)
                seen.append(("models", headers.get("authorization")))
                return _json_response({"data": [{"id": "gpt-4o"}]}, 200, request)
            return _json_response({}, 404, request)

        with _ProbeClientPatcher(handler):
            run_probe("https://api.example.com/v1", "sk-abc", visibility="platform")
        self.assertIn(("chat", "Bearer sk-abc"), seen)
        self.assertIn(("models", "Bearer sk-abc"), seen)
        self.assertIn(("v1_models", "sk-abc", "2023-06-01"), seen)
        self.assertIn(("gemini", "sk-abc"), seen)

    def test_gemini_catalog_limits_and_suggestions(self):
        def gemini(request):
            return _json_response({"models": [{
                "name": "models/gemini-2.5-pro",
                "inputTokenLimit": 2000000,
                "outputTokenLimit": 65536,
                "supportedGenerationMethods": ["generateContent"],
            }]}, 200, request)

        with _ProbeClientPatcher(_default_handler(gemini=gemini)):
            result = run_probe("https://generativelanguage.googleapis.com/v1beta", "k",
                               visibility="platform")
        model = next(m for m in result["models"] if m["model_name"] == "gemini-2.5-pro")
        self.assertEqual(model["suggested_model_type"], "LLM")
        self.assertEqual(model["suggested_protocol"], "gemini_generate")
        self.assertEqual(model["capabilities"]["limits"]["context_window"], 2000000)
        self.assertEqual(model["capabilities"]["limits"]["max_output_tokens"], 65536)

    def test_auth_classification(self):
        def gemini(request):
            return _json_response({"error": {
                "code": 400, "message": "API key not valid",
                "status": "INVALID_ARGUMENT",
                "details": [{"reason": "API_KEY_INVALID"}]}}, 400, request)

        handler = _default_handler(
            chat=lambda r: _json_response({}, 401, r),
            messages=lambda r: _json_response({}, 401, r),
            gemini=gemini,
        )
        with _ProbeClientPatcher(handler):
            result = run_probe("https://x.example/v1", "bad", visibility="platform")
        statuses = {p["protocol"]: p["status"] for p in result["probes"]}
        self.assertEqual(statuses["openai_chat"], "auth_required")
        self.assertEqual(statuses["anthropic_messages"], "auth_required")
        self.assertEqual(statuses["gemini_generate"], "auth_required")

    def test_quota_limited_not_unsupported(self):
        def chat(request):
            return _json_response({"error": {"message": "Insufficient quota",
                                             "code": "insufficient_quota"}}, 402, request)

        def gemini(request):
            return _json_response({"models": [{
                "name": "models/gemini-2.5-flash",
                "supportedGenerationMethods": ["generateContent"]}]}, 200, request)

        with _ProbeClientPatcher(_default_handler(chat=chat, gemini=gemini)):
            result = run_probe("https://x.example/v1", "k", visibility="platform")
        chat_probe = next(p for p in result["probes"] if p["protocol"] == "openai_chat")
        self.assertEqual(chat_probe["status"], "quota_limited")
        self.assertEqual(chat_probe["evidence"], "insufficient_quota")
        self.assertIn("openai_compat", result["recommendation"])
        self.assertEqual(result["recommendation_limited"], ["openai_compat"])

    def test_rate_limit_evidence(self):
        def chat(request):
            return _json_response({"error": {"message": "rate limit exceeded"}}, 429, request)
        with _ProbeClientPatcher(_default_handler(chat=chat)):
            result = run_probe("https://x.example/v1", "k", visibility="platform")
        chat_probe = next(p for p in result["probes"] if p["protocol"] == "openai_chat")
        self.assertEqual(chat_probe["status"], "quota_limited")
        self.assertEqual(chat_probe["evidence"], "rate_limited")

    def test_v1_models_does_not_prove_anthropic(self):
        handler = _default_handler(
            messages=lambda r: _json_response({}, 404, r),
            v1_models=lambda r: _json_response({"data": [{"id": "claude-3"}]}, 200, r),
        )
        with _ProbeClientPatcher(handler):
            result = run_probe("https://gw.example", "k", visibility="platform")
        anthropic = next(p for p in result["probes"]
                         if p["protocol"] == "anthropic_messages")
        self.assertEqual(anthropic["status"], "not_found")
        self.assertIn("v1_catalog", result["models_source"])
        claude = next(m for m in result["models"] if m["model_name"] == "claude-3")
        self.assertIsNone(claude["suggested_protocol"])

    def test_base_url_version_dedup(self):
        paths = []

        def handler(request):
            paths.append(request.url.path)
            if request.url.path == "/v1/messages":
                return _json_response({"type": "error", "error": {
                    "type": "invalid_request_error", "message": "model required"}}, 400, request)
            if request.url.path == "/v1/models":
                return _json_response({"data": []}, 200, request)
            return _json_response({}, 404, request)

        with _ProbeClientPatcher(handler):
            run_probe("https://api.anthropic.com/v1", "k", visibility="platform")
        self.assertIn("/v1/messages", paths)
        self.assertNotIn("/v1/v1/messages", paths)
        self.assertNotIn("/v1/v1/models", paths)

        paths.clear()

        def gemini_handler(request):
            paths.append(request.url.path)
            if request.url.path == "/v1beta/models":
                return _json_response({"models": []}, 200, request)
            return _json_response({}, 404, request)

        with _ProbeClientPatcher(gemini_handler):
            run_probe("https://generativelanguage.googleapis.com/v1beta", "k",
                      visibility="platform")
        self.assertIn("/v1beta/models", paths)
        self.assertNotIn("/v1beta/v1beta/models", paths)

    def test_pagination_merges_and_truncation(self):
        calls = {"gemini": 0}

        def gemini(request):
            calls["gemini"] += 1
            token = request.url.params.get("pageToken")
            if not token:
                return _json_response({
                    "models": [{"name": "models/gemini-a",
                                "supportedGenerationMethods": ["generateContent"]}],
                    "nextPageToken": "t1"}, 200, request)
            return _json_response({
                "models": [{"name": "models/gemini-b",
                            "supportedGenerationMethods": ["generateContent"]}]}, 200, request)

        with _ProbeClientPatcher(_default_handler(gemini=gemini)):
            result = run_probe("https://x.example", "k", visibility="platform")
        names = {m["model_name"] for m in result["models"]}
        self.assertEqual(names, {"gemini-a", "gemini-b"})
        self.assertFalse(result["models_truncated"])
        self.assertEqual(calls["gemini"], 2)

    def test_pagination_max_pages_marks_truncated(self):
        calls = {"gemini": 0}

        def gemini(request):
            calls["gemini"] += 1
            index = calls["gemini"]
            return _json_response({
                "models": [{"name": f"models/gemini-{index}",
                            "supportedGenerationMethods": ["generateContent"]}],
                "nextPageToken": f"t{index}"}, 200, request)

        with _ProbeClientPatcher(_default_handler(gemini=gemini)):
            result = run_probe("https://x.example", "k", visibility="platform")
        self.assertEqual(calls["gemini"], 4)
        self.assertTrue(result["models_truncated"])

    def test_all_not_found_custom_openai_then_manual(self):
        def all_404(request):
            return _json_response({}, 404, request)

        def models_ok(request):
            return _json_response({"data": [{"id": "m1"}]}, 200, request)

        with _ProbeClientPatcher(_default_handler(
                chat=all_404, responses=all_404, messages=all_404, gemini=all_404,
                models=models_ok, v1_models=all_404)):
            result = run_probe("https://x.example/v1", "k", visibility="platform")
        self.assertEqual(result["recommendation"], "openai_compat")

        with _ProbeClientPatcher(_default_handler(
                chat=all_404, responses=all_404, messages=all_404, gemini=all_404,
                models=all_404, v1_models=all_404)):
            result = run_probe("https://x.example/v1", "k", visibility="platform")
        self.assertEqual(result["recommendation"], "manual")
        self.assertIn("base_url_may_miss_version", result["warnings"])

    def test_base_url_may_miss_version_requires_chat_and_models_404(self):
        # responses 单独 404 不触发
        def not_found(request):
            return _json_response({}, 404, request)

        with _ProbeClientPatcher(_default_handler(
                chat=lambda r: _json_response(
                    {"error": {"message": "model required"}}, 400, r),
                responses=not_found, models=not_found)):
            result = run_probe("https://api.openai.com", "k", visibility="platform")
        self.assertNotIn("base_url_may_miss_version", result["warnings"])

    def test_gemini_only_embedding_warns(self):
        def gemini(request):
            return _json_response({"models": [{
                "name": "models/text-embedding-004",
                "supportedGenerationMethods": ["embedContent"]}]}, 200, request)

        with _ProbeClientPatcher(_default_handler(gemini=gemini)):
            result = run_probe("https://x.example/v1beta", "k", visibility="platform")
        gemini_probe = next(p for p in result["probes"]
                            if p["protocol"] == "gemini_generate")
        self.assertEqual(gemini_probe["status"], "compatible")
        self.assertIn("probe_no_generative_model", result["warnings"])
        self.assertFalse(any(m["model_name"] == "text-embedding-004"
                             for m in result["models"]))

    def test_post_200_is_unsupported(self):
        def chat(request):
            return _json_response({"ok": True}, 200, request)
        with _ProbeClientPatcher(_default_handler(chat=chat)):
            result = run_probe("https://x.example/v1", "k", visibility="platform")
        chat_probe = next(p for p in result["probes"] if p["protocol"] == "openai_chat")
        self.assertEqual(chat_probe["status"], "unsupported")
        self.assertEqual(chat_probe["evidence"], "accepted_empty_request")
        self.assertIn("use_deep_probe", result["warnings"])

    def test_request_budget_shallow(self):
        calls = []

        def handler(request):
            calls.append((request.method, request.url.path))
            return _json_response({"error": {"message": "model required"}}, 400, request) \
                if request.method == "POST" else _json_response({"data": []}, 200, request)

        with _ProbeClientPatcher(handler):
            run_probe("https://x.example/v1", "k", visibility="platform")
        # 3 POST + 3 GET 基础预算（gemini 目录兼任 gemini 探测）
        self.assertLessEqual(len([c for c in calls if c[0] == "POST"]), 3)
        self.assertLessEqual(len(calls), 6)


class DeepProbeTests(SimpleTestCase):
    def _compatible_chat_handler(self, deep_handler):
        def chat(request):
            if request.method == "POST" and b'"max_tokens"' in request.content:
                return deep_handler(request)
            return _json_response({"error": {"message": "model required"}}, 400, request)
        return chat

    def test_deep_explicit_model_success(self):
        def deep(request):
            body = json.loads(request.content)
            self.assertEqual(body["model"], "gpt-4o-mini")
            self.assertEqual(body["max_tokens"], 1)
            return _json_response({"choices": []}, 200, request)

        with _ProbeClientPatcher(_default_handler(
                chat=self._compatible_chat_handler(deep))):
            result = run_probe("https://x.example/v1", "k", visibility="platform",
                               deep=True, deep_model="gpt-4o-mini")
        row = next(p for p in result["probes"] if p["protocol"] == "openai_chat")
        self.assertTrue(row["usable"])
        self.assertEqual(row["deep_status"], "usable")
        self.assertEqual(row["deep_model"], "gpt-4o-mini")

    def test_deep_without_catalog_unavailable(self):
        def chat(request):
            return _json_response({"error": {"message": "model required"}}, 400, request)

        with _ProbeClientPatcher(_default_handler(chat=chat)):
            result = run_probe("https://x.example/v1", "k", visibility="platform", deep=True)
        row = next(p for p in result["probes"] if p["protocol"] == "openai_chat")
        self.assertEqual(row["deep_status"], "unavailable")
        self.assertNotIn("usable", row)
        self.assertNotIn("deep_model", row)

    def test_deep_skipped_states(self):
        handler = _default_handler(
            chat=lambda r: _json_response({}, 401, r),
            responses=lambda r: _json_response({"error": {"message": "quota"}}, 402, r),
            messages=lambda r: _json_response({}, 404, r),
        )
        with _ProbeClientPatcher(handler):
            result = run_probe("https://x.example/v1", "k", visibility="platform", deep=True)
        by_protocol = {p["protocol"]: p for p in result["probes"]}
        self.assertEqual(by_protocol["openai_chat"]["deep_status"], "deep_skipped_auth")
        self.assertEqual(by_protocol["openai_responses"]["deep_status"], "deep_skipped_quota")
        self.assertEqual(by_protocol["anthropic_messages"]["deep_status"],
                         "deep_skipped_incompatible")
        self.assertNotIn("usable", by_protocol["openai_chat"])

    def test_deep_responses_uses_max_output_tokens(self):
        def responses(request):
            if b'"max_output_tokens"' in request.content:
                return _json_response({"output": []}, 200, request)
            return _json_response({"error": {"message": "model required"}}, 400, request)

        with _ProbeClientPatcher(_default_handler(responses=responses,
                                                  models=lambda r: _json_response(
                                                      {"data": [{"id": "gpt-4o-mini"}]}, 200, r))):
            result = run_probe("https://x.example/v1", "k", visibility="platform",
                               deep=True, deep_model="gpt-4o-mini")
        row = next(p for p in result["probes"] if p["protocol"] == "openai_responses")
        self.assertTrue(row["usable"])

    def test_deep_gemini_skips_unsafe_catalog_names(self):
        generate_calls = []

        def gemini(request):
            if "generateContent" in request.url.path:
                generate_calls.append(request.url.path)
                return _json_response({}, 200, request)
            return _json_response({"models": [{
                "name": "models/../admin",
                "supportedGenerationMethods": ["generateContent"]}]}, 200, request)

        with _ProbeClientPatcher(_default_handler(gemini=gemini)):
            result = run_probe("https://x.example/v1beta", "k", visibility="platform", deep=True)
        row = next(p for p in result["probes"] if p["protocol"] == "gemini_generate")
        self.assertEqual(row["deep_status"], "unavailable")
        self.assertEqual(generate_calls, [])


class ProbeAPITests(APITestCase):
    def setUp(self):
        self.admin = CustomUser.objects.create_user(
            username="probeadmin", password="Passw0rd!123", is_platform_admin=True)
        self.user = CustomUser.objects.create_user(
            username="probeuser", password="Passw0rd!123", role=UserRole.PRODUCER)
        self.url_saved = "/api/ai-gateway/providers/{}/probe/"
        self.url_unsaved = "/api/ai-gateway/providers/probe/"

    def _handler(self, request):
        path = request.url.path
        if path.endswith("/chat/completions"):
            return _json_response({"error": {"message": "model required"}}, 400, request)
        if path.endswith("/v1beta/models"):
            return _json_response({"models": []}, 200, request)
        if path.endswith("/models"):
            return _json_response({"data": [{"id": "m1"}]}, 200, request)
        return _json_response({}, 404, request)

    def test_unsaved_probe_no_persistence_and_no_key_echo(self):
        self.client.force_authenticate(self.admin)
        with _ProbeClientPatcher(self._handler):
            resp = self.client.post(self.url_unsaved, {
                "base_url": "https://agg.example/v1",
                "api_key": "super-secret-key",
                "visibility": "platform",
            }, format="json")
        self.assertEqual(resp.status_code, 200, resp.data)
        self.assertEqual(resp.data["visibility"], "platform")
        self.assertNotIn("super-secret-key", json.dumps(resp.data, ensure_ascii=False))
        self.assertEqual(AIProvider.objects.count(), 0)
        self.assertEqual(AIModel.objects.count(), 0)

    def test_saved_probe_echo_visibility_and_readonly(self):
        provider = AIProvider.objects.create(
            name="p", provider_type="LLM", adapter_type="openai",
            base_url="https://agg.example/v1", api_key_encrypted="k",
            api_protocol="openai_chat", visibility="platform")
        model = AIModel.objects.create(provider=provider, model_name="m1",
                                       display_name="m1", model_type="LLM")
        self.client.force_authenticate(self.admin)
        with _ProbeClientPatcher(self._handler):
            resp = self.client.post(self.url_saved.format(provider.pk), {}, format="json")
        self.assertEqual(resp.status_code, 200, resp.data)
        self.assertEqual(resp.data["visibility"], "platform")
        provider.refresh_from_db()
        self.assertEqual(provider.api_protocol, "openai_chat")
        self.assertEqual(provider.protocol_config, {})
        self.assertEqual(list(provider.models.values_list("pk", flat=True)), [model.pk])

    def test_saved_custom_without_platform_key_returns_no_credential(self):
        provider = AIProvider.objects.create(
            name="custom", provider_type="LLM", adapter_type="openai",
            base_url="https://custom.example/v1", api_key_encrypted="",
            visibility="custom", created_by=self.admin)
        self.client.force_authenticate(self.admin)
        resp = self.client.post(self.url_saved.format(provider.pk), {}, format="json")
        self.assertEqual(resp.status_code, 400)
        self.assertIn("no_credential", resp.data["detail"])

    def test_invalid_probe_target(self):
        self.client.force_authenticate(self.admin)
        for body in (
            {"base_url": "", "visibility": "platform"},
            {"base_url": "ftp://x.example", "visibility": "platform"},
            {"base_url": "https://x.example", "visibility": "weird"},
        ):
            resp = self.client.post(self.url_unsaved, body, format="json")
            self.assertEqual(resp.status_code, 400, body)
            self.assertIn("invalid_probe_target", resp.data["detail"])

    def test_invalid_deep_model(self):
        self.client.force_authenticate(self.admin)
        for value in ("../admin", "a/b", "", None, "a b"):
            resp = self.client.post(self.url_unsaved, {
                "base_url": "https://x.example/v1",
                "api_key": "k",
                "visibility": "platform",
                "deep": True,
                "deep_model": value,
            }, format="json")
            self.assertEqual(resp.status_code, 400, value)
            self.assertIn("invalid_deep_model", resp.data["detail"])

    def test_probe_permissions(self):
        for url, body in (
            (self.url_unsaved, {"base_url": "https://x.example/v1",
                                "api_key": "k", "visibility": "platform"}),
            (self.url_saved.format(1), {}),
        ):
            resp = self.client.post(url, body, format="json")
            self.assertEqual(resp.status_code, 401)
            self.client.force_authenticate(self.user)
            resp = self.client.post(url, body, format="json")
            self.assertEqual(resp.status_code, 403)
            self.client.force_authenticate(None)

    @override_settings(SAFE_FETCH_ALLOWED_HOSTS=["internal.example"])
    def test_unsaved_probe_does_not_use_whitelist(self):
        self.client.force_authenticate(self.admin)
        patcher = _ProbeClientPatcher(self._handler)
        with patcher:
            resp = self.client.post(self.url_unsaved, {
                "base_url": "https://internal.example/v1",
                "api_key": "k",
                "visibility": "platform",
            }, format="json")
        self.assertEqual(resp.status_code, 200, resp.data)
        self.assertTrue(any("internal.example" in url for url in patcher.checked),
                        patcher.checked)

    @override_settings(SAFE_FETCH_ALLOWED_HOSTS=["internal.example"])
    def test_saved_probe_still_uses_whitelist(self):
        provider = AIProvider.objects.create(
            name="internal", provider_type="LLM", adapter_type="openai",
            base_url="https://internal.example/v1", api_key_encrypted="k",
            visibility="platform")
        self.client.force_authenticate(self.admin)
        patcher = _ProbeClientPatcher(self._handler)
        with patcher:
            resp = self.client.post(self.url_saved.format(provider.pk), {}, format="json")
        self.assertEqual(resp.status_code, 200, resp.data)
        self.assertEqual(patcher.checked, [])
