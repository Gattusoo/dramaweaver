"""创作者 MVP 五步流程服务：投影、就绪检查、幂等派发、剧本导入/编辑。

步骤：script → cast → storyboard → assets → compose。
不新增流程状态表：状态由 Asset / TaskRecord / Scene / Shot 投影。
"""
from __future__ import annotations

import logging
from collections import Counter
from decimal import Decimal

from django.db import transaction
from django.db.models import Q
from django.utils import timezone

from apps.ai_gateway.credentials import is_model_usable_for_user
from apps.billing.services.gate import InsufficientPoints, QuotaExceeded, preflight
from apps.billing.services.wallet import yuan_to_points

from ..assistant.cost_estimator import estimate_task_cost
from ..models import (
    Asset, AssetLibrary, AssetStatus, AssetType, Character, Episode,
    EpisodeStatus, Play, Shot, TaskRecord, TaskStatus, TaskType, VoiceProfile,
)
from . import dispatcher, state_machine
from .script_draft import (
    SCHEMA_VERSION, SceneRemovalConflict, ScriptDraftError, draft_to_text,
    normalize_character_name, parse_script_text, script_draft_from_asset,
    sync_scenes, validate_script_draft,
)

logger = logging.getLogger(__name__)

# TTS 开关与 auto_advance 同规则；定义在 dispatcher，供 flow/legacy/任务共用。
tts_enabled = dispatcher.tts_enabled

FLOW_STEPS = ("script", "cast", "storyboard", "assets", "compose")

REQUIRED_TASK_TYPES = {
    "script": (TaskType.OUTLINE, TaskType.EPISODE_SCRIPT),
    "cast": (),
    "storyboard": (TaskType.STORYBOARD,),
    "assets": (TaskType.IMAGE_GEN, TaskType.TTS_GEN, TaskType.SUBTITLE_GEN),
    "compose": (TaskType.VIDEO_COMPOSE,),
}
OPTIONAL_TASK_TYPES = {
    "cast": (TaskType.CHARACTER_REF,),
    "assets": (TaskType.BGM_SELECT,),
}

ACTIVE_STATUSES = (
    TaskStatus.PENDING, TaskStatus.RUNNING, TaskStatus.RETRYING,
    TaskStatus.WAITING_APPROVAL,
)
_SHOT_COUNT_MIN = 15
_SHOT_COUNT_MAX = 25

# 这些 blocker 属于“配置/前置未满足”，步骤 locked；invalid_draft 可由 run 修复，
# frozen/upstream_stale 只提示不改变投影。
# TTS 可选：no_tts_model/no_voice/unassigned_dialogue/missing_audio 只进 warnings，
# 不阻塞 assets/compose；开关见 tts_enabled()。
_LOCKING_CODES = {
    "no_llm_model", "no_image_model", "no_credential",
    "no_script", "no_characters", "no_shots",
    "missing_image", "missing_subtitle",
}


class FlowError(Exception):
    """flow 业务错误；视图映射 HTTP/业务码并保留稳定 reason。"""

    def __init__(self, message: str, *, reason: str, http_status: int = 400,
                 blockers=None, business_code=None, extra=None):
        self.reason = reason
        self.http_status = http_status
        self.blockers = blockers or []
        self.business_code = business_code
        self.extra = extra or {}
        super().__init__(message)


def _blocker(code, message, refs=None):
    data = {"code": code, "message": message}
    if refs:
        data["refs"] = refs
    return data


def _warning(code, message, refs=None):
    data = {"code": code, "message": message}
    if refs:
        data["refs"] = refs
    return data


def _has_pricing(model) -> bool:
    return bool(getattr(model, "cost_config", None))


class FlowContext:
    def __init__(self, play: Play, episode: Episode):
        self.play = play
        self.episode = episode
        self.script_asset = Asset.objects.filter(
            play=play, episode=episode, asset_type=AssetType.EPISODE_SCRIPT,
            status=AssetStatus.READY,
        ).order_by("-version").first()
        self.raw_draft_present = bool(
            self.script_asset and (self.script_asset.metadata or {}).get("script_draft"))
        self.draft = script_draft_from_asset(self.script_asset) if self.script_asset else None
        self.script_invalid = bool(
            self.script_asset and self.raw_draft_present and self.draft is None)
        self.scenes = list(episode.scenes.order_by("scene_number"))
        self.shots = list(Shot.objects.filter(scene__episode=episode).select_related(
            "scene", "dialogue_character").order_by("scene__scene_number", "shot_number"))
        self.config = getattr(play, "agent_config", None)
        self._tts_blockers_cache = None

    # ── 基础查询 ──────────────────────────────────────────────────────────

    def task_qs(self, step):
        qs = TaskRecord.objects.filter(play=self.play)
        if step == "script":
            return qs.filter(
                Q(task_type=TaskType.OUTLINE)
                | Q(task_type=TaskType.EPISODE_SCRIPT, episode=self.episode)
            )
        types = REQUIRED_TASK_TYPES.get(step, ()) + OPTIONAL_TASK_TYPES.get(step, ())
        qs = qs.filter(task_type__in=types)
        if step == "cast":
            return qs
        return qs.filter(episode=self.episode)

    def _target_key(self, step, task):
        if step == "script":
            return "outline" if task.task_type == TaskType.OUTLINE else f"episode:{self.episode.pk}"
        if step == "cast":
            return f"character:{(task.input_summary or {}).get('character')}"
        if step == "storyboard":
            return f"scene:{task.scene_id}"
        if step == "assets":
            if task.task_type in (TaskType.IMAGE_GEN, TaskType.TTS_GEN):
                return f"{task.task_type}:{task.shot_id}"
            if task.task_type == TaskType.SUBTITLE_GEN:
                return f"subtitle:{self.episode.pk}"
            return f"bgm:{self.episode.pk}"
        return f"episode:{self.episode.pk}"

    def required_task_types(self, step):
        """步骤完成所需的子任务类型；关闭 TTS 时 TTS 不再计入必需任务。"""
        types = REQUIRED_TASK_TYPES.get(step, ())
        if step == "assets" and not tts_enabled(self.play):
            return tuple(t for t in types if t != TaskType.TTS_GEN)
        return types

    def _latest_tasks(self, step, *, required_only=False):
        types = self.required_task_types(step)
        qs = self.task_qs(step)
        if required_only and types:
            qs = qs.filter(task_type__in=types)
        latest = {}
        for task in qs.order_by("-created_at", "-pk"):
            latest.setdefault(self._target_key(step, task), task)
        return latest

    def _active_required(self, step):
        types = self.required_task_types(step)
        if not types:
            return False
        return self.task_qs(step).filter(
            task_type__in=types, status__in=ACTIVE_STATUSES).exists()

    # ── 模型 / 凭证 ────────────────────────────────────────────────────────

    def model_blockers(self, field, code):
        model = getattr(self.config, field, None) if self.config else None
        if model is None:
            label = {
                "llm_model": "LLM", "image_model": "图像", "tts_model": "TTS",
                "video_model": "视频",
            }.get(field, field)
            return [_blocker(code, f"未配置{label}模型")]
        owner = self.play.created_by
        if owner is None:
            return [_blocker("no_credential", f"{field} 缺少属主凭证")]
        ok, reason = is_model_usable_for_user(owner, model)
        if not ok:
            return [_blocker("no_credential", reason, {"model": model.pk})]
        return []

    # ── 角色 / 声线 ────────────────────────────────────────────────────────

    def _play_characters(self):
        return list(self.play.characters.all())

    def _character_by_name(self):
        return {
            normalize_character_name(c.name): c
            for c in self._play_characters()
        }

    def _draft_characters(self):
        return (self.draft or {}).get("characters", [])

    def _dialogue_character_keys(self):
        keys = []
        for scene in (self.draft or {}).get("scenes", []):
            for beat in scene.get("beats", []):
                if beat.get("type") == "dialogue":
                    key = beat.get("character_key")
                    if key not in keys:
                        keys.append(key)
        return keys

    def _draft_char_by_key(self):
        return {c["key"]: c for c in self._draft_characters()}

    def missing_script_characters(self):
        """draft 角色 → 未落库的 Character 名称。"""
        by_name = self._character_by_name()
        missing = []
        for c in self._draft_characters():
            if normalize_character_name(c["name"]) not in by_name:
                missing.append(c["name"])
        return missing

    def dialogue_voice_missing(self):
        """有对白的 draft 角色缺少有效声线；返回 [{character,name}]。"""
        by_name = self._character_by_name()
        char_by_key = self._draft_char_by_key()
        missing = []
        for key in self._dialogue_character_keys():
            draft_char = char_by_key.get(key)
            if draft_char is None:
                continue
            character = by_name.get(normalize_character_name(draft_char["name"]))
            if character is None:
                missing.append({"character": None, "name": draft_char["name"]})
                continue
            profile = character.voice_profile
            if profile is None or not profile.voice_id:
                missing.append({"character": character.pk, "name": character.name})
        return missing

    def tts_blockers(self):
        """TTS 模型/凭证问题；TTS 可选，只作告警与派发门槛。"""
        if self._tts_blockers_cache is None:
            self._tts_blockers_cache = self.model_blockers("tts_model", "no_tts_model")
        return self._tts_blockers_cache

    def tts_usable(self):
        return tts_enabled(self.play) and not self.tts_blockers()

    def voiced_shot_requires_audio(self, shot):
        """该镜头的对白是否应产生配音：有对白角色且声线 voice_id 非空。"""
        character = shot.dialogue_character
        profile = character.voice_profile if character is not None else None
        return bool(profile is not None and (profile.voice_id or "").strip())

    def dialogue_shots_without_voice(self):
        """有对白、已绑定角色但角色没有有效声线的镜头（不派 TTS，仅告警）。"""
        return [
            shot for shot in self.shots
            if shot.dialogue.strip()
            and shot.dialogue_character_id is not None
            and not self.voiced_shot_requires_audio(shot)
        ]

    def shots_missing_voiced_audio(self):
        """启用且可用 TTS 时，应配音但尚无 READY AUDIO 的对白镜头。"""
        if not self.tts_usable():
            return []
        return [
            shot for shot in self.shots_missing_audio()
            if self.voiced_shot_requires_audio(shot)
        ]

    def tts_task_expected(self, task):
        """失败的 TTS 任务是否仍属于“当前应配音”的范围。"""
        if not self.tts_usable():
            return False
        shot = task.shot
        return shot is not None and self.voiced_shot_requires_audio(shot)

    def cast_done(self):
        if not self.draft or self.script_asset is None:
            return False
        draft_chars = self._draft_characters()
        play_chars = self._play_characters()
        if not draft_chars and not play_chars:
            return False
        if self.missing_script_characters():
            return False
        # 声线只影响 TTS 是否派发，不再是 cast 完成条件（TTS 可选）。
        return True

    def cast_ref_retry_character_ids(self):
        """有外貌、无 READY 定妆图、且最近一次 CHARACTER_REF 失败的角色。"""
        retry_ids = []
        for character in self._play_characters():
            if not (character.appearance_prompt or "").strip():
                continue
            has_ready = Asset.objects.filter(
                play=self.play, character=character,
                asset_type=AssetType.CHARACTER_REF,
                status=AssetStatus.READY,
            ).exists()
            if has_ready:
                continue
            latest = TaskRecord.objects.filter(
                play=self.play, task_type=TaskType.CHARACTER_REF,
                input_summary__character=character.pk,
            ).order_by("-created_at", "-id").first()
            if latest is not None and latest.status == TaskStatus.FAILED:
                retry_ids.append(character.pk)
        return retry_ids

    def cast_stale(self):
        if not self.draft:
            return False
        by_name = self._character_by_name()
        for c in self._draft_characters():
            character = by_name.get(normalize_character_name(c["name"]))
            if character is None:
                return True
            if (character.role != c["role"]
                    or character.description != c.get("description", "")
                    or character.appearance_prompt != (
                        c.get("appearance_prompt") or c.get("description", ""))):
                return True
        # 定妆图是可选产物，但失败后必须能从 flow 重试；否则 UI 的“可重试”是空话。
        return bool(self.cast_ref_retry_character_ids())

    # ── 分镜 ──────────────────────────────────────────────────────────────

    def _latest_storyboard_asset(self, shot):
        return Asset.objects.filter(
            play=self.play, shot=shot, asset_type=AssetType.STORYBOARD,
            status=AssetStatus.READY,
        ).order_by("-version").first()

    def storyboard_done(self):
        if not self.cast_done() or not self.scenes:
            return False
        return all(scene.shots.exists() for scene in self.scenes)

    def storyboard_stale_scene_ids(self):
        """已完成分镜中需要重跑的场景：脚本版本落后，或分镜资产已因上游失效。"""
        if not self.script_asset or not self.storyboard_done():
            return set()
        stale = set()
        for shot in self.shots:
            asset = self._latest_storyboard_asset(shot)
            if asset is None:
                # 曾有分镜资产但已被上游版本级联 SUPERSEDED：需重跑；
                # 从未有过分镜资产（历史数据无依赖）保守视为不 stale。
                if Asset.objects.filter(
                        play=self.play, shot=shot,
                        asset_type=AssetType.STORYBOARD,
                        status=AssetStatus.SUPERSEDED).exists():
                    stale.add(shot.scene_id)
                continue
            version = (asset.generation_spec or {}).get("source_script_version")
            if (version is not None
                    and int(version) < self.script_asset.version):
                stale.add(shot.scene_id)
        return stale

    def storyboard_stale(self):
        return bool(self.storyboard_stale_scene_ids())

    def unassigned_dialogue(self):
        return [
            {"shot": shot.pk, "scene": shot.scene_id,
             "shot_number": shot.shot_number, "dialogue": shot.dialogue}
            for shot in self.shots
            if shot.dialogue.strip() and shot.dialogue_character_id is None
        ]

    def missing_dialogue_beats(self):
        if not self.draft:
            return []
        # 同一句台词可能出现在不同场景；必须按场景分别计数，不能用全剧 set 判断，
        # 否则 A 场的重复台词会掩盖 B 场同句对白的缺失。
        dialogues_by_scene: dict[int, Counter] = {}
        for shot in self.shots:
            if not shot.dialogue.strip():
                continue
            scene_number = shot.scene.scene_number if shot.scene else None
            dialogues_by_scene.setdefault(scene_number, Counter())[
                shot.dialogue.strip()] += 1
        missing = []
        for scene in self.draft.get("scenes", []):
            counts = Counter(dialogues_by_scene.get(scene.get("scene_number"), {}))
            for beat in scene.get("beats", []):
                if beat.get("type") != "dialogue":
                    continue
                dialogue = beat.get("dialogue", "").strip()
                if counts[dialogue] > 0:
                    counts[dialogue] -= 1
                    continue
                missing.append({
                    "scene_number": scene.get("scene_number"),
                    "character_key": beat.get("character_key"),
                    "dialogue": beat.get("dialogue"),
                })
        return missing

    # ── 素材 / 成片 ────────────────────────────────────────────────────────

    def shots_missing_image(self):
        return [
            shot for shot in self.shots
            if not Asset.objects.filter(
                play=self.play, shot=shot, asset_type=AssetType.IMAGE,
                status=AssetStatus.READY).exists()
        ]

    def shots_missing_audio(self):
        return [
            shot for shot in self.shots
            if shot.dialogue.strip() and not Asset.objects.filter(
                play=self.play, shot=shot, asset_type=AssetType.AUDIO,
                status=AssetStatus.READY).exists()
        ]

    def subtitle_ready(self):
        from apps.distribution.models import SubtitleStatus, SubtitleTrack
        return SubtitleTrack.objects.filter(
            episode=self.episode, language="zh-CN", status=SubtitleStatus.READY,
        ).exists()

    def assets_done(self):
        if not self.storyboard_done() or not self.shots:
            return False
        if self.shots_missing_image():
            return False
        # 只有“应配音”的镜头（启用 TTS + 有有效声线）才等音频；
        # 无声线/未绑定角色/关闭 TTS 都不阻塞素材完成。
        if self.shots_missing_voiced_audio():
            return False
        return self.subtitle_ready()

    def video_asset(self):
        return Asset.objects.filter(
            play=self.play, episode=self.episode, asset_type=AssetType.VIDEO,
            status=AssetStatus.READY,
        ).order_by("-version").first()

    def compose_done(self):
        return self.video_asset() is not None and self.assets_done()

    def _asset_upstream_stale(self, asset):
        if asset is None:
            return False
        refs = (asset.generation_spec or {}).get("upstream") or []
        if not refs:
            # 无依赖记录的历史资产保守视为不 stale，直到重跑一次建立依赖
            return False
        ref_by_uuid = {str(r.get("uuid")): r for r in refs if r.get("uuid")}
        for ref in refs:
            uuid = str(ref.get("uuid") or "")
            if not uuid:
                continue
            current = Asset.objects.filter(play=self.play, uuid=uuid).first()
            if current is None:
                return True
            if current.status != AssetStatus.READY:
                return True
            if (ref.get("fingerprint") or "") != (current.input_fingerprint or ""):
                return True
        return False

    def assets_stale(self):
        if self.storyboard_stale():
            return True
        for shot in self.shots:
            for asset_type in (AssetType.IMAGE, AssetType.AUDIO):
                if asset_type == AssetType.AUDIO and not (
                        self.tts_usable()
                        and self.voiced_shot_requires_audio(shot)):
                    continue
                asset = Asset.objects.filter(
                    play=self.play, shot=shot, asset_type=asset_type,
                    status=AssetStatus.READY,
                ).order_by("-version").first()
                if asset is not None and self._asset_upstream_stale(asset):
                    return True
        return False

    def compose_stale(self):
        if self.assets_stale():
            return True
        video = self.video_asset()
        if video is None:
            return False
        sources = {
            int(asset_id) for asset_id in ((video.metadata or {}).get("source_assets") or [])
            if str(asset_id).isdigit()
        }
        if not sources:
            return False
        for asset_id in sources:
            asset = Asset.objects.filter(pk=asset_id).first()
            if asset is None or asset.status != AssetStatus.READY:
                return True
        current = set()
        for shot in self.shots:
            for asset_type in (AssetType.IMAGE, AssetType.AUDIO):
                # TTS 关闭/不适用时合成不消费 AUDIO：历史配音不得使成片永久 stale
                if asset_type == AssetType.AUDIO and not (
                        self.tts_usable()
                        and self.voiced_shot_requires_audio(shot)):
                    continue
                asset = Asset.objects.filter(
                    play=self.play, shot=shot, asset_type=asset_type,
                    status=AssetStatus.READY,
                ).order_by("-version").first()
                if asset is not None:
                    current.add(asset.pk)
        return bool(current - sources)

    # ── 任务状态投影 ──────────────────────────────────────────────────────

    def _satisfied(self, step, key):
        if step == "script":
            if key == "outline":
                return bool(Asset.objects.filter(
                    play=self.play, asset_type=AssetType.OUTLINE,
                    status=AssetStatus.READY).exists())
            if not (self.script_asset and self.draft):
                return False
            latest = TaskRecord.objects.filter(
                play=self.play, episode=self.episode,
                task_type=TaskType.EPISODE_SCRIPT,
            ).order_by("-created_at").first()
            # 失败若发生在当前剧本版本之后（如重跑时 scene_removal_conflict），
            # 需要视为仍缺失，允许 run 携带 confirm_remove 重试；旧失败不误报。
            if (latest is not None and latest.status == TaskStatus.FAILED
                    and latest.created_at > self.script_asset.created_at):
                return False
            return True
        if step == "storyboard":
            try:
                scene_id = int(key.split(":", 1)[1])
            except (TypeError, ValueError):
                return False
            shot_qs = Shot.objects.filter(scene_id=scene_id)
            if not shot_qs.exists():
                return False
            latest = TaskRecord.objects.filter(
                play=self.play, scene_id=scene_id,
                task_type=TaskType.STORYBOARD,
            ).order_by("-created_at").first()
            if latest is not None and latest.status == TaskStatus.FAILED:
                latest_asset = Asset.objects.filter(
                    play=self.play, shot__in=shot_qs,
                    asset_type=AssetType.STORYBOARD,
                    status=AssetStatus.READY,
                ).order_by("-created_at").first()
                if latest_asset is None or latest.created_at > latest_asset.created_at:
                    return False
            return True
        if step == "assets":
            kind, _, raw_id = key.partition(":")
            try:
                target_id = int(raw_id)
            except (TypeError, ValueError):
                return False
            if kind == "subtitle":
                return self.subtitle_ready()
            asset_type = AssetType.IMAGE if kind == str(TaskType.IMAGE_GEN) else AssetType.AUDIO
            shot = Shot.objects.filter(pk=target_id, scene__episode=self.episode).first()
            if shot is None:
                return False
            if asset_type == AssetType.AUDIO and not shot.dialogue.strip():
                return True
            asset = Asset.objects.filter(
                play=self.play, shot=shot, asset_type=asset_type,
                status=AssetStatus.READY).order_by("-created_at").first()
            if asset is None:
                return False
            latest = TaskRecord.objects.filter(
                play=self.play, shot=shot,
                task_type=(TaskType.IMAGE_GEN if asset_type == AssetType.IMAGE
                           else TaskType.TTS_GEN),
            ).order_by("-created_at").first()
            if latest is not None and latest.status == TaskStatus.FAILED:
                return latest.created_at <= asset.created_at
            return True
        if step == "compose":
            return self.video_asset() is not None
        return False

    def failed_tasks(self, step):
        if not self.required_task_types(step):
            # cast 的 CHARACTER_REF 是可选任务：失败只进 warnings，不影响步骤状态
            return []
        latest = self._latest_tasks(step, required_only=True)
        failed = []
        for key, task in latest.items():
            if task.status != TaskStatus.FAILED or self._satisfied(step, key):
                continue
            # TTS 关闭/声线被清空/模型不可用时，历史失败不再算步骤失败
            if (step == "assets" and task.task_type == TaskType.TTS_GEN
                    and not self.tts_task_expected(task)):
                continue
            failed.append(task)
        return failed

    def status(self, step, done, hard_blockers):
        if self._active_required(step):
            return "running"
        if self.failed_tasks(step):
            return "failed"
        if done:
            return "done"
        if any(b["code"] in _LOCKING_CODES for b in hard_blockers):
            return "locked"
        return "ready"

    # ── 估算 ──────────────────────────────────────────────────────────────

    def _cost_pair(self, task_type, **ctx):
        try:
            estimate = estimate_task_cost(self.play, task_type, **ctx)
        except Exception:  # noqa: BLE001 — 估算失败不阻断流程
            return None, None
        model_field = {
            TaskType.IMAGE_GEN: "image_model",
            TaskType.TTS_GEN: "tts_model",
            TaskType.VIDEO_COMPOSE: "video_model",
        }.get(task_type)
        model = getattr(self.config, model_field, None) if (self.config and model_field) else None
        if not _has_pricing(model):
            return None, None
        value = Decimal(estimate["estimated_cost"])
        return value, value

    def estimate(self, step):
        base = {
            "image_calls": 0, "tts_seconds": 0, "llm_calls": 0,
            "cost_min": None, "cost_max": None, "currency": "CNY",
            "confidence": "low",
        }
        if step == "script":
            base["llm_calls"] = 2 if not Asset.objects.filter(
                play=self.play, asset_type=AssetType.OUTLINE,
                status=AssetStatus.READY).exists() else 1
            return base
        if step == "cast":
            missing = self.missing_script_characters()
            base["image_calls"] = len(missing)
            if missing:
                low, high = self._cost_pair(TaskType.IMAGE_GEN, shot_count=len(missing))
                base.update(cost_min=low, cost_max=high,
                            confidence="medium" if low is not None else "low")
            return base
        if step == "storyboard":
            base["llm_calls"] = len(self.scenes) or 1
            return base
        if step == "assets":
            base["image_calls"] = len(self.shots)
            if tts_enabled(self.play) and not self.tts_blockers():
                base["tts_seconds"] = round(sum(
                    max(0.5, len(shot.dialogue.strip()) / 4.0)
                    for shot in self.shots
                    if shot.dialogue.strip()
                    and self.voiced_shot_requires_audio(shot)), 2)
            low = high = Decimal("0")
            has_price = True
            image_low, image_high = self._cost_pair(
                TaskType.IMAGE_GEN, shot_count=max(1, len(self.shots)))
            if image_low is None:
                has_price = False
            else:
                low, high = image_low, image_high
            if base["tts_seconds"]:
                tts_low, tts_high = self._cost_pair(
                    TaskType.TTS_GEN, duration_s=max(0.5, base["tts_seconds"]))
                if tts_low is None:
                    has_price = False
                else:
                    low, high = low + tts_low, high + tts_high
            base.update(
                cost_min=low if has_price else None,
                cost_max=high if has_price else None,
                confidence="medium" if has_price else "low",
            )
            return base
        if step == "compose":
            duration = sum(int(shot.duration_estimate or 0) for shot in self.shots) or 60
            low, high = self._cost_pair(TaskType.VIDEO_COMPOSE, duration_s=duration)
            base.update(cost_min=low, cost_max=high,
                        confidence="medium" if low is not None else "low")
            return base
        return base

    # ── 五步投影 ──────────────────────────────────────────────────────────

    def _script_blockers(self):
        blockers = []
        if not (self.script_asset and self.draft):
            blockers.extend(self.model_blockers("llm_model", "no_llm_model"))
        if self.script_invalid:
            blockers.append(_blocker("invalid_draft", "ScriptDraft 结构非法，请重新生成剧本"))
        return blockers

    def _cast_blockers(self):
        blockers = []
        if not (self.script_asset and self.draft):
            blockers.append(_blocker("no_script", "当前集尚无可用剧本"))
            return blockers
        play_chars = self._play_characters()
        if not self._draft_characters() and not play_chars:
            blockers.append(_blocker("no_characters", "剧本未解析出角色，请手动补角色"))
            return blockers
        missing = self.missing_script_characters()
        if missing:
            blockers.append(_blocker("no_characters", "剧本角色尚未落库", {"names": missing}))
        return blockers

    def _storyboard_blockers(self):
        blockers = []
        if not (self.script_asset and self.draft):
            blockers.append(_blocker("no_script", "当前集尚无可用剧本"))
        elif not self.cast_done():
            blockers.append(_blocker("no_characters", "角色步骤尚未完成"))
        if not self.scenes:
            blockers.append(_blocker("no_shots", "当前集尚无场景"))
        blockers.extend(self.model_blockers("llm_model", "no_llm_model"))
        return blockers

    def _assets_blockers(self):
        blockers = []
        if not self.storyboard_done():
            blockers.append(_blocker("no_shots", "分镜尚未完成"))
        blockers.extend(self.model_blockers("image_model", "no_image_model"))
        # TTS 可选：缺声线/缺 TTS 模型/未绑定角色的对白都只进 warnings。
        return blockers

    def _compose_blockers(self):
        blockers = []
        missing_image = [shot.pk for shot in self.shots_missing_image()]
        if missing_image:
            blockers.append(_blocker("missing_image", "缺少分镜图片", {"shots": missing_image}))
        # 配音可选：缺音频只告警，合成输出静音视频；图片与字幕仍是硬门禁。
        if not self.subtitle_ready():
            blockers.append(_blocker(
                "missing_subtitle", "缺少 zh-CN 字幕轨", {"episode": self.episode.pk}))
        if not self.shots:
            blockers.append(_blocker("no_shots", "当前集尚无镜头"))
        return blockers

    def _frozen(self):
        if self.play.frozen_reason:
            return [_blocker("frozen", f"短剧已被平台管理员冻结：{self.play.frozen_reason}")]
        return []

    def _warnings(self, step):
        warnings = []
        image_model = getattr(self.config, "image_model", None) if self.config else None
        if step == "cast":
            # 只看“仍然失败且无 READY 定妆图”的角色；历史失败但后来成功的不再告警。
            if self.cast_ref_retry_character_ids():
                warnings.append(_warning("reference_not_supported", "角色定妆图生成失败，可重试而不阻塞流程"))
            elif image_model is None or self.model_blockers(
                    "image_model", "no_image_model"):
                warnings.append(_warning(
                    "reference_not_supported", "图像模型不可用，角色定妆图不可用"))
            if tts_enabled(self.play) and self.cast_done():
                voices = self.dialogue_voice_missing()
                if voices:
                    warnings.append(_warning(
                        "no_voice", "部分对白角色未分配声线，将跳过这些角色的配音",
                        voices))
        elif step == "storyboard":
            unassigned = self.unassigned_dialogue()
            if unassigned:
                warnings.append(_warning(
                    "unassigned_dialogue", "有对白镜头未匹配角色",
                    {"shots": [u["shot"] for u in unassigned]}))
            missing = self.missing_dialogue_beats()
            if missing:
                warnings.append(_warning(
                    "missing_dialogue_beats", "部分剧本对白未落入分镜", missing))
            # 15–25 是单集约束，不是每场约束；只在全部分镜完成后判断总量。
            if (self.storyboard_done()
                    and not _SHOT_COUNT_MIN <= len(self.shots) <= _SHOT_COUNT_MAX):
                warnings.append(_warning(
                    "shot_count_warning",
                    f"本集有 {len(self.shots)} 个镜头，建议 "
                    f"{_SHOT_COUNT_MIN}–{_SHOT_COUNT_MAX}",
                    {"episode": self.episode.pk}))
        elif step == "assets":
            if tts_enabled(self.play):
                voices = self.dialogue_voice_missing()
                silent_shots = self.dialogue_shots_without_voice()
                if voices or silent_shots:
                    refs = {"characters": voices}
                    if silent_shots:
                        refs["shots"] = [shot.pk for shot in silent_shots]
                    warnings.append(_warning(
                        "no_voice", "部分对白角色未分配声线，将跳过这些角色的配音",
                        refs))
                unassigned = self.unassigned_dialogue()
                if unassigned:
                    warnings.append(_warning(
                        "unassigned_dialogue",
                        "有对白镜头未绑定角色，将跳过这些镜头的配音",
                        {"shots": [u["shot"] for u in unassigned]}))
                if self.tts_blockers():
                    warnings.append(_warning(
                        "no_tts_model", "TTS 模型或凭证不可用，将跳过配音",
                        {"reasons": [b["code"] for b in self.tts_blockers()]}))
                failed_tts = [
                    task for task in self.failed_tasks("assets")
                    if task.task_type == TaskType.TTS_GEN
                ]
                if failed_tts:
                    warnings.append(_warning(
                        "tts_failed",
                        "部分配音任务失败，可重试或关闭 TTS 后静音合成",
                        {"tasks": [task.pk for task in failed_tts]}))
            if not self._bgm_available() or self._bgm_failed():
                warnings.append(_warning("no_bgm", "BGM 不可用或生成失败，将跳过"))
        elif step == "compose":
            missing_audio = self.shots_missing_audio()
            if missing_audio:
                warnings.append(_warning(
                    "missing_audio", "部分对白镜头无配音，将静音合成",
                    {"shots": [shot.pk for shot in missing_audio]}))
            if not self._bgm_available() or self._bgm_failed():
                warnings.append(_warning("no_bgm", "BGM 不可用或生成失败，将跳过"))
        for shot in self.shots:
            if shot.duration_estimate and not 3 <= shot.duration_estimate <= 6:
                warnings.append(_warning(
                    "duration_warning",
                    f"镜头 {shot.shot_number} 时长 {shot.duration_estimate}s，建议 3–6s",
                    {"shot": shot.pk}))
                break
        return warnings

    def _bgm_available(self):
        return (Asset.objects.filter(
            play=self.play, episode=self.episode, asset_type=AssetType.BGM,
            status=AssetStatus.READY).exists()
            or AssetLibrary.objects.filter(
                asset_type=AssetType.BGM, is_public=True).exists())

    def _bgm_failed(self):
        latest = TaskRecord.objects.filter(
            play=self.play, episode=self.episode,
            task_type=TaskType.BGM_SELECT,
        ).order_by("-created_at").first()
        return latest is not None and latest.status == TaskStatus.FAILED

    def _artifacts(self, step):
        if step == "script":
            if self.script_asset is None:
                return {
                    "script_asset": None, "scene_count": 0,
                    "character_count": len(self._play_characters()),
                    "shot_count": len(self.shots),
                }
            metadata = self.script_asset.metadata or {}
            draft = self.draft or {}
            return {
                "script_asset": self.script_asset.pk,
                "version": self.script_asset.version,
                "text_length": len(metadata.get("text") or ""),
                "scene_count": len(draft.get("scenes", [])),
                "character_count": len(draft.get("characters", [])),
                "shot_count": len(self.shots),
                "source": draft.get("source"),
                "updated_at": self.script_asset.created_at,
            }
        if step == "cast":
            return {"characters": [
                {
                    "id": c.pk, "name": c.name, "role": c.role,
                    "voice_profile": c.voice_profile_id,
                    "voice_name": c.voice_profile.name if c.voice_profile_id else None,
                    "reference_image": c.reference_image_id,
                }
                for c in self._play_characters()
            ]}
        if step == "storyboard":
            return {"scenes": [
                {
                    "id": scene.pk, "scene_number": scene.scene_number,
                    "shot_count": scene.shots.count(),
                }
                for scene in self.scenes
            ], "shot_count": len(self.shots)}
        if step == "assets":
            return {
                "image_count": sum(1 for shot in self.shots if Asset.objects.filter(
                    play=self.play, shot=shot, asset_type=AssetType.IMAGE,
                    status=AssetStatus.READY).exists()),
                "audio_count": sum(1 for shot in self.shots if Asset.objects.filter(
                    play=self.play, shot=shot, asset_type=AssetType.AUDIO,
                    status=AssetStatus.READY).exists()),
                "subtitle_ready": self.subtitle_ready(),
                "bgm_ready": Asset.objects.filter(
                    play=self.play, episode=self.episode, asset_type=AssetType.BGM,
                    status=AssetStatus.READY).exists(),
                "missing_image": [s.pk for s in self.shots_missing_image()],
                "missing_audio": [s.pk for s in self.shots_missing_audio()],
            }
        if step == "compose":
            video = self.video_asset()
            return {
                "video_asset_id": video.pk if video else None,
                "video_url": video.artifact_url if video else "",
                "version": video.version if video else None,
            }
        return {}

    def step(self, name):
        if name == "script":
            done = bool(self.script_asset and self.draft)
            stale = False
            blockers = self._script_blockers()
            status = self.status(name, done, blockers)
            next_action = self._next_action(name, status, stale)
            return self._step_payload(name, status, stale, done, blockers, next_action)
        if name == "cast":
            done = self.cast_done()
            stale = self.cast_stale() if done else False
            blockers = self._cast_blockers()
            status = self.status(name, done, blockers)
            next_action = self._next_action(name, status, stale)
            return self._step_payload(name, status, stale, done, blockers, next_action)
        if name == "storyboard":
            done = self.storyboard_done()
            stale = self.storyboard_stale() if done else False
            blockers = self._storyboard_blockers()
            status = self.status(name, done, blockers)
            next_action = self._next_action(name, status, stale)
            return self._step_payload(name, status, stale, done, blockers, next_action)
        if name == "assets":
            done = self.assets_done()
            stale = self.assets_stale() if done else False
            blockers = self._assets_blockers()
            status = self.status(name, done, blockers)
            next_action = self._next_action(name, status, stale)
            return self._step_payload(name, status, stale, done, blockers, next_action)
        if name == "compose":
            done = self.compose_done()
            stale = self.compose_stale() if done else False
            blockers = self._compose_blockers()
            status = self.status(name, done, blockers)
            next_action = self._next_action(name, status, stale)
            return self._step_payload(name, status, stale, done, blockers, next_action)
        raise FlowError("未知步骤", reason="step_unknown", http_status=400)

    def _next_action(self, step, status, stale):
        if status == "running":
            return "wait"
        if status == "failed":
            return "retry"
        if status == "locked":
            return "resolve_blockers"
        if status == "done":
            return "rerun" if stale else "none"
        if step == "script":
            outline_ready = Asset.objects.filter(
                play=self.play, asset_type=AssetType.OUTLINE,
                status=AssetStatus.READY).exists()
            return "generate_script" if outline_ready else "generate_outline"
        return {
            "cast": "cast_characters",
            "storyboard": "generate_storyboard",
            "assets": "generate_assets",
            "compose": "compose",
        }[step]

    def _step_payload(self, name, status, stale, done, blockers, next_action):
        blockers = self._frozen() + blockers
        if stale:
            blockers.append(_blocker("upstream_stale", "上游已更新，当前产物可能过期"))
        warnings = self._warnings(name)
        return {
            "id": name,
            "step": name,
            "status": status,
            "stale": stale,
            "ready": status in ("ready", "done", "failed"),
            "blockers": blockers,
            "warnings": warnings,
            "next_action": next_action,
            "artifacts": self._artifacts(name),
            "estimate": self._estimate_payload(name),
        }

    def _estimate_payload(self, step):
        raw = self.estimate(step)
        has_cost = raw["cost_min"] is not None
        return {
            "image_calls": raw["image_calls"],
            "tts_seconds": raw["tts_seconds"],
            "llm_calls": raw["llm_calls"],
            "cost_min": str(raw["cost_min"]) if has_cost else None,
            "cost_max": str(raw["cost_max"]) if has_cost else None,
            "currency": raw["currency"],
            "confidence": raw["confidence"] if has_cost else "none",
        }

    def payload(self):
        return {
            "play": self.play.pk,
            "episode": self.episode.pk,
            "episode_detail": {
                "id": self.episode.pk,
                "episode_number": self.episode.episode_number,
                "status": self.episode.status,
            },
            "auto_advance": dispatcher.auto_advance_enabled(self.play),
            "tts_enabled": tts_enabled(self.play),
            "steps": [self.step(name) for name in FLOW_STEPS],
        }


# ─── 选集 ──────────────────────────────────────────────────────────────────

def resolve_episode(play, episode_id=None):
    if episode_id not in (None, ""):
        try:
            episode_id = int(episode_id)
        except (TypeError, ValueError):
            raise FlowError("episode 参数非法", reason="no_episode")
        episode = Episode.objects.filter(pk=episode_id, play=play).first()
        if episode is None:
            raise FlowError("分集不存在或不属于该短剧", reason="no_episode")
        return episode
    episode = play.episodes.order_by("episode_number").first()
    if episode is None:
        raise FlowError("短剧没有分集", reason="no_episode")
    return episode


def build_flow(play, episode):
    return FlowContext(play, episode).payload()


# ─── 派发辅助 ──────────────────────────────────────────────────────────────

def _record_payload(record):
    if record is None:
        return None
    target = {}
    if record.shot_id:
        target["shot"] = record.shot_id
    if record.scene_id:
        target["scene"] = record.scene_id
    if record.episode_id:
        target["episode"] = record.episode_id
    return {
        "task_id": record.pk,
        "task_type": record.task_type,
        "status": record.status,
        "target": target,
    }


def _retry_of(play, step, task_type, *, episode=None, scene=None, shot=None,
              character=None):
    qs = TaskRecord.objects.filter(play=play, task_type=task_type)
    if episode is not None:
        qs = qs.filter(episode=episode)
    if scene is not None:
        qs = qs.filter(scene=scene)
    if shot is not None:
        qs = qs.filter(shot=shot)
    latest = qs.order_by("-created_at").first()
    return latest.pk if latest is not None and latest.status == TaskStatus.FAILED else None


def _preflight_flow(play, step, estimate, *, daily_seconds=None):
    """同步计费预检（不创建 TaskRecord）：402/4001、402/4029、409/4090。"""
    if play.created_by_id is None:
        return
    points = 0
    cost = estimate.get("cost_max")
    if cost is not None:
        try:
            points = yuan_to_points(cost)
        except Exception:  # noqa: BLE001
            points = 0
    slot_kind = "render" if step == "compose" else "ai"
    try:
        preflight(
            play.created_by, points, slot_kind=slot_kind,
            daily_seconds=daily_seconds,
            daily_exhausted_only=(daily_seconds is None),
        )
    except InsufficientPoints as exc:
        raise FlowError(
            f"积分余额不足，请充值后重试：{exc}", reason="insufficient_points",
            http_status=402, business_code=4001,
            extra={"needed": exc.needed, "balance": exc.balance},
        )
    except QuotaExceeded as exc:
        if getattr(exc, "kind", "") == "daily_render":
            raise FlowError(
                f"今日渲染时长额度已用完：{exc}", reason="daily_render_exhausted",
                http_status=402, business_code=4029,
            )
        raise FlowError(
            f"并发任务已达上限，请稍后重试：{exc}", reason="quota_exceeded",
            http_status=409,
        )


def _assert_not_frozen(play):
    if play.frozen_reason:
        raise FlowError(
            f"短剧已被平台管理员冻结：{play.frozen_reason}", reason="play_frozen",
            http_status=403, business_code=4003,
        )


# ─── 角色 cast ─────────────────────────────────────────────────────────────

def _assign_default_voice(character, gender_hint):
    if gender_hint not in ("MALE", "FEMALE"):
        return
    profile = VoiceProfile.objects.filter(
        gender=gender_hint, voice_id__gt="").order_by("id").first()
    if profile is not None:
        character.voice_profile = profile
        character.save(update_fields=["voice_profile", "updated_at"])


def _run_cast(play, episode, ctx, force=False):
    draft_chars = ctx._draft_characters()
    retry_ref_ids = set(ctx.cast_ref_retry_character_ids())
    changed_ref_ids: set[int] = set()
    with transaction.atomic():
        play = Play.objects.select_for_update().get(pk=play.pk)
        existing = {normalize_character_name(c.name): c for c in play.characters.all()}
        created = []
        for item in draft_chars:
            normalized = normalize_character_name(item["name"])
            character = existing.get(normalized)
            appearance = item.get("appearance_prompt") or item.get("description", "")
            if character is None:
                character = Character.objects.create(
                    play=play, name=item["name"], role=item["role"],
                    description=item.get("description", ""),
                    appearance_prompt=appearance,
                )
                existing[normalized] = character
                created.append(character)
                changed_ref_ids.add(character.pk)
            else:
                before = (
                    character.role, character.description,
                    character.appearance_prompt,
                )
                character.role = item["role"]
                character.description = item.get("description", "")
                character.appearance_prompt = appearance
                character.save(update_fields=[
                    "role", "description", "appearance_prompt", "updated_at"])
                if before != (
                        character.role, character.description,
                        character.appearance_prompt):
                    changed_ref_ids.add(character.pk)
            if character.voice_profile_id is None:
                _assign_default_voice(character, item.get("gender_hint"))

    ctx = FlowContext(play, episode)
    blockers = ctx._cast_blockers()
    if blockers:
        raise FlowError(
            "角色步骤仍有阻塞项", reason="flow_blocked",
            blockers=blockers,
        )
    # 定妆图是可选产物：无图像模型/凭证时不派发付费任务（只告警）。
    # force 重跑时只补“新角色/字段变化/上次失败”的目标，避免把所有 READY 定妆图重刷一遍。
    records = []
    if not ctx.model_blockers("image_model", "no_image_model"):
        target_ids = None
        if force:
            target_ids = sorted(changed_ref_ids | retry_ref_ids)
        records = dispatcher.dispatch_character_ref(
            play, force=force, defer_send=True, character_ids=target_ids)
    return {
        "dispatched": records,
        "created_character_ids": [c.pk for c in created],
    }


# ─── 剧本导入 / 编辑 ──────────────────────────────────────────────────────

def _save_script_asset(play, episode, draft, text, *, source):
    scenes, removed = sync_scenes(
        episode, draft, confirm_remove=bool(
            (draft.get("_confirm_remove") if isinstance(draft, dict) else False)))
    scene_ids = [scene.pk for scene in scenes]
    asset = Asset(
        play=play, episode=episode, asset_type=AssetType.EPISODE_SCRIPT,
        status=AssetStatus.READY,
        metadata={
            "text": text,
            "script_draft": {k: v for k, v in draft.items() if not k.startswith("_")},
            "scenes": scene_ids,
            "removed_scene_numbers": removed,
        },
    )
    # 下游派发必须在事务提交后，避免 worker 读到未提交的 Scene/Asset
    asset._skip_pipeline_dispatch = True
    asset.save()
    return asset, scene_ids, removed


def import_script(play, episode, text, *, confirm_remove=False):
    try:
        draft = parse_script_text(text)
    except ScriptDraftError as exc:
        raise FlowError(str(exc), reason="invalid_script", blockers=[_blocker(
            "invalid_script", str(exc))])
    draft["_confirm_remove"] = bool(confirm_remove)
    try:
        with transaction.atomic():
            # 与 run_step 的 Play 行锁串行化：避免“导入”与“生成/保存”并发写同一集
            play = Play.objects.select_for_update().get(pk=play.pk)
            _assert_not_frozen(play)
            if TaskRecord.objects.filter(
                play=play, episode=episode,
                task_type=TaskType.EPISODE_SCRIPT, status__in=ACTIVE_STATUSES,
            ).exists():
                raise FlowError("当前集剧本任务正在运行", reason="active_task",
                                http_status=409)
            asset, scene_ids, removed = _save_script_asset(
                play, episode, draft, text, source="imported")
            transaction.on_commit(
                lambda asset_id=asset.pk: _dispatch_after_script_saved(asset_id))
    except SceneRemovalConflict as exc:
        raise FlowError(
            str(exc), reason="scene_removal_conflict", http_status=409,
            blockers=[_blocker("scene_removal_conflict", str(exc),
                               {"scenes": exc.scene_numbers})])
    return {
        "script_asset": asset.pk,
        "asset_id": asset.pk,
        "version": asset.version,
        "scenes": scene_ids,
        "scene_ids": scene_ids,
        "removed_scene_numbers": removed,
        "draft": asset.metadata["script_draft"],
        "script_draft": asset.metadata["script_draft"],
    }


def _dispatch_after_script_saved(asset_id):
    asset = Asset.objects.filter(pk=asset_id).first()
    if asset is None:
        return
    # 已 SUPERSEDED（保存后立刻又保存了新版本）则不重复触发下游
    if asset.status != AssetStatus.READY:
        return
    from .dispatcher import handle_asset_ready
    try:
        handle_asset_ready(asset)
    except Exception:  # noqa: BLE001
        logger.exception("剧本保存后触发下游失败 asset=%s", asset_id)


def save_script_draft(play, episode, draft, *, expected_version,
                      confirm_remove=False):
    if expected_version in (None, ""):
        raise FlowError("expected_version 必填", reason="invalid_draft",
                        http_status=400)
    try:
        expected_version = int(expected_version)
    except (TypeError, ValueError):
        raise FlowError("expected_version 非法", reason="invalid_draft",
                        http_status=400)
    try:
        with transaction.atomic():
            # Play 行锁 + 当前剧本行锁：并发保存只有一个能通过版本校验
            play = Play.objects.select_for_update().get(pk=play.pk)
            _assert_not_frozen(play)
            if TaskRecord.objects.filter(
                play=play, episode=episode,
                task_type=TaskType.EPISODE_SCRIPT, status__in=ACTIVE_STATUSES,
            ).exists():
                raise FlowError("当前集剧本任务正在运行", reason="active_task",
                                http_status=409)
            current = Asset.objects.select_for_update().filter(
                play=play, episode=episode, asset_type=AssetType.EPISODE_SCRIPT,
                status=AssetStatus.READY,
            ).order_by("-version").first()
            if current is None:
                raise FlowError("当前集尚无剧本", reason="no_script")
            if current.version != expected_version:
                raise FlowError(
                    f"剧本版本已变化（当前 {current.version}）",
                    reason="version_conflict", http_status=409)
            source = (current.metadata or {}).get("script_draft", {}).get(
                "source", "imported")
            try:
                normalized = validate_script_draft(
                    draft, require_characters=False, source=source)
            except ScriptDraftError as exc:
                raise FlowError(str(exc), reason="invalid_script",
                                blockers=[_blocker("invalid_script", str(exc))])
            normalized["_confirm_remove"] = bool(confirm_remove)
            text = draft_to_text(normalized)
            asset, scene_ids, removed = _save_script_asset(
                play, episode, normalized, text, source=source)
            transaction.on_commit(
                lambda asset_id=asset.pk: _dispatch_after_script_saved(asset_id))
    except SceneRemovalConflict as exc:
        raise FlowError(
            str(exc), reason="scene_removal_conflict", http_status=409,
            blockers=[_blocker("scene_removal_conflict", str(exc),
                               {"scenes": exc.scene_numbers})])
    return {
        "script_asset": asset.pk,
        "asset_id": asset.pk,
        "version": asset.version,
        "scenes": scene_ids,
        "scene_ids": scene_ids,
        "removed_scene_numbers": removed,
        "draft": asset.metadata["script_draft"],
        "script_draft": asset.metadata["script_draft"],
    }


def get_script_draft(play, episode):
    ctx = FlowContext(play, episode)
    if ctx.script_asset is None:
        raise FlowError("当前集尚无剧本", reason="no_script", http_status=404)
    return {
        "script_asset": ctx.script_asset.pk,
        "asset_id": ctx.script_asset.pk,
        "version": ctx.script_asset.version,
        "text": (ctx.script_asset.metadata or {}).get("text", ""),
        "draft": ctx.draft,
        "script_draft": ctx.draft,
        "invalid": ctx.script_invalid,
    }


# ─── 运行 ─────────────────────────────────────────────────────────────────

def _noop(play, episode, step, message="没有需要派发的任务"):
    flow = build_flow(play, episode)
    step_payload = next((s for s in flow["steps"] if s["id"] == step), {})
    return {
        "step": step,
        "status": step_payload.get("status"),
        "noop": True,
        "message": message,
        "blockers": step_payload.get("blockers", []),
        "warnings": step_payload.get("warnings", []),
        "flow": flow,
    }


def _dispatch_script_targets(play, episode, ctx, force, confirm_remove):
    records = []
    failed = ctx.failed_tasks("script")
    if any(task.task_type == TaskType.OUTLINE for task in failed):
        retry = _retry_of(play, "script", TaskType.OUTLINE)
        summary = {"retry_of": retry} if retry else {}
        records.append(dispatcher.dispatch_task(
            TaskType.OUTLINE, play=play, input_summary=summary, defer_send=True))
        return records
    script_done = bool(ctx.script_asset and ctx.draft)
    if script_done and not failed:
        return records
    if not script_done:
        outline_ready = Asset.objects.filter(
            play=play, asset_type=AssetType.OUTLINE, status=AssetStatus.READY).exists()
        if not outline_ready and ctx.script_asset is None:
            retry = _retry_of(play, "script", TaskType.OUTLINE)
            summary = {"retry_of": retry} if retry else {}
            records.append(dispatcher.dispatch_task(
                TaskType.OUTLINE, play=play, input_summary=summary, defer_send=True))
            return records
    state_machine.advance_episode_to(episode, EpisodeStatus.SCRIPTING)
    retry = _retry_of(play, "script", TaskType.EPISODE_SCRIPT, episode=episode)
    summary = {
        "episode_number": episode.episode_number,
        "confirm_remove": bool(confirm_remove),
        "force": bool(force),
    }
    if retry:
        summary["retry_of"] = retry
    records.append(dispatcher.dispatch_task(
        TaskType.EPISODE_SCRIPT, play=play, episode=episode,
        input_summary=summary, defer_send=True))
    return records


def _dispatch_storyboard_targets(play, episode, ctx, force):
    records = []
    targets = [scene for scene in ctx.scenes if not scene.shots.exists()]
    failed_scene_ids = {
        task.scene_id for task in ctx.failed_tasks("storyboard") if task.scene_id
    }
    if failed_scene_ids:
        targets = list({s.pk: s for s in targets + [
            scene for scene in ctx.scenes if scene.pk in failed_scene_ids]}.values())
    if force:
        stale_scene_ids = ctx.storyboard_stale_scene_ids()
        targets = list({s.pk: s for s in targets + [
            scene for scene in ctx.scenes if scene.pk in stale_scene_ids]}.values())
    for scene in targets:
        retry = _retry_of(
            play, "storyboard", TaskType.STORYBOARD, episode=episode, scene=scene)
        summary = {"scene_number": scene.scene_number, "force": bool(force)}
        if retry:
            summary["retry_of"] = retry
        records.append(dispatcher.dispatch_task(
            TaskType.STORYBOARD, play=play, episode=episode, scene=scene,
            input_summary=summary, defer_send=True))
    return records


def _dispatch_asset_targets(play, episode, ctx, force):
    records = []
    image_shots = ctx.shots_missing_image()
    # TTS 可选：只为“启用 TTS + 角色已绑定有效声线”的缺失音频镜头派发。
    audio_shots = ctx.shots_missing_voiced_audio()
    subtitle_target = not ctx.subtitle_ready()
    failed = ctx.failed_tasks("assets")
    failed_image_ids = {
        task.shot_id for task in failed if task.task_type == TaskType.IMAGE_GEN}
    failed_audio_ids = {
        task.shot_id for task in failed if task.task_type == TaskType.TTS_GEN}
    failed_subtitle = any(
        task.task_type == TaskType.SUBTITLE_GEN for task in failed)
    if failed_image_ids or failed_audio_ids:
        by_id = {shot.pk: shot for shot in ctx.shots}
        image_shots = list({
            s.pk: s for s in image_shots + [
                by_id[sid] for sid in failed_image_ids if sid in by_id]
        }.values())
        if ctx.tts_usable() and failed_audio_ids:
            audio_shots = list({
                s.pk: s for s in audio_shots + [
                    by_id[sid] for sid in failed_audio_ids
                    if sid in by_id
                    and ctx.voiced_shot_requires_audio(by_id[sid])]
            }.values())
    if failed_subtitle:
        subtitle_target = True
    if force:
        stale_shots = []
        for shot in ctx.shots:
            for asset_type in (AssetType.IMAGE, AssetType.AUDIO):
                if asset_type == AssetType.AUDIO and not (
                        ctx.tts_usable()
                        and ctx.voiced_shot_requires_audio(shot)):
                    continue
                asset = Asset.objects.filter(
                    play=play, shot=shot, asset_type=asset_type,
                    status=AssetStatus.READY).order_by("-version").first()
                if asset is not None and ctx._asset_upstream_stale(asset):
                    stale_shots.append(shot)
                    break
        if stale_shots:
            image_shots = list({s.pk: s for s in image_shots + stale_shots}.values())
            if ctx.tts_usable():
                audio_extra = [
                    s for s in stale_shots
                    if s.dialogue.strip() and ctx.voiced_shot_requires_audio(s)]
                audio_shots = list({
                    s.pk: s for s in audio_shots + audio_extra}.values())
            subtitle_target = True
    for shot in image_shots:
        retry = _retry_of(
            play, "assets", TaskType.IMAGE_GEN, episode=episode, shot=shot)
        summary = {"force": bool(force)}
        if retry:
            summary["retry_of"] = retry
        records.append(dispatcher.dispatch_task(
            TaskType.IMAGE_GEN, play=play, episode=episode, scene=shot.scene,
            shot=shot, input_summary=summary, defer_send=True))
    for shot in audio_shots:
        retry = _retry_of(
            play, "assets", TaskType.TTS_GEN, episode=episode, shot=shot)
        # creator flow 的 TTS 必须绑定声线；legacy/自动推进任务不带此标记，
        # 继续使用适配器默认音色，避免破坏历史项目。
        summary = {"force": bool(force), "require_voice": True}
        if retry:
            summary["retry_of"] = retry
        records.append(dispatcher.dispatch_task(
            TaskType.TTS_GEN, play=play, episode=episode, scene=shot.scene,
            shot=shot, input_summary=summary, defer_send=True))
    # 字幕要等“应配音”的音频齐全，才能用真实时长；无声线/关闭 TTS 时立即派发。
    if subtitle_target and not ctx.shots_missing_voiced_audio():
        retry = _retry_of(
            play, "assets", TaskType.SUBTITLE_GEN, episode=episode)
        record = dispatcher.dispatch_subtitle_gen(
            episode, force=force, retry_of=retry)
        if record is not None:
            records.append(record)
    # BGM 可选：有库才派，无库只告警
    if (not Asset.objects.filter(
            play=play, episode=episode, asset_type=AssetType.BGM,
            status=AssetStatus.READY).exists()
            and not TaskRecord.objects.filter(
                play=play, episode=episode, task_type=TaskType.BGM_SELECT,
                status__in=ACTIVE_STATUSES).exists()
            and AssetLibrary.objects.filter(
                asset_type=AssetType.BGM, is_public=True).exists()):
        retry = _retry_of(play, "assets", TaskType.BGM_SELECT, episode=episode)
        summary = {"force": bool(force)}
        if retry:
            summary["retry_of"] = retry
        records.append(dispatcher.dispatch_task(
            TaskType.BGM_SELECT, play=play, episode=episode,
            input_summary=summary, defer_send=True))
    return records


def run_step(play, episode, step, *, force=False, confirm_remove=False):
    if step not in FLOW_STEPS:
        raise FlowError("未知步骤", reason="step_unknown")
    _assert_not_frozen(play)
    pending_error = None
    result = None
    with transaction.atomic():
        play = Play.objects.select_for_update().get(pk=play.pk)
        ctx = FlowContext(play, episode)
        info = ctx.step(step)
        status = info["status"]
        if status == "running":
            raise FlowError(
                "当前步骤已有任务在运行", reason="active_task", http_status=409)
        if step == "compose":
            blockers = [b for b in info["blockers"] if b["code"] in (
                "missing_image", "missing_subtitle", "no_shots")]
            if blockers:
                raise FlowError(
                    "合成所需素材不完整", reason="compose_incomplete",
                    blockers=blockers)
        if status == "locked" and step != "cast":
            raise FlowError(
                "步骤前置条件未满足", reason="flow_blocked",
                blockers=info["blockers"])
        if status == "done" and not (force and info["stale"]):
            return _noop(play, episode, step, "步骤已完成")
        if status == "ready" and force:
            return _noop(play, episode, step, "force 仅对 failed/stale 步骤生效")
        estimate = ctx.estimate(step)
        daily_seconds = None
        if step == "compose":
            daily_seconds = sum(
                int(shot.duration_estimate or 0) for shot in ctx.shots) or None
        _preflight_flow(play, step, estimate, daily_seconds=daily_seconds)

        if step == "script":
            records = _dispatch_script_targets(
                play, episode, ctx, force, confirm_remove)
        elif step == "cast":
            try:
                result = _run_cast(play, episode, ctx, force=force)
            except FlowError as exc:
                # cast 先落角色/声线再报告剩余阻塞；提交后再返回 400，避免回滚已建角色
                pending_error = exc
                result = {"dispatched": [], "created_character_ids": []}
            records = result["dispatched"]
        elif step == "storyboard":
            records = _dispatch_storyboard_targets(play, episode, ctx, force)
        elif step == "assets":
            records = _dispatch_asset_targets(play, episode, ctx, force)
        else:
            retry = _retry_of(
                play, "compose", TaskType.VIDEO_COMPOSE, episode=episode)
            record = dispatcher.dispatch_video_compose_once(
                episode, force=force, retry_of=retry)
            records = [record] if record is not None else []
    if pending_error is not None:
        raise pending_error
    if not records:
        payload = _noop(play, episode, step)
        if result and result.get("created_character_ids"):
            payload["created_character_ids"] = result["created_character_ids"]
        return payload
    flow = build_flow(play, episode)
    step_payload = next((s for s in flow["steps"] if s["id"] == step), {})
    payload = {
        "step": step,
        "status": step_payload.get("status"),
        "noop": False,
        "dispatched": [_record_payload(r) for r in records],
        "reused": [],
        "blockers": step_payload.get("blockers", []),
        "warnings": step_payload.get("warnings", []),
        "flow": flow,
    }
    if result and result.get("created_character_ids"):
        payload["created_character_ids"] = result["created_character_ids"]
    return payload
