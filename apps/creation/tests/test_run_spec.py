"""P1-2 第一阶段：RunSpec 契约与运行摘要测试。"""
from decimal import Decimal

from django.test import SimpleTestCase, TestCase
from rest_framework.test import APITestCase

from apps.ai_gateway.models import AIModel, AIProvider
from apps.core.system.models import CustomUser
from apps.creation.assistant import runner
from apps.creation.assistant.models import AssistantRun
from apps.creation.assistant.run_spec import (
    MAX_SERIALIZED_BYTES, RunSpec, _truncate, build_collaboration_run_spec, build_run_spec,
    compatible, normalize_prompt, prompt_hash, serialized_size, stable_hash,
)
from apps.creation.models import TaskRecord, TaskStatus, TaskType

from .test_assistant import AssistantFixtureMixin, FakeChatGateway, _say, _use


class RunSpecContractTests(SimpleTestCase):
    def _spec(self, config=None, identity=None, context=None):
        return RunSpec(
            identity=identity or {"task_record_id": 1, "session_id": 2, "play_id": 3},
            config=config or {"schema_version": 1, "mode": "single", "budget": {"max_cost": None}},
            context=context or {"prompt_hash": "a", "selected_skills": []},
        )

    def test_stable_hash_is_order_independent(self):
        self.assertEqual(stable_hash({"b": 2, "a": 1}), stable_hash({"a": 1, "b": 2}))
        self.assertEqual(stable_hash({"a": Decimal("1.5")}), stable_hash({"a": "1.5"}))
        self.assertEqual(len(stable_hash({"a": 1})), 64)

    def test_prompt_hash_normalizes_random_fences(self):
        one = "--- MEM-aaaaaaaaaaaaaaaa BEGIN ---\n记忆\n--- MEM-aaaaaaaaaaaaaaaa END ---"
        two = "--- MEM-bbbbbbbbbbbbbbbb BEGIN ---\n记忆\n--- MEM-bbbbbbbbbbbbbbbb END ---"
        self.assertEqual(prompt_hash(one), prompt_hash(two))
        self.assertNotEqual(prompt_hash(one), prompt_hash("--- MEM-cccccccccccccccc BEGIN ---\n别的\n--- MEM-cccccccccccccccc END ---"))
        self.assertIn("MEM-<fence>", normalize_prompt(one))

    def test_spec_hash_only_covers_config(self):
        base = self._spec()
        changed_identity = self._spec(identity={"task_record_id": 99, "session_id": 2, "play_id": 3})
        changed_context = self._spec(context={"prompt_hash": "z", "selected_skills": []})
        self.assertEqual(base.spec_hash, changed_identity.spec_hash)
        self.assertEqual(base.spec_hash, changed_context.spec_hash)

    def test_spec_hash_changes_with_config(self):
        base = self._spec()
        changed = self._spec(config={"schema_version": 1, "mode": "collaboration",
                                     "budget": {"max_cost": None}})
        self.assertNotEqual(base.spec_hash, changed.spec_hash)

    def test_compatible_full_config_fields(self):
        stored = self._spec().to_dict()
        current = self._spec()
        self.assertEqual(compatible(stored, current), (True, []))
        self.assertEqual(compatible(None, current), (True, []))
        self.assertEqual(compatible({}, current), (True, []))

        for key in ("mode", "model_route", "budget", "policy_profile", "tool_profile"):
            config = dict(stored["config"])
            config[key] = "changed"
            ok, changes = compatible(stored, {"config": config})
            self.assertFalse(ok, key)
            self.assertIn(key, changes)

    def test_compatible_unknown_schema_and_missing(self):
        stored = self._spec().to_dict()
        stored["config"]["schema_version"] = 99
        ok, changes = compatible(stored, self._spec())
        self.assertFalse(ok)
        self.assertEqual(changes, ["schema_version"])
        self.assertEqual(compatible("not-a-spec", self._spec()), (False, ["run_spec"]))

    def test_truncation_drops_skill_details(self):
        spec = self._spec(context={"selected_skills": [
            {"name": f"skill-{i}", "source": "builtin", "content_hash": "x" * 64}
            for i in range(200)
        ]})
        self.assertGreater(serialized_size(spec.to_dict()), MAX_SERIALIZED_BYTES)
        truncated = _truncate(spec)
        self.assertTrue(truncated.truncated)
        self.assertEqual(truncated.context["selected_skills"], [])
        self.assertLessEqual(serialized_size(truncated.to_dict()), MAX_SERIALIZED_BYTES)


class RunSpecBuildTests(AssistantFixtureMixin, TestCase):
    def setUp(self):
        super().setUp()
        provider = AIProvider.objects.create(
            name="run-spec-p", provider_type="LLM", adapter_type="deepseek",
            base_url="https://x", api_key_encrypted="", priority=1, retry_count=0)
        self.model = AIModel.objects.create(
            provider=provider, model_name="run-spec-model", display_name="测试模型",
            model_type="LLM", capabilities={"supports_tools": True},
            cost_config={"input_per_1k": 1, "output_per_1k": 2})
        self.config.assistant_model = self.model
        self.config.save(update_fields=["assistant_model"])

    def turn(self, gw, text="改一下"):
        from apps.creation.assistant.runner import _save, run_assistant_turn
        record = TaskRecord.objects.create(
            play=self.play, task_type=TaskType.ASSISTANT_TURN,
            input_summary={"session_id": self.session.pk})
        _save(self.session, "user", [{"type": "text", "text": text}], record)
        from apps.creation.models import AssistantSession
        AssistantSession.objects.filter(pk=self.session.pk).update(running_task=record)
        import unittest.mock as mock
        with mock.patch("apps.ai_gateway.gateway.AIGateway", return_value=gw):
            run_assistant_turn(record.pk)
        record.refresh_from_db()
        return record

    def test_single_turn_persists_run_spec_but_not_input_summary(self):
        record = self.turn(FakeChatGateway([_use("t1", "get_outline", {}), _say("完成")]))
        run = AssistantRun.objects.get(task_record=record)
        self.assertIsNotNone(run.run_spec)
        self.assertEqual(len(run.run_spec_hash), 64)
        self.assertNotIn("run_spec", record.input_summary)
        self.assertNotIn("run_spec_hash", record.input_summary)
        self.assertEqual(run.run_spec["config"]["mode"], "single")
        self.assertEqual(run.run_spec["identity"]["task_record_id"], record.pk)
        self.assertTrue(run.run_spec["config"]["tool_names"])
        self.assertEqual(run.run_spec["config"]["model_route"]["selected"]["model_name"],
                         "run-spec-model")

    def test_ensure_run_is_idempotent(self):
        record = TaskRecord.objects.create(
            play=self.play, task_type=TaskType.ASSISTANT_TURN,
            input_summary={"session_id": self.session.pk})
        first = runner.ensure_run(record, self.session)
        second = runner.ensure_run(record, self.session)
        self.assertEqual(first.pk, second.pk)
        self.assertEqual(AssistantRun.objects.filter(task_record=record).count(), 1)

    def test_build_failure_does_not_block_turn(self):
        import unittest.mock as mock
        with mock.patch("apps.creation.assistant.runner.build_run_spec",
                        side_effect=RuntimeError("spec boom")):
            with self.assertLogs("apps.creation.assistant.runner", "ERROR"):
                record = self.turn(FakeChatGateway([_say("仍完成")]))
        run = AssistantRun.objects.get(task_record=record)
        self.assertEqual(record.status, TaskStatus.SUCCESS)
        self.assertIsNone(run.run_spec)
        self.assertEqual(run.run_spec_hash, "")

    def test_synthetic_turn_record_has_no_run(self):
        from apps.creation.assistant.views import _summary_attribution_record
        record = _summary_attribution_record(self.session)
        self.assertFalse(AssistantRun.objects.filter(task_record=record).exists())

    def test_collaboration_spec_is_minimal(self):
        record = TaskRecord.objects.create(
            play=self.play, task_type=TaskType.ASSISTANT_TURN,
            input_summary={"session_id": self.session.pk})
        spec = build_collaboration_run_spec(
            self.session, record, budget={"max_cost": None}, roles=["writer", "director"])
        payload = spec.to_dict()
        self.assertEqual(payload["config"]["mode"], "collaboration")
        self.assertEqual(payload["config"]["tool_names"], [])
        self.assertEqual(payload["context"]["roles"], ["director", "writer"])
        self.assertEqual(payload["context"]["prompt_hash"], "")

    def test_build_run_spec_is_stable_for_same_state(self):
        record = TaskRecord.objects.create(
            play=self.play, task_type=TaskType.ASSISTANT_TURN,
            input_summary={"session_id": self.session.pk})
        from apps.creation.assistant.tools import tool_specs
        first = build_run_spec(self.session, record, system_prompt="SYS",
                               prompt_template="TPL", tool_specs=tool_specs(),
                               budget={"max_cost": None}, model=None)
        second = build_run_spec(self.session, record, system_prompt="SYS",
                                prompt_template="TPL", tool_specs=tool_specs(),
                                budget={"max_cost": None}, model=None)
        self.assertEqual(first.spec_hash, second.spec_hash)
        self.assertEqual(first.context["prompt_hash"], second.context["prompt_hash"])


class RunSummaryApiTests(AssistantFixtureMixin, APITestCase):
    def setUp(self):
        super().setUp()
        provider = AIProvider.objects.create(
            name="summary-p", provider_type="LLM", adapter_type="deepseek",
            base_url="https://x", api_key_encrypted="", priority=1, retry_count=0)
        self.model = AIModel.objects.create(
            provider=provider, model_name="summary-model", display_name="摘要模型",
            model_type="LLM", capabilities={"supports_tools": True},
            cost_config={"input_per_1k": 1, "output_per_1k": 2})
        self.config.assistant_model = self.model
        self.config.save(update_fields=["assistant_model"])

    def make_run(self, *, fail=False):
        from apps.creation.assistant.runner import _save, run_assistant_turn
        from apps.creation.models import AssistantSession
        record = TaskRecord.objects.create(
            play=self.play, task_type=TaskType.ASSISTANT_TURN,
            input_summary={"session_id": self.session.pk})
        _save(self.session, "user", [{"type": "text", "text": "看下大纲"}], record)
        AssistantSession.objects.filter(pk=self.session.pk).update(running_task=record)
        if fail:
            def boom(_record):
                from apps.ai_gateway.gateway import AIGatewayError
                raise AIGatewayError("模型临时不可用")
            gw = FakeChatGateway([boom])
        else:
            gw = FakeChatGateway([
                _use("t1", "get_outline", {}),
                dict(_say("完成"), _cost=Decimal("0.42")),
            ])
        import unittest.mock as mock
        with mock.patch("apps.ai_gateway.gateway.AIGateway", return_value=gw):
            if fail:
                import contextlib
                with self.assertLogs("apps.creation.assistant.runner", "ERROR"):
                    run_assistant_turn(record.pk)
            else:
                run_assistant_turn(record.pk)
        record.refresh_from_db()
        return AssistantRun.objects.get(task_record=record)

    def get(self, run, user):
        self.client.force_authenticate(user)
        return self.client.get(f"/api/assistant/runs/{run.pk}/")

    def test_owner_gets_readable_summary_and_diagnostics(self):
        run = self.make_run()
        resp = self.get(run, self.producer)
        self.assertEqual(resp.status_code, 200, resp.data)
        body = resp.data
        self.assertEqual((body["mode"], body["status"]), ("single", TaskStatus.SUCCESS))
        self.assertEqual(body["model"], "摘要模型")
        self.assertEqual(body["tools"]["used"], ["get_outline"])
        self.assertGreater(body["tools"]["count"], 0)
        self.assertEqual(body["cost"], "0.420000")
        self.assertIn("diagnostics", body)
        self.assertEqual(body["diagnostics"]["run_spec_hash"], run.run_spec_hash)
        self.assertTrue(body["run_spec"]["available"])
        self.assertGreaterEqual(body["duration_ms"], 0)
        self.assertIn("headline", body)

    def test_other_member_gets_summary_without_diagnostics(self):
        run = self.make_run()
        resp = self.get(run, self.viewer)
        self.assertEqual(resp.status_code, 200, resp.data)
        self.assertNotIn("diagnostics", resp.data)
        self.assertIn("headline", resp.data)

    def test_non_member_gets_404(self):
        run = self.make_run()
        stranger = CustomUser.objects.create_user(username="run-stranger", password="Passw0rd!123")
        self.assertEqual(self.get(run, stranger).status_code, 404)

    def test_admin_gets_diagnostics(self):
        run = self.make_run()
        admin = CustomUser.objects.create_user(
            username="run-admin", password="Passw0rd!123", is_platform_admin=True)
        resp = self.get(run, admin)
        self.assertEqual(resp.status_code, 200, resp.data)
        self.assertIn("diagnostics", resp.data)

    def test_failed_run_exposes_readable_failure(self):
        run = self.make_run(fail=True)
        resp = self.get(run, self.producer)
        self.assertEqual(resp.status_code, 200, resp.data)
        self.assertEqual(resp.data["status"], TaskStatus.FAILED)
        self.assertIn("模型临时不可用", resp.data["failure"]["message"])
        self.assertEqual(resp.data["recovery"]["state"], "unavailable")
