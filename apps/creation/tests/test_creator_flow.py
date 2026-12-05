"""创作者 MVP 五步流程 API 测试（creator-mvp-flow）。

覆盖：creator_flow 建剧默认值、流程投影、步骤派发与执行、剧本导入/编辑版本、
权限矩阵、冻结与旧客户端兼容。
"""
import json
from unittest.mock import patch

from django.test import override_settings
from rest_framework.test import APITestCase

from apps.ai_gateway.models import AIModel, AIProvider
from apps.creation.models import (
    AgentConfig, Asset, AssetLibrary, AssetStatus, AssetType, AuditMode, Character,
    Episode, MemberRole, MemberStatus, Play, PlayMember, Scene, Shot,
    TaskRecord, TaskStatus, TaskType, VoiceProfile,
)
from apps.creation.pipeline import dispatcher
from apps.creation.pipeline.creator_flow import FlowContext
from apps.creation.tasks import (
    generate_episode_script, generate_image, generate_outline,
    generate_storyboard, generate_subtitle, generate_tts,
)
from apps.core.system.models import CustomUser, UserRole

SCRIPT_TEXT = (
    "# 第1集\n"
    "第1场 夜 办公室\n"
    "林晚：你逃不了\n"
    "她转身离开。\n"
    "第2场 日 天台\n"
    "林晚：别过来"
)


def _script_json():
    return json.dumps({
        "characters": [{
            "key": "c1", "name": "林晚", "role": "PROTAGONIST",
            "description": "女主", "appearance_prompt": "",
            "gender_hint": "FEMALE",
        }],
        "scenes": [{
            "scene_number": 1, "location": "办公室", "time_of_day": "NIGHT",
            "description": "办公室对峙", "mood": "紧张",
            "beats": [
                {"type": "dialogue", "character_key": "c1",
                 "dialogue": "你逃不了"},
                {"type": "action", "action": "林晚转身离开"},
            ],
        }],
    }, ensure_ascii=False)


def _storyboard_json():
    return json.dumps({"shots": [{
        "shot_number": 1, "shot_type": "MEDIUM",
        "visual_prompt": "办公室对峙", "dialogue": "你逃不了",
        "dialogue_character_key": "c1", "action_note": "",
        "emotion_tag": "紧张", "duration_estimate": 4,
    }]}, ensure_ascii=False)


class FlowFakeGateway:
    """按顺序返回 LLM 文本；图片/配音返回 URL（避免媒体探测与落盘）。"""

    def __init__(self, llm_texts=()):
        self.llm_texts = list(llm_texts)
        self.calls = []

    def call(self, provider_type, config, **payload):
        self.calls.append((provider_type, payload))
        if provider_type == "LLM":
            return {"text": self.llm_texts.pop(0), "usage": {},
                    "model": "fake-llm", "cost": 0}
        if provider_type == "IMAGE":
            return {"url": "https://example.test/img.png", "usage": {}, "cost": 0}
        if provider_type == "TTS":
            return {"url": "https://example.test/audio.mp3",
                    "duration_seconds": 2.0, "usage": {}, "cost": 0}
        return {}


@override_settings(ENABLE_BILLING_HOLD=False)
class FlowApiBase(APITestCase):
    def setUp(self):
        super().setUp()
        self.user = CustomUser.objects.create_user(
            username="creator", password="Passw0rd!123", role=UserRole.PRODUCER)
        self.provider = AIProvider.objects.create(
            name="P", provider_type="LLM", adapter_type="deepseek",
            base_url="https://x", api_key_encrypted="", priority=1)
        self.llm = AIModel.objects.create(
            provider=self.provider, model_name="llm", display_name="LLM",
            model_type="LLM")
        self.image = AIModel.objects.create(
            provider=self.provider, model_name="img", display_name="IMG",
            model_type="IMAGE")
        self.tts = AIModel.objects.create(
            provider=self.provider, model_name="tts", display_name="TTS",
            model_type="TTS")
        self.config = AgentConfig.objects.create(
            name="配方", llm_model=self.llm, image_model=self.image,
            tts_model=self.tts, created_by=self.user)
        self.voice = VoiceProfile.objects.create(
            name="女主声线", gender="FEMALE", provider=self.provider,
            voice_id="voice-female")
        self.client.force_authenticate(self.user)

    def create_play(self, **extra):
        payload = {"title": "创作者剧", "agent_config_id": self.config.pk,
                   "creator_flow": True}
        payload.update(extra)
        response = self.client.post("/api/plays/", payload, format="json")
        self.assertEqual(response.status_code, 201, response.content)
        return Play.objects.get(pk=response.json()["data"]["id"])

    def flow(self, play, episode=None):
        url = f"/api/plays/{play.pk}/flow/"
        if episode is not None:
            url += f"?episode={episode}"
        return self.client.get(url)

    def run_step(self, play, step, **body):
        return self.client.post(
            f"/api/plays/{play.pk}/flow/{step}/run/", body, format="json")

    def step(self, response, step_id):
        return next(s for s in response.json()["data"]["steps"]
                    if s["id"] == step_id)


class CreatorFlowProjectTests(FlowApiBase):
    def test_creator_flow_defaults_single_episode_and_no_auto_advance(self):
        play = self.create_play()
        self.assertEqual(play.total_episodes, 1)
        self.assertEqual(play.audit_mode, AuditMode.NONE)
        self.assertIs(play.gen_params.get("auto_advance"), False)
        self.assertEqual(play.episodes.count(), 1)
        self.assertTrue(PlayMember.objects.filter(
            play=play, user=self.user, role=MemberRole.OWNER,
            status=MemberStatus.ACTIVE).exists())

    def test_explicit_values_are_respected(self):
        play = self.create_play(
            total_episodes=3, audit_mode=AuditMode.EVERY_STEP,
            gen_params={"auto_advance": True})
        self.assertEqual(play.total_episodes, 3)
        self.assertEqual(play.audit_mode, AuditMode.EVERY_STEP)
        self.assertIs(play.gen_params.get("auto_advance"), True)

    def test_legacy_client_creation_unchanged(self):
        response = self.client.post(
            "/api/plays/", {"title": "旧客户端"}, format="json")
        self.assertEqual(response.status_code, 201)
        play = Play.objects.get(pk=response.json()["data"]["id"])
        self.assertEqual(play.total_episodes, 10)
        self.assertEqual(play.episodes.count(), 0)
        self.assertNotIn("auto_advance", play.gen_params)

    def test_creator_flow_flag_is_rejected_on_update(self):
        play = self.create_play()
        response = self.client.patch(
            f"/api/plays/{play.pk}/", {"creator_flow": True}, format="json")
        self.assertEqual(response.status_code, 400, response.content)
        play.refresh_from_db()
        self.assertEqual(play.total_episodes, 1)


class FlowProjectionTests(FlowApiBase):
    def test_new_project_projection(self):
        play = self.create_play()
        response = self.flow(play)
        self.assertEqual(response.status_code, 200)
        body = response.json()["data"]
        self.assertEqual(body["play"], play.pk)
        self.assertEqual(body["episode"], play.episodes.get().pk)
        self.assertIs(body["auto_advance"], False)
        self.assertEqual([s["id"] for s in body["steps"]],
                         ["script", "cast", "storyboard", "assets", "compose"])

        script = self.step(response, "script")
        self.assertEqual(script["status"], "ready")
        self.assertEqual(script["next_action"], "generate_outline")
        cast = self.step(response, "cast")
        self.assertEqual(cast["status"], "locked")
        self.assertEqual(cast["next_action"], "resolve_blockers")
        self.assertIn("no_script", [b["code"] for b in cast["blockers"]])

        draft = self.client.get(f"/api/plays/{play.pk}/flow/script/draft/")
        self.assertEqual(draft.status_code, 404)
        self.assertEqual(draft.json()["reason"], "no_script")

    def test_outline_ready_next_action_is_generate_script(self):
        play = self.create_play()
        response = self.run_step(play, "script")
        self.assertEqual(response.status_code, 202)
        record = TaskRecord.objects.get(play=play, task_type=TaskType.OUTLINE)
        gateway = FlowFakeGateway(["大纲文本"])
        with patch("apps.creation.tasks._gateway", return_value=gateway):
            generate_outline(record.pk)
        response = self.flow(play)
        script = self.step(response, "script")
        self.assertEqual(script["status"], "ready")
        self.assertEqual(script["next_action"], "generate_script")

    def test_no_episode_returns_stable_reason(self):
        play = Play.objects.create(title="无集", created_by=self.user)
        PlayMember.objects.create(
            play=play, user=self.user, role=MemberRole.OWNER,
            status=MemberStatus.ACTIVE)
        response = self.flow(play)
        self.assertEqual(response.status_code, 400)
        body = response.json()
        self.assertEqual(body["code"], 4000)
        self.assertEqual(body["reason"], "no_episode")

    def test_episode_must_belong_to_play(self):
        play = self.create_play()
        other = self.create_play()
        response = self.flow(play, episode=other.episodes.get().pk)
        self.assertEqual(response.status_code, 400)
        self.assertEqual(response.json()["reason"], "no_episode")

    def test_unknown_step_rejected(self):
        play = self.create_play()
        response = self.run_step(play, "publish")
        self.assertEqual(response.status_code, 400)
        self.assertEqual(response.json()["reason"], "step_unknown")

    def test_script_run_dispatches_outline_once(self):
        play = self.create_play()
        response = self.run_step(play, "script")
        self.assertEqual(response.status_code, 202)
        data = response.json()["data"]
        self.assertEqual(data["dispatched"][0]["task_type"], TaskType.OUTLINE)
        # 在跑（PENDING 亦属 running 投影）→ next_action=wait
        script = self.step(self.flow(play), "script")
        self.assertEqual(script["status"], "running")
        self.assertEqual(script["next_action"], "wait")
        self.assertEqual(TaskRecord.objects.filter(
            play=play, task_type=TaskType.OUTLINE).count(), 1)
        # 运行中再次触发 → 409，不重复派发
        again = self.run_step(play, "script")
        self.assertEqual(again.status_code, 409)
        self.assertEqual(again.json()["reason"], "active_task")
        self.assertEqual(TaskRecord.objects.filter(
            play=play, task_type=TaskType.OUTLINE).count(), 1)


class FullCreatorFlowTests(FlowApiBase):
    def test_script_cast_storyboard_assets_compose(self):
        play = self.create_play()
        episode = play.episodes.get()
        gateway = FlowFakeGateway(
            ["大纲文本", _script_json(), _storyboard_json()])

        # 1) 大纲 → 2) 剧本
        response = self.run_step(play, "script")
        self.assertEqual(response.status_code, 202)
        outline_task = TaskRecord.objects.get(
            play=play, task_type=TaskType.OUTLINE)
        with patch("apps.creation.tasks._gateway", return_value=gateway):
            generate_outline(outline_task.pk)

        response = self.run_step(play, "script")
        self.assertEqual(response.status_code, 202)
        script_task = TaskRecord.objects.get(
            play=play, task_type=TaskType.EPISODE_SCRIPT)
        with patch("apps.creation.tasks._gateway", return_value=gateway):
            generate_episode_script(script_task.pk)

        script_asset = Asset.objects.get(
            play=play, episode=episode, asset_type=AssetType.EPISODE_SCRIPT,
            status=AssetStatus.READY)
        self.assertEqual(Scene.objects.filter(episode=episode).count(), 1)
        response = self.flow(play)
        self.assertEqual(self.step(response, "script")["status"], "done")
        self.assertEqual(self.step(response, "cast")["status"], "locked")

        # 3) 角色：自动落库并分配同性别默认声线；外貌缺失时回退 description
        #    派发定妆图（202），角色行本身已提交
        response = self.run_step(play, "cast")
        self.assertEqual(response.status_code, 202)
        cast_data = response.json()["data"]
        self.assertEqual(cast_data["dispatched"][0]["task_type"],
                         TaskType.CHARACTER_REF)
        character = Character.objects.get(play=play, name="林晚")
        self.assertEqual(character.voice_profile_id, self.voice.pk)
        self.assertEqual(cast_data["created_character_ids"], [character.pk])
        self.assertEqual(self.step(self.flow(play), "cast")["status"], "done")

        # 4) 分镜：对白绑定角色，依赖记录剧本版本
        response = self.run_step(play, "storyboard")
        self.assertEqual(response.status_code, 202)
        storyboard_task = TaskRecord.objects.get(
            play=play, task_type=TaskType.STORYBOARD)
        with patch("apps.creation.tasks._gateway", return_value=gateway):
            generate_storyboard(storyboard_task.pk)
        shot = Shot.objects.get(scene__episode=episode)
        self.assertEqual(shot.dialogue_character_id, character.pk)
        board_asset = Asset.objects.get(
            play=play, shot=shot, asset_type=AssetType.STORYBOARD,
            status=AssetStatus.READY)
        self.assertEqual(
            board_asset.generation_spec["source_script_version"],
            script_asset.version)
        self.assertEqual(self.step(self.flow(play), "storyboard")["status"],
                         "done")

        # 5) 素材：图片 + 配音；字幕待音频齐备后单独派发
        response = self.run_step(play, "assets")
        self.assertEqual(response.status_code, 202)
        dispatched = response.json()["data"]["dispatched"]
        self.assertEqual(
            sorted(t["task_type"] for t in dispatched),
            [TaskType.IMAGE_GEN, TaskType.TTS_GEN])
        records = list(TaskRecord.objects.filter(
            play=play,
            task_type__in=(TaskType.IMAGE_GEN, TaskType.TTS_GEN)).order_by("pk"))
        with patch("apps.creation.tasks._gateway", return_value=gateway):
            for record in records:
                if record.task_type == TaskType.IMAGE_GEN:
                    generate_image(record.pk)
                else:
                    generate_tts(record.pk)
        self.assertEqual(Asset.objects.filter(
            play=play, shot=shot, asset_type=AssetType.IMAGE,
            status=AssetStatus.READY).count(), 1)
        self.assertEqual(Asset.objects.filter(
            play=play, shot=shot, asset_type=AssetType.AUDIO,
            status=AssetStatus.READY).count(), 1)

        response = self.run_step(play, "assets")
        self.assertEqual(response.status_code, 202)
        self.assertEqual(response.json()["data"]["dispatched"][0]["task_type"],
                         TaskType.SUBTITLE_GEN)
        subtitle_task = TaskRecord.objects.get(
            play=play, task_type=TaskType.SUBTITLE_GEN)
        with patch("apps.creation.tasks._gateway", return_value=gateway):
            generate_subtitle(subtitle_task.pk)
        # auto_advance=false：字幕完成后不得后台补派合成
        self.assertFalse(TaskRecord.objects.filter(
            play=play, task_type=TaskType.VIDEO_COMPOSE).exists())
        self.assertEqual(self.step(self.flow(play), "assets")["status"], "done")

        # 6) 显式合成
        response = self.run_step(play, "compose")
        self.assertEqual(response.status_code, 202)
        self.assertEqual(response.json()["data"]["dispatched"][0]["task_type"],
                         TaskType.VIDEO_COMPOSE)
        compose_task = TaskRecord.objects.get(
            play=play, task_type=TaskType.VIDEO_COMPOSE)
        self.assertEqual(compose_task.input_summary.get("force"), False)
        self.assertEqual(self.step(self.flow(play), "compose")["status"],
                         "running")
        again = self.run_step(play, "compose")
        self.assertEqual(again.status_code, 409)


class ScriptDraftApiTests(FlowApiBase):
    def test_import_get_edit_and_version_conflict(self):
        play = self.create_play()
        episode = play.episodes.get()
        response = self.client.post(
            f"/api/plays/{play.pk}/flow/script/import/",
            {"text": SCRIPT_TEXT}, format="json")
        self.assertEqual(response.status_code, 201, response.content)
        data = response.json()["data"]
        self.assertEqual(data["version"], 1)
        self.assertEqual(len(data["draft"]["scenes"]), 2)
        self.assertEqual(Scene.objects.filter(episode=episode).count(), 2)
        asset = Asset.objects.get(pk=data["asset_id"])
        self.assertEqual(asset.metadata["text"], SCRIPT_TEXT)

        response = self.client.get(
            f"/api/plays/{play.pk}/flow/script/draft/")
        self.assertEqual(response.status_code, 200)
        draft = response.json()["data"]["draft"]
        dialogue_beat = next(
            beat for beat in draft["scenes"][0]["beats"]
            if beat["type"] == "dialogue")
        dialogue_beat["dialogue"] = "你逃不掉"
        response = self.client.put(
            f"/api/plays/{play.pk}/flow/script/draft/",
            {"expected_version": 1, "draft": draft}, format="json")
        self.assertEqual(response.status_code, 200, response.content)
        self.assertEqual(response.json()["data"]["version"], 2)
        asset.refresh_from_db()
        self.assertEqual(asset.status, AssetStatus.SUPERSEDED)
        current = Asset.objects.get(
            play=play, episode=episode, asset_type=AssetType.EPISODE_SCRIPT,
            status=AssetStatus.READY)
        self.assertEqual(current.version, 2)
        dialogue = next(
            beat for beat in current.metadata["script_draft"]["scenes"][0]["beats"]
            if beat["type"] == "dialogue")
        self.assertEqual(dialogue["dialogue"], "你逃不掉")

        stale = self.client.put(
            f"/api/plays/{play.pk}/flow/script/draft/",
            {"expected_version": 1, "draft": draft}, format="json")
        self.assertEqual(stale.status_code, 409)
        body = stale.json()
        self.assertEqual(body["code"], 4090)
        self.assertEqual(body["reason"], "version_conflict")

    def test_missing_or_invalid_draft_fields_are_400_not_409(self):
        play = self.create_play()
        response = self.client.post(
            f"/api/plays/{play.pk}/flow/script/import/",
            {"text": SCRIPT_TEXT}, format="json")
        self.assertEqual(response.status_code, 201, response.content)
        imported = response.json()["data"]
        version = imported["version"]
        draft = imported["draft"]
        url = f"/api/plays/{play.pk}/flow/script/draft/"
        for payload in (
                {"expected_version": version},              # 缺 draft
                {"draft": draft},                           # 缺 expected_version
                {"expected_version": "not-int", "draft": draft},  # 类型错误
        ):
            response = self.client.put(url, payload, format="json")
            self.assertEqual(response.status_code, 400, response.content)
            self.assertEqual(response.json()["reason"], "invalid_draft")
        response = self.client.put(
            url, {"expected_version": version + 1, "draft": draft}, format="json")
        self.assertEqual(response.status_code, 409, response.content)
        self.assertEqual(response.json()["reason"], "version_conflict")

    def test_import_triggers_downstream_only_after_commit(self):
        play = self.create_play()
        with patch(
                "apps.creation.pipeline.creator_flow._dispatch_after_script_saved"
        ) as downstream:
            with self.captureOnCommitCallbacks(execute=True):
                response = self.client.post(
                    f"/api/plays/{play.pk}/flow/script/import/",
                    {"text": SCRIPT_TEXT}, format="json")
        self.assertEqual(response.status_code, 201, response.content)
        downstream.assert_called_once_with(response.json()["data"]["asset_id"])

    def test_import_write_failure_leaves_no_half_script(self):
        play = self.create_play()
        with patch(
                "apps.creation.pipeline.creator_flow.sync_scenes",
                side_effect=RuntimeError("scene write failed")):
            response = self.client.post(
                f"/api/plays/{play.pk}/flow/script/import/",
                {"text": SCRIPT_TEXT}, format="json")
        self.assertEqual(response.status_code, 500)
        self.assertFalse(Asset.objects.filter(
            play=play, asset_type=AssetType.EPISODE_SCRIPT).exists())
        self.assertFalse(Scene.objects.filter(
            episode__play=play).exists())

    def test_scene_removal_requires_confirmation(self):
        play = self.create_play()
        episode = play.episodes.get()
        response = self.client.post(
            f"/api/plays/{play.pk}/flow/script/import/",
            {"text": SCRIPT_TEXT}, format="json")
        self.assertEqual(response.status_code, 201)
        scene1 = Scene.objects.get(episode=episode, scene_number=1)
        Shot.objects.create(scene=scene1, shot_number=1, visual_prompt="x")
        draft = response.json()["data"]["draft"]
        draft["scenes"] = draft["scenes"][1:]
        draft["scenes"][0]["scene_number"] = 2

        response = self.client.put(
            f"/api/plays/{play.pk}/flow/script/draft/",
            {"expected_version": 1, "draft": draft}, format="json")
        self.assertEqual(response.status_code, 409)
        body = response.json()
        self.assertEqual(body["reason"], "scene_removal_conflict")
        self.assertEqual(body["blockers"][0]["refs"]["scenes"], [1])
        self.assertTrue(Scene.objects.filter(pk=scene1.pk).exists())

        response = self.client.put(
            f"/api/plays/{play.pk}/flow/script/draft/",
            {"expected_version": 1, "draft": draft,
             "confirm_remove": True}, format="json")
        self.assertEqual(response.status_code, 200, response.content)
        self.assertFalse(Scene.objects.filter(pk=scene1.pk).exists())
        self.assertEqual(response.json()["data"]["removed_scene_numbers"], [1])

    def test_empty_import_text_returns_invalid_script(self):
        play = self.create_play()
        response = self.client.post(
            f"/api/plays/{play.pk}/flow/script/import/",
            {"text": "   "}, format="json")
        self.assertEqual(response.status_code, 400)
        body = response.json()
        self.assertEqual(body["reason"], "invalid_script")
        self.assertFalse(Asset.objects.filter(
            play=play, asset_type=AssetType.EPISODE_SCRIPT).exists())

    def test_import_conflicts_with_running_script_task(self):
        play = self.create_play()
        TaskRecord.objects.create(
            play=play, episode=play.episodes.get(),
            task_type=TaskType.EPISODE_SCRIPT, status=TaskStatus.PENDING)
        response = self.client.post(
            f"/api/plays/{play.pk}/flow/script/import/",
            {"text": SCRIPT_TEXT}, format="json")
        self.assertEqual(response.status_code, 409)
        self.assertEqual(response.json()["reason"], "active_task")


class FlowBlockerTests(FlowApiBase):
    def _import(self, play):
        response = self.client.post(
            f"/api/plays/{play.pk}/flow/script/import/",
            {"text": SCRIPT_TEXT}, format="json")
        self.assertEqual(response.status_code, 201, response.content)
        return response.json()["data"]

    def test_cast_without_image_model_skips_character_ref(self):
        self.config.image_model = None
        self.config.save(update_fields=["image_model"])
        play = self.create_play()
        imported = self._import(play)
        draft = imported["draft"]
        draft["characters"][0]["gender_hint"] = "FEMALE"
        response = self.client.put(
            f"/api/plays/{play.pk}/flow/script/draft/",
            {"expected_version": imported["version"], "draft": draft},
            format="json")
        self.assertEqual(response.status_code, 200, response.content)

        response = self.run_step(play, "cast")
        self.assertEqual(response.status_code, 200, response.content)
        self.assertEqual(response.json()["data"].get("dispatched", []), [])
        self.assertFalse(TaskRecord.objects.filter(
            play=play, task_type=TaskType.CHARACTER_REF).exists())
        cast = self.step(self.flow(play), "cast")
        self.assertEqual(cast["status"], "done")
        self.assertIn("reference_not_supported",
                      [w["code"] for w in cast["warnings"]])
        character = Character.objects.get(play=play, name="林晚")
        self.assertEqual(character.voice_profile_id, self.voice.pk)

    def test_failed_character_ref_is_warning_not_cast_failure(self):
        play = self.create_play()
        imported = self._import(play)
        draft = imported["draft"]
        draft["characters"][0]["gender_hint"] = "FEMALE"
        draft["characters"][0]["appearance_prompt"] = "林晚的外貌"
        self.client.put(
            f"/api/plays/{play.pk}/flow/script/draft/",
            {"expected_version": imported["version"], "draft": draft},
            format="json")
        self.run_step(play, "cast")
        character = Character.objects.get(play=play, name="林晚")
        ref_task = TaskRecord.objects.get(
            play=play, task_type=TaskType.CHARACTER_REF)
        ref_task.status = TaskStatus.FAILED
        ref_task.error_message = "image down"
        ref_task.save(update_fields=["status", "error_message"])
        cast = self.step(self.flow(play), "cast")
        self.assertEqual(cast["status"], "done")
        self.assertTrue(cast["stale"])
        self.assertIn("reference_not_supported",
                      [w["code"] for w in cast["warnings"]])

        # 失败定妆图必须能从 cast 步骤重试，只重派目标角色
        response = self.run_step(play, "cast", force=True)
        self.assertEqual(response.status_code, 202, response.content)
        retry = TaskRecord.objects.get(
            play=play, task_type=TaskType.CHARACTER_REF,
            status=TaskStatus.PENDING)
        retry.status = TaskStatus.SUCCESS
        retry.save(update_fields=["status"])
        cast = self.step(self.flow(play), "cast")
        self.assertNotIn("reference_not_supported",
                         [w["code"] for w in cast["warnings"]])

    def test_default_voice_skips_empty_voice_id(self):
        play = self.create_play()
        self.voice.voice_id = ""
        self.voice.save(update_fields=["voice_id"])
        valid = VoiceProfile.objects.create(
            name="可用声线", gender="FEMALE", provider=self.provider,
            voice_id="voice-ok")
        imported = self._import(play)
        draft = imported["draft"]
        draft["characters"][0]["gender_hint"] = "FEMALE"
        response = self.client.put(
            f"/api/plays/{play.pk}/flow/script/draft/",
            {"expected_version": imported["version"], "draft": draft},
            format="json")
        self.assertEqual(response.status_code, 200, response.content)
        response = self.run_step(play, "cast")
        self.assertEqual(response.status_code, 200, response.content)
        character = Character.objects.get(play=play, name="林晚")
        self.assertEqual(character.voice_profile_id, valid.pk)

    def test_no_credentials_locks_script(self):
        other = CustomUser.objects.create_user(
            username="provider-owner", password="Passw0rd!123",
            role=UserRole.PRODUCER)
        provider = AIProvider.objects.create(
            name="私有", provider_type="LLM", adapter_type="deepseek",
            base_url="https://x", api_key_encrypted="", priority=1,
            visibility="custom", created_by=other)
        model = AIModel.objects.create(
            provider=provider, model_name="private", display_name="Private",
            model_type="LLM")
        self.config.llm_model = model
        self.config.save(update_fields=["llm_model"])
        play = self.create_play()
        script = self.step(self.flow(play), "script")
        self.assertEqual(script["status"], "locked")
        self.assertIn("no_credential",
                      [b["code"] for b in script["blockers"]])
        response = self.run_step(play, "script")
        self.assertEqual(response.status_code, 400)
        self.assertFalse(TaskRecord.objects.filter(
            play=play, task_type=TaskType.OUTLINE).exists())

    def test_bgm_failure_is_warning_not_step_failure(self):
        play = self.create_play()
        self._import(play)
        TaskRecord.objects.create(
            play=play, episode=play.episodes.get(),
            task_type=TaskType.BGM_SELECT, status=TaskStatus.FAILED,
            error_message="no match")
        response = self.flow(play)
        assets = self.step(response, "assets")
        self.assertNotEqual(assets["status"], "failed")
        self.assertIn("no_bgm", [w["code"] for w in assets["warnings"]])

    def test_force_does_not_rerun_done_step(self):
        play = self.create_play()
        self._import(play)
        self.assertEqual(self.step(self.flow(play), "script")["status"], "done")
        before = TaskRecord.objects.filter(play=play).count()
        response = self.run_step(play, "script", force=True)
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.json()["data"]["noop"])
        self.assertEqual(TaskRecord.objects.filter(play=play).count(), before)

    def test_missing_llm_model_locks_script_without_dispatch(self):
        self.config.llm_model = None
        self.config.save(update_fields=["llm_model"])
        play = self.create_play()
        script = self.step(self.flow(play), "script")
        self.assertEqual(script["status"], "locked")
        self.assertIn("no_llm_model",
                      [b["code"] for b in script["blockers"]])
        response = self.run_step(play, "script")
        self.assertEqual(response.status_code, 400)
        self.assertEqual(response.json()["reason"], "flow_blocked")
        self.assertFalse(TaskRecord.objects.filter(
            play=play, task_type=TaskType.OUTLINE).exists())

    def test_unknown_gender_does_not_guess_voice_and_manual_selection_recovers(self):
        play = self.create_play()
        self._import(play)
        response = self.run_step(play, "cast")
        self.assertEqual(response.status_code, 200, response.content)
        character = Character.objects.get(play=play, name="林晚")
        self.assertIsNone(character.voice_profile_id)
        cast = self.step(self.flow(play), "cast")
        self.assertEqual(cast["status"], "done")
        self.assertIn("no_voice", [w["code"] for w in cast["warnings"]])

        response = self.client.patch(
            f"/api/characters/{character.pk}/",
            {"voice_profile_id": self.voice.pk}, format="json")
        self.assertEqual(response.status_code, 200, response.content)
        self.assertNotIn(
            "no_voice",
            [w["code"] for w in self.step(self.flow(play), "cast")["warnings"]])
        response = self.run_step(play, "cast")
        self.assertEqual(response.status_code, 200, response.content)
        self.assertEqual(Character.objects.filter(
            play=play, name="林晚").count(), 1)

    def test_no_characters_can_be_manually_added_then_cast_completes(self):
        play = self.create_play()
        response = self.client.post(
            f"/api/plays/{play.pk}/flow/script/import/",
            {"text": "雨夜，一男一女在街头对视。"}, format="json")
        self.assertEqual(response.status_code, 201, response.content)
        cast = self.step(self.flow(play), "cast")
        self.assertEqual(cast["status"], "locked")
        self.assertIn("no_characters",
                      [b["code"] for b in cast["blockers"]])
        response = self.run_step(play, "cast")
        self.assertEqual(response.status_code, 400)

        response = self.client.post("/api/characters/", {
            "play": play.pk, "name": "林晚", "role": "PROTAGONIST",
            "voice_profile_id": self.voice.pk,
        }, format="json")
        self.assertEqual(response.status_code, 201, response.content)
        self.assertEqual(self.step(self.flow(play), "cast")["status"], "done")

    def test_missing_image_model_locks_assets_without_dispatch(self):
        play = self.create_play()
        imported = self._import(play)
        scene = Scene.objects.get(episode=play.episodes.get(), scene_number=1)
        character = Character.objects.create(
            play=play, name="林晚", role="SUPPORTING",
            description=imported["draft"]["characters"][0]["description"])
        Shot.objects.create(
            scene=scene, shot_number=1, visual_prompt="近景",
            dialogue="你逃不了", dialogue_character=character)
        self.config.image_model = None
        self.config.save(update_fields=["image_model"])

        assets = self.step(self.flow(play), "assets")
        self.assertEqual(assets["status"], "locked")
        codes = [b["code"] for b in assets["blockers"]]
        self.assertIn("no_image_model", codes)
        # TTS 可选：缺声线只告警，不参与锁定
        self.assertNotIn("no_voice", codes)
        self.assertIn("no_voice", [w["code"] for w in assets["warnings"]])
        response = self.run_step(play, "assets")
        self.assertEqual(response.status_code, 400)
        self.assertFalse(TaskRecord.objects.filter(
            play=play, task_type__in=(TaskType.IMAGE_GEN, TaskType.TTS_GEN)).exists())

    def test_missing_tts_model_skips_tts_but_assets_continues(self):
        play = self.create_play()
        response = self.client.post(
            f"/api/plays/{play.pk}/flow/script/import/",
            {"text": "第1场 夜 办公室\n林晚：你逃不了"}, format="json")
        self.assertEqual(response.status_code, 201, response.content)
        scene = Scene.objects.get(episode=play.episodes.get(), scene_number=1)
        character = Character.objects.create(
            play=play, name="林晚", role="SUPPORTING",
            voice_profile=self.voice)
        Shot.objects.create(
            scene=scene, shot_number=1, visual_prompt="近景",
            dialogue="你逃不了", dialogue_character=character)
        self.config.tts_model = None
        self.config.save(update_fields=["tts_model"])

        assets = self.step(self.flow(play), "assets")
        self.assertEqual(assets["status"], "ready")
        self.assertNotIn("no_tts_model",
                         [b["code"] for b in assets["blockers"]])
        self.assertIn("no_tts_model",
                      [w["code"] for w in assets["warnings"]])
        response = self.run_step(play, "assets")
        self.assertEqual(response.status_code, 202, response.content)
        dispatched = response.json()["data"]["dispatched"]
        self.assertNotIn(TaskType.TTS_GEN,
                         [item["task_type"] for item in dispatched])
        self.assertIn(TaskType.IMAGE_GEN,
                      [item["task_type"] for item in dispatched])

    def test_compose_without_materials_returns_compose_incomplete(self):
        play = self.create_play()
        self._import(play)
        scene = Scene.objects.get(episode=play.episodes.get(), scene_number=1)
        Shot.objects.create(scene=scene, shot_number=1, visual_prompt="近景",
                            dialogue="你逃不了")
        response = self.run_step(play, "compose")
        self.assertEqual(response.status_code, 400)
        body = response.json()
        self.assertEqual(body["reason"], "compose_incomplete")
        codes = [b["code"] for b in body["blockers"]]
        self.assertIn("missing_image", codes)
        # 配音可选：缺音频只告警，不再进入 compose_incomplete
        self.assertNotIn("missing_audio", codes)
        self.assertIn("missing_subtitle", codes)
        self.assertFalse(TaskRecord.objects.filter(
            play=play, task_type=TaskType.VIDEO_COMPOSE).exists())

    def test_tts_disabled_skips_tts_and_composes_silently(self):
        play = self.create_play(gen_params={"tts_enabled": False})
        response = self.client.post(
            f"/api/plays/{play.pk}/flow/script/import/",
            {"text": "第1场 夜 办公室\n林晚：你逃不了"}, format="json")
        self.assertEqual(response.status_code, 201, response.content)
        scene = Scene.objects.get(episode=play.episodes.get(), scene_number=1)
        character = Character.objects.create(
            play=play, name="林晚", role="SUPPORTING", voice_profile=self.voice)
        Shot.objects.create(
            scene=scene, shot_number=1, visual_prompt="近景",
            dialogue="你逃不了", dialogue_character=character)

        flow = self.flow(play).json()["data"]
        self.assertIs(flow["tts_enabled"], False)
        assets = self.step(self.flow(play), "assets")
        self.assertEqual(assets["status"], "ready")
        self.assertEqual(assets["estimate"]["tts_seconds"], 0)
        self.assertNotIn("no_voice", [w["code"] for w in assets["warnings"]])

        response = self.run_step(play, "assets")
        self.assertEqual(response.status_code, 202, response.content)
        dispatched = [item["task_type"]
                      for item in response.json()["data"]["dispatched"]]
        self.assertNotIn(TaskType.TTS_GEN, dispatched)
        self.assertIn(TaskType.IMAGE_GEN, dispatched)
        self.assertIn(TaskType.SUBTITLE_GEN, dispatched)
        self.assertFalse(TaskRecord.objects.filter(
            play=play, task_type=TaskType.TTS_GEN).exists())

        gateway = FlowFakeGateway([])
        with patch("apps.creation.tasks._gateway", return_value=gateway):
            for record in TaskRecord.objects.filter(
                    play=play, task_type=TaskType.IMAGE_GEN):
                generate_image(record.pk)
        for record in TaskRecord.objects.filter(
                play=play, task_type=TaskType.SUBTITLE_GEN):
            generate_subtitle(record.pk)
        self.assertEqual(self.step(self.flow(play), "assets")["status"], "done")

        compose = self.step(self.flow(play), "compose")
        self.assertEqual(compose["status"], "ready")
        self.assertIn("missing_audio", [w["code"] for w in compose["warnings"]])
        response = self.run_step(play, "compose")
        self.assertEqual(response.status_code, 202, response.content)
        self.assertEqual(response.json()["data"]["dispatched"][0]["task_type"],
                         TaskType.VIDEO_COMPOSE)

    def test_tts_enabled_skips_unvoiced_shots_with_warning(self):
        play = self.create_play()
        response = self.client.post(
            f"/api/plays/{play.pk}/flow/script/import/",
            {"text": "第1场 夜 办公室\n林晚：你逃不了\n沈舟：别过来"},
            format="json")
        self.assertEqual(response.status_code, 201, response.content)
        scene = Scene.objects.get(episode=play.episodes.get(), scene_number=1)
        lin = Character.objects.create(
            play=play, name="林晚", role="PROTAGONIST", voice_profile=self.voice)
        shen = Character.objects.create(
            play=play, name="沈舟", role="SUPPORTING")
        shot1 = Shot.objects.create(
            scene=scene, shot_number=1, visual_prompt="近景",
            dialogue="你逃不了", dialogue_character=lin)
        shot2 = Shot.objects.create(
            scene=scene, shot_number=2, visual_prompt="反打",
            dialogue="别过来", dialogue_character=shen)

        assets = self.step(self.flow(play), "assets")
        self.assertNotIn("no_voice", [b["code"] for b in assets["blockers"]])
        no_voice = next(
            w for w in assets["warnings"] if w["code"] == "no_voice")
        self.assertIn(shot2.pk, no_voice["refs"]["shots"])

        response = self.run_step(play, "assets")
        self.assertEqual(response.status_code, 202, response.content)
        tts_shots = [
            item["target"]["shot"]
            for item in response.json()["data"]["dispatched"]
            if item["task_type"] == TaskType.TTS_GEN
        ]
        self.assertEqual(tts_shots, [shot1.pk])
        self.assertFalse(TaskRecord.objects.filter(
            play=play, shot=shot2, task_type=TaskType.TTS_GEN).exists())


class FlowRecoveryTests(FlowApiBase):
    SINGLE_SCRIPT = "第1场 夜 办公室\n林晚：你逃不了"

    def _prepare_storyboard(self, play, shots=None, text=None):
        text = text or SCRIPT_TEXT
        response = self.client.post(
            f"/api/plays/{play.pk}/flow/script/import/",
            {"text": text}, format="json")
        self.assertEqual(response.status_code, 201, response.content)
        imported = response.json()["data"]
        draft = imported["draft"]
        draft["characters"][0]["gender_hint"] = "FEMALE"
        response = self.client.put(
            f"/api/plays/{play.pk}/flow/script/draft/",
            {"expected_version": imported["version"], "draft": draft},
            format="json")
        self.assertEqual(response.status_code, 200, response.content)
        version = response.json()["data"]["version"]
        # 落角色与默认声线；定义外貌为空时不派发定妆图
        response = self.run_step(play, "cast")
        self.assertIn(response.status_code, (200, 202), response.content)

        response = self.run_step(play, "storyboard")
        self.assertEqual(response.status_code, 202, response.content)
        shot_payload = shots or [{
            "shot_number": 1, "visual_prompt": "办公室对峙",
            "dialogue": "你逃不了", "dialogue_character_key": "c1",
            "duration_estimate": 4,
        }]
        tasks = list(TaskRecord.objects.filter(
            play=play, task_type=TaskType.STORYBOARD).order_by("pk"))
        gateway = FlowFakeGateway([
            json.dumps({"shots": shot_payload}, ensure_ascii=False)
            for _ in tasks
        ])
        with patch("apps.creation.tasks._gateway", return_value=gateway):
            for task in tasks:
                generate_storyboard(task.pk)
        return version

    def test_failed_outline_redispatched_once(self):
        play = self.create_play()
        episode = play.episodes.get()
        with patch("apps.creation.pipeline.dispatcher.send_task", return_value=None):
            failed = dispatcher.dispatch_task(
                TaskType.OUTLINE, play=play, episode=episode)
        failed.refresh_from_db()
        self.assertEqual(failed.status, TaskStatus.FAILED)
        # 失败且无在跑任务 → failed/retry
        script = self.step(self.flow(play), "script")
        self.assertEqual(script["status"], "failed")
        self.assertEqual(script["next_action"], "retry")

        response = self.run_step(play, "script")
        self.assertEqual(response.status_code, 202, response.content)
        retry = TaskRecord.objects.filter(
            play=play, task_type=TaskType.OUTLINE).order_by("-pk").first()
        self.assertEqual((retry.input_summary or {}).get("retry_of"), failed.pk)
        # 在跑重试存在时再次 run → 409，不重复派发
        again = self.run_step(play, "script")
        self.assertEqual(again.status_code, 409)
        self.assertEqual(TaskRecord.objects.filter(
            play=play, task_type=TaskType.OUTLINE).count(), 2)

    def test_script_edit_marks_storyboard_stale_and_force_redispatches(self):
        play = self.create_play()
        episode = play.episodes.get()
        version = self._prepare_storyboard(play)
        board = self.step(self.flow(play), "storyboard")
        self.assertEqual(board["status"], "done")
        self.assertFalse(board["stale"])
        shot_ids = list(Shot.objects.filter(
            scene__episode=episode).values_list("pk", flat=True))

        draft = self.client.get(
            f"/api/plays/{play.pk}/flow/script/draft/").json()["data"]["draft"]
        dialogue_beat = next(
            beat for beat in draft["scenes"][0]["beats"]
            if beat["type"] == "dialogue")
        dialogue_beat["dialogue"] = "你逃不掉"
        response = self.client.put(
            f"/api/plays/{play.pk}/flow/script/draft/",
            {"expected_version": version, "draft": draft}, format="json")
        self.assertEqual(response.status_code, 200, response.content)

        board = self.step(self.flow(play), "storyboard")
        self.assertTrue(board["stale"])
        self.assertEqual(board["next_action"], "rerun")
        self.assertEqual(list(Shot.objects.filter(
            scene__episode=episode).values_list("pk", flat=True)), shot_ids)

        response = self.run_step(play, "storyboard", force=True)
        self.assertEqual(response.status_code, 202, response.content)
        dispatched = response.json()["data"]["dispatched"]
        self.assertEqual(len(dispatched), len(shot_ids))
        for item in dispatched:
            record = TaskRecord.objects.get(pk=item["task_id"])
            self.assertIs(record.input_summary.get("force"), True)

    def test_failed_asset_targets_retry_without_rerunning_ready(self):
        play = self.create_play()
        episode = play.episodes.get()
        shots = [
            {"shot_number": 1, "visual_prompt": "一",
             "dialogue": "你逃不了", "dialogue_character_key": "c1",
             "duration_estimate": 4},
            {"shot_number": 2, "visual_prompt": "二",
             "dialogue": "别过来", "dialogue_character_key": "c1",
             "duration_estimate": 4},
        ]
        self._prepare_storyboard(play, shots=shots, text=self.SINGLE_SCRIPT)
        response = self.run_step(play, "assets")
        self.assertEqual(response.status_code, 202, response.content)
        shot1, shot2 = Shot.objects.filter(
            scene__episode=episode).order_by("shot_number")

        good = FlowFakeGateway([])
        with patch("apps.creation.tasks._gateway", return_value=good):
            generate_image(TaskRecord.objects.get(
                play=play, shot=shot1, task_type=TaskType.IMAGE_GEN).pk)

        class BadGateway:
            def call(self, *args, **kwargs):
                raise ValueError("provider failed")

        with patch("apps.creation.tasks._gateway", return_value=BadGateway()):
            for record in TaskRecord.objects.filter(
                    play=play, shot=shot2,
                    task_type=TaskType.IMAGE_GEN):
                with self.assertRaises(ValueError):
                    generate_image(record.pk)
            for record in TaskRecord.objects.filter(
                    play=play, task_type=TaskType.TTS_GEN):
                with self.assertRaises(ValueError):
                    generate_tts(record.pk)

        assets = self.step(self.flow(play), "assets")
        self.assertEqual(assets["status"], "failed")
        response = self.run_step(play, "assets")
        self.assertEqual(response.status_code, 202, response.content)
        dispatched = response.json()["data"]["dispatched"]
        self.assertEqual(
            sorted((d["task_type"], d["target"].get("shot")) for d in dispatched),
            sorted([
                (TaskType.IMAGE_GEN, shot2.pk),
                (TaskType.TTS_GEN, shot1.pk),
                (TaskType.TTS_GEN, shot2.pk),
            ]))
        self.assertEqual(TaskRecord.objects.filter(
            play=play, shot=shot1, task_type=TaskType.IMAGE_GEN).count(), 1)

    def test_failed_tts_retry_then_disable_tts_recovers(self):
        play = self.create_play()
        self._prepare_storyboard(play, text=self.SINGLE_SCRIPT)
        response = self.run_step(play, "assets")
        self.assertEqual(response.status_code, 202, response.content)
        shot = Shot.objects.get(scene__episode=play.episodes.get())
        image_task = TaskRecord.objects.get(
            play=play, shot=shot, task_type=TaskType.IMAGE_GEN)
        tts_task = TaskRecord.objects.get(
            play=play, shot=shot, task_type=TaskType.TTS_GEN)

        gateway = FlowFakeGateway([])
        with patch("apps.creation.tasks._gateway", return_value=gateway):
            generate_image(image_task.pk)

        class BadGateway:
            def call(self, *args, **kwargs):
                raise ValueError("provider failed")

        with patch("apps.creation.tasks._gateway", return_value=BadGateway()):
            with self.assertRaises(ValueError):
                generate_tts(tts_task.pk)
        self.assertEqual(self.step(self.flow(play), "assets")["status"], "failed")

        response = self.run_step(play, "assets")
        self.assertEqual(response.status_code, 202, response.content)
        retry = TaskRecord.objects.filter(
            play=play, shot=shot, task_type=TaskType.TTS_GEN).order_by("-pk").first()
        self.assertNotEqual(retry.pk, tts_task.pk)

        play.gen_params = {**(play.gen_params or {}), "tts_enabled": False}
        play.save(update_fields=["gen_params"])
        assets = self.step(self.flow(play), "assets")
        self.assertNotEqual(assets["status"], "failed")

        response = self.run_step(play, "assets")
        self.assertEqual(response.status_code, 202, response.content)
        dispatched = [item["task_type"]
                      for item in response.json()["data"]["dispatched"]]
        self.assertEqual(dispatched, [TaskType.SUBTITLE_GEN])
        generate_subtitle(TaskRecord.objects.get(
            play=play, task_type=TaskType.SUBTITLE_GEN).pk)
        self.assertEqual(self.step(self.flow(play), "assets")["status"], "done")


class FlowPermissionTests(FlowApiBase):
    def setUp(self):
        super().setUp()
        self.play = self.create_play()

    def _member(self, username, role, status=MemberStatus.ACTIVE):
        user = CustomUser.objects.create_user(
            username=username, password="Passw0rd!123", role=UserRole.PRODUCER)
        PlayMember.objects.create(play=self.play, user=user, role=role,
                                  status=status)
        return user

    def test_owner_editor_viewer_matrix(self):
        editor = self._member("editor", MemberRole.EDITOR)
        viewer = self._member("viewer", MemberRole.VIEWER)

        self.client.force_authenticate(viewer)
        self.assertEqual(self.flow(self.play).status_code, 200)
        forbidden = self.client.post(
            f"/api/plays/{self.play.pk}/flow/script/import/",
            {"text": SCRIPT_TEXT}, format="json")
        self.assertEqual(forbidden.status_code, 403)
        self.assertEqual(forbidden.json()["code"], 4030)

        self.client.force_authenticate(editor)
        allowed = self.client.post(
            f"/api/plays/{self.play.pk}/flow/script/import/",
            {"text": SCRIPT_TEXT}, format="json")
        self.assertEqual(allowed.status_code, 201, allowed.content)

    def test_removed_member_and_other_user_see_404(self):
        removed = self._member("removed", MemberRole.VIEWER,
                               status=MemberStatus.REMOVED)
        self.client.force_authenticate(removed)
        self.assertEqual(self.flow(self.play).status_code, 404)
        self.assertEqual(self.client.post(
            f"/api/plays/{self.play.pk}/flow/script/import/",
            {"text": SCRIPT_TEXT}, format="json").status_code, 404)
        self.assertEqual(self.client.put(
            f"/api/plays/{self.play.pk}/flow/script/draft/",
            {"expected_version": 1, "draft": {}}, format="json").status_code, 404)

        outsider = CustomUser.objects.create_user(
            username="outsider", password="Passw0rd!123", role=UserRole.PRODUCER)
        self.client.force_authenticate(outsider)
        self.assertEqual(self.flow(self.play).status_code, 404)
        self.assertEqual(self.client.post(
            f"/api/plays/{self.play.pk}/flow/script/import/",
            {"text": SCRIPT_TEXT}, format="json").status_code, 404)
        self.assertEqual(self.client.put(
            f"/api/plays/{self.play.pk}/flow/script/draft/",
            {"expected_version": 1, "draft": {}}, format="json").status_code, 404)

    def test_anonymous_unauthorized(self):
        self.client.force_authenticate(None)
        response = self.flow(self.play)
        self.assertEqual(response.status_code, 401)
        self.assertEqual(response.json()["code"], 4010)
        response = self.client.post(
            f"/api/plays/{self.play.pk}/flow/script/import/",
            {"text": SCRIPT_TEXT}, format="json")
        self.assertEqual(response.status_code, 401)
        response = self.client.put(
            f"/api/plays/{self.play.pk}/flow/script/draft/",
            {"expected_version": 1, "draft": {}}, format="json")
        self.assertEqual(response.status_code, 401)

    def test_all_steps_enforce_write_permission(self):
        viewer = self._member("viewer2", MemberRole.VIEWER)
        removed = self._member("removed2", MemberRole.VIEWER,
                               status=MemberStatus.REMOVED)
        outsider = CustomUser.objects.create_user(
            username="outsider2", password="Passw0rd!123", role=UserRole.PRODUCER)
        steps = ("script", "cast", "storyboard", "assets", "compose")

        self.client.force_authenticate(viewer)
        for step in steps:
            response = self.client.post(
                f"/api/plays/{self.play.pk}/flow/{step}/run/", {}, format="json")
            self.assertEqual(response.status_code, 403, step)
            self.assertEqual(response.json()["code"], 4030)
        draft_put = self.client.put(
            f"/api/plays/{self.play.pk}/flow/script/draft/",
            {"expected_version": 1, "draft": {}}, format="json")
        self.assertEqual(draft_put.status_code, 403)

        self.client.force_authenticate(removed)
        for step in steps:
            self.assertEqual(self.client.post(
                f"/api/plays/{self.play.pk}/flow/{step}/run/",
                {}, format="json").status_code, 404, step)

        self.client.force_authenticate(outsider)
        for step in steps:
            self.assertEqual(self.client.post(
                f"/api/plays/{self.play.pk}/flow/{step}/run/",
                {}, format="json").status_code, 404, step)

        self.client.force_authenticate(None)
        for step in steps:
            self.assertEqual(self.client.post(
                f"/api/plays/{self.play.pk}/flow/{step}/run/",
                {}, format="json").status_code, 401, step)

    def test_read_only_member_403_precedes_active_task(self):
        viewer = self._member("viewer-active", MemberRole.VIEWER)
        TaskRecord.objects.create(
            play=self.play, episode=self.play.episodes.get(),
            task_type=TaskType.OUTLINE, status=TaskStatus.PENDING)
        self.client.force_authenticate(viewer)
        response = self.run_step(self.play, "script")
        self.assertEqual(response.status_code, 403, response.content)
        self.assertEqual(response.json()["code"], 4030)

    def test_frozen_play_rejects_run(self):
        self.play.frozen_reason = "违规内容"
        self.play.save(update_fields=["frozen_reason"])
        response = self.run_step(self.play, "script")
        self.assertEqual(response.status_code, 403)
        body = response.json()
        self.assertEqual(body["code"], 4003)
        self.assertEqual(body["reason"], "play_frozen")
        for step in ("cast", "storyboard", "assets", "compose"):
            response = self.client.post(
                f"/api/plays/{self.play.pk}/flow/{step}/run/", {}, format="json")
            self.assertEqual(response.status_code, 403, step)
            self.assertEqual(response.json()["code"], 4003)
        response = self.client.post(
            f"/api/plays/{self.play.pk}/flow/script/import/",
            {"text": SCRIPT_TEXT}, format="json")
        self.assertEqual(response.status_code, 403)
        self.assertEqual(response.json()["code"], 4003)
        response = self.client.put(
            f"/api/plays/{self.play.pk}/flow/script/draft/",
            {"expected_version": 1, "draft": {}}, format="json")
        self.assertEqual(response.status_code, 403)
        self.assertEqual(response.json()["code"], 4003)

    def test_voice_catalog_readable_by_creator_writable_only_by_admin(self):
        response = self.client.get("/api/voice-profiles/")
        self.assertEqual(response.status_code, 200)
        self.assertGreaterEqual(len(response.json()["data"]), 1)
        response = self.client.post(
            "/api/voice-profiles/",
            {"name": "x", "gender": "FEMALE", "provider": self.provider.pk,
             "voice_id": "v"}, format="json")
        self.assertEqual(response.status_code, 403)

    def test_voice_catalog_rejects_anonymous(self):
        from rest_framework.test import APIClient
        anonymous = APIClient()
        self.assertEqual(
            anonymous.get("/api/voice-profiles/").status_code, 401)


class FlowBillingGateTests(FlowApiBase):
    """任务 4.7/4.8：flow run 预检拒绝不派发；估算字段稳定。"""

    def test_insufficient_points_blocks_dispatch_without_task(self):
        from apps.billing.services.wallet import InsufficientPoints
        play = self.create_play()
        with patch("apps.creation.pipeline.creator_flow.preflight",
                   side_effect=InsufficientPoints(100, 0)):
            response = self.run_step(play, "script")
        self.assertEqual(response.status_code, 402, response.content)
        body = response.json()
        self.assertEqual(body["code"], 4001)
        self.assertEqual(body["reason"], "insufficient_points")
        self.assertFalse(TaskRecord.objects.filter(play=play).exists())

    def test_quota_exceeded_returns_409_without_task(self):
        from apps.billing.services.quotas import QuotaExceeded
        play = self.create_play()
        with patch("apps.creation.pipeline.creator_flow.preflight",
                   side_effect=QuotaExceeded("ai_slots")):
            response = self.run_step(play, "script")
        self.assertEqual(response.status_code, 409, response.content)
        self.assertEqual(response.json()["code"], 4090)
        self.assertEqual(response.json()["reason"], "quota_exceeded")
        self.assertFalse(TaskRecord.objects.filter(play=play).exists())

    def test_daily_render_quota_maps_to_4029(self):
        from apps.billing.services.quotas import QuotaExceeded
        from apps.creation.pipeline.creator_flow import FlowError, _preflight_flow
        play = self.create_play()
        with patch("apps.creation.pipeline.creator_flow.preflight",
                   side_effect=QuotaExceeded("daily_render")):
            with self.assertRaises(FlowError) as ctx:
                _preflight_flow(play, "compose", {"cost_max": None},
                                daily_seconds=60)
        self.assertEqual(ctx.exception.http_status, 402)
        self.assertEqual(ctx.exception.business_code, 4029)
        self.assertEqual(ctx.exception.reason, "daily_render_exhausted")

    def test_flow_estimate_shape(self):
        play = self.create_play()
        body = self.flow(play).json()["data"]
        assets = next(s for s in body["steps"] if s["id"] == "assets")
        self.assertEqual(set(assets["estimate"]), {
            "image_calls", "tts_seconds", "llm_calls", "cost_min", "cost_max",
            "currency", "confidence"})
        self.assertEqual(assets["estimate"]["currency"], "CNY")
        self.assertIsNone(assets["estimate"]["cost_min"])
        self.assertEqual(assets["estimate"]["confidence"], "none")
