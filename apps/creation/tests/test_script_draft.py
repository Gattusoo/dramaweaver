"""ScriptDraft 契约与剧本/分镜任务测试（creator-mvp-flow R1/R5/R7）。

覆盖：确定性文本解析、结构校验、Scene 同步与删除确认、生成失败不覆盖旧剧本、
分镜对白角色绑定与依赖版本。
"""
import json
from unittest.mock import patch

from django.test import TestCase

from apps.ai_gateway.models import AIModel, AIProvider
from apps.creation.models import (
    AgentConfig, Asset, AssetDependency, AssetStatus, AssetType, AuditMode,
    Character, CharacterRole, Episode, Play, Scene, Shot, TaskRecord, TaskStatus,
    TaskType, VoiceProfile,
)
from apps.creation.pipeline.script_draft import (
    SceneRemovalConflict, ScriptDraftError, parse_script_text,
    script_draft_from_asset, sync_scenes, validate_script_draft,
)
from apps.creation.tasks import generate_episode_script, generate_storyboard
from apps.core.system.models import CustomUser, UserRole


def _draft(scene_numbers, *, characters=None, dialogue=None):
    return {
        "schema_version": 1,
        "source": "generated",
        "characters": characters or [
            {"key": "c1", "name": "林晚", "role": "PROTAGONIST",
             "description": "女主", "appearance_prompt": "",
             "gender_hint": "FEMALE"},
        ],
        "scenes": [
            {
                "scene_number": number,
                "location": f"地点{number}",
                "time_of_day": "DAY",
                "description": f"场景{number}",
                "mood": "",
                "beats": dialogue or [
                    {"type": "action", "action": f"动作{number}"}],
            }
            for number in scene_numbers
        ],
    }


class ParseScriptTextTests(TestCase):
    def test_standard_chinese_script_parses_scenes_and_dialogue(self):
        draft = parse_script_text(
            "第1场 夜 办公室\n"
            "林晚：你逃不了\n"
            "她转身离开。\n"
            "第2场 日 天台\n"
            "林晚：别过来"
        )
        self.assertEqual([s["scene_number"] for s in draft["scenes"]], [1, 2])
        first, second = draft["scenes"]
        self.assertEqual(first["time_of_day"], "NIGHT")
        self.assertEqual(first["location"], "办公室")
        self.assertEqual(first["beats"][0], {
            "type": "dialogue", "character_key": "c1", "dialogue": "你逃不了"})
        self.assertEqual(first["beats"][1],
                         {"type": "action", "action": "她转身离开。"})
        self.assertEqual(second["time_of_day"], "DAY")
        self.assertEqual(len(draft["characters"]), 1)
        self.assertEqual(draft["characters"][0]["name"], "林晚")

    def test_scene_heading_time_suffix_is_parsed(self):
        draft = parse_script_text(
            "第1场 办公室 夜\n林晚：你逃不了")
        scene = draft["scenes"][0]
        self.assertEqual(scene["location"], "办公室")
        self.assertEqual(scene["time_of_day"], "NIGHT")

    def test_location_starting_with_time_word_is_not_stripped(self):
        draft = parse_script_text(
            "第1场 夜店\n林晚：走吧\n"
            "第2场 日式公寓\n林晚：到了")
        self.assertEqual(
            [s["location"] for s in draft["scenes"]],
            ["夜店", "日式公寓"],
        )

    def test_metadata_lines_do_not_become_characters_or_dialogue(self):
        draft = parse_script_text(
            "地点：办公室 夜\n"
            "时间：夜\n"
            "人物：林晚、顾言\n"
            "备注：本场为回忆\n"
            "\n"
            "第1场 办公室 夜\n"
            "林晚：你逃不了")
        names = [c["name"] for c in draft["characters"]]
        self.assertEqual(names, ["林晚"])
        scene = draft["scenes"][0]
        self.assertEqual(scene["location"], "办公室")
        self.assertEqual(scene["time_of_day"], "NIGHT")
        self.assertEqual(len(scene["beats"]), 1)
        self.assertEqual(scene["beats"][0]["dialogue"], "你逃不了")

    def test_plain_text_falls_back_to_single_action_scene(self):
        draft = parse_script_text("一男一女在雨中对视。")
        self.assertEqual(len(draft["scenes"]), 1)
        self.assertEqual(draft["scenes"][0]["scene_number"], 1)
        self.assertEqual(draft["scenes"][0]["beats"],
                         [{"type": "action", "action": "一男一女在雨中对视。"}])
        self.assertEqual(draft["characters"], [])

    def test_empty_and_over_limit_text_raise(self):
        for text in ("", "   ", "\n\n"):
            with self.assertRaises(ScriptDraftError):
                parse_script_text(text)
        with self.assertRaises(ScriptDraftError):
            parse_script_text("字" * 100_001)

    def test_duplicate_speaker_gets_one_character(self):
        draft = parse_script_text("林晚：一\n林晚：二")
        self.assertEqual(len(draft["characters"]), 1)
        self.assertEqual(len(draft["scenes"][0]["beats"]), 2)

    def test_title_before_first_scene_heading_does_not_duplicate_scene(self):
        draft = parse_script_text("# 第1集\n第1场 夜 办公室\n林晚：台词")
        self.assertEqual([s["scene_number"] for s in draft["scenes"]], [1])
        self.assertEqual(draft["scenes"][0]["location"], "办公室")
        self.assertEqual(draft["scenes"][0]["time_of_day"], "NIGHT")
        self.assertTrue(any(
            beat.get("dialogue") == "台词"
            for beat in draft["scenes"][0]["beats"]))


class ValidateScriptDraftTests(TestCase):
    def test_duplicate_scene_number_rejected(self):
        with self.assertRaises(ScriptDraftError):
            validate_script_draft(_draft([1, 1]))

    def test_dangling_character_key_rejected(self):
        draft = _draft([1], dialogue=[
            {"type": "dialogue", "character_key": "c9", "dialogue": "台词"}])
        with self.assertRaises(ScriptDraftError):
            validate_script_draft(draft)

    def test_empty_beats_and_unknown_beat_type_rejected(self):
        draft = _draft([1])
        draft["scenes"][0]["beats"] = []
        with self.assertRaises(ScriptDraftError):
            validate_script_draft(draft)
        draft = _draft([1])
        draft["scenes"][0]["beats"] = [{"type": "voiceover", "text": "x"}]
        with self.assertRaises(ScriptDraftError):
            validate_script_draft(draft)

    def test_import_allows_empty_characters_but_generation_requires_them(self):
        draft = _draft([1])
        draft["characters"] = []
        self.assertEqual(validate_script_draft(draft, source="imported")["characters"], [])
        with self.assertRaises(ScriptDraftError):
            validate_script_draft(draft, require_characters=True, source="generated")

    def test_legacy_text_asset_builds_minimal_draft(self):
        user = CustomUser.objects.create_user(username="u", role=UserRole.PRODUCER)
        play = Play.objects.create(title="t", created_by=user,
                                   gen_params={"auto_advance": False})
        asset = Asset(play=play, asset_type=AssetType.EPISODE_SCRIPT,
                      status=AssetStatus.READY, metadata={"text": "旧文本"})
        asset._skip_pipeline_dispatch = True
        asset.save()
        draft = script_draft_from_asset(asset)
        self.assertEqual(draft["scenes"][0]["beats"],
                         [{"type": "action", "action": "旧文本"}])
        self.assertEqual(draft["characters"], [])


class SyncScenesTests(TestCase):
    def setUp(self):
        self.user = CustomUser.objects.create_user(username="u", role=UserRole.PRODUCER)
        self.play = Play.objects.create(
            title="t", created_by=self.user, gen_params={"auto_advance": False})
        self.episode = Episode.objects.create(play=self.play, episode_number=1)
        self.scene1 = Scene.objects.create(episode=self.episode, scene_number=1)
        self.scene2 = Scene.objects.create(episode=self.episode, scene_number=2)

    def test_removal_with_shot_requires_confirmation_and_keeps_everything(self):
        Shot.objects.create(scene=self.scene1, shot_number=1, visual_prompt="x")
        with self.assertRaises(SceneRemovalConflict) as ctx:
            sync_scenes(self.episode, _draft([2]))
        self.assertEqual(ctx.exception.scene_numbers, [1])
        self.assertTrue(Scene.objects.filter(pk=self.scene1.pk).exists())
        self.assertTrue(Shot.objects.filter(scene=self.scene1).exists())

    def test_confirm_remove_deletes_scene_and_supersedes_downstream_assets(self):
        shot = Shot.objects.create(scene=self.scene1, shot_number=1, visual_prompt="x")
        image = Asset.objects.create(
            play=self.play, episode=self.episode, scene=self.scene1, shot=shot,
            asset_type=AssetType.IMAGE, status=AssetStatus.READY,
            artifact_url="https://x/img.png")
        scenes, removed = sync_scenes(self.episode, _draft([2]), confirm_remove=True)
        self.assertEqual(removed, [1])
        self.assertEqual([s.scene_number for s in scenes], [2])
        self.assertFalse(Scene.objects.filter(pk=self.scene1.pk).exists())
        self.assertFalse(Shot.objects.filter(pk=shot.pk).exists())
        image.refresh_from_db()
        self.assertEqual(image.status, AssetStatus.SUPERSEDED)

    def test_updates_existing_scene_fields(self):
        scenes, removed = sync_scenes(self.episode, _draft([1, 2]))
        self.assertEqual(removed, [])
        self.scene1.refresh_from_db()
        self.assertEqual(self.scene1.location, "地点1")
        self.assertEqual(self.scene1.description, "场景1")


class _TaskBase(TestCase):
    def setUp(self):
        self.user = CustomUser.objects.create_user(
            username="writer", password="Passw0rd!123", role=UserRole.PRODUCER)
        self.provider = AIProvider.objects.create(
            name="P", provider_type="LLM", adapter_type="deepseek",
            base_url="https://x", api_key_encrypted="", priority=1)
        self.model = AIModel.objects.create(
            provider=self.provider, model_name="m", display_name="M",
            model_type="LLM")
        self.config = AgentConfig.objects.create(
            name="配方", llm_model=self.model, created_by=self.user)
        self.play = Play.objects.create(
            title="剧", total_episodes=1, agent_config=self.config,
            created_by=self.user, audit_mode=AuditMode.NONE,
            gen_params={"auto_advance": False})
        self.episode = Episode.objects.create(play=self.play, episode_number=1)

    def record(self, task_type, **kwargs):
        return TaskRecord.objects.create(
            play=self.play, task_type=task_type, **kwargs)


class EpisodeScriptTaskTests(_TaskBase):
    def _script_llm(self):
        return patch("apps.creation.tasks._gateway", return_value=type(
            "GW", (), {"call": lambda *a, **kw: {
                "text": json.dumps(_draft([1, 2], dialogue=[
                    {"type": "dialogue", "character_key": "c1",
                     "dialogue": "你逃不了"}]), ensure_ascii=False),
                "usage": {}, "model": "m", "cost": 0}})())

    def test_generation_persists_draft_and_scenes(self):
        record = self.record(TaskType.EPISODE_SCRIPT, episode=self.episode)
        with self._script_llm():
            generate_episode_script(record.pk)
        record.refresh_from_db()
        self.assertEqual(record.status, TaskStatus.SUCCESS)
        asset = Asset.objects.get(
            play=self.play, episode=self.episode,
            asset_type=AssetType.EPISODE_SCRIPT, status=AssetStatus.READY)
        self.assertEqual(asset.metadata["script_draft"]["scenes"][1]["scene_number"], 2)
        self.assertEqual(Scene.objects.filter(episode=self.episode).count(), 2)

    def test_invalid_generated_draft_fails_without_touching_existing_script(self):
        first = self.record(TaskType.EPISODE_SCRIPT, episode=self.episode)
        with self._script_llm():
            generate_episode_script(first.pk)
        script = Asset.objects.get(
            play=self.play, episode=self.episode,
            asset_type=AssetType.EPISODE_SCRIPT, status=AssetStatus.READY)
        scene_numbers = list(Scene.objects.filter(
            episode=self.episode).values_list("scene_number", flat=True))

        invalid = _draft([3], dialogue=[
            {"type": "dialogue", "character_key": "missing", "dialogue": "x"}])
        second = self.record(TaskType.EPISODE_SCRIPT, episode=self.episode)
        with patch("apps.creation.tasks._gateway", return_value=type(
                "GW", (), {"call": lambda *a, **kw: {
                    "text": json.dumps(invalid, ensure_ascii=False),
                    "usage": {}, "model": "m", "cost": 0}})()):
            with self.assertRaises(ValueError):
                generate_episode_script(second.pk)

        second.refresh_from_db()
        self.assertEqual(second.status, TaskStatus.FAILED)
        self.assertTrue(Asset.objects.filter(
            pk=script.pk, status=AssetStatus.READY).exists())
        self.assertEqual(list(Scene.objects.filter(
            episode=self.episode).values_list("scene_number", flat=True)),
            scene_numbers)
        self.assertFalse(Scene.objects.filter(
            episode=self.episode, scene_number=3).exists())

    def test_duplicate_scene_number_rejected_before_writes(self):
        record = self.record(TaskType.EPISODE_SCRIPT, episode=self.episode)
        with patch("apps.creation.tasks._gateway", return_value=type(
                "GW", (), {"call": lambda *a, **kw: {
                    "text": json.dumps(_draft([1, 1]), ensure_ascii=False),
                    "usage": {}, "model": "m", "cost": 0}})()):
            with self.assertRaises(ValueError):
                generate_episode_script(record.pk)
        self.assertFalse(Scene.objects.filter(episode=self.episode).exists())
        self.assertFalse(Asset.objects.filter(
            play=self.play, asset_type=AssetType.EPISODE_SCRIPT).exists())

    def test_scene_removal_conflict_then_confirm_remove(self):
        first = self.record(TaskType.EPISODE_SCRIPT, episode=self.episode)
        with self._script_llm():
            generate_episode_script(first.pk)
        scene1 = Scene.objects.get(episode=self.episode, scene_number=1)
        shot = Shot.objects.create(scene=scene1, shot_number=1, visual_prompt="x")

        conflict = self.record(TaskType.EPISODE_SCRIPT, episode=self.episode)
        with patch("apps.creation.tasks._gateway", return_value=type(
                "GW", (), {"call": lambda *a, **kw: {
                    "text": json.dumps(_draft([2]), ensure_ascii=False),
                    "usage": {}, "model": "m", "cost": 0}})()):
            with self.assertRaises(SceneRemovalConflict):
                generate_episode_script(conflict.pk)
        conflict.refresh_from_db()
        self.assertEqual(conflict.status, TaskStatus.FAILED)
        self.assertTrue(Scene.objects.filter(pk=scene1.pk).exists())
        self.assertTrue(Shot.objects.filter(pk=shot.pk).exists())

        confirm = self.record(
            TaskType.EPISODE_SCRIPT, episode=self.episode,
            input_summary={"confirm_remove": True})
        with patch("apps.creation.tasks._gateway", return_value=type(
                "GW", (), {"call": lambda *a, **kw: {
                    "text": json.dumps(_draft([2]), ensure_ascii=False),
                    "usage": {}, "model": "m", "cost": 0}})()):
            generate_episode_script(confirm.pk)
        confirm.refresh_from_db()
        self.assertEqual(confirm.status, TaskStatus.SUCCESS)
        self.assertFalse(Scene.objects.filter(pk=scene1.pk).exists())
        self.assertFalse(Shot.objects.filter(pk=shot.pk).exists())
        script = Asset.objects.filter(
            play=self.play, episode=self.episode,
            asset_type=AssetType.EPISODE_SCRIPT,
            status=AssetStatus.READY).order_by("-version").first()
        self.assertEqual(script.metadata["removed_scene_numbers"], [1])
        self.assertEqual(script.version, 2)


class StoryboardTaskTests(_TaskBase):
    def setUp(self):
        super().setUp()
        draft = _draft([1], dialogue=[
            {"type": "dialogue", "character_key": "c1", "dialogue": "你逃不了"}])
        self.script_asset = Asset(
            play=self.play, episode=self.episode,
            asset_type=AssetType.EPISODE_SCRIPT, status=AssetStatus.READY,
            metadata={"text": "剧本", "script_draft": draft},
            input_fingerprint="script-fp")
        self.script_asset._skip_pipeline_dispatch = True
        self.script_asset.save()
        self.scene = Scene.objects.create(episode=self.episode, scene_number=1)
        self.character = Character.objects.create(
            play=self.play, name="林晚", role=CharacterRole.PROTAGONIST,
            description="女主", appearance_prompt="")

    def _storyboard(self, shots):
        return patch("apps.creation.tasks._gateway", return_value=type(
            "GW", (), {"call": lambda *a, **kw: {
                "text": json.dumps({"shots": shots}, ensure_ascii=False),
                "usage": {}, "model": "m", "cost": 0}})())

    def test_binds_dialogue_character_and_records_script_version(self):
        record = TaskRecord.objects.create(
            play=self.play, task_type=TaskType.STORYBOARD,
            episode=self.episode, scene=self.scene)
        with self._storyboard([{
            "shot_number": 1, "shot_type": "MEDIUM",
            "visual_prompt": "办公室对峙", "dialogue": "你逃不了",
            "dialogue_character_key": "c1", "duration_estimate": 4,
        }]):
            result = generate_storyboard(record.pk)
        shot = Shot.objects.get(scene=self.scene, shot_number=1)
        self.assertEqual(shot.dialogue_character_id, self.character.pk)
        asset = Asset.objects.get(
            play=self.play, shot=shot, asset_type=AssetType.STORYBOARD,
            status=AssetStatus.READY)
        self.assertEqual(
            asset.generation_spec["source_script_version"],
            self.script_asset.version)
        self.assertTrue(AssetDependency.objects.filter(
            upstream=self.script_asset, downstream=asset).exists())
        self.assertEqual(result["unassigned_dialogue"], [])
        self.assertIn("storyboard_shot_count",
                      [w["code"] for w in result["warnings"]])

    def test_prompt_allocates_episode_shot_budget_across_scenes(self):
        Scene.objects.create(episode=self.episode, scene_number=2)
        Scene.objects.create(episode=self.episode, scene_number=3)
        record = TaskRecord.objects.create(
            play=self.play, task_type=TaskType.STORYBOARD,
            episode=self.episode, scene=self.scene)
        prompts = []

        class GW:
            def call(self, provider_type, config, **payload):
                prompts.append(payload.get("prompt", ""))
                return {
                    "text": json.dumps({"shots": [{
                        "shot_number": 1, "shot_type": "MEDIUM",
                        "visual_prompt": "办公室", "dialogue": "",
                        "duration_estimate": 4,
                    }]}, ensure_ascii=False),
                    "usage": {}, "model": "m", "cost": 0,
                }

        with patch("apps.creation.tasks._gateway", return_value=GW()):
            generate_storyboard(record.pk)
        # 3 场分 20 镜：前 2 场 7 镜，第 3 场 6 镜；不能按每场 15–25 生成。
        self.assertEqual(len(prompts), 1)
        self.assertIn("本集共 3 场", prompts[0])
        self.assertIn("约 7 个分镜", prompts[0])

    def test_unassigned_and_missing_dialogue_beats_are_reported(self):
        record = TaskRecord.objects.create(
            play=self.play, task_type=TaskType.STORYBOARD,
            episode=self.episode, scene=self.scene)
        with self._storyboard([{
            "shot_number": 1, "visual_prompt": "空镜", "dialogue": "",
            "duration_estimate": 4,
        }]):
            result = generate_storyboard(record.pk)
        shot = Shot.objects.get(scene=self.scene, shot_number=1)
        self.assertIsNone(shot.dialogue_character_id)
        codes = [w["code"] for w in result["warnings"]]
        self.assertIn("missing_dialogue_beats", codes)

    def test_duplicate_dialogue_beats_are_counted_by_occurrence(self):
        draft = self.script_asset.metadata["script_draft"]
        draft["scenes"][0]["beats"].append({
            "type": "dialogue", "character_key": "c1", "dialogue": "你逃不了"})
        Asset.objects.filter(pk=self.script_asset.pk).update(
            metadata={**self.script_asset.metadata, "script_draft": draft})
        record = TaskRecord.objects.create(
            play=self.play, task_type=TaskType.STORYBOARD,
            episode=self.episode, scene=self.scene)
        with self._storyboard([{
            "shot_number": 1, "visual_prompt": "办公室对峙",
            "dialogue": "你逃不了", "dialogue_character_key": "c1",
            "duration_estimate": 4,
        }]):
            result = generate_storyboard(record.pk)
        # 两个同句 beat 只落了一个镜头：必须报告剩余 1 条，而不是整句视为已覆盖。
        self.assertEqual(len(result["missing_dialogue_beats"]), 1)

    def test_unknown_character_key_leaves_dialogue_unassigned(self):
        record = TaskRecord.objects.create(
            play=self.play, task_type=TaskType.STORYBOARD,
            episode=self.episode, scene=self.scene)
        with self._storyboard([{
            "shot_number": 1, "visual_prompt": "办公室",
            "dialogue": "你逃不了", "dialogue_character_key": "ghost",
            "duration_estimate": 4,
        }]):
            result = generate_storyboard(record.pk)
        shot = Shot.objects.get(scene=self.scene, shot_number=1)
        self.assertIsNone(shot.dialogue_character_id)
        self.assertEqual(len(result["unassigned_dialogue"]), 1)
        self.assertIn("unassigned_dialogue",
                      [w["code"] for w in result["warnings"]])
