"""能力优先路由（2026-12-03-backend-provider-model-capability P0）。

覆盖：
- global_fallback 按 AIModel.model_type 选模型，provider_type 不再过滤，无匹配不回退；
- 主模型/failover/assistant 错标数据被跳过并记录 model_capability_rejected；
- 候选链为空抛 no_model_for_capability（含能力与可用模型摘要），不调用适配器、不写 CostRecord。
"""
from django.test import TestCase

from apps.ai_gateway.gateway import AIGateway, AIGatewayError
from apps.ai_gateway.models import AIModel, AIProvider, CostRecord
from apps.ai_gateway.redis_client import MemoryStore
from apps.ai_gateway.router import (
    build_candidate_chain,
    build_chat_chain,
    global_fallback,
    select_model_for_task,
)
from apps.creation.models import AgentConfig, Play
from apps.core.system.models import CustomUser, UserRole


def _provider(name, provider_type="LLM", priority=99):
    return AIProvider.objects.create(
        name=name,
        provider_type=provider_type,
        adapter_type="openai",
        base_url="https://api.example.com/v1",
        api_key_encrypted="k",
        priority=priority,
    )


def _model(provider, model_name, model_type="LLM", **capabilities):
    return AIModel.objects.create(
        provider=provider,
        model_name=model_name,
        display_name=model_name,
        model_type=model_type,
        capabilities=capabilities,
    )


class GlobalFallbackModelTypeTests(TestCase):
    """方案 B：全局降级只选同能力模型，provider_type 不参与过滤。"""

    def test_provider_without_matching_model_is_skipped(self):
        image_provider = _provider("Image Only", provider_type="IMAGE", priority=1)
        image_model = _model(image_provider, "img-1", "IMAGE")
        llm_provider = _provider("LLM", provider_type="LLM", priority=2)
        llm_model = _model(llm_provider, "llm-1", "LLM")

        chain = global_fallback("LLM")

        self.assertEqual(chain, [(llm_model, llm_provider)])
        self.assertNotIn(image_model, [model for model, _ in chain])

    def test_provider_type_does_not_filter_models(self):
        """聚合 provider（provider_type=IMAGE）下的 LLM 模型可被 LLM 链选中。"""
        provider = _provider("Aggregated", provider_type="IMAGE", priority=1)
        llm_model = _model(provider, "agg-llm", "LLM")

        chain = global_fallback("LLM")

        self.assertEqual(chain, [(llm_model, provider)])

    def test_mismatched_type_never_falls_back_to_any_active_model(self):
        provider = _provider("Mislabeled", provider_type="LLM", priority=1)
        _model(provider, "tts-1", "TTS")

        self.assertEqual(global_fallback("LLM"), [])

    def test_chat_alias_uses_llm_models(self):
        provider = _provider("LLM", priority=1)
        llm_model = _model(provider, "llm-1", "LLM")

        chain = global_fallback("CHAT")

        self.assertEqual(chain, [(llm_model, provider)])


class CandidateChainModelTypeTests(TestCase):
    """主模型/配方 failover 类型不匹配时运行期跳过并记录结构化事件。"""

    def setUp(self):
        self.user = CustomUser.objects.create_user(
            username="cap-producer", password="Passw0rd!123", role=UserRole.PRODUCER
        )

    def test_mislabeled_primary_is_skipped_and_logged(self):
        provider = _provider("P", priority=1)
        image_model = _model(provider, "img-1", "IMAGE", supports_tools=True)
        config = AgentConfig.objects.create(
            name="旧错标配方", llm_model=image_model, created_by=self.user,
        )

        with self.assertLogs("apps.ai_gateway.router", level="WARNING") as logs:
            chain = build_candidate_chain(config, "LLM")

        self.assertEqual(chain, [])
        joined = "\n".join(logs.output)
        self.assertIn("model_capability_rejected", joined)
        self.assertIn(f"provider_id={provider.pk}", joined)
        self.assertIn("model=img-1", joined)
        self.assertIn("requested_type=LLM", joined)
        self.assertIn("actual_type=IMAGE", joined)

    def test_mislabeled_failover_skipped_but_valid_model_still_used(self):
        bad_provider = _provider("Bad", priority=1)
        bad_model = _model(bad_provider, "img-1", "IMAGE")
        good_provider = _provider("Good", priority=2)
        good_model = _model(good_provider, "llm-1", "LLM")
        config = AgentConfig.objects.create(
            name="配方", llm_model=bad_model, llm_failover=[bad_model.pk, good_model.pk],
            created_by=self.user,
        )

        with self.assertLogs("apps.ai_gateway.router", level="WARNING"):
            chain = build_candidate_chain(config, "LLM")

        self.assertEqual(chain, [(good_model, good_provider)])

    def test_mislabeled_assistant_model_skipped_in_chat_chain(self):
        provider = _provider("P", priority=1)
        image_model = _model(provider, "img-1", "IMAGE", supports_tools=True)
        config = AgentConfig.objects.create(
            name="助手配方", assistant_model=image_model, created_by=self.user,
        )

        with self.assertLogs("apps.ai_gateway.router", level="WARNING") as logs:
            chain = build_chat_chain(config)

        self.assertEqual(chain, [])
        self.assertIn("model_capability_rejected", "\n".join(logs.output))

    def test_select_model_for_task_ignores_non_llm_tier(self):
        provider = _provider("P", priority=1)
        image_model = _model(provider, "img-1", "IMAGE", supports_tools=True)
        config = AgentConfig.objects.create(
            name="多级", assistant_models={"small": image_model.pk}, created_by=self.user,
        )

        self.assertIsNone(select_model_for_task(config, 0.1))


class NoModelForCapabilityTests(TestCase):
    """链为空：报 no_model_for_capability，不调用适配器、不写 CostRecord。"""

    def setUp(self):
        self.user = CustomUser.objects.create_user(
            username="cap-owner", password="Passw0rd!123", role=UserRole.PRODUCER
        )
        self.provider = _provider("Image Only", provider_type="IMAGE", priority=1)
        _model(self.provider, "img-1", "IMAGE")
        self.config = AgentConfig.objects.create(name="配方", created_by=self.user)
        self.play = Play.objects.create(title="短剧", created_by=self.user)

    def test_empty_chain_raises_capability_error_with_summary(self):
        calls = []

        def factory(provider):
            calls.append(provider)
            raise AssertionError("不应构建适配器")

        gateway = AIGateway(store=MemoryStore(), adapter_factory=factory)

        with self.assertRaises(AIGatewayError) as ctx:
            gateway.call("VIDEO", self.config, prompt="x", play=self.play)

        message = str(ctx.exception)
        self.assertIn("no_model_for_capability", message)
        self.assertIn("VIDEO", message)
        self.assertIn("IMAGE=1", message)
        self.assertEqual(calls, [])
        self.assertEqual(CostRecord.objects.count(), 0)
