"""Harness P1-1：执行策略、审批实体/API、等待语义与批次恢复。"""
import json
from datetime import timedelta
from unittest.mock import MagicMock, patch

from django.test import TestCase, override_settings
from django.utils import timezone
from rest_framework.test import APITestCase

from apps.creation.assistant import approvals, events, run_journal
from apps.creation.assistant.models import (
    ApprovalStatus, AssistantApproval, AssistantMessage, AssistantRun, AssistantRunEvent,
    AssistantSession, MessageRole,
)
from apps.creation.assistant.policy import ASK, DENY, PolicyDecision
from apps.creation.assistant.resilience import ToolExecutor, ToolPaused
from apps.creation.assistant.runner import run_assistant_turn
from apps.creation.assistant.tools import ToolContext
from apps.creation.models import TaskRecord, TaskStatus, TaskType
from apps.creation.tests.test_assistant import (
    AssistantFixtureMixin, FakeChatGateway, _say, _use,
)
from apps.core.system.models import CustomUser, UserRole


def _decision(effect=ASK, *, stage="execution", risk="high", fingerprint="fp-test",
              reason="execution_approval_required", tool="memory_save"):
    return PolicyDecision(
        effect=effect, stage=stage, reason=reason, risk=risk,
        requires_confirmation=effect != "allow", tool=tool,
        matched_rule="execution_ask" if effect == ASK else "explicit_deny",
        policy_fingerprint=fingerprint,
    )


class ApprovalFixtureMixin(AssistantFixtureMixin):
    def make_run(self, *, status=TaskStatus.WAITING_APPROVAL, tool_name="memory_save",
                 args=None, tool_use_id="t1", decision=None, content=None):
        args = args if args is not None else {"content": "记忆", "revision": "r1"}
        record = TaskRecord.objects.create(
            play=self.play, task_type=TaskType.ASSISTANT_TURN, status=status,
            input_summary={"session_id": self.session.pk})
        run = AssistantRun.objects.create(
            task_record=record, session=self.session, play=self.play,
            idempotency_key=f"approval-test:{record.pk}",
            run_spec={"config": {"policy_profile": "default", "tool_manifest_hash": "mh",
                                 "tool_names": [tool_name]}})
        message = AssistantMessage.objects.create(
            session=self.session, seq=self.session.messages.count() + 1,
            role=MessageRole.ASSISTANT,
            content=content or [{"type": "tool_use", "id": tool_use_id,
                                 "name": tool_name, "input": args}],
            task_record=record)
        approval = approvals.create_approval(
            run, self.session, message, tool_use_id=tool_use_id,
            tool_name=tool_name, args=args, decision=decision or _decision())
        return record, run, message, approval

    def as_(self, user):
        self.client.force_authenticate(user)
        return self.client


class ApprovalServiceTests(ApprovalFixtureMixin, TestCase):
    def test_approval_bound_to_run_and_tool_use_id(self):
        record, run, message, approval = self.make_run()
        self.assertEqual((approval.status, approval.payer_id),
                         (ApprovalStatus.PENDING, self.producer.pk))
        self.assertEqual(approval.args_hash,
                         run_journal.tool_args_hash("memory_save",
                                                    {"content": "记忆", "revision": "r1"}))
        self.assertEqual(approval.policy_fingerprint, "fp-test")
        self.assertEqual(approval.assistant_message_id, message.pk)
        again = approvals.create_approval(
            run, self.session, message, tool_use_id="t1", tool_name="memory_save",
            args={"content": "记忆", "revision": "r1"}, decision=_decision())
        self.assertEqual(again.pk, approval.pk)
        self.assertEqual(AssistantApproval.objects.filter(run=run).count(), 1)
        other = approvals.create_approval(
            run, self.session, message, tool_use_id="t2", tool_name="memory_save",
            args={"content": "记忆2", "revision": "r1"}, decision=_decision())
        self.assertNotEqual(other.pk, approval.pk)
        self.assertEqual(AssistantApproval.objects.filter(run=run).count(), 2)

    def test_args_change_resets_pending(self):
        record, run, message, approval = self.make_run()
        old_hash = approval.args_hash
        reset = approvals.create_approval(
            run, self.session, message, tool_use_id="t1", tool_name="memory_save",
            args={"content": "不同", "revision": "r1"}, decision=_decision())
        reset.refresh_from_db()
        self.assertEqual(reset.pk, approval.pk)
        self.assertNotEqual(reset.args_hash, old_hash)
        self.assertEqual(reset.status, ApprovalStatus.PENDING)

    def test_only_payer_can_decide(self):
        record, run, message, approval = self.make_run()
        with self.assertRaises(approvals.ApprovalPermission):
            approvals.decide(approval, user=self.viewer, decision="approved")
        approval.refresh_from_db()
        self.assertEqual(approval.status, ApprovalStatus.PENDING)
        decided = approvals.decide(approval, user=self.producer, decision="approved")
        self.assertEqual(decided.status, ApprovalStatus.APPROVED)
        with self.assertRaises(approvals.ApprovalInvalid) as ctx:
            approvals.decide(decided, user=self.producer, decision="rejected")
        self.assertEqual(ctx.exception.code, "approval_not_pending")

    def test_expected_args_hash_is_checked(self):
        record, run, message, approval = self.make_run()
        with self.assertRaises(approvals.ApprovalInvalid) as ctx:
            approvals.decide(approval, user=self.producer, decision="approved",
                             expected_args_hash="bad")
        self.assertEqual(ctx.exception.code, "approval_invalidated")

    def test_consume_once_and_policy_change(self):
        record, run, message, approval = self.make_run()
        approvals.decide(approval, user=self.producer, decision="approved")
        with self.assertRaises(approvals.ApprovalInvalid) as ctx:
            approvals.consume(approval, tool_use_id="t1",
                              args_hash=approval.args_hash,
                              policy_fingerprint="different")
        self.assertEqual(ctx.exception.code, "approval_policy_changed")
        approval.refresh_from_db()
        self.assertEqual(approval.status, ApprovalStatus.APPROVED)
        consumed = approvals.consume(approval, tool_use_id="t1",
                                     args_hash=approval.args_hash,
                                     policy_fingerprint="fp-test")
        self.assertEqual(consumed.status, ApprovalStatus.CONSUMED)
        with self.assertRaises(approvals.ApprovalInvalid) as ctx:
            approvals.consume(consumed, tool_use_id="t1",
                              args_hash=approval.args_hash,
                              policy_fingerprint="fp-test")
        self.assertEqual(ctx.exception.code, "approval_consumed")

    def test_expiry_fails_waiting_task(self):
        record, run, message, approval = self.make_run()
        AssistantApproval.objects.filter(pk=approval.pk).update(
            expires_at=timezone.now() - timedelta(seconds=1))
        count = approvals.expire_stale(session=self.session)
        self.assertEqual(count, 1)
        approval.refresh_from_db()
        record.refresh_from_db()
        self.assertEqual(approval.status, ApprovalStatus.EXPIRED)
        self.assertEqual(record.status, TaskStatus.FAILED)
        self.assertIsNotNone(record.completed_at)


class ApprovalApiTests(ApprovalFixtureMixin, APITestCase):
    def setUp(self):
        super().setUp()
        from apps.ai_gateway import redis_client
        redis_client.reset_store()
        self.addCleanup(redis_client.reset_store)

    def _approve_url(self, approval, action="approve"):
        return f"/api/assistant/approvals/{approval.pk}/{action}/"

    def test_list_filters_and_visibility(self):
        record, run, message, approval = self.make_run()
        data = self.as_(self.producer).get(
            "/api/assistant/approvals/?status=pending").data["results"]
        self.assertEqual([row["id"] for row in data], [approval.pk])
        self.assertTrue(data[0]["can_decide"])
        viewer_rows = self.as_(self.viewer).get(
            "/api/assistant/approvals/").data["results"]
        self.assertEqual([row["id"] for row in viewer_rows], [approval.pk])
        self.assertFalse(viewer_rows[0]["can_decide"])
        stranger = CustomUser.objects.create_user(
            username="apx", password="Passw0rd!123", role=UserRole.PRODUCER)
        self.assertEqual(self.as_(stranger).get(
            "/api/assistant/approvals/").data["results"], [])
        self.assertEqual(self.as_(stranger).get(
            f"/api/assistant/approvals/{approval.pk}/").status_code, 404)
        self.assertEqual(self.as_(self.producer).get(
            f"/api/assistant/runs/{run.pk}/approvals/").data["approvals"][0]["id"],
            approval.pk)

    def test_non_payer_approve_403_and_state_unchanged(self):
        record, run, message, approval = self.make_run()
        resp = self.as_(self.viewer).post(self._approve_url(approval), {}, format="json")
        self.assertEqual(resp.status_code, 403)
        self.assertEqual(resp.data["reason"], "approval_payer_mismatch")
        approval.refresh_from_db()
        self.assertEqual(approval.status, ApprovalStatus.PENDING)

    def test_admin_can_read_but_not_approve(self):
        record, run, message, approval = self.make_run()
        admin = CustomUser.objects.create_superuser(
            username="apadmin", password="Passw0rd!123", email="a@x.com")
        self.assertEqual(self.as_(admin).get(
            f"/api/assistant/approvals/{approval.pk}/").status_code, 200)
        self.assertEqual(self.as_(admin).post(
            self._approve_url(approval), {}, format="json").status_code, 403)

    @patch("apps.creation.assistant.run_journal.resume_run",
           return_value={"ok": True, "dispatched": True, "status": 202})
    def test_approve_dispatches_and_is_one_shot(self, resume):
        record, run, message, approval = self.make_run()
        resp = self.as_(self.producer).post(
            self._approve_url(approval), {"reason": "同意"}, format="json")
        self.assertEqual(resp.status_code, 200, resp.data)
        self.assertEqual(resp.data["approval"]["status"], ApprovalStatus.APPROVED)
        self.assertEqual(resp.data["approval"]["decision_reason"], "同意")
        self.assertTrue(resp.data["resume"]["ok"])
        resume.assert_called_once()
        again = self.as_(self.producer).post(
            self._approve_url(approval), {}, format="json")
        self.assertEqual(again.status_code, 409)
        self.assertEqual(again.data["reason"], "approval_not_pending")

    @patch("apps.creation.assistant.run_journal.resume_run",
           return_value={"ok": True, "dispatched": True, "status": 202})
    def test_expected_args_hash_mismatch(self, resume):
        record, run, message, approval = self.make_run()
        resp = self.as_(self.producer).post(
            self._approve_url(approval), {"expected_args_hash": "bad"}, format="json")
        self.assertEqual(resp.status_code, 409)
        self.assertEqual(resp.data["reason"], "approval_invalidated")
        resume.assert_not_called()

    @patch("apps.creation.assistant.run_journal.resume_run",
           return_value={"ok": True, "dispatched": True, "status": 202})
    def test_expired_approve_409_and_task_failed(self, resume):
        record, run, message, approval = self.make_run()
        AssistantApproval.objects.filter(pk=approval.pk).update(
            expires_at=timezone.now() - timedelta(seconds=1))
        resp = self.as_(self.producer).post(
            self._approve_url(approval), {}, format="json")
        self.assertEqual(resp.status_code, 409)
        self.assertEqual(resp.data["reason"], "approval_expired")
        approval.refresh_from_db()
        record.refresh_from_db()
        self.assertEqual(approval.status, ApprovalStatus.EXPIRED)
        self.assertEqual(record.status, TaskStatus.FAILED)
        resume.assert_not_called()

    @patch("apps.creation.assistant.run_journal.resume_run",
           return_value={"ok": True, "dispatched": True, "status": 202})
    def test_reject_carries_reason(self, resume):
        record, run, message, approval = self.make_run()
        resp = self.as_(self.producer).post(
            self._approve_url(approval, "reject"), {"reason": "不要写记忆"}, format="json")
        self.assertEqual(resp.status_code, 200, resp.data)
        self.assertEqual(resp.data["approval"]["status"], ApprovalStatus.REJECTED)
        self.assertEqual(resp.data["approval"]["decision_reason"], "不要写记忆")
        resume.assert_called_once()


class WaitingSemanticsTests(ApprovalFixtureMixin, APITestCase):
    def setUp(self):
        super().setUp()
        from apps.ai_gateway import redis_client
        redis_client.reset_store()
        self.addCleanup(redis_client.reset_store)

    def test_session_exposes_waiting_and_pending_approval(self):
        record, run, message, approval = self.make_run()
        data = self.as_(self.producer).get(
            f"/api/assistant/sessions/{self.session.pk}/").data
        self.assertEqual(data["waiting_task_id"], record.pk)
        self.assertIsNone(data["running_task_id"])
        self.assertEqual(data["pending_approval"]["id"], approval.pk)

    def test_message_while_waiting_409_without_new_run(self):
        record, run, message, approval = self.make_run()
        before = TaskRecord.objects.count()
        resp = self.as_(self.producer).post(
            f"/api/assistant/sessions/{self.session.pk}/messages/",
            {"text": "继续"}, format="json")
        self.assertEqual(resp.status_code, 409)
        self.assertEqual(resp.data["reason"], "approval_pending")
        self.assertEqual(resp.data["approval_id"], approval.pk)
        self.assertEqual(TaskRecord.objects.count(), before)

    def test_cancel_cancels_waiting_and_approval(self):
        record, run, message, approval = self.make_run()
        resp = self.as_(self.producer).post(
            f"/api/assistant/sessions/{self.session.pk}/cancel/")
        self.assertEqual(resp.status_code, 200, resp.data)
        self.assertEqual(resp.data["cancelled_approvals"], 1)
        approval.refresh_from_db()
        record.refresh_from_db()
        self.assertEqual(approval.status, ApprovalStatus.CANCELLED)
        self.assertEqual(record.status, TaskStatus.CANCELLED)
        self.assertIn("cancelled", [e["type"] for e in events.read(self.session.pk)[0]])


class ExecutorPolicyTests(ApprovalFixtureMixin, TestCase):
    def _executor(self, run, **kwargs):
        kwargs.setdefault("tool_names", ["memory_save"])
        return ToolExecutor({"max_tool_calls": 5, "max_tool_attempts": 3},
                            self.session.pk, run=run, **kwargs)

    def test_ask_pauses_and_creates_pending(self):
        record, run, message, _ = self.make_run(status=TaskStatus.RUNNING)
        AssistantApproval.objects.filter(run=run).delete()
        ctx = ToolContext(self.session, message)
        with self.assertRaises(ToolPaused) as caught:
            self._executor(run).run(
                ctx, "memory_save", {"content": "x", "revision": "r"},
                tool_use_id="t9")
        approval = caught.exception.approval
        self.assertEqual((approval.status, approval.tool_use_id),
                         (ApprovalStatus.PENDING, "t9"))
        self.assertEqual(approval.assistant_message_id, message.pk)

    def test_fallback_cannot_bypass_policy(self):
        from dataclasses import replace

        from apps.creation.assistant import resilience, tool_manifest
        from apps.creation.assistant.tools import ToolError
        record, run, message, _ = self.make_run(status=TaskStatus.RUNNING)
        AssistantApproval.objects.filter(run=run).delete()
        ctx = ToolContext(self.session, message)
        real_get_tool = resilience.get_tool
        real_manifest_for = tool_manifest.manifest_for

        def fake_get_tool(name):
            if name != "synth_primary":
                return real_get_tool(name)
            spec = dict(real_get_tool("memory_save"))
            spec.update({"name": "synth_primary", "fallback": "memory_save",
                         "handler": lambda ctx, **kw: (_ for _ in ()).throw(
                             ToolError("确定性失败"))})
            return spec

        def fake_manifest(name):
            if name == "synth_primary":
                return replace(real_manifest_for("memory_read"), name="synth_primary")
            return real_manifest_for(name)

        with patch.object(resilience, "get_tool", side_effect=fake_get_tool), \
                patch.object(tool_manifest, "manifest_for", side_effect=fake_manifest):
            with self.assertRaises(ToolPaused) as caught:
                self._executor(run, tool_names=["synth_primary"]).run(
                    ctx, "synth_primary", {"content": "x", "revision": "r"},
                    tool_use_id="fb1")
        approval = caught.exception.approval
        self.assertEqual((approval.tool_name, approval.status),
                         ("memory_save", ApprovalStatus.PENDING))
        self.assertEqual(approval.tool_use_id, "fb1")

    def test_no_interactive_channel_denies_without_pending(self):
        record, run, message, _ = self.make_run(status=TaskStatus.RUNNING)
        AssistantApproval.objects.filter(run=run).delete()
        ctx = ToolContext(self.session, message)
        result, is_error, meta = self._executor(
            run, approval_available=False).run(
            ctx, "memory_save", {"content": "x", "revision": "r"},
            tool_use_id="t9")
        self.assertTrue(is_error)
        self.assertEqual(result["error"], "policy_denied")
        self.assertEqual(result["reason"], "approval_unavailable")
        self.assertEqual(meta["policy"]["effect"], DENY)
        self.assertFalse(AssistantApproval.objects.filter(run=run).exists())


class ApprovalRunnerIntegrationTests(ApprovalFixtureMixin, TestCase):
    def turn(self, gw, text="记住这个", input_summary=None):
        from apps.creation.assistant.runner import _save
        record = TaskRecord.objects.create(
            play=self.play, task_type=TaskType.ASSISTANT_TURN,
            input_summary={"session_id": self.session.pk, **(input_summary or {})})
        _save(self.session, "user", [{"type": "text", "text": text}], record)
        AssistantSession.objects.filter(pk=self.session.pk).update(running_task=record)
        with patch("apps.ai_gateway.gateway.AIGateway", return_value=gw):
            run_assistant_turn(record.pk)
        record.refresh_from_db()
        self.session.refresh_from_db()
        return record

    def resume_turn(self, run, gw):
        with patch("apps.creation.assistant.run_journal._dispatch_turn"):
            result = run_journal.resume_run(run)
        self.assertEqual(result["status"], 202, result)
        self.assertTrue(result["dispatched"])
        with patch("apps.ai_gateway.gateway.AIGateway", return_value=gw):
            run_assistant_turn(run.task_record_id)
        run.task_record.refresh_from_db()
        return run.task_record

    def test_pause_then_approve_executes_once_and_finishes(self):
        gw = FakeChatGateway([
            _use("t1", "memory_save", {"content": "记忆内容", "revision": "r1"}),
            _say("本该继续"),
        ])
        record = self.turn(gw)
        self.assertEqual(record.status, TaskStatus.WAITING_APPROVAL)
        self.session.refresh_from_db()
        self.assertIsNone(self.session.running_task)
        approval = AssistantApproval.objects.get(run__task_record=record)
        self.assertEqual(approval.status, ApprovalStatus.PENDING)
        self.assertEqual(len(gw.calls), 1)
        run = AssistantRun.objects.get(task_record=record)
        self.assertTrue(run_journal.read_events(run)[0])
        types = [e.type for e in run.events.all()]
        self.assertIn("approval_required", types)
        self.assertNotIn("run_finished", types)

        approvals.decide(approval, user=self.producer, decision="approved")
        resumed = self.resume_turn(run, FakeChatGateway([_say("已完成")]))
        self.assertEqual(resumed.status, TaskStatus.SUCCESS)
        approval.refresh_from_db()
        self.assertEqual(approval.status, ApprovalStatus.CONSUMED)
        self.assertTrue(run_journal.lookup_tool_result(run, "t1"))
        # 恢复后模型收到 tool_result，且工具只产生一次结果
        self.assertEqual(self.session.messages.filter(role=MessageRole.TOOL).count(), 1)
        tool_msg = self.session.messages.filter(role=MessageRole.TOOL).first()
        self.assertEqual(tool_msg.content[0]["tool_use_id"], "t1")

    def test_reject_returns_rejection_to_model_and_finishes(self):
        gw = FakeChatGateway([
            _use("t1", "memory_save", {"content": "记忆内容", "revision": "r1"}),
            _say("本该继续"),
        ])
        record = self.turn(gw)
        run = AssistantRun.objects.get(task_record=record)
        approval = AssistantApproval.objects.get(run=run)
        approvals.decide(approval, user=self.producer, decision="rejected",
                         reason="不要保存")
        gateway = FakeChatGateway([_say("好的，不保存")])
        resumed = self.resume_turn(run, gateway)
        self.assertEqual(resumed.status, TaskStatus.SUCCESS)
        approval.refresh_from_db()
        self.assertEqual(approval.status, ApprovalStatus.REJECTED)
        self.assertTrue(run_journal.lookup_tool_result(run, "t1")["is_error"])
        context = json.dumps(gateway.calls[0], ensure_ascii=False)
        self.assertIn("approval_rejected", context)
        self.assertIn("不要保存", context)

    def test_batch_reuses_completed_sibling(self):
        content = [
            {"type": "tool_use", "id": "r1", "name": "get_outline", "input": {}},
            {"type": "tool_use", "id": "w1", "name": "memory_save",
             "input": {"content": "批次", "revision": "r1"}},
        ]
        gw = FakeChatGateway([
            {"content_blocks": content, "stop_reason": "tool_use",
             "usage": {"input_tokens": 1, "output_tokens": 1}},
            _say("继续"),
        ])
        record = self.turn(gw)
        run = AssistantRun.objects.get(task_record=record)
        approval = AssistantApproval.objects.get(run=run, tool_use_id="w1")
        self.assertEqual(approval.status, ApprovalStatus.PENDING)
        # 同批次已完成的只读调用有结果；等待中的写调用没有
        self.assertTrue(run_journal.lookup_tool_result(run, "r1"))
        self.assertIsNone(run_journal.lookup_tool_result(run, "w1"))
        approvals.decide(approval, user=self.producer, decision="approved")
        gateway = FakeChatGateway([_say("完成")])
        resumed = self.resume_turn(run, gateway)
        self.assertEqual(resumed.status, TaskStatus.SUCCESS)
        tool_events = [e for e in run.events.filter(type="tool_result")
                       if e.payload.get("tool_use_id") == "r1"]
        self.assertEqual(len(tool_events), 1)  # 兄弟调用未重跑
        tool_msg = self.session.messages.filter(role=MessageRole.TOOL).first()
        self.assertEqual({b["tool_use_id"] for b in tool_msg.content}, {"r1", "w1"})

    def test_resume_with_pending_approval_does_not_dispatch(self):
        gw = FakeChatGateway([
            _use("t1", "memory_save", {"content": "记忆内容", "revision": "r1"}),
            _say("本该继续"),
        ])
        record = self.turn(gw)
        run = AssistantRun.objects.get(task_record=record)
        with patch("apps.creation.assistant.run_journal._dispatch_turn") as dispatch:
            result = run_journal.resume_run(run)
        self.assertEqual(result["status"], 202)
        self.assertFalse(result["dispatched"])
        self.assertEqual(result["reason"], "waiting_approval")
        dispatch.assert_not_called()
        record.refresh_from_db()
        self.assertEqual(record.status, TaskStatus.WAITING_APPROVAL)

    def test_db_approval_is_authoritative_when_events_missing(self):
        gw = FakeChatGateway([
            _use("t1", "memory_save", {"content": "记忆内容", "revision": "r1"}),
            _say("本该继续"),
        ])
        record = self.turn(gw)
        run = AssistantRun.objects.get(task_record=record)
        approval = AssistantApproval.objects.get(run=run)
        approvals.decide(approval, user=self.producer, decision="approved")
        AssistantRunEvent.objects.filter(run=run).delete()
        resumed = self.resume_turn(run, FakeChatGateway([_say("完成")]))
        self.assertEqual(resumed.status, TaskStatus.SUCCESS)
        approval.refresh_from_db()
        self.assertEqual(approval.status, ApprovalStatus.CONSUMED)

    def test_resume_with_expired_approval_does_not_execute(self):
        gw = FakeChatGateway([
            _use("t1", "memory_save", {"content": "记忆内容", "revision": "r1"}),
            _say("本该继续"),
        ])
        record = self.turn(gw)
        run = AssistantRun.objects.get(task_record=record)
        AssistantApproval.objects.filter(run=run).update(
            expires_at=timezone.now() - timedelta(seconds=1))
        with patch("apps.creation.assistant.run_journal._dispatch_turn") as dispatch:
            result = run_journal.resume_run(run)
        self.assertEqual(result["status"], 409)
        self.assertEqual(result["reason"], "approval_expired")
        dispatch.assert_not_called()
        record.refresh_from_db()
        self.assertEqual(record.status, TaskStatus.FAILED)
        self.assertIsNone(run_journal.lookup_tool_result(run, "t1"))

    @override_settings(ASSISTANT_APPROVAL_MODE="unattended")
    def test_unattended_run_denies_instead_of_waiting(self):
        gw = FakeChatGateway([
            _use("t1", "memory_save", {"content": "无人值守", "revision": "r1"}),
            _say("结束"),
        ])
        record = self.turn(gw, input_summary={"trigger": "cron"})
        self.assertEqual(record.status, TaskStatus.SUCCESS)
        self.assertFalse(AssistantApproval.objects.filter(
            run__task_record=record).exists())
        run = AssistantRun.objects.get(task_record=record)
        result = run_journal.lookup_tool_result(run, "t1")
        self.assertTrue(result["is_error"])
        self.assertIn("approval_unavailable", result["result_text"] or "")


class TrustBoundaryTests(ApprovalFixtureMixin, TestCase):
    def setUp(self):
        super().setUp()
        from apps.creation.assistant.models import TrustLevel
        TrustLevel.objects.update_or_create(
            user=self.producer, defaults={"trust_score": 0.99,
                                          "auto_approve_threshold": None})

    @override_settings(ENABLE_PROGRESSIVE_AUTONOMY=True,
                       AUTO_APPROVE_MIN_CONFIDENCE=0.5)
    def test_generation_and_critical_excluded_from_auto_approve(self):
        from apps.creation.assistant.models import ProposalKind
        from apps.creation.assistant.trust import should_auto_approve
        normal = MagicMock(pk=1, kind=ProposalKind.EPISODE_SCRIPT,
                           payload={"confidence": 0.99})
        self.assertTrue(should_auto_approve(self.producer, normal))
        generation = MagicMock(pk=2, kind=ProposalKind.GENERATION,
                               payload={"confidence": 0.99})
        self.assertFalse(should_auto_approve(self.producer, generation))
        shot_delete = MagicMock(pk=3, kind=ProposalKind.SHOT_DELETE,
                                payload={"confidence": 0.99})
        self.assertFalse(should_auto_approve(self.producer, shot_delete))
        critical = MagicMock(pk=4, kind=ProposalKind.EPISODE_SCRIPT,
                             payload={"confidence": 0.99, "risk": "critical"})
        self.assertFalse(should_auto_approve(self.producer, critical))
        external = MagicMock(pk=5, kind=ProposalKind.EPISODE_SCRIPT,
                             payload={"confidence": 0.99, "external": True})
        self.assertFalse(should_auto_approve(self.producer, external))


class RecoveryPolicyTests(ApprovalFixtureMixin, TestCase):
    def _recover(self, decision_effect):
        record, run, message, _ = self.make_run(
            status=TaskStatus.RUNNING, tool_use_id="t1")
        AssistantApproval.objects.filter(run=run).delete()
        run_journal.append_event(run, "tool_call", {
            "tool_use_id": "t1", "name": "memory_save",
            "args_hash": run_journal.tool_args_hash(
                "memory_save", {"content": "记忆", "revision": "r1"}),
            "args_summary": {"content": "记忆"},
        })
        with patch("apps.creation.assistant.run_journal._recovery_policy") as engine:
            engine.return_value.decide.return_value = _decision(
                decision_effect, reason="execution_approval_required"
                if decision_effect == ASK else "hardline_denied")
            waiting, blocked, resolved = run_journal._recover_unknown_execution_calls(
                run, record, [{"tool_use_id": "t1", "name": "memory_save"}])
        return record, run, waiting, blocked, resolved

    def test_crash_window_ask_creates_pending_and_waits(self):
        record, run, waiting, blocked, resolved = self._recover(ASK)
        record.refresh_from_db()
        self.assertTrue(waiting)
        self.assertEqual(blocked, [])
        self.assertEqual(record.status, TaskStatus.WAITING_APPROVAL)
        approval = AssistantApproval.objects.get(run=run, tool_use_id="t1")
        self.assertEqual(approval.status, ApprovalStatus.PENDING)
        self.assertIn("approval_required",
                      [e.type for e in run.events.all()])

    def test_crash_window_deny_writes_policy_denied(self):
        record, run, waiting, blocked, resolved = self._recover(DENY)
        self.assertFalse(waiting)
        self.assertEqual(blocked, [])
        self.assertEqual(len(resolved), 1)
        result = run_journal.lookup_tool_result(run, "t1")
        self.assertTrue(result["is_error"])
        self.assertIn("policy_denied", result["result_text"] or "")

    def test_consumed_without_result_blocks_recovery(self):
        record, run, message, approval = self.make_run(
            status=TaskStatus.RUNNING, tool_use_id="t1")
        approvals.decide(approval, user=self.producer, decision="approved")
        approvals.consume(approval, tool_use_id="t1", args_hash=approval.args_hash,
                          policy_fingerprint=approval.policy_fingerprint)
        run_journal.append_event(run, "tool_call", {
            "tool_use_id": "t1", "name": "memory_save",
            "args_hash": approval.args_hash, "args_summary": {},
        })
        waiting, blocked, _ = run_journal._recover_unknown_execution_calls(
            run, record, [{"tool_use_id": "t1", "name": "memory_save"}])
        self.assertFalse(waiting)
        self.assertEqual(blocked, ["memory_save"])
