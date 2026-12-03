"""创作者五步纵向 smoke（creator-mvp-flow 任务 7.1/7.2）。

真实写入路径：API 建剧/导入/逐步 run → TaskRecord → LocalTaskExecution →
`run_local_worker` 领取执行 → 素材/字幕/成片落库。fake adapters 只替换
供应商调用与 FFmpeg 进程边界（媒体探测/编码字节），链路其余部分为生产代码。
"""
import io
import shutil
import tempfile
from contextlib import ExitStack
from pathlib import Path
from unittest.mock import patch

from django.core.management import call_command
from django.test import override_settings

from apps.creation.models import (
    Asset, AssetStatus, AssetType, Character, LocalTaskExecution, Play, Shot,
    TaskRecord, TaskStatus, TaskType,
)
from apps.creation.pipeline import dispatcher
from apps.creation.tests.test_creator_flow import (
    FlowApiBase, FlowFakeGateway, SCRIPT_TEXT, _script_json, _storyboard_json,
)
from apps.distribution.models import SubtitleStatus, SubtitleTrack

MEDIA_INFO = {"duration": 4.0, "has_audio": True, "width": 1080, "height": 1920,
              "fps": 30.0, "vcodec": "h264", "acodec": "aac", "size": 1024}


def _fake_ffmpeg(args, timeout=600, progress_cb=None, cancel_check=None):
    """只落输出文件字节：链路关注编排/状态，真实编码由 FFmpeg 环境验收。"""
    out = Path(args[-1])
    out.parent.mkdir(parents=True, exist_ok=True)
    if not out.suffix:
        return
    out.write_bytes(b"FAKE-MEDIA")


def _fake_download(url, path, play_pk=None):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(b"FAKE-DOWNLOAD")
    return path


@override_settings(ENABLE_BILLING_HOLD=False, CREATION_TASK_BACKEND="local")
class CreatorFlowLocalWorkerSmokeTests(FlowApiBase):
    """创意与导入两条入口各跑一次 API→worker→compose 全链。"""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls._media_tmp = tempfile.mkdtemp(prefix="creator-smoke-media-")
        from django.conf import settings
        cls._orig_media = settings.MEDIA_ROOT
        settings.MEDIA_ROOT = cls._media_tmp

    @classmethod
    def tearDownClass(cls):
        from django.conf import settings
        settings.MEDIA_ROOT = cls._orig_media
        shutil.rmtree(cls._media_tmp, ignore_errors=True)
        super().tearDownClass()

    def setUp(self):
        super().setUp()
        # 供应商与 FFmpeg 边界（真实任务函数 + 真实 DB 状态机）
        from apps.creation import tasks as t
        self.gateway = FlowFakeGateway()
        self._stack = ExitStack()
        self._stack.enter_context(
            patch.object(t, "_gateway", side_effect=lambda play=None: self.gateway))
        self._stack.enter_context(patch.object(t, "run_ffmpeg", side_effect=_fake_ffmpeg))
        self._stack.enter_context(patch.object(t, "_download", side_effect=_fake_download))
        self._stack.enter_context(patch.object(t, "_probe_media", return_value=dict(MEDIA_INFO)))
        self._stack.enter_context(patch.object(t, "_probe_duration", return_value=4.0))
        self._stack.enter_context(patch.object(t, "_decode_check", return_value=None))
        self._stack.enter_context(
            patch.object(t, "_verify_output",
                         side_effect=lambda out, expected, tolerance=1.5: float(expected)))
        self.addCleanup(self._stack.close)

    # ── helpers ─────────────────────────────────────────────────────────

    def _run(self, play, step, **body):
        """flow run + 执行 on_commit（defer_send 入本地队列）。"""
        with self.captureOnCommitCallbacks(execute=True):
            return self.client.post(
                f"/api/plays/{play.pk}/flow/{step}/run/", body, format="json")

    def _import(self, play, text=SCRIPT_TEXT):
        with self.captureOnCommitCallbacks(execute=True):
            return self.client.post(
                f"/api/plays/{play.pk}/flow/script/import/",
                {"text": text}, format="json")

    def _drain(self, rounds=12):
        for _ in range(rounds):
            call_command("run_local_worker", "--once", "--max-tasks", "1",
                         stdout=io.StringIO())
            if not LocalTaskExecution.objects.filter(
                    claim_status="PENDING").exists():
                return
        self.fail("本地任务队列未拉空")

    def _assert_no_failed(self, play, ignore=()):
        failed = list(TaskRecord.objects.filter(play=play).exclude(
            status__in=(TaskStatus.SUCCESS, TaskStatus.PENDING,
                        TaskStatus.RUNNING)).exclude(pk__in=ignore).values_list(
                            "task_type", "status", "error_message"))
        self.assertEqual(failed, [])

    def _assert_composed(self, play, ignore_failed=()):
        episode = play.episodes.get()
        video = Asset.objects.get(
            play=play, episode=episode, asset_type=AssetType.VIDEO,
            status=AssetStatus.READY)
        self.assertTrue(video.artifact_url)
        track = SubtitleTrack.objects.get(episode=episode, language="zh-CN")
        self.assertEqual(track.status, SubtitleStatus.READY)
        self._assert_no_failed(play, ignore=ignore_failed)
        return video

    # ── 7.1 创意路径 ─────────────────────────────────────────────────────

    def test_creative_path_api_worker_compose(self):
        self.gateway.llm_texts = ["大纲文本", _script_json(), _storyboard_json()]
        play = self.create_play()

        response = self._run(play, "script")
        self.assertEqual(response.status_code, 202, response.content)
        self._drain()
        response = self._run(play, "script")
        self.assertEqual(response.status_code, 202, response.content)
        self._drain()
        self.assertTrue(Asset.objects.filter(
            play=play, asset_type=AssetType.EPISODE_SCRIPT,
            status=AssetStatus.READY).exists())

        response = self._run(play, "cast")
        self.assertIn(response.status_code, (200, 202), response.content)
        self._drain()
        self.assertTrue(Character.objects.filter(play=play, name="林晚").exists())

        response = self._run(play, "storyboard")
        self.assertEqual(response.status_code, 202, response.content)
        self._drain()

        response = self._run(play, "assets")
        self.assertEqual(response.status_code, 202, response.content)
        self._drain()
        response = self._run(play, "assets")  # 音频齐备后派字幕
        self.assertIn(response.status_code, (200, 202), response.content)
        self._drain()

        # 7.9 恢复：合成失败一次（broker 不可用 → FAILED）后 run 重派同一集
        with patch("apps.creation.pipeline.dispatcher.send_task", return_value=None):
            failed = dispatcher.dispatch_task(
                TaskType.VIDEO_COMPOSE, play=play, episode=play.episodes.get())
        failed.refresh_from_db()
        self.assertEqual(failed.status, TaskStatus.FAILED)
        response = self._run(play, "compose")
        self.assertEqual(response.status_code, 202, response.content)
        retry = TaskRecord.objects.filter(
            play=play, task_type=TaskType.VIDEO_COMPOSE).order_by("-pk").first()
        self.assertEqual((retry.input_summary or {}).get("retry_of"), failed.pk)
        self._drain()
        self._assert_composed(play, ignore_failed=[failed.pk])

    # ── 7.2 导入路径 ─────────────────────────────────────────────────────

    def test_import_path_skips_outline_and_composes(self):
        # 导入剧本有 2 个场景 → 分镜任务按场景各调一次 LLM
        self.gateway.llm_texts = [_storyboard_json(), _storyboard_json()]
        play = self.create_play()

        response = self._import(play)
        self.assertEqual(response.status_code, 201, response.content)
        self.assertFalse(TaskRecord.objects.filter(
            play=play, task_type=TaskType.OUTLINE).exists())
        self._drain()

        # 导入角色 gender_hint=UNKNOWN：cast 完成但只给 no_voice 警告；
        # 手动选声线后该角色才会派发 TTS（TTS 可选）。
        response = self._run(play, "cast")
        self.assertEqual(response.status_code, 200, response.content)
        cast = next(
            step for step in response.json()["data"]["flow"]["steps"]
            if step["id"] == "cast")
        self.assertIn("no_voice", [w["code"] for w in cast["warnings"]])
        self._drain()
        character = Character.objects.get(play=play, name="林晚")
        response = self.client.patch(
            f"/api/characters/{character.pk}/",
            {"voice_profile_id": self.voice.pk}, format="json")
        self.assertEqual(response.status_code, 200, response.content)
        response = self._run(play, "cast")
        self.assertEqual(response.status_code, 200, response.content)

        response = self._run(play, "storyboard")
        self.assertEqual(response.status_code, 202, response.content)
        self._drain()

        response = self._run(play, "assets")
        self.assertEqual(response.status_code, 202, response.content)
        self._drain()
        response = self._run(play, "assets")
        self.assertIn(response.status_code, (200, 202), response.content)
        self._drain()

        response = self._run(play, "compose")
        self.assertEqual(response.status_code, 202, response.content)
        self._drain()
        self._assert_composed(play)
        self.assertFalse(TaskRecord.objects.filter(
            play=play, task_type=TaskType.OUTLINE).exists())

    # ── TTS 可选（D-020）─────────────────────────────────────────────────

    def test_tts_disabled_composes_without_consuming_audio(self):
        self.gateway.llm_texts = [_storyboard_json(), _storyboard_json()]
        play = self.create_play(gen_params={"tts_enabled": False})
        response = self._import(play)
        self.assertEqual(response.status_code, 201, response.content)
        self._drain()

        response = self._run(play, "cast")
        self.assertIn(response.status_code, (200, 202), response.content)
        self._drain()
        # 即使角色配置了声线，关闭 TTS 也不得派发配音
        character = Character.objects.get(play=play, name="林晚")
        response = self.client.patch(
            f"/api/characters/{character.pk}/",
            {"voice_profile_id": self.voice.pk}, format="json")
        self.assertEqual(response.status_code, 200, response.content)

        response = self._run(play, "storyboard")
        self.assertEqual(response.status_code, 202, response.content)
        self._drain()

        response = self._run(play, "assets")
        self.assertEqual(response.status_code, 202, response.content)
        self._drain()
        self.assertFalse(TaskRecord.objects.filter(
            play=play, task_type=TaskType.TTS_GEN).exists())
        self.assertFalse(Asset.objects.filter(
            play=play, asset_type=AssetType.AUDIO).exists())

        # 模拟关闭前生成的存量配音：静音合成不得消费它，也不得因此永久 stale
        episode = play.episodes.get()
        for shot in Shot.objects.filter(scene__episode=episode):
            Asset.objects.create(
                play=play, episode=episode, scene=shot.scene, shot=shot,
                asset_type=AssetType.AUDIO, status=AssetStatus.READY,
                artifact_url="/media/legacy-voice.mp3")

        # 合成不得读取历史/残留配音（开关关闭时静音）
        from apps.creation import tasks as t
        with patch.object(t, "_shot_voice", wraps=t._shot_voice) as shot_voice:
            response = self._run(play, "compose")
            self.assertEqual(response.status_code, 202, response.content)
            self._drain()
        self.assertFalse(shot_voice.called)
        self._assert_composed(play)
        compose_step = next(
            s for s in self.client.get(f"/api/plays/{play.pk}/flow/")
            .json()["data"]["steps"] if s["id"] == "compose")
        self.assertEqual(compose_step["status"], "done")
        self.assertFalse(compose_step["stale"])
