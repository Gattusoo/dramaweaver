"""助手原子变更集：创建/应用/回滚/反向/API（2026-11-29-backend-assistant-change-set）。"""
from unittest.mock import patch

from django.test import TestCase, override_settings
from rest_framework.test import APITestCase

from apps.creation.assistant.change_sets import (
    ChangeSetConflict, ChangeSetInvalid, apply_change_set, build_inverse_change_set,
    create_change_set, discard_change_set, preview_change_set, rollback_change_set,
)
from apps.creation.assistant.models import (
    AssistantChangeSet, AssistantProposal, ChangeSetStatus, ProposalKind, ProposalStatus,
)
from apps.creation.assistant.proposals import apply_proposal, create_proposal, discard_proposal
from apps.creation.assistant import tools
from apps.creation.models import (
    Asset, AssetStatus, AssetType, ReviewLog, Shot, TaskRecord,
)

from .test_assistant import AssistantFixtureMixin


class ChangeSetFixtureMixin(AssistantFixtureMixin):
    def setUp(self):
        super().setUp()
        self.shot2 = Shot.objects.create(scene=self.scene, shot_number=2, dialogue="第二镜")
        # 两个镜头各一个分镜，确保 SHOT 编辑有结构化目标；不影响变更集逻辑
        self.board1 = self.seed(asset_type=AssetType.STORYBOARD, shot=self.shot,
                                metadata={"text": '{"dialogue":"你以为你还能逃吗"}'})
        self.board2 = self.seed(asset_type=AssetType.STORYBOARD, shot=self.shot2,
                                metadata={"text": '{"dialogue":"第二镜"}'})

    def ops(self):
        return [
            {"kind": "SHOT", "args": {"shot_id": self.shot.pk, "dialogue": "改一",
                                      "summary": "改镜头1"}},
            {"kind": "SHOT", "args": {"shot_id": self.shot2.pk, "dialogue": "改二",
                                      "summary": "改镜头2"}},
        ]


class ChangeSetServiceTests(ChangeSetFixtureMixin, TestCase):
    def test_create_aggregates_and_generation_last(self):
        ops = self.ops() + [
            {"kind": "GENERATION", "args": {"action": "redo_shot", "target_id": self.shot2.pk,
                                            "summary": "重做镜头2"}},
        ]
        change_set = create_change_set(self.session, None, ops, "整组修改")
        self.assertEqual(change_set.status, ChangeSetStatus.PENDING)
        proposals = list(change_set.proposals.order_by("position"))
        self.assertEqual(len(proposals), 3)
        self.assertEqual([p.position for p in proposals], [0, 1, 2])
        self.assertEqual(proposals[-1].kind, ProposalKind.GENERATION)
        self.assertEqual(change_set.impacted_asset_ids,
                         sorted({i for p in proposals for i in (p.impacted_asset_ids or [])}))
        self.assertGreater(float(change_set.cost_estimate["estimated_cost"]), 0)
        self.assertTrue(all(p.status == ProposalStatus.PENDING for p in proposals))

    def test_create_is_atomic_and_restores_old_pending(self):
        old = create_proposal(
            self.session, None, ProposalKind.SHOT, payload={"dialogue": "旧提案"},
            summary="旧", episode=self.ep, scene=self.scene, shot=self.shot,
            base_snapshot={"dialogue": "第二镜"})
        count = AssistantProposal.objects.count()
        ops = [
            {"kind": "SHOT", "args": {"shot_id": self.shot.pk, "dialogue": "新", "summary": "新"}},
            {"kind": "SHOT", "args": {"shot_id": 999999, "dialogue": "坏", "summary": "坏"}},
        ]
        with self.assertRaises(ChangeSetInvalid):
            create_change_set(self.session, None, ops, "失败")
        self.assertEqual(AssistantChangeSet.objects.count(), 0)
        self.assertEqual(AssistantProposal.objects.count(), count)
        old.refresh_from_db()
        self.assertEqual(old.status, ProposalStatus.PENDING)

    def test_true_conflict_same_shot_delete_and_edit(self):
        ops = [
            {"kind": "SHOT_DELETE", "args": {"shot_id": self.shot.pk, "summary": "删"}},
            {"kind": "SHOT", "args": {"shot_id": self.shot.pk, "dialogue": "改", "summary": "改"}},
        ]
        with self.assertRaises(ChangeSetInvalid) as ctx:
            create_change_set(self.session, None, ops, "矛盾")
        self.assertEqual(ctx.exception.code, "conflict")
        self.assertFalse(AssistantChangeSet.objects.exists())

    def test_same_target_disjoint_fields_allowed(self):
        ops = [
            {"kind": "SHOT", "args": {"shot_id": self.shot.pk, "dialogue": "新对白",
                                      "summary": "改对白"}},
            {"kind": "SHOT", "args": {"shot_id": self.shot.pk, "emotion_tag": "紧张",
                                      "summary": "改情绪"}},
        ]
        change_set = create_change_set(self.session, None, ops, "同镜头不同字段")
        apply_change_set(change_set.pk, self.producer)
        self.shot.refresh_from_db()
        self.assertEqual((self.shot.dialogue, self.shot.emotion_tag), ("新对白", "紧张"))
        rollback_change_set(change_set.pk, self.producer)
        self.shot.refresh_from_db()
        self.assertEqual((self.shot.dialogue, self.shot.emotion_tag),
                         ("你以为你还能逃吗", ""))

    def test_same_target_overlapping_field_rejected(self):
        ops = [
            {"kind": "SHOT", "args": {"shot_id": self.shot.pk, "dialogue": "A", "summary": "A"}},
            {"kind": "SHOT", "args": {"shot_id": self.shot.pk, "dialogue": "B", "summary": "B"}},
        ]
        with self.assertRaises(ChangeSetInvalid) as ctx:
            create_change_set(self.session, None, ops, "重复字段")
        self.assertEqual(ctx.exception.code, "conflict")

    def test_mixed_delete_and_edit_allowed(self):
        ops = [
            {"kind": "SHOT_DELETE", "args": {"shot_id": self.shot.pk, "summary": "删镜头1"}},
            {"kind": "SHOT", "args": {"shot_id": self.shot2.pk, "dialogue": "改镜头2",
                                      "summary": "改镜头2"}},
        ]
        change_set = create_change_set(self.session, None, ops, "混合")
        apply_change_set(change_set.pk, self.producer)
        self.assertFalse(Shot.objects.filter(pk=self.shot.pk).exists())
        self.shot2.refresh_from_db()
        self.assertEqual(self.shot2.dialogue, "改镜头2")
        change_set.refresh_from_db()
        self.assertEqual(change_set.status, ChangeSetStatus.APPLIED)
        self.assertEqual(ReviewLog.objects.filter(play=self.play).count(), 2)

    def test_apply_stale_is_all_or_nothing(self):
        change_set = create_change_set(self.session, None, self.ops(), "整组")
        Shot.objects.filter(pk=self.shot2.pk).update(dialogue="用户先改了")
        with self.assertRaises(ChangeSetConflict):
            apply_change_set(change_set.pk, self.producer)
        self.shot.refresh_from_db()
        self.assertEqual(self.shot.dialogue, "你以为你还能逃吗")
        self.shot2.refresh_from_db()
        self.assertEqual(self.shot2.dialogue, "用户先改了")
        change_set.refresh_from_db()
        self.assertEqual(change_set.status, ChangeSetStatus.STALE)
        stale = change_set.proposals.get(position=1)
        self.assertEqual(stale.status, ProposalStatus.STALE)

    def test_single_proposal_endpoints_guard(self):
        change_set = create_change_set(self.session, None, self.ops(), "整组")
        child = change_set.proposals.order_by("position").first()
        with self.assertRaises(Exception) as ctx:
            apply_proposal(child.pk, self.producer)
        self.assertIn("变更集", str(ctx.exception))
        with self.assertRaises(Exception) as ctx:
            discard_proposal(child.pk, self.producer)
        self.assertIn("变更集", str(ctx.exception))
        # 内部路径放行
        apply_proposal(child.pk, self.producer, via_change_set=True)
        child.refresh_from_db()
        self.assertEqual(child.status, ProposalStatus.APPLIED)

    def test_discard_group(self):
        change_set = create_change_set(self.session, None, self.ops(), "整组")
        discard_change_set(change_set.pk, self.producer)
        change_set.refresh_from_db()
        self.assertEqual(change_set.status, ChangeSetStatus.DISCARDED)
        self.assertFalse(change_set.proposals.exclude(status=ProposalStatus.DISCARDED).exists())

    def test_preview_aggregates(self):
        change_set = create_change_set(self.session, None, self.ops(), "整组")
        data = preview_change_set(change_set)
        self.assertEqual(len(data["proposals"]), 2)
        self.assertEqual(data["problems"], [])
        self.assertEqual(data["diff"]["counts"], {"SHOT": 2})
        self.assertEqual(data["cost_estimate"]["assets"],
                         {"STORYBOARD": 2})

    def test_rollback_field_edits(self):
        change_set = create_change_set(self.session, None, self.ops(), "整组")
        apply_change_set(change_set.pk, self.producer)
        self.shot.refresh_from_db()
        self.assertEqual(self.shot.dialogue, "改一")
        rollback_change_set(change_set.pk, self.producer)
        self.shot.refresh_from_db()
        self.shot2.refresh_from_db()
        self.assertEqual(self.shot.dialogue, "你以为你还能逃吗")
        self.assertEqual(self.shot2.dialogue, "第二镜")
        change_set.refresh_from_db()
        self.assertEqual(change_set.status, ChangeSetStatus.ROLLED_BACK)
        self.assertFalse(change_set.proposals.exclude(status=ProposalStatus.ROLLED_BACK).exists())
        self.assertEqual(ReviewLog.objects.filter(play=self.play).count(), 2)

    def test_rollback_blocked_by_later_edit(self):
        change_set = create_change_set(self.session, None, self.ops(), "整组")
        apply_change_set(change_set.pk, self.producer)
        Shot.objects.filter(pk=self.shot.pk).update(dialogue="应用后用户又改")
        with self.assertRaises(ChangeSetConflict) as ctx:
            rollback_change_set(change_set.pk, self.producer)
        self.assertTrue(ctx.exception.blockers)
        self.assertTrue(ctx.exception.inverse_available)
        self.shot.refresh_from_db()
        self.assertEqual(self.shot.dialogue, "应用后用户又改")
        self.shot2.refresh_from_db()
        self.assertEqual(self.shot2.dialogue, "改二")

    def test_structural_rollback_restores_deleted_shot(self):
        Asset.objects.filter(shot=self.shot).delete()  # 无下游素材才可原地恢复
        ops = [
            {"kind": "SHOT_DELETE", "args": {"shot_id": self.shot.pk, "summary": "删镜头1"}},
            {"kind": "SHOT", "args": {"shot_id": self.shot2.pk, "dialogue": "改镜头2",
                                      "summary": "改镜头2"}},
        ]
        change_set = create_change_set(self.session, None, ops, "混合")
        apply_change_set(change_set.pk, self.producer)
        rollback_change_set(change_set.pk, self.producer)
        restored = Shot.objects.get(pk=self.shot.pk)
        self.assertEqual(restored.shot_number, 1)
        self.assertEqual(restored.dialogue, "你以为你还能逃吗")
        self.shot2.refresh_from_db()
        self.assertEqual(self.shot2.dialogue, "第二镜")
        self.assertEqual(list(Shot.objects.filter(scene=self.scene).order_by("shot_number")
                              .values_list("pk", flat=True)), [self.shot.pk, self.shot2.pk])

    def test_structural_rollback_removes_created_shot(self):
        ops = [
            {"kind": "SHOT_CREATE", "args": {"scene_id": self.scene.pk, "after_shot_number": 0,
                                             "visual_prompt": "新镜头", "summary": "插入"}},
            {"kind": "SHOT", "args": {"shot_id": self.shot.pk, "dialogue": "改镜头1",
                                      "summary": "改镜头1"}},
        ]
        change_set = create_change_set(self.session, None, ops, "插入")
        apply_change_set(change_set.pk, self.producer)
        self.assertEqual(Shot.objects.filter(scene=self.scene).count(), 3)
        rollback_change_set(change_set.pk, self.producer)
        self.assertEqual(list(Shot.objects.filter(scene=self.scene).order_by("shot_number")
                              .values_list("pk", flat=True)), [self.shot.pk, self.shot2.pk])
        self.shot.refresh_from_db()
        self.assertEqual(self.shot.dialogue, "你以为你还能逃吗")

    def test_created_shot_with_downstream_asset_blocks_and_inverse(self):
        ops = [
            {"kind": "SHOT_CREATE", "args": {"scene_id": self.scene.pk, "after_shot_number": 1,
                                             "visual_prompt": "新镜头", "summary": "插入"}},
            {"kind": "SHOT", "args": {"shot_id": self.shot.pk, "dialogue": "改镜头1",
                                      "summary": "改镜头1"}},
        ]
        change_set = create_change_set(self.session, None, ops, "插入")
        apply_change_set(change_set.pk, self.producer)
        created = Shot.objects.get(scene=self.scene, shot_number=2)
        image = Asset(play=self.play, episode=self.ep, scene=self.scene, shot=created,
                      asset_type=AssetType.IMAGE, status=AssetStatus.READY,
                      metadata={"source": "test"})
        image._skip_pipeline_dispatch = True
        image.save()
        with self.assertRaises(ChangeSetConflict) as ctx:
            rollback_change_set(change_set.pk, self.producer)
        self.assertTrue(ctx.exception.inverse_available)
        inverse = build_inverse_change_set(change_set.pk, self.producer)
        self.assertEqual(inverse.status, ChangeSetStatus.PENDING)
        kinds = list(inverse.proposals.order_by("position").values_list("kind", flat=True))
        self.assertEqual(kinds, [ProposalKind.SHOT_DELETE, ProposalKind.SHOT])
        # 反向变更集走普通预览/应用
        self.assertEqual(preview_change_set(inverse)["problems"], [])
        apply_change_set(inverse.pk, self.producer)
        self.assertFalse(Shot.objects.filter(pk=created.pk).exists())
        self.shot.refresh_from_db()
        self.assertEqual(self.shot.dialogue, "你以为你还能逃吗")

    def test_generation_in_same_set_creates_task_records(self):
        ops = self.ops() + [
            {"kind": "GENERATION", "args": {"action": "redo_shot", "target_id": self.shot2.pk,
                                            "summary": "重做"}},
        ]
        change_set = create_change_set(self.session, None, ops, "带生成")
        with patch("apps.creation.pipeline.dispatcher.send_task"):
            apply_change_set(change_set.pk, self.producer)
        self.shot2.refresh_from_db()
        self.assertEqual(self.shot2.dialogue, "改二")
        self.assertTrue(TaskRecord.objects.exists())
        change_set.refresh_from_db()
        self.assertEqual(change_set.status, ChangeSetStatus.APPLIED)
        self.assertTrue(change_set.result.get("generation"))
        self.assertTrue(change_set.result["generation"][0]["task_record_ids"])


    def test_generation_async_failure_keeps_content(self):
        from apps.creation.models import TaskStatus
        ops = self.ops() + [
            {"kind": "GENERATION", "args": {"action": "redo_shot", "target_id": self.shot2.pk,
                                            "summary": "重做"}},
        ]
        change_set = create_change_set(self.session, None, ops, "带生成")
        with patch("apps.creation.pipeline.dispatcher.send_task"):
            apply_change_set(change_set.pk, self.producer)
        TaskRecord.objects.update(status=TaskStatus.FAILED)
        self.shot2.refresh_from_db()
        change_set.refresh_from_db()
        self.assertEqual(self.shot2.dialogue, "改二")
        self.assertEqual(change_set.status, ChangeSetStatus.APPLIED)
        self.assertTrue(TaskRecord.objects.filter(status=TaskStatus.FAILED).exists())


class ChangeSetToolAndApiTests(ChangeSetFixtureMixin, APITestCase):
    def setUp(self):
        super().setUp()
        self.client.force_authenticate(self.producer)

    def test_tool_flag_off_by_default(self):
        names = {s["name"] for s in tools.tool_specs()}
        self.assertNotIn("propose_change_set", names)

    @override_settings(ENABLE_CHANGE_SETS=True)
    def test_tool_flag_on_and_execute(self):
        names = {s["name"] for s in tools.tool_specs()}
        self.assertIn("propose_change_set", names)
        ctx = tools.ToolContext(self.session)
        result, is_error = tools.run_tool(ctx, "propose_change_set",
                                          {"operations": self.ops(), "summary": "工具组"})
        self.assertFalse(is_error, result)
        self.assertEqual(len(ctx.proposals), 2)
        cs = AssistantChangeSet.objects.get(pk=result["change_set_id"])
        self.assertEqual(cs.proposals.count(), 2)

    def test_api_list_hides_children_and_preview_apply(self):
        change_set = create_change_set(self.session, None, self.ops(), "整组")
        list_url = "/api/assistant/change-sets/"
        resp = self.client.get(list_url)
        self.assertEqual(resp.status_code, 200, resp.data)
        self.assertEqual(resp.data["results"][0]["id"], change_set.pk)
        self.assertEqual(resp.data["results"][0]["proposal_count"], 2)

        # 子提案在列表默认隐藏，include_change_set=true 可见
        proposals_url = "/api/assistant/proposals/?play=%s" % self.play.pk
        self.assertEqual(len(self.client.get(proposals_url).data["results"]), 0)
        self.assertEqual(len(self.client.get(proposals_url + "&include_change_set=true").data["results"]), 2)

        detail = self.client.get(f"{list_url}{change_set.pk}/")
        self.assertEqual(detail.status_code, 200, detail.data)
        self.assertEqual(len(detail.data["proposals"]), 2)
        preview = self.client.get(f"{list_url}{change_set.pk}/preview/")
        self.assertEqual(preview.status_code, 200, preview.data)
        self.assertEqual(len(preview.data["proposals"]), 2)

        # 单提案端点返回 409 归属提示（详情仍可定位子提案）
        child = change_set.proposals.order_by("position").first()
        resp = self.client.post(f"/api/assistant/proposals/{child.pk}/apply/", {}, format="json")
        self.assertEqual(resp.status_code, 409, resp.data)
        self.assertIn("变更集", resp.data["detail"])

        resp = self.client.post(f"{list_url}{change_set.pk}/apply/", {}, format="json")
        self.assertEqual(resp.status_code, 200, resp.data)
        self.assertEqual(resp.data["status"], ChangeSetStatus.APPLIED)
        resp = self.client.post(f"{list_url}{change_set.pk}/rollback/", {}, format="json")
        self.assertEqual(resp.status_code, 200, resp.data)
        self.assertEqual(resp.data["status"], ChangeSetStatus.ROLLED_BACK)

    def test_api_inverse_after_blocked_rollback(self):
        ops = [
            {"kind": "SHOT_CREATE", "args": {"scene_id": self.scene.pk, "after_shot_number": 1,
                                             "visual_prompt": "新镜头", "summary": "插入"}},
            {"kind": "SHOT", "args": {"shot_id": self.shot.pk, "dialogue": "改镜头1",
                                      "summary": "改镜头1"}},
        ]
        change_set = create_change_set(self.session, None, ops, "插入")
        self.client.post(f"/api/assistant/change-sets/{change_set.pk}/apply/", {}, format="json")
        created = Shot.objects.get(scene=self.scene, shot_number=2)
        image = Asset(play=self.play, episode=self.ep, scene=self.scene, shot=created,
                      asset_type=AssetType.IMAGE, status=AssetStatus.READY, metadata={"source": "test"})
        image._skip_pipeline_dispatch = True
        image.save()
        resp = self.client.post(f"/api/assistant/change-sets/{change_set.pk}/rollback/", {}, format="json")
        self.assertEqual(resp.status_code, 409, resp.data)
        self.assertTrue(resp.data["inverse_available"])
        self.assertTrue(resp.data["blockers"])
        resp = self.client.post(f"/api/assistant/change-sets/{change_set.pk}/inverse/", {}, format="json")
        self.assertEqual(resp.status_code, 200, resp.data)
        self.assertEqual(resp.data["status"], ChangeSetStatus.PENDING)
        self.assertEqual(resp.data["proposal_count"], 2)

    def test_api_discard_and_permissions(self):
        change_set = create_change_set(self.session, None, self.ops(), "整组")
        self.client.force_authenticate(self.viewer)
        resp = self.client.post(f"/api/assistant/change-sets/{change_set.pk}/apply/", {}, format="json")
        self.assertEqual(resp.status_code, 403, resp.data)
        self.client.force_authenticate(self.producer)
        resp = self.client.post(f"/api/assistant/change-sets/{change_set.pk}/discard/", {}, format="json")
        self.assertEqual(resp.status_code, 200, resp.data)
        self.assertEqual(resp.data["status"], ChangeSetStatus.DISCARDED)
