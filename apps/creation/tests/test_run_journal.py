"""P1-2 第二阶段：事件日志、快照、租约、恢复与幂等测试。"""
import re
from datetime import timedelta
from unittest import mock

from django.db import IntegrityError
from django.test import TestCase, override_settings
from django.utils import timezone
from rest_framework.test import APITestCase

from apps.core.system.models import CustomUser
from apps.creation.assistant import run_journal
from apps.creation.assistant.models import (
    AssistantMessage, AssistantRun, AssistantRunEvent, AssistantRunSnapshot, AssistantSession,
    MessageRole,
)
from apps.creation.assistant.run_spec import (
    build_run_spec, ensure_run, persist_run_spec,
)
from apps.creation.models import TaskRecord, TaskStatus, TaskType

from .test_assistant import (
    AssistantFixtureMixin, FakeChatGateway, _say, _use,
)


class JournalContractTests(AssistantFixtureMixin, TestCase):
    def setUp(self):
        super().setUp()
        self.record = TaskRecord.objects.create(
            play=self.play, task_type=TaskType.ASSISTANT_TURN,
            input_summary={"session_id": self.session.pk})
        self.run = ensure_run(self.record, self.session)

    def append(self, event_type, payload=None, epoch=None):
        return run_journal.append_event(self.run, event_type, payload, epoch=epoch)

    def test_seq_is_contiguous_and_after_seq_reads(self):
        for i in range(3):
            self.append("plan_updated", {"plan_id": i})
        events, has_more = run_journal.read_events(self.run, 0, 2)
        self.assertEqual([e["seq"] for e in events], [1, 2])
        self.assertTrue(has_more)
        events, has_more = run_journal.read_events(self.run, 2, 10)
        self.assertEqual([e["seq"] for e in events], [3])
        self.assertFalse(has_more)
        self.assertEqual(run_journal.current_last_seq(self.run), 3)
        self.assertEqual(AssistantRunEvent.objects.get(run=self.run, seq=1).schema_version, 1)

    def test_payload_whitelist_and_truncation(self):
        event = self.append("tool_result", {
            "tool_use_id": "t1", "name": "get_outline",
            "result_text": "a" * 70000, "secret": "leak",
        })
        self.assertNotIn("secret", event.payload)
        self.assertTrue(event.payload.get("truncated"))
        self.assertNotIn("result_text", event.payload)

        event = self.append("tool_result", {"tool_use_id": "t2", "name": "x", "result_text": "ok"})
        self.assertEqual(event.payload["result_text"], "ok")
        self.assertFalse(event.payload.get("truncated"))

    def test_unknown_event_type_rejected(self):
        with self.assertLogs("apps.creation.assistant.run_journal", "WARNING"):
            self.assertIsNone(self.append("not_a_type", {}))
        self.assertEqual(AssistantRunEvent.objects.filter(run=self.run).count(), 0)

    def test_integrity_conflict_retries(self):
        self.append("plan_updated", {"plan_id": 1})
        real_create = AssistantRunEvent.objects.create
        calls = {"n": 0}

        def flaky(**kwargs):
            if calls["n"] == 0:
                calls["n"] += 1
                raise IntegrityError("seq conflict")
            return real_create(**kwargs)

        with mock.patch.object(AssistantRunEvent.objects, "create", side_effect=flaky):
            event = self.append("plan_updated", {"plan_id": 2})
        self.assertIsNotNone(event)
        self.assertEqual(run_journal.current_last_seq(self.run), 2)

    def test_realtime_envelope_after_commit(self):
        with mock.patch("apps.creation.assistant.events.emit") as emit:
            with self.captureOnCommitCallbacks(execute=True):
                self.append("run_started", {"mode": "single"})
            emit.assert_called_once()
            args, _kwargs = emit.call_args
            self.assertEqual(args[0], self.session.pk)
            self.assertEqual(args[1], "run_event")
            self.assertEqual(args[2]["type"], "run_started")
            self.assertEqual(args[2]["run_id"], self.run.pk)

    @override_settings(ASSISTANT_RUN_SNAPSHOT_EVENTS=2)
    def test_snapshot_every_n_events_and_prune_keeps_snapshot(self):
        self.append("tool_call", {"tool_use_id": "t1", "name": "get_outline", "args_hash": "h1"})
        self.assertFalse(AssistantRunSnapshot.objects.filter(run=self.run).exists())
        self.append("tool_result", {
            "tool_use_id": "t1", "name": "get_outline", "result_text": "ok", "result_hash": "rh"})
        snapshot = AssistantRunSnapshot.objects.get(run=self.run)
        self.assertEqual(snapshot.last_seq, 2)
        self.assertEqual(snapshot.state["completed_tools"], 1)
        self.assertEqual(snapshot.state["tools"][0]["result_hash"], "rh")

        TaskRecord.objects.filter(pk=self.record.pk).update(status=TaskStatus.SUCCESS)
        AssistantRunEvent.objects.filter(run=self.run).update(
            created_at=timezone.now() - timedelta(days=31))
        deleted = run_journal.prune_events()
        self.assertGreaterEqual(deleted, 2)
        self.assertTrue(AssistantRunSnapshot.objects.filter(run=self.run).exists())
        self.assertTrue(AssistantRun.objects.filter(pk=self.run.pk).exists())

    def test_lease_fencing_and_renewal(self):
        epoch1 = run_journal.acquire_lease(self.run)
        self.assertEqual(epoch1, 1)
        self.assertTrue(run_journal.lease_valid(self.run, epoch1))
        epoch2 = run_journal.acquire_lease(self.run)
        self.assertEqual(epoch2, 2)
        self.assertFalse(run_journal.lease_valid(self.run, epoch1))
        self.assertIsNone(self.append("run_started", {}, epoch=epoch1))
        self.assertIsNotNone(self.append("run_started", {}, epoch=epoch2))
        self.assertFalse(run_journal.renew_lease(self.run, epoch1))
        self.assertTrue(run_journal.renew_lease(self.run, epoch2))
        run_journal.release_lease(self.run, epoch2)
        self.run.refresh_from_db()
        self.assertIsNone(self.run.lease_owner)
        self.assertIsNone(self.run.lease_expires_at)

    @override_settings(ASSISTANT_RUN_LEASE_HEARTBEAT_SECONDS=1)
    def test_heartbeat_stops_when_lease_superseded(self):
        with mock.patch.object(run_journal, "renew_lease", return_value=False) as renew:
            stop = run_journal.start_heartbeat(self.run, 7)
            self.assertTrue(stop.wait(3))
            renew.assert_called_with(self.run, 7)

    def test_completed_tool_result_lookup(self):
        self.append("tool_call", {"tool_use_id": "t1", "name": "propose_shot_edit",
                                  "args_hash": "h1"})
        self.append("tool_result", {"tool_use_id": "t1", "name": "propose_shot_edit",
                                    "result_text": "ok", "result_hash": "rh"})
        payload = run_journal.find_completed_tool_result(self.run, "propose_shot_edit", "h1")
        self.assertEqual(payload["result_text"], "ok")
        self.assertIsNone(run_journal.find_completed_tool_result(
            self.run, "propose_shot_edit", "other"))
        self.assertIsNone(run_journal.find_completed_tool_result(
            self.run, "get_outline", "h1"))
        self.assertEqual(run_journal.lookup_tool_result(self.run, "t1")["result_hash"], "rh")
        self.assertIsNone(run_journal.lookup_tool_result(self.run, "missing"))


class ResumeTests(AssistantFixtureMixin, TestCase):
    def setUp(self):
        super().setUp()
        self.record = TaskRecord.objects.create(
            play=self.play, task_type=TaskType.ASSISTANT_TURN,
            input_summary={"session_id": self.session.pk})
        self.run = ensure_run(self.record, self.session)

    def _persist_spec(self):
        from apps.creation.assistant.runner import (
            _tool_specs_for_session, budget_of, prompt_template, system_prompt,
        )
        spec = build_run_spec(
            self.session, self.record, system_prompt=system_prompt(self.session),
            prompt_template=prompt_template(self.session),
            tool_specs=_tool_specs_for_session(self.session),
            budget=budget_of(self.session), model=None, mode="single")
        persist_run_spec(self.run, spec)
        return spec

    def test_missing_run_spec_requires_recovery(self):
        result = run_journal.resume_run(self.run)
        self.assertFalse(result["ok"])
        self.assertEqual(result["reason"], "missing_run_spec")
        self.record.refresh_from_db()
        self.assertEqual(self.record.status, TaskStatus.RECOVERY_REQUIRED)
        self.assertTrue(AssistantRunEvent.objects.filter(
            run=self.run, type="recovery_required").exists())

    def test_incompatible_config_requires_recovery(self):
        spec = self._persist_spec()
        stored = spec.to_dict()
        stored["config"] = {**stored["config"], "budget": {"max_iterations": 1}}
        AssistantRun.objects.filter(pk=self.run.pk).update(run_spec=stored)
        self.run.refresh_from_db()
        TaskRecord.objects.filter(pk=self.record.pk).update(status=TaskStatus.FAILED)
        result = run_journal.resume_run(self.run)
        self.assertFalse(result["ok"])
        self.assertEqual(result["reason"], "incompatible")
        self.assertIn("budget", result["changes"])
        self.record.refresh_from_db()
        self.assertEqual(self.record.status, TaskStatus.RECOVERY_REQUIRED)

    def test_unknown_side_effect_requires_recovery(self):
        self._persist_spec()
        TaskRecord.objects.filter(pk=self.record.pk).update(status=TaskStatus.RUNNING)
        run_journal.append_event(self.run, "tool_call", {
            "tool_use_id": "t1", "name": "propose_shot_edit", "args_hash": "h1"})
        result = run_journal.resume_run(self.run)
        self.assertFalse(result["ok"])
        self.assertEqual(result["reason"], "unknown_tool_result")
        self.assertEqual(result["tools"], ["propose_shot_edit"])
        self.record.refresh_from_db()
        self.assertEqual(self.record.status, TaskStatus.RECOVERY_REQUIRED)

    def test_idempotent_unknown_is_safely_retried(self):
        self._persist_spec()
        TaskRecord.objects.filter(pk=self.record.pk).update(status=TaskStatus.RUNNING)
        run_journal.append_event(self.run, "tool_call", {
            "tool_use_id": "t1", "name": "get_outline", "args_hash": "h1"})
        with self.captureOnCommitCallbacks(execute=True):
            result = run_journal.resume_run(self.run)
        self.assertTrue(result["ok"], result)
        self.assertTrue(result["dispatched"])
        self.assertEqual(result["safe_retry_tools"], ["get_outline"])
        self.record.refresh_from_db()
        self.assertEqual(self.record.status, TaskStatus.PENDING)
        self.send.assert_called()
        self.run.refresh_from_db()
        self.assertIsNone(self.run.lease_owner)

    def test_terminal_run_not_resumable(self):
        self._persist_spec()
        TaskRecord.objects.filter(pk=self.record.pk).update(status=TaskStatus.SUCCESS)
        result = run_journal.resume_run(self.run)
        self.assertEqual(result["reason"], "not_resumable")


class RunJournalApiTests(AssistantFixtureMixin, APITestCase):
    def setUp(self):
        super().setUp()
        self.record = TaskRecord.objects.create(
            play=self.play, task_type=TaskType.ASSISTANT_TURN,
            input_summary={"session_id": self.session.pk})
        self.run = ensure_run(self.record, self.session)
        for i in range(3):
            run_journal.append_event(self.run, "plan_updated", {"plan_id": i})

    def _get(self, user, path):
        self.client.force_authenticate(user)
        return self.client.get(path)

    def test_events_owner_after_seq(self):
        resp = self._get(self.producer, f"/api/assistant/runs/{self.run.pk}/events/?after_seq=1")
        self.assertEqual(resp.status_code, 200, resp.data)
        self.assertEqual([e["seq"] for e in resp.data["events"]], [2, 3])
        self.assertFalse(resp.data["has_more"])
        self.assertEqual(resp.data["next_after_seq"], 3)
        self.assertEqual(resp.data["last_seq"], 3)

    def test_events_play_member_non_owner_forbidden(self):
        resp = self._get(self.viewer, f"/api/assistant/runs/{self.run.pk}/events/")
        self.assertEqual(resp.status_code, 403)

    def test_events_non_member_404(self):
        stranger = CustomUser.objects.create_user(
            username="journal-stranger", password="Passw0rd!123")
        resp = self._get(stranger, f"/api/assistant/runs/{self.run.pk}/events/")
        self.assertEqual(resp.status_code, 404)

    def test_admin_can_read_events(self):
        admin = CustomUser.objects.create_user(
            username="journal-admin", password="Passw0rd!123", is_platform_admin=True)
        resp = self._get(admin, f"/api/assistant/runs/{self.run.pk}/events/")
        self.assertEqual(resp.status_code, 200, resp.data)

    def test_stream_reconnect_after_seq(self):
        resp = self._get(
            self.producer, f"/api/assistant/runs/{self.run.pk}/stream/?after_seq=1&wait=0")
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp["Content-Type"].split(";")[0], "text/event-stream")
        body = b"".join(resp.streaming_content).decode("utf-8")
        self.assertEqual(re.findall(r"^id: (\d+)$", body, re.M), ["2", "3"])
        self.assertIn("event: end", body)

    def test_resume_endpoint_owner_and_permissions(self):
        self.client.force_authenticate(self.viewer)
        self.assertEqual(self.client.post(f"/api/assistant/runs/{self.run.pk}/resume/").status_code,
                         403)
        self.client.force_authenticate(self.producer)
        resp = self.client.post(f"/api/assistant/runs/{self.run.pk}/resume/")
        self.assertEqual(resp.status_code, 409, resp.data)
        self.assertEqual(resp.data["reason"], "missing_run_spec")

    def test_summary_includes_journal(self):
        run_journal.write_snapshot(self.run)
        resp = self._get(self.producer, f"/api/assistant/runs/{self.run.pk}/")
        self.assertEqual(resp.status_code, 200, resp.data)
        self.assertEqual(resp.data["journal"]["last_seq"], 3)
        self.assertEqual(resp.data["journal"]["events"], 3)
        self.assertIn("snapshot", resp.data["diagnostics"])


class RunnerJournalTests(AssistantFixtureMixin, TestCase):
    def _record(self):
        record = TaskRecord.objects.create(
            play=self.play, task_type=TaskType.ASSISTANT_TURN,
            input_summary={"session_id": self.session.pk})
        from apps.creation.assistant.runner import _save
        _save(self.session, "user", [{"type": "text", "text": "看下大纲"}], record)
        AssistantSession.objects.filter(pk=self.session.pk).update(running_task=record)
        return record

    def _run(self, record, gateway):
        from apps.creation.assistant.runner import run_assistant_turn
        with mock.patch("apps.ai_gateway.gateway.AIGateway", return_value=gateway):
            run_assistant_turn(record.pk)
        record.refresh_from_db()
        return AssistantRun.objects.get(task_record=record)

    def test_turn_writes_journal_trace_and_summary(self):
        record = self._record()
        run = self._run(record, FakeChatGateway([_use("t1", "get_outline", {}), _say("完成")]))
        types = list(AssistantRunEvent.objects.filter(run=run).order_by("seq")
                     .values_list("type", flat=True))
        self.assertEqual(types[0], "run_started")
        self.assertIn("tool_call", types)
        self.assertIn("tool_result", types)
        self.assertIn("run_finished", types)
        self.assertEqual(record.output_summary["trace"]["run_id"], run.pk)
        run.refresh_from_db()
        self.assertIsNone(run.lease_owner)
        self.assertTrue(AssistantRunSnapshot.objects.filter(run=run).exists())
        from apps.creation.assistant.run_spec import build_run_summary
        summary = build_run_summary(run, include_diagnostics=True)
        self.assertEqual(summary["journal"]["last_seq"], run.last_seq)
        self.assertGreater(summary["journal"]["events"], 0)
        self.assertIn("snapshot", summary["diagnostics"])

    def test_runner_reuses_completed_side_effect_result(self):
        record = self._record()
        run = ensure_run(record, self.session)
        args = {"shot_id": self.shot.pk, "dialogue": "新台词", "summary": "改台词"}
        args_hash = run_journal.tool_args_hash("propose_shot_edit", args)
        run_journal.append_event(run, "tool_call", {
            "tool_use_id": "old", "name": "propose_shot_edit", "args_hash": args_hash})
        run_journal.append_event(run, "tool_result", {
            "tool_use_id": "old", "name": "propose_shot_edit", "is_error": False,
            "result_hash": "rh", "result_text": '{"proposal_id": 999}'})
        run = self._run(record, FakeChatGateway([
            _use("t1", "propose_shot_edit", args), _say("完成")]))
        from apps.creation.assistant.models import AssistantProposal
        self.assertEqual(AssistantProposal.objects.count(), 0)
        tool_message = AssistantMessage.objects.filter(
            session=self.session, role=MessageRole.TOOL).order_by("-seq").first()
        self.assertIn("999", tool_message.content[0]["content"])
        calls = list(AssistantRunEvent.objects.filter(run=run, type="tool_call")
                     .values_list("payload", flat=True))
        self.assertTrue(any(call.get("name") == "propose_shot_edit" for call in calls))
        # 复用时为新的 tool_use_id 补齐了结果事件，日志无悬空调用
        self.assertTrue(AssistantRunEvent.objects.filter(
            run=run, type="tool_result", payload__tool_use_id="t1").exists())


class IdempotentSubmissionTests(AssistantFixtureMixin, APITestCase):
    def setUp(self):
        super().setUp()
        self.url = f"/api/assistant/sessions/{self.session.pk}/messages/"

    def test_duplicate_key_returns_same_run(self):
        self.client.force_authenticate(self.producer)
        with self.captureOnCommitCallbacks(execute=True):
            first = self.client.post(self.url, {"text": "改一下", "idempotency_key": "k1"},
                                     format="json")
        self.assertEqual(first.status_code, 202, first.data)
        second = self.client.post(self.url, {"text": "改一下", "idempotency_key": "k1"},
                                  format="json")
        self.assertEqual(second.status_code, 202, second.data)
        self.assertEqual(second.data["task_record_id"], first.data["task_record_id"])
        self.assertEqual(second.data["run_id"], first.data["run_id"])
        self.assertTrue(second.data.get("duplicate"))
        self.assertEqual(TaskRecord.objects.filter(
            play=self.play, task_type=TaskType.ASSISTANT_TURN).count(), 1)
        self.assertEqual(AssistantMessage.objects.filter(
            session=self.session, role=MessageRole.USER).count(), 1)

    def test_different_keys_create_different_runs(self):
        self.client.force_authenticate(self.producer)
        with self.captureOnCommitCallbacks(execute=True):
            first = self.client.post(self.url, {"text": "一", "idempotency_key": "a"},
                                     format="json")
        TaskRecord.objects.filter(pk=first.data["task_record_id"]).update(
            status=TaskStatus.SUCCESS)
        AssistantSession.objects.filter(pk=self.session.pk).update(running_task=None)
        with self.captureOnCommitCallbacks(execute=True):
            second = self.client.post(self.url, {"text": "二", "idempotency_key": "b"},
                                      format="json")
        self.assertNotEqual(first.data["run_id"], second.data["run_id"])

    def test_invalid_key_rejected(self):
        self.client.force_authenticate(self.producer)
        resp = self.client.post(self.url, {"text": "x", "idempotency_key": "  "}, format="json")
        self.assertEqual(resp.status_code, 400)
