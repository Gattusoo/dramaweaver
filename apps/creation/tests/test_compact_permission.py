"""手动压缩写权限（openspec change: 2026-11-25-backend-assistant-compact-write-permission）。

手动 compact 是会话写操作：与 messages / tree_navigate 一致校验短剧写权限，
只读成员 403 且不产生压缩摘要/模型调用；权限判定先于运行中 409。
"""
from unittest.mock import patch

from rest_framework.test import APITestCase

from apps.creation.assistant.models import AssistantSession
from apps.creation.assistant.session_tree import SessionStorage, SessionTreeManager
from apps.creation.models import (
    AgentConfig, MemberRole, PlayMember, TaskRecord, TaskStatus, TaskType,
)
from apps.creation.tests.test_assistant import AssistantFixtureMixin

# 小窗口配置使 4 条消息即可触发压缩（每组各自成组，keep=1 保留最后一条）
COMPACT_CFG = {"context_window": 200, "reserve_tokens": 10, "keep_recent_tokens": 1}


class CompactWritePermissionTests(AssistantFixtureMixin, APITestCase):
    """compact 端点的 403/200/409 与权限优先级。"""

    def setUp(self):
        super().setUp()
        self.vcfg = AgentConfig.objects.create(
            name="viewer-cfg", created_by=self.viewer,
            assistant_compaction=dict(COMPACT_CFG))
        self.vsession = AssistantSession.objects.create(
            play=self.play, user=self.viewer, agent_config=self.vcfg)
        path = SessionStorage.get_session_file(
            str(self.vsession.play_id), str(self.vsession.pk))
        path.unlink(missing_ok=True)
        self.addCleanup(path.unlink, missing_ok=True)
        # 走真实写入路径造历史（JSONL 不存在时 compact 从 DB 重建）
        from apps.creation.assistant.runner import _save
        for role, text in (("user", "q1"), ("assistant", "a1"),
                           ("user", "q2"), ("assistant", "a2")):
            _save(self.vsession, role, [{"type": "text", "text": text}], None)
        self.url = f"/api/assistant/sessions/{self.vsession.pk}/compact/"

    def _compaction_entries(self):
        tree = SessionTreeManager.get_or_create(self.vsession)
        return [e for e in tree.entries if e.type == "compaction"]

    def _set_member_role(self, role):
        PlayMember.objects.filter(play=self.play, user=self.viewer).update(role=role)

    def _running_record(self):
        return TaskRecord.objects.create(
            play=self.play, task_type=TaskType.ASSISTANT_TURN,
            status=TaskStatus.PENDING,
            input_summary={"session_id": self.vsession.pk})

    def test_viewer_403_and_no_compaction(self):
        """只读成员压缩 403：不写会话树、不调用摘要模型。"""
        self.client.force_authenticate(self.viewer)
        with patch("apps.creation.assistant.compaction.llm_summary") as summ:
            resp = self.client.post(self.url, {}, format="json")
        self.assertEqual(resp.status_code, 403, resp.data)
        summ.assert_not_called()
        self.assertEqual(self._compaction_entries(), [], "403 不得写压缩条目")

    def test_restored_write_permission_compacts(self):
        """恢复写权限后 compact 200，摘要写入会话树。"""
        self._set_member_role(MemberRole.EDITOR)
        self.client.force_authenticate(self.viewer)
        with patch("apps.creation.assistant.compaction.llm_summary",
                   return_value="压缩摘要") as summ:
            resp = self.client.post(self.url, {"instructions": "保留设定"},
                                    format="json")
        self.assertEqual(resp.status_code, 200, resp.data)
        summ.assert_called_once()
        compactions = self._compaction_entries()
        self.assertEqual(len(compactions), 1)
        self.assertEqual(compactions[0].content["summary"], "压缩摘要")

    def test_running_task_409_tree_unchanged(self):
        """有运行中轮次时 compact 409，不生成压缩摘要。"""
        self._set_member_role(MemberRole.EDITOR)
        AssistantSession.objects.filter(pk=self.vsession.pk).update(
            running_task=self._running_record())
        self.client.force_authenticate(self.viewer)
        with patch("apps.creation.assistant.compaction.llm_summary") as summ:
            resp = self.client.post(self.url, {}, format="json")
        self.assertEqual(resp.status_code, 409, resp.data)
        summ.assert_not_called()
        self.assertEqual(self._compaction_entries(), [])

    def test_viewer_with_running_task_is_403_not_409(self):
        """权限判定先于运行中判定：只读成员运行中仍返回 403。"""
        AssistantSession.objects.filter(pk=self.vsession.pk).update(
            running_task=self._running_record())
        self.client.force_authenticate(self.viewer)
        resp = self.client.post(self.url, {}, format="json")
        self.assertEqual(resp.status_code, 403, resp.data)
