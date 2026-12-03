"""auto_advance 闸测试：事件只投影或派发下游（creator-mvp-flow design D2）。

creator flow 显式运行（auto_advance=false）时，Asset READY 只推进状态，
不派发下游、不进入审核暂停；历史项目缺省 true 保持原链。
"""
from unittest.mock import MagicMock, patch

from django.test import TestCase, override_settings

from apps.ai_gateway.models import AIModel, AIProvider
from apps.creation.models import (
    AgentConfig, Asset, AssetStatus, AssetType, AuditMode, Character,
    CharacterRole, Episode, EpisodeStatus, Play, PlayStatus, Scene, Shot,
    TaskRecord, TaskType, VoiceProfile,
)
from apps.creation.pipeline import dispatcher
from apps.creation.tasks import generate_outline, generate_subtitle
from apps.core.system.models import CustomUser, UserRole


@override_settings(ENABLE_BILLING_HOLD=False)
class AutoAdvanceParsingTests(TestCase):
    def test_missing_true_and_explicit_false(self):
        user = CustomUser.objects.create_user(username="u", role=UserRole.PRODUCER)
        play = Play.objects.create(title="t", created_by=user)
        self.assertTrue(dispatcher.auto_advance_enabled(play))
        play.gen_params = {"auto_advance": True}
        self.assertTrue(dispatcher.auto_advance_enabled(play))
        play.gen_params = {"auto_advance": False}
        self.assertFalse(dispatcher.auto_advance_enabled(play))
        play.gen_params = {"auto_advance": "false"}
        self.assertFalse(dispatcher.auto_advance_enabled(play))
        play.gen_params = {"auto_advance": None}
        self.assertTrue(dispatcher.auto_advance_enabled(play))


class _OutlineBase(TestCase):
    def setUp(self):
        self.user = CustomUser.objects.create_user(username="u", role=UserRole.PRODUCER)
        self.provider = AIProvider.objects.create(
            name="P", provider_type="LLM", adapter_type="deepseek",
            base_url="https://x", api_key_encrypted="", priority=1)
        self.model = AIModel.objects.create(
            provider=self.provider, model_name="m", display_name="M",
            model_type="LLM")
        self.config = AgentConfig.objects.create(
            name="cfg", llm_model=self.model, created_by=self.user)

    def make_play(self, *, auto_advance, audit_mode):
        play = Play.objects.create(
            title="剧", total_episodes=1, agent_config=self.config,
            created_by=self.user, audit_mode=audit_mode,
            gen_params={"auto_advance": auto_advance})
        Episode.objects.create(play=play, episode_number=1)
        return play

    def run_outline(self, play):
        record = TaskRecord.objects.create(play=play, task_type=TaskType.OUTLINE)
        gateway = type("GW", (), {"call": lambda *a, **kw: {
            "text": '{"episodes": []}', "usage": {}, "model": "m", "cost": 0}})()
        with patch("apps.creation.tasks._gateway", return_value=gateway), \
             patch("apps.creation.pipeline.dispatcher.send_task",
                   return_value=MagicMock(id="x")):
            generate_outline(record.pk)
        return record

    def test_auto_advance_false_projects_state_only(self):
        play = self.make_play(auto_advance=False,
                              audit_mode=AuditMode.KEY_CHECKPOINTS)
        self.run_outline(play)
        play.refresh_from_db()
        episode = play.episodes.get()
        self.assertEqual(play.status, PlayStatus.SCRIPTING)
        self.assertEqual(episode.status, EpisodeStatus.PENDING)
        self.assertNotIn(play.status, Play.PAUSED_STATES)
        self.assertFalse(TaskRecord.objects.filter(
            play=play, task_type=TaskType.EPISODE_SCRIPT).exists())

    def test_legacy_auto_advance_dispatches_script(self):
        play = self.make_play(auto_advance=True, audit_mode=AuditMode.NONE)
        self.run_outline(play)
        play.refresh_from_db()
        self.assertEqual(play.status, PlayStatus.SCRIPTING)
        self.assertTrue(TaskRecord.objects.filter(
            play=play, task_type=TaskType.EPISODE_SCRIPT).exists())
        self.assertEqual(play.episodes.get().status, EpisodeStatus.SCRIPTING)

    def test_legacy_auto_advance_still_pauses_at_key_checkpoint(self):
        play = self.make_play(auto_advance=True,
                              audit_mode=AuditMode.KEY_CHECKPOINTS)
        self.run_outline(play)
        play.refresh_from_db()
        self.assertEqual(play.status, PlayStatus.PAUSED_AT_OUTLINE)
        self.assertFalse(TaskRecord.objects.filter(
            play=play, task_type=TaskType.EPISODE_SCRIPT).exists())


class _SubtitleComposeBase(TestCase):
    def setUp(self):
        self.user = CustomUser.objects.create_user(username="u", role=UserRole.PRODUCER)
        self.provider = AIProvider.objects.create(
            name="P", provider_type="LLM", adapter_type="deepseek",
            base_url="https://x", api_key_encrypted="", priority=1)
        self.voice = VoiceProfile.objects.create(
            name="声线", gender="FEMALE", provider=self.provider,
            voice_id="v1")
        self.play = Play.objects.create(
            title="剧", total_episodes=1, created_by=self.user,
            gen_params={"auto_advance": False})
        self.episode = Episode.objects.create(play=self.play, episode_number=1)
        self.scene = Scene.objects.create(episode=self.episode, scene_number=1)
        self.character = Character.objects.create(
            play=self.play, name="林晚", role=CharacterRole.PROTAGONIST,
            appearance_prompt="", voice_profile=self.voice)
        self.shot = Shot.objects.create(
            scene=self.scene, shot_number=1, visual_prompt="近景",
            dialogue="你逃不了", dialogue_character=self.character,
            duration_estimate=4)
        # 建 READY 素材（auto_advance=false 下信号只投影状态）
        Asset.objects.create(
            play=self.play, episode=self.episode, scene=self.scene,
            shot=self.shot, asset_type=AssetType.IMAGE,
            status=AssetStatus.READY, artifact_url="https://x/img.png")
        Asset.objects.create(
            play=self.play, episode=self.episode, scene=self.scene,
            shot=self.shot, asset_type=AssetType.AUDIO,
            status=AssetStatus.READY, artifact_url="https://x/audio.mp3")

    def run_subtitle(self):
        record = TaskRecord.objects.create(
            play=self.play, episode=self.episode,
            task_type=TaskType.SUBTITLE_GEN)
        generate_subtitle(record.pk)
        record.refresh_from_db()
        return record

    def test_disabled_does_not_auto_compose_after_subtitle(self):
        record = self.run_subtitle()
        self.assertEqual(record.status, "SUCCESS")
        self.assertFalse(TaskRecord.objects.filter(
            play=self.play, task_type=TaskType.VIDEO_COMPOSE).exists())

    def test_enabled_auto_composes_after_subtitle(self):
        self.play.gen_params = {"auto_advance": True}
        self.play.save(update_fields=["gen_params"])
        with patch("apps.creation.pipeline.dispatcher.send_task",
                   return_value=MagicMock(id="x")):
            self.run_subtitle()
        self.assertTrue(TaskRecord.objects.filter(
            play=self.play, task_type=TaskType.VIDEO_COMPOSE).exists())
