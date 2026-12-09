"""MVP 3.2 实验 B：按镜头图生视频选择（Play.gen_params.video_shot_ids）。

契约：openspec/changes/2026-12-07-backend-shortplay-agent-mvp/
specs/production/video-composition/spec.md（MODIFIED 图像动态化）。
"""
from unittest.mock import patch

from django.test import TestCase

from apps.ai_gateway.models import AIModel, AIProvider
from apps.core.system.models import CustomUser
from apps.creation import tasks
from apps.creation.models import (
    Asset,
    AssetType,
    Episode,
    Play,
    Scene,
    Shot,
    TaskRecord,
    TaskStatus,
    TaskType,
)

from .test_ffmpeg_quality import ComposeFixtureMixin

_ABSENT = object()


class VideoShotSelectionTests(TestCase):
    """选择器解析：缺省/null/空数组/子集/他集/重复/非法。"""

    def setUp(self):
        owner = CustomUser.objects.create_user(username="vss", password="Passw0rd!123")
        self.play = Play.objects.create(title="选择器剧", created_by=owner)
        self.ep = Episode.objects.create(play=self.play, episode_number=1)
        scene = Scene.objects.create(episode=self.ep, scene_number=1)
        self.s1 = Shot.objects.create(scene=scene, shot_number=1)
        self.s2 = Shot.objects.create(scene=scene, shot_number=2)
        ep2 = Episode.objects.create(play=self.play, episode_number=2)
        scene2 = Scene.objects.create(episode=ep2, scene_number=1)
        self.other_ep_shot = Shot.objects.create(scene=scene2, shot_number=1)
        other_play = Play.objects.create(title="他剧", created_by=owner)
        ep3 = Episode.objects.create(play=other_play, episode_number=1)
        scene3 = Scene.objects.create(episode=ep3, scene_number=1)
        self.other_play_shot = Shot.objects.create(scene=scene3, shot_number=1)
        self.episode_ids = {self.s1.pk, self.s2.pk}

    def _resolve(self, value=_ABSENT):
        self.play.gen_params = {} if value is _ABSENT else {"video_shot_ids": value}
        self.play.save(update_fields=["gen_params"])
        return tasks._video_shot_selection(self.play, self.episode_ids)

    def test_absent_keeps_legacy_all(self):
        self.assertIsNone(self._resolve())

    def test_null_keeps_legacy_all(self):
        self.assertIsNone(self._resolve(None))

    def test_empty_list_disables_all(self):
        self.assertEqual(self._resolve([]), set())

    def test_subset_selected(self):
        self.assertEqual(self._resolve([self.s1.pk]), {self.s1.pk})

    def test_duplicate_ids_deduped(self):
        self.assertEqual(
            self._resolve([self.s1.pk, self.s1.pk, self.s2.pk]),
            {self.s1.pk, self.s2.pk},
        )

    def test_other_episode_ids_ignored(self):
        self.assertEqual(self._resolve([self.other_ep_shot.pk]), set())
        self.assertEqual(
            self._resolve([self.s1.pk, self.other_ep_shot.pk]), {self.s1.pk}
        )

    def test_unknown_play_id_rejected(self):
        with self.assertRaises(ValueError) as ctx:
            self._resolve([self.other_play_shot.pk])
        self.assertIn("不属于本剧", str(ctx.exception))
        self.assertIn(str(self.other_play_shot.pk), str(ctx.exception))

    def test_invalid_types_rejected(self):
        for value in ("7", 7, [7.0], [True], ["7"], [None], [{"id": 1}]):
            with self.subTest(value=value):
                with self.assertRaises(ValueError) as ctx:
                    self._resolve(value)
                self.assertIn("video_shot_ids", str(ctx.exception))

    def test_non_dict_params_treated_as_absent(self):
        self.play.gen_params = []  # JSONField 可存数组；非 dict 视为未配置
        self.play.save(update_fields=["gen_params"])
        self.assertIsNone(tasks._video_shot_selection(self.play, self.episode_ids))


class ComposeSelectionTests(ComposeFixtureMixin, TestCase):
    """合成接线：命中镜才调用 i2v、i2v_shots 回显、非法选择 fail-closed。"""

    def _enable_video_model(self):
        provider = AIProvider.objects.create(
            name="V", provider_type="VIDEO", adapter_type="kling",
            base_url="https://v", api_key_encrypted="", priority=1)
        self.config.video_model = AIModel.objects.create(
            provider=provider, model_name="v", display_name="V", model_type="VIDEO")
        self.config.save(update_fields=["video_model"])

    def _set_selection(self, ids):
        self.play.gen_params = {} if ids is None else {"video_shot_ids": ids}
        self.play.save(update_fields=["gen_params"])

    def _video_stub(self, calls, succeed=True):
        def stub(tmp, shot, image_asset, config, duration, canvas=None):
            calls.append(shot.pk)
            if not succeed:
                return None
            return tasks._video_input_segment(
                str(self.fx / "intro.mp4"), "body", planned=duration, canvas=canvas)
        return stub

    def _compose_once(self):
        rec = TaskRecord.objects.create(
            play=self.play, episode=self.ep, task_type=TaskType.VIDEO_COMPOSE)
        result = tasks.compose_video(rec.pk)
        rec.refresh_from_db()
        self.assertEqual(rec.status, TaskStatus.SUCCESS, rec.error_message)
        return Asset.objects.get(pk=result["asset_id"])

    def _preview_once(self):
        rec = TaskRecord.objects.create(
            play=self.play, episode=self.ep, task_type=TaskType.PREVIEW_RENDER)
        result = tasks.render_preview(rec.pk)
        rec.refresh_from_db()
        self.assertEqual(rec.status, TaskStatus.SUCCESS, rec.error_message)
        return Asset.objects.get(pk=result["asset_id"])

    def test_selected_shots_only_call_i2v(self):
        self._enable_video_model()
        s1, _s2, s3 = self.add_shot(1), self.add_shot(2), self.add_shot(3)
        self._set_selection([s1.pk, s3.pk])
        calls = []
        with patch("apps.creation.tasks._video_segment",
                   side_effect=self._video_stub(calls)):
            asset = self._compose_once()
        self.assertEqual(calls, [s1.pk, s3.pk])
        self.assertEqual(asset.metadata["i2v_shots"], [s1.pk, s3.pk])

    def test_i2v_shots_order_and_metadata(self):
        """乱序/重复选择：按分集镜头顺序回显，每镜只尝试一次。"""
        self._enable_video_model()
        s1, _s2, s3 = self.add_shot(1), self.add_shot(2), self.add_shot(3)
        self._set_selection([s3.pk, s3.pk, s1.pk])
        calls = []
        with patch("apps.creation.tasks._video_segment",
                   side_effect=self._video_stub(calls)):
            asset = self._compose_once()
        self.assertEqual(calls, [s1.pk, s3.pk])
        self.assertEqual(asset.metadata["i2v_shots"], [s1.pk, s3.pk])

    def test_empty_selection_no_i2v(self):
        self._enable_video_model()
        self.add_shot(1)
        self._set_selection([])
        calls = []
        with patch("apps.creation.tasks._video_segment",
                   side_effect=self._video_stub(calls)):
            asset = self._compose_once()
        self.assertEqual(calls, [])
        self.assertEqual(asset.metadata["i2v_shots"], [])

    def test_failed_i2v_not_in_metadata(self):
        self._enable_video_model()
        s1 = self.add_shot(1)
        self.add_shot(2)
        self._set_selection([s1.pk])
        calls = []
        with patch("apps.creation.tasks._video_segment",
                   side_effect=self._video_stub(calls, succeed=False)):
            asset = self._compose_once()
        self.assertEqual(calls, [s1.pk])
        self.assertEqual(asset.metadata["i2v_shots"], [])

    def test_no_video_model_i2v_shots_empty(self):
        s1 = self.add_shot(1)
        self._set_selection([s1.pk])
        with patch("apps.creation.tasks._video_segment", return_value=None):
            asset = self._compose_once()
        self.assertEqual(asset.metadata["i2v_shots"], [])

    def test_preview_never_calls_i2v(self):
        self._enable_video_model()
        s1 = self.add_shot(1)
        self._set_selection([s1.pk])
        with patch("apps.creation.tasks._video_segment") as vseg:
            self._preview_once()
        vseg.assert_not_called()

    def test_preview_i2v_shots_empty(self):
        self._enable_video_model()
        s1 = self.add_shot(1)
        self._set_selection([s1.pk])
        with patch("apps.creation.tasks._video_segment"):
            asset = self._preview_once()
        self.assertEqual(asset.metadata["i2v_shots"], [])

    def _assert_invalid_fails(self, task_fn, task_type, value):
        self._enable_video_model()
        s1 = self.add_shot(1)
        self._set_selection(value)
        calls = []
        before = (self.ep.video_url, self.ep.poster_url, self.ep.duration_seconds)
        rec = TaskRecord.objects.create(
            play=self.play, episode=self.ep, task_type=task_type)
        with patch("apps.creation.tasks._video_segment",
                   side_effect=self._video_stub(calls)), \
                self.assertRaises(ValueError):
            task_fn(rec.pk)
        rec.refresh_from_db()
        self.ep.refresh_from_db()
        self.assertEqual(rec.status, TaskStatus.FAILED)
        self.assertIn("video_shot_ids", rec.error_message)
        self.assertEqual(calls, [])
        self.assertEqual(
            (self.ep.video_url, self.ep.poster_url, self.ep.duration_seconds), before)
        self.assertFalse(Asset.objects.filter(
            episode=self.ep, asset_type__in=[AssetType.VIDEO, AssetType.PREVIEW]).exists())
        return s1

    def test_invalid_selection_no_asset_compose(self):
        self._assert_invalid_fails(tasks.compose_video, TaskType.VIDEO_COMPOSE, ["7"])

    def test_invalid_selection_unknown_id_compose(self):
        self._assert_invalid_fails(tasks.compose_video, TaskType.VIDEO_COMPOSE, [999999])

    def test_invalid_selection_preview_failed(self):
        self._assert_invalid_fails(tasks.render_preview, TaskType.PREVIEW_RENDER, [999999])

    def test_invalid_selection_precedes_missing_image_check(self):
        """无可用画面时非法选择仍先报选择器错误（校验顺序契约）。"""
        Shot.objects.create(scene=self.scene, shot_number=2)  # 无 IMAGE 资产
        self._set_selection([999999])
        rec = TaskRecord.objects.create(
            play=self.play, episode=self.ep, task_type=TaskType.VIDEO_COMPOSE)
        with self.assertRaises(ValueError) as ctx:
            tasks.compose_video(rec.pk)
        self.assertIn("video_shot_ids", str(ctx.exception))
        self.assertNotIn("缺少可用画面", str(ctx.exception))

    def test_selection_matches_baseline_timeline(self):
        """缺省（全量 Ken Burns）vs 子集（选中镜成功 i2v）：时间轴/计划时长/配音一致。"""
        self._enable_video_model()
        s1 = self.add_shot(1, "台词", est=2, voice=True)
        s2 = self.add_shot(2, est=1)
        self._set_selection(None)
        calls = []
        with patch("apps.creation.tasks._video_segment",
                   side_effect=self._video_stub(calls, succeed=False)):
            baseline = self._compose_once()
        self.assertEqual(calls, [s1.pk, s2.pk])
        self.assertEqual(baseline.metadata["i2v_shots"], [])

        self._set_selection([s1.pk])
        calls = []
        with patch("apps.creation.tasks._video_segment",
                   side_effect=self._video_stub(calls)):
            selected = self._compose_once()
        self.assertEqual(calls, [s1.pk])
        self.assertEqual(selected.metadata["i2v_shots"], [s1.pk])
        self.assertEqual(selected.metadata["timeline"], baseline.metadata["timeline"])
        self.assertEqual(selected.metadata["clip_count"], baseline.metadata["clip_count"])
        self.assertAlmostEqual(
            selected.metadata["duration_seconds"], baseline.metadata["duration_seconds"], delta=0.1)
