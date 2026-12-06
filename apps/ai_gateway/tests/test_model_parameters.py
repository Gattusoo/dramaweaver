"""模型参数契约测试（P4）：结构校验、source 归一、运行时协商、PCM/WAV、指纹。"""
import wave
from io import BytesIO

import httpx
from django.test import SimpleTestCase
from rest_framework.test import APITestCase

from apps.ai_gateway.adapters import OpenAICompatTTSAdapter, _pcm_to_wav
from apps.ai_gateway.models import AIModel, AIProvider
from apps.ai_gateway.parameters import (
    contract_digest,
    negotiate_params,
    public_effective,
    validate_parameters_schema,
)
from apps.ai_gateway.tests.test_adapter_real import (
    _ClientPatcher,
    _Provider,
)
from apps.core.system.models import CustomUser


def _contract(fields, strict=True, source="static"):
    return {"schema_version": 1, "strict": strict, "source": source, "fields": fields}


class ValidateSchemaTests(SimpleTestCase):
    def test_valid_contract(self):
        ok, _ = validate_parameters_schema(_contract({
            "speed": {"type": "number", "min": 0.25, "max": 4.0},
        }))
        self.assertTrue(ok)

    def test_missing_strict_rejected(self):
        ok, reason = validate_parameters_schema({
            "schema_version": 1, "fields": {"speed": {"type": "number"}}})
        self.assertFalse(ok)
        self.assertIn("strict", reason)

    def test_bad_schema_version_rejected(self):
        ok, _ = validate_parameters_schema({"schema_version": 2, "strict": True, "fields": {}})
        self.assertFalse(ok)

    def test_bad_field_type_rejected(self):
        ok, _ = validate_parameters_schema(_contract({"x": {"type": "wat"}}))
        self.assertFalse(ok)

    def test_bad_source_rejected(self):
        ok, _ = validate_parameters_schema({
            "schema_version": 1, "strict": True, "source": "stolen", "fields": {}})
        self.assertFalse(ok)


class NegotiateTests(SimpleTestCase):
    def _model(self, fields, strict=True):
        return type("M", (), {
            "model_name": "m",
            "capabilities": {"parameters": _contract(fields, strict)},
        })()

    def test_unsupported_param_removed(self):
        model = self._model({"temperature": {"type": "number"}})
        result = negotiate_params(model, "LLM", {"temperature": 0.5, "top_k": 5})
        self.assertNotIn("top_k", result["effective"])
        self.assertEqual(result["effective"]["temperature"], 0.5)
        self.assertEqual(result["warnings"][0]["code"], "param_unsupported")

    def test_invalid_enum_falls_back_to_default(self):
        model = self._model({"response_format": {
            "type": "enum", "values": ["mp3", "wav"], "default": "mp3"}})
        result = negotiate_params(model, "TTS", {"response_format": "ogg"})
        self.assertEqual(result["effective"]["response_format"], "mp3")
        self.assertEqual(result["warnings"][0]["code"], "param_invalid")

    def test_integer_bounds(self):
        model = self._model({"n": {"type": "integer", "min": 1, "max": 4, "default": 1}})
        result = negotiate_params(model, "IMAGE", {"n": 9})
        self.assertEqual(result["effective"]["n"], 1)
        self.assertEqual(result["warnings"][0]["code"], "param_invalid")

    def test_required_missing_defaulted(self):
        model = self._model({"style": {"type": "enum", "values": ["a", "b"],
                                       "default": "a", "required": True}})
        result = negotiate_params(model, "IMAGE", {})
        self.assertEqual(result["effective"]["style"], "a")
        self.assertEqual(result["warnings"][0]["code"], "param_defaulted")

    def test_voice_substitution(self):
        model = self._model({"voice_id": {"type": "enum",
                                          "values": ["voice-a", "voice-b"],
                                          "default": "voice-a"}})
        result = negotiate_params(model, "TTS", {"voice_id": "voice-x"})
        self.assertEqual(result["effective"]["voice_id"], "voice-a")
        self.assertEqual(result["warnings"][0]["code"], "voice_substituted")

    def test_strict_false_passthrough(self):
        model = self._model({"temperature": {"type": "number"}}, strict=False)
        result = negotiate_params(model, "LLM", {"top_k": 3})
        self.assertEqual(result["effective"], {"top_k": 3})
        self.assertEqual(result["warnings"], [])
        self.assertFalse(result["strict"])

    def test_no_contract_passthrough(self):
        model = type("M", (), {"model_name": "m", "capabilities": {}})()
        result = negotiate_params(model, "LLM", {"x": 1})
        self.assertEqual(result["effective"], {"x": 1})
        self.assertFalse(result["strict"])


class PublicEffectiveTests(SimpleTestCase):
    def test_strips_internal_keeps_business(self):
        params = {
            "model": "m", "prompt": "p", "text": "t", "voice_id": "alloy",
            "aspect_ratio": "16:9", "response_format": "mp3",
        }
        self.assertEqual(public_effective(params), {
            "voice_id": "alloy", "aspect_ratio": "16:9",
            "response_format": "mp3",
        })


class ContractDigestTests(SimpleTestCase):
    def test_digest_stable_and_order_insensitive(self):
        a = type("M", (), {"capabilities": {"parameters": _contract({
            "speed": {"type": "number"}, "voice_id": {"type": "enum", "values": ["a"]}})}})()
        b = type("M", (), {"capabilities": {"parameters": {
            "fields": {"voice_id": {"values": ["a"], "type": "enum"},
                       "speed": {"type": "number"}},
            "source": "static", "strict": True, "schema_version": 1}}})()
        self.assertEqual(contract_digest(a), contract_digest(b))
        self.assertEqual(len(contract_digest(a)), 16)

    def test_no_contract_empty_digest(self):
        model = type("M", (), {"capabilities": {}})()
        self.assertEqual(contract_digest(model), "")


class ParameterWriteAPITests(APITestCase):
    def setUp(self):
        self.admin = CustomUser.objects.create_user(
            username="paramadmin", password="Passw0rd!123", is_platform_admin=True)
        self.provider = AIProvider.objects.create(
            name="p", provider_type="LLM", adapter_type="openai",
            base_url="https://api.example.com/v1", api_key_encrypted="k")
        self.client.force_authenticate(self.admin)

    def _post(self, capabilities):
        return self.client.post("/api/ai-models/", {
            "provider": self.provider.pk,
            "model_name": "m1",
            "display_name": "M1",
            "model_type": "LLM",
            "capabilities": capabilities,
        }, format="json")

    def test_source_normalized_to_manual(self):
        resp = self._post({"parameters": _contract(
            {"temperature": {"type": "number"}}, source="upstream")})
        self.assertEqual(resp.status_code, 201, resp.data)
        model = AIModel.objects.get(pk=resp.data["id"])
        self.assertEqual(model.capabilities["parameters"]["source"], "manual")

    def test_missing_source_becomes_manual(self):
        resp = self._post({"parameters": {
            "schema_version": 1, "strict": True,
            "fields": {"temperature": {"type": "number"}}}})
        self.assertEqual(resp.status_code, 201, resp.data)
        model = AIModel.objects.get(pk=resp.data["id"])
        self.assertEqual(model.capabilities["parameters"]["source"], "manual")

    def test_invalid_contract_rejected(self):
        resp = self._post({"parameters": {"schema_version": 1, "fields": {}}})
        self.assertEqual(resp.status_code, 400)
        self.assertIn("parameters 非法", str(resp.data))

    def test_patch_invalid_capabilities_rejected(self):
        model = AIModel.objects.create(
            provider=self.provider, model_name="m2", display_name="M2",
            model_type="LLM", capabilities={})
        resp = self.client.patch(f"/api/ai-models/{model.pk}/", {
            "capabilities": {"parameters": {"schema_version": 1, "strict": "yes",
                                            "fields": {}}}}, format="json")
        self.assertEqual(resp.status_code, 400)


class PcmWavTests(SimpleTestCase):
    def test_pcm_wrapped_in_wav(self):
        wav = _pcm_to_wav(b"\x00" * 480)
        self.assertEqual(wav[:4], b"RIFF")
        with wave.open(BytesIO(wav), "rb") as reader:
            self.assertEqual(reader.getframerate(), 24000)
            self.assertEqual(reader.getnchannels(), 1)
            self.assertEqual(reader.getsampwidth(), 2)

    def test_riff_passthrough(self):
        original = b"RIFF" + b"\x00" * 100
        self.assertEqual(_pcm_to_wav(original), original)

    def test_pcm_config_override(self):
        model = type("M", (), {"capabilities": {"parameters": {
            "pcm": {"sample_rate": 16000, "channels": 2, "sample_width": 1}}}})()
        wav = _pcm_to_wav(b"\x00" * 100, model)
        with wave.open(BytesIO(wav), "rb") as reader:
            self.assertEqual(reader.getframerate(), 16000)
            self.assertEqual(reader.getnchannels(), 2)
            self.assertEqual(reader.getsampwidth(), 1)


class TtsStrictPayloadTests(SimpleTestCase):
    def _model(self, fields):
        return type("M", (), {
            "model_name": "tts-1",
            "capabilities": {"parameters": {
                "schema_version": 1, "strict": True, "fields": fields}},
        })()

    def test_strict_only_declared_fields(self):
        model = self._model({"response_format": {"type": "enum", "values": ["mp3", "pcm"]}})
        seen = {}

        def handler(request):
            seen["body"] = request.content
            return httpx.Response(200, content=b"audio", request=request)

        adapter = OpenAICompatTTSAdapter(_Provider("https://api.example.com/v1"), model=model)
        with _ClientPatcher(handler):
            adapter.synthesize("hi", "alloy", {
                "model": "tts-1", "response_format": "mp3",
                "_negotiation": {"strict": True}})
        body = seen["body"]
        self.assertIn(b'"response_format"', body)
        self.assertNotIn(b'"speed"', body)

    def test_non_strict_keeps_defaults(self):
        model = self._model({"response_format": {"type": "enum", "values": ["mp3"]}})
        seen = {}

        def handler(request):
            seen["body"] = request.content
            return __import__("httpx").Response(200, content=b"audio", request=request)

        adapter = OpenAICompatTTSAdapter(_Provider("https://api.example.com/v1"), model=model)
        with _ClientPatcher(handler):
            adapter.synthesize("hi", "alloy", {"model": "tts-1"})
        self.assertIn(b'"speed"', seen["body"])
        self.assertIn(b'"response_format"', seen["body"])


class FingerprintContractTests(SimpleTestCase):
    def test_normalize_spec_includes_contract_digest(self):
        from apps.creation.pipeline.generation import normalize_spec

        model = type("M", (), {
            "pk": 1, "model_name": "m",
            "capabilities": {"parameters": _contract({"temperature": {"type": "number"}})},
        })()
        spec = normalize_spec(target_type="LLM", model=model)
        self.assertIn("parameter_schema", spec["model"])
        self.assertEqual(len(spec["model"]["parameter_schema"]), 16)

    def test_no_contract_no_digest_key(self):
        from apps.creation.pipeline.generation import normalize_spec

        model = type("M", (), {"pk": 1, "model_name": "m", "capabilities": {}})()
        spec = normalize_spec(target_type="LLM", model=model)
        self.assertNotIn("parameter_schema", spec["model"])
