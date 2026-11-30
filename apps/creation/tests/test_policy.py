"""P1-1：工具策略引擎与确认阶段。"""
from types import SimpleNamespace
from unittest import mock

from django.test import SimpleTestCase, override_settings

from apps.creation.assistant import policy
from apps.creation.assistant.tool_manifest import manifest_for


class ConfirmationStageTests(SimpleTestCase):
    def test_stage_derivation_for_known_tools(self):
        self.assertEqual(manifest_for("get_outline").confirmation_stage, "none")
        self.assertEqual(manifest_for("propose_shot_delete").confirmation_stage,
                         "proposal_apply")
        self.assertEqual(manifest_for("request_generation").confirmation_stage,
                         "proposal_apply")
        self.assertEqual(manifest_for("memory_save").confirmation_stage, "execution")
        self.assertEqual(manifest_for("memory_record_save").confirmation_stage, "execution")
        self.assertEqual(manifest_for("inspiration_save").confirmation_stage, "execution")
        self.assertEqual(manifest_for("chain_tools").confirmation_stage, "execution")
        self.assertEqual(manifest_for("load_skill").confirmation_stage, "none")
        self.assertEqual(manifest_for("web_fetch").confirmation_stage, "none")

    def test_every_manifest_has_valid_stage(self):
        from apps.creation.assistant import tool_manifest as M
        for manifest in M._MANIFESTS:
            self.assertIn(manifest.confirmation_stage, M.CONFIRMATION_STAGES)


class PolicyEngineTests(SimpleTestCase):
    def engine(self, **kwargs):
        return policy.PolicyEngine("default", fingerprint="fp", tool_names=[], **kwargs)

    def test_read_is_allowed(self):
        d = self.engine().decide("get_outline", {})
        self.assertEqual(d.effect, policy.ALLOW)
        self.assertEqual(d.stage, "none")
        self.assertEqual(d.policy_fingerprint, "fp")

    def test_request_generation_allowed_at_execution_layer(self):
        d = self.engine().decide("request_generation", {"action": "redo_shot"})
        self.assertEqual(d.effect, policy.ALLOW)
        self.assertEqual(d.stage, "proposal_apply")

    def test_delete_proposal_allowed_at_execution_layer(self):
        d = self.engine().decide("propose_shot_delete", {})
        self.assertEqual(d.effect, policy.ALLOW)
        self.assertEqual(d.stage, "proposal_apply")

    def test_direct_memory_write_asks(self):
        for name in ("memory_save", "memory_record_save", "inspiration_save"):
            d = self.engine().decide(name, {})
            self.assertEqual(d.effect, policy.ASK, name)
            self.assertEqual(d.stage, "execution", name)

    def test_chain_tools_asks_when_all_steps_visible(self):
        with mock.patch.object(policy, "_allowed_tool", return_value=True):
            d = self.engine().decide(
                "chain_tools", {"chain": [{"tool": "calc", "args": {}}]})
        self.assertEqual(d.effect, policy.ASK)
        self.assertEqual(d.matched_rule, "execution_ask")

    def test_chain_tools_denies_unknown_step(self):
        with mock.patch.object(policy, "_allowed_tool", return_value=False):
            d = self.engine().decide(
                "chain_tools", {"chain": [{"tool": "not_visible", "args": {}}]})
        self.assertEqual(d.effect, policy.DENY)
        self.assertEqual(d.matched_rule, "chain_steps")

    @override_settings(WEB_FETCH_ALLOWED_HOSTS="example.com")
    def test_web_fetch_allowlist(self):
        d = self.engine().decide("web_fetch", {"url": "https://example.com/a"})
        self.assertEqual(d.effect, policy.ALLOW)
        d = self.engine().decide("web_fetch", {"url": "https://evil.test/a"})
        self.assertEqual(d.effect, policy.DENY)
        self.assertEqual(d.matched_rule, "external_allowlist")

    def test_unknown_tool_fails_closed(self):
        d = self.engine().decide("not_a_tool", {})
        self.assertEqual(d.effect, policy.DENY)
        self.assertEqual(d.matched_rule, "unregistered")

    def test_registry_visible_tool_allowed(self):
        with mock.patch.object(policy, "_allowed_tool", return_value=True):
            d = self.engine().decide("my_registry_tool", {})
        self.assertEqual(d.effect, policy.ALLOW)
        self.assertEqual(d.matched_rule, "registry_visible")

    def test_load_skill_code_activation_asks(self):
        with mock.patch.object(policy, "_skill_activates_code", return_value=True):
            d = self.engine().decide("load_skill", {"name": "demo"})
        self.assertEqual(d.effect, policy.ASK)
        self.assertEqual(d.stage, "execution")
        self.assertEqual(d.matched_rule, "skill_tools_code")

    def test_load_skill_instructions_only_allowed(self):
        with mock.patch.object(policy, "_skill_activates_code", return_value=False):
            d = self.engine().decide("load_skill", {"name": "demo"})
        self.assertEqual(d.effect, policy.ALLOW)
        self.assertEqual(d.matched_rule, "skill_read")

    @override_settings(ASSISTANT_POLICY_DENY_TOOLS="get_outline")
    def test_explicit_deny_wins(self):
        d = self.engine().decide("get_outline", {})
        self.assertEqual(d.effect, policy.DENY)
        self.assertEqual(d.matched_rule, "explicit_deny")


class PolicyFingerprintTests(SimpleTestCase):
    def test_fingerprint_is_stable_and_uses_run_spec(self):
        run = SimpleNamespace(run_spec={"config": {
            "policy_profile": "default", "tool_manifest_hash": "abc"}})
        first = policy.policy_fingerprint(run=run)
        second = policy.policy_fingerprint(run=run)
        self.assertEqual(first, second)
        self.assertEqual(len(first), 64)
        other = policy.policy_fingerprint(tool_names=["get_outline"])
        self.assertNotEqual(first, other)

    def test_missing_run_spec_falls_back_to_current_surface(self):
        run = SimpleNamespace(run_spec=None)
        self.assertEqual(policy.policy_fingerprint(run=run, tool_names=["get_outline"]),
                         policy.policy_fingerprint(tool_names=["get_outline"]))
