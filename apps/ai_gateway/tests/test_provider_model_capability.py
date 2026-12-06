"""P2/P3 生命周期与混合模态纵向 smoke（task 6.1/3.6/4.8）。"""
import json
from io import StringIO
from unittest.mock import patch

import httpx
from django.core.management import call_command
from django.db import IntegrityError, transaction
from django.test import TestCase
from rest_framework.test import APITestCase

from apps.ai_gateway.adapters import (
    OpenAICompatImageAdapter,
    OpenAICompatLLMAdapter,
    OpenAICompatTTSAdapter,
    OpenAIVideosAdapter,
    build_adapter,
)
from apps.ai_gateway.lifecycle import model_references
from apps.ai_gateway.model_catalog import fetch_provider_models, import_provider_models
from apps.ai_gateway.models import AIModel, AIProvider
from apps.ai_gateway.tests.test_model_discovery import _CatalogClientPatcher
from apps.core.system.models import CustomUser
from apps.creation.models import AgentConfig


def _admin():
    return CustomUser.objects.create_user(
        username="capadmin", password="Passw0rd!123", is_platform_admin=True)


def _provider(**kw):
    defaults = {"name": "p", "provider_type": "LLM", "adapter_type": "openai",
                "base_url": "https://api.example.com/v1", "api_key_encrypted": "k"}
    defaults.update(kw)
    return AIProvider.objects.create(**defaults)


def _model(provider, name="m", model_type="LLM", **kw):
    return AIModel.objects.create(
        provider=provider, model_name=name, display_name=name,
        model_type=model_type, **kw)


class ModelLifecycleTests(APITestCase):
    def setUp(self):
        self.admin = _admin()
        self.provider = _provider()

    def test_unique_constraint_database(self):
        _model(self.provider, "dup")
        with self.assertRaises(IntegrityError), transaction.atomic():
            _model(self.provider, "dup")

    def test_unique_serializer_400(self):
        _model(self.provider, "dup")
        self.client.force_authenticate(self.admin)
        resp = self.client.post("/api/ai-models/", {
            "provider": self.provider.pk, "model_name": "dup",
            "display_name": "Dup", "model_type": "LLM"}, format="json")
        self.assertEqual(resp.status_code, 400)
        self.assertIn("unique", str(resp.data))

    def test_delete_referenced_409(self):
        model = _model(self.provider, "used")
        config = AgentConfig.objects.create(
            name="cfg", created_by=self.admin, llm_model=model)
        self.client.force_authenticate(self.admin)
        resp = self.client.delete(f"/api/ai-models/{model.pk}/")
        self.assertEqual(resp.status_code, 409)
        self.assertIn("model_in_use", resp.data["detail"])
        fields = [ref["field"] for ref in resp.data["references"]]
        self.assertIn("llm_model", fields)
        self.assertTrue(AIModel.objects.filter(pk=model.pk).exists())
        self.assertEqual(config.pk, resp.data["references"][0]["config_id"])

    def test_delete_references_cover_failover_and_assistant_slots(self):
        model = _model(self.provider, "used2")
        AgentConfig.objects.create(
            name="cfg2", created_by=self.admin,
            llm_failover=[model.pk], assistant_models={"small": model.pk})
        refs = model_references(model)
        fields = {r["field"] for r in refs}
        self.assertIn("llm_failover", fields)
        self.assertIn("assistant_models.small", fields)

    def test_delete_unreferenced_204(self):
        model = _model(self.provider, "free")
        self.client.force_authenticate(self.admin)
        resp = self.client.delete(f"/api/ai-models/{model.pk}/")
        self.assertEqual(resp.status_code, 204)
        self.assertFalse(AIModel.objects.filter(pk=model.pk).exists())

    def test_bulk_enable_disable_idempotent(self):
        a, b = _model(self.provider, "a"), _model(self.provider, "b")
        a.is_active = False
        a.save(update_fields=["is_active"])
        self.client.force_authenticate(self.admin)
        resp = self.client.post("/api/ai-models/bulk/", {
            "ids": [a.pk, b.pk], "action": "enable"}, format="json")
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(set(resp.data["updated"]), {a.pk, b.pk})
        a.refresh_from_db()
        b.refresh_from_db()
        self.assertTrue(a.is_active)
        self.assertTrue(b.is_active)
        # 幂等：重复 enable 不报错
        resp = self.client.post("/api/ai-models/bulk/", {
            "ids": [a.pk], "action": "enable"}, format="json")
        self.assertEqual(resp.status_code, 200)

    def test_bulk_delete_blocked_and_deleted(self):
        used = _model(self.provider, "used3")
        free = _model(self.provider, "free3")
        AgentConfig.objects.create(name="c3", created_by=self.admin, llm_model=used)
        self.client.force_authenticate(self.admin)
        resp = self.client.post("/api/ai-models/bulk/", {
            "ids": [used.pk, free.pk], "action": "delete"}, format="json")
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp.data["deleted"], [free.pk])
        self.assertEqual(resp.data["blocked"][0]["id"], used.pk)
        self.assertIn("references", resp.data["blocked"][0])

    def test_disable_does_not_remove_reference_protection(self):
        model = _model(self.provider, "dis")
        AgentConfig.objects.create(name="c4", created_by=self.admin, llm_model=model)
        self.client.force_authenticate(self.admin)
        self.client.post("/api/ai-models/bulk/", {
            "ids": [model.pk], "action": "disable"}, format="json")
        resp = self.client.delete(f"/api/ai-models/{model.pk}/")
        self.assertEqual(resp.status_code, 409)

    def test_bulk_requires_admin(self):
        model = _model(self.provider, "perm")
        payload = {"ids": [model.pk], "action": "disable"}
        self.client.force_authenticate(None)
        resp = self.client.post("/api/ai-models/bulk/", payload, format="json")
        self.assertIn(resp.status_code, (401, 403))
        user = CustomUser.objects.create_user(
            username="plainuser", password="Passw0rd!123")
        self.client.force_authenticate(user)
        resp = self.client.post("/api/ai-models/bulk/", payload, format="json")
        self.assertEqual(resp.status_code, 403)
        model.refresh_from_db()
        self.assertTrue(model.is_active)


class SupportedAdaptersEndpointTests(APITestCase):
    def test_admin_sees_protocol_groups(self):
        from apps.ai_gateway.protocols import PROTOCOLS

        self.client.force_authenticate(_admin())
        resp = self.client.get("/api/ai-gateway/adapters/")
        self.assertEqual(resp.status_code, 200)
        data = _unwrap(resp)
        self.assertEqual(data["count"], len(PROTOCOLS))
        self.assertNotIn("adapters", data)
        self.assertTrue({p["protocol"] for p in data["protocols"]["LLM"]} >= {
            "openai_chat", "openai_responses", "anthropic_messages", "gemini_generate"})
        self.assertIn("openai_images", {p["protocol"] for p in data["protocols"]["IMAGE"]})

    def test_non_admin_403(self):
        self.client.force_authenticate(CustomUser.objects.create_user(
            username="adaptersuser", password="Passw0rd!123"))
        resp = self.client.get("/api/ai-gateway/adapters/")
        self.assertEqual(resp.status_code, 403)


def _unwrap(resp):
    body = resp.json()
    if isinstance(body, dict) and "data" in body and "code" in body:
        return body["data"]
    return body


class ProviderProtocolWriteTests(APITestCase):
    def setUp(self):
        self.client.force_authenticate(_admin())

    def _post(self, **extra):
        body = {
            "name": "proto-provider",
            "provider_type": "LLM",
            "base_url": "https://api.example.com/v1",
            "api_key_encrypted": "k",
            "visibility": "platform",
        }
        body.update(extra)
        return self.client.post("/api/ai-providers/", body, format="json")

    def test_adapter_type_normalized_to_api_protocol(self):
        resp = self._post(adapter_type="openai")
        self.assertEqual(resp.status_code, 201, resp.content)
        data = _unwrap(resp)
        self.assertEqual(data["api_protocol"], "openai_chat")
        self.assertEqual(data["adapter_type"], "openai")
        self.assertEqual(
            AIProvider.objects.get(pk=data["id"]).api_protocol, "openai_chat")

    def test_adapter_type_conflict_400(self):
        resp = self._post(adapter_type="openai", api_protocol="anthropic_messages")
        self.assertEqual(resp.status_code, 400)
        self.assertIn("protocol_conflict", str(resp.data))

    def test_protocol_config_only_for_custom_openai(self):
        resp = self._post(adapter_type="openai",
                          protocol_config={"chat_path": "/v2/chat"})
        self.assertEqual(resp.status_code, 400)
        self.assertIn("protocol_config", str(resp.data))
        resp = self._post(adapter_type="custom_openai",
                          protocol_config={"chat_path": "/v2/chat"})
        self.assertEqual(resp.status_code, 201, resp.content)
        data = _unwrap(resp)
        self.assertEqual(data["protocol_config"]["chat_path"], "/v2/chat")


class ModelProtocolWriteTests(APITestCase):
    def setUp(self):
        self.client.force_authenticate(_admin())
        self.provider = _provider()

    def _post(self, **extra):
        body = {
            "provider": self.provider.pk,
            "model_name": "proto-model",
            "display_name": "Proto",
            "model_type": "LLM",
        }
        body.update(extra)
        return self.client.post("/api/ai-models/", body, format="json")

    def test_model_adapter_type_normalized_to_api_protocol(self):
        resp = self._post(adapter_type="openai")
        self.assertEqual(resp.status_code, 201, resp.content)
        data = _unwrap(resp)
        self.assertEqual(data["api_protocol"], "openai_chat")
        self.assertEqual(
            AIModel.objects.get(pk=data["id"]).api_protocol, "openai_chat")

    def test_model_adapter_type_conflict_400(self):
        resp = self._post(adapter_type="openai", api_protocol="anthropic_messages")
        self.assertEqual(resp.status_code, 400)
        self.assertIn("protocol_conflict", str(resp.data))


class AuditCommandTests(TestCase):
    def setUp(self):
        self.admin = _admin()

    def test_audit_reports_issues(self):
        provider = _provider(name="gem", adapter_type="gemini", provider_type="LLM",
                             api_protocol="gemini_generate")
        _model(provider, "../admin")
        referenced = _model(provider, "used")
        AgentConfig.objects.create(name="c", created_by=self.admin, llm_model=referenced)
        out = StringIO()
        call_command("audit_model_capabilities", "--json", stdout=out)
        payload = json.loads(out.getvalue())
        codes = {issue["code"] for issue in payload["issues"]}
        self.assertIn("model_in_use", codes)
        self.assertIn("invalid_model_name", codes)
        self.assertIn("models", payload)

    def test_audit_provider_filter(self):
        p1 = _provider(name="p1")
        _provider(name="p2", adapter_type="openai")
        _model(p1, "m1")
        out = StringIO()
        call_command("audit_model_capabilities", "--provider", str(p1.pk), "--json",
                     stdout=out)
        payload = json.loads(out.getvalue())
        self.assertEqual(payload["models"], 1)
        self.assertEqual(payload["providers"], 1)


class ProviderTestEndpointTests(APITestCase):
    def setUp(self):
        self.admin = _admin()
        self.client.force_authenticate(self.admin)
        self.provider = _provider(name="pt", provider_type="LLM")

    def test_model_id_echo_and_protocol(self):
        model = _model(self.provider, "resp-model",
                       api_protocol="openai_responses")
        with patch("apps.ai_gateway.views.build_adapter") as mock_build:
            mock_build.return_value.generate.return_value = {"text": "pong"}
            resp = self.client.post(
                f"/api/ai-gateway/providers/{self.provider.pk}/test/",
                {"model_id": model.pk}, format="json")
        self.assertEqual(resp.status_code, 200, resp.data)
        self.assertTrue(resp.data["success"])
        self.assertEqual(resp.data["model_id"], model.pk)
        self.assertEqual(resp.data["model_name"], "resp-model")
        self.assertEqual(resp.data["model_type"], "LLM")
        self.assertEqual(resp.data["api_protocol"], "openai_responses")
        mock_build.assert_called_once()
        kwargs = mock_build.call_args.kwargs
        self.assertEqual(kwargs["model"], model)
        self.assertEqual(kwargs["capability"], "LLM")

    def test_model_id_wrong_provider_400(self):
        other = _provider(name="other")
        model = _model(other, "foreign")
        resp = self.client.post(
            f"/api/ai-gateway/providers/{self.provider.pk}/test/",
            {"model_id": model.pk}, format="json")
        self.assertEqual(resp.status_code, 400)
        self.assertIn("model_not_found", resp.data["detail"])

    def test_no_matching_provider_type_model(self):
        _model(self.provider, "img", model_type="IMAGE")
        resp = self.client.post(
            f"/api/ai-gateway/providers/{self.provider.pk}/test/", {}, format="json")
        self.assertFalse(resp.data["success"])
        self.assertIn("no_model_for_provider_type", resp.data["error"])


class MixedModalSmokeTests(TestCase):
    """发现 → 显式导入 → 配方引用 → 协议分发（task 4.8）。"""

    def setUp(self):
        self.admin = _admin()
        self.provider = _provider(name="agg", provider_type="LLM",
                                  adapter_type="openai", base_url="https://agg.example/v1")

    def _handler(self, request):
        if request.url.path == "/v1/models":
            return httpx.Response(200, json={"data": [
                {"id": "gpt-4o"},
                {"id": "dall-e-3"},
                {"id": "tts-1"},
                {"id": "sora-2"},
            ]}, request=request)
        return httpx.Response(404, json={}, request=request)

    def test_discover_import_reference_and_adapter_dispatch(self):
        with _CatalogClientPatcher(self._handler):
            catalog = fetch_provider_models(self.provider)
            by_name = {m["model_name"]: m for m in catalog["models"]}
            self.assertEqual(by_name["gpt-4o"]["suggested_model_type"], "LLM")
            self.assertEqual(by_name["dall-e-3"]["suggested_model_type"], "IMAGE")
            self.assertEqual(by_name["tts-1"]["suggested_model_type"], "TTS")
            self.assertEqual(by_name["sora-2"]["suggested_model_type"], "VIDEO")

            result = import_provider_models(self.provider, models=[
                {"model_name": m["model_name"], "model_type": m["suggested_model_type"],
                 "api_protocol": m["suggested_protocol"]}
                for m in catalog["models"]
            ])
        self.assertEqual(len(result["imported"]), 4)

        models = {m.model_name: m for m in self.provider.models.all()}
        config = AgentConfig.objects.create(
            name="mixed", created_by=self.admin,
            llm_model=models["gpt-4o"], image_model=models["dall-e-3"],
            tts_model=models["tts-1"], video_model=models["sora-2"])

        self.assertIsInstance(build_adapter(self.provider, model=models["gpt-4o"]),
                              OpenAICompatLLMAdapter)
        self.assertIsInstance(build_adapter(self.provider, model=models["dall-e-3"]),
                              OpenAICompatImageAdapter)
        self.assertIsInstance(build_adapter(self.provider, model=models["tts-1"]),
                              OpenAICompatTTSAdapter)
        self.assertIsInstance(build_adapter(self.provider, model=models["sora-2"]),
                              OpenAIVideosAdapter)
        self.assertEqual(len(model_references(models["gpt-4o"])), 1)
        self.assertEqual(model_references(models["gpt-4o"])[0]["config_id"], config.pk)
