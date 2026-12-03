"""ScriptDraft 契约：校验、确定性导入解析、Scene 同步。

ScriptDraft 存于 `Asset(EPISODE_SCRIPT).metadata["script_draft"]`，不新增表。
本模块只依赖模型层，供任务、flow API 与测试共用。
"""
from __future__ import annotations

import re
import unicodedata

from django.db import transaction

from ..models import (
    Asset, AssetStatus, CharacterRole, Scene, TimeOfDay,
)

SCHEMA_VERSION = 1
MAX_SCRIPT_CHARS = 100_000

VALID_ROLES = {str(c) for c in CharacterRole.values}
VALID_GENDERS = {"MALE", "FEMALE", "UNKNOWN"}
VALID_TIMES = {str(t) for t in TimeOfDay.values}

_CN_DIGITS = {
    "零": 0, "〇": 0, "一": 1, "二": 2, "两": 2, "三": 3, "四": 4,
    "五": 5, "六": 6, "七": 7, "八": 8, "九": 9,
}
_SCENE_HEADING = re.compile(
    r"^\s*(?:第\s*([0-9一二三四五六七八九十百零〇两]+)\s*[场幕]"
    r"|(?:场景|scene)\s*([0-9]+)|([0-9]+)\s*[.、])\s*(.*)$",
    re.IGNORECASE,
)
_DIALOGUE_LINE = re.compile(r"^\s*([^\s：:0-9][^：:\n]{0,19})[：:]\s*(.*)$")
# 中文剧本常见的前置元信息；这些行不是角色台词，不能生成“地点/时间”等假角色。
_METADATA_LINE = re.compile(
    r"^\s*(地点|场景地点|场景|时间|时段|人物|角色|备注|标题)\s*[：:]\s*(.*)$")
_LOCATION_KEYS = {"地点", "场景地点", "场景"}
_TIME_KEYS = {"时间", "时段"}
_TIME_PREFIXES = (
    ("NIGHT", ("夜晚", "深夜", "夜间", "夜")),
    ("DUSK", ("黄昏", "傍晚")),
    ("DAWN", ("黎明", "清晨", "早晨", "凌晨")),
    ("DAY", ("白天", "中午", "上午", "下午", "日")),
)


class ScriptDraftError(ValueError):
    """ScriptDraft 结构非法；errors 供 API 字段级返回。"""

    def __init__(self, message: str, errors: dict | None = None):
        self.errors = errors or {}
        super().__init__(message)


class SceneRemovalConflict(ScriptDraftError):
    """新 draft 删除了已有下游（Shot/Asset）的 Scene。"""

    def __init__(self, scene_numbers):
        self.scene_numbers = sorted(int(n) for n in scene_numbers)
        super().__init__(
            f"删除场景需要确认：{self.scene_numbers}",
            {"scene_numbers": self.scene_numbers},
        )


def normalize_character_name(name) -> str:
    """角色名归一：NFKC（全半角/兼容字符）+ trim + casefold。"""
    return unicodedata.normalize("NFKC", str(name or "")).strip().casefold()


def normalize_role(value) -> str:
    role = str(value or "").strip().upper()
    return role if role in VALID_ROLES else CharacterRole.SUPPORTING


def normalize_gender_hint(value) -> str:
    gender = str(value or "").strip().upper()
    return gender if gender in VALID_GENDERS else "UNKNOWN"


def normalize_time_of_day(value) -> str:
    tod = str(value or "").strip().upper()
    return tod if tod in VALID_TIMES else TimeOfDay.DAY


def _cn_number(raw: str) -> int:
    raw = str(raw or "").strip()
    if raw.isdigit():
        return int(raw)
    if "百" in raw:
        left, _, right = raw.partition("百")
        hundreds = _CN_DIGITS.get(left, 1) if left else 1
        tens = _cn_number(right) if right else 0
        return hundreds * 100 + tens
    if "十" in raw:
        left, _, right = raw.partition("十")
        tens = _CN_DIGITS.get(left, 1) if left else 1
        ones = _CN_DIGITS.get(right, 0) if right else 0
        return tens * 10 + ones
    return _CN_DIGITS.get(raw, 0)


def _parse_scene_heading(line: str):
    match = _SCENE_HEADING.match(line)
    if not match:
        return None
    raw_number = match.group(1) or match.group(2) or match.group(3)
    number = _cn_number(raw_number)
    if number <= 0:
        return None
    rest = (match.group(4) or "").strip()
    return number, rest


def _split_time_location(rest: str):
    text = (rest or "").strip()
    time_of_day = TimeOfDay.DAY
    matched = False
    # 常见“夜 办公室”前缀格式；时段词后必须有边界，避免把“夜店”“日式公寓”
    # 这类地点名的首字误吞成时段。
    for code, prefixes in _TIME_PREFIXES:
        for prefix in sorted(prefixes, key=len, reverse=True):
            if not text.startswith(prefix):
                continue
            remainder = text[len(prefix):]
            if remainder and not (remainder[0].isspace() or remainder[0] in "，,、/（(:："):
                continue
            time_of_day = code
            text = remainder.strip()
            matched = True
            break
        if matched:
            break
    text = re.sub(r"^(内景|外景|INT\.?|EXT\.?)\s*", "", text, flags=re.IGNORECASE).strip()
    # 更常见的“办公室 夜”尾缀格式；长词优先，避免“深夜”只吃掉“夜”。
    if not matched:
        for code, prefixes in _TIME_PREFIXES:
            for prefix in sorted(prefixes, key=len, reverse=True):
                match = re.search(rf"(?:^|\s){re.escape(prefix)}\s*$", text)
                if match:
                    time_of_day = code
                    text = text[:match.start()].strip()
                    matched = True
                    break
            if matched:
                break
    return time_of_day, text


def _new_character(name: str, index: int) -> dict:
    return {
        "key": f"c{index}",
        "name": name,
        "role": CharacterRole.SUPPORTING,
        "description": "",
        "appearance_prompt": "",
        "gender_hint": "UNKNOWN",
    }


def parse_script_text(text) -> dict:
    """把用户文本确定性解析为 ScriptDraft；不调用 LLM。"""
    if not isinstance(text, str) or not text.strip():
        raise ScriptDraftError("剧本不能为空", {"text": "剧本不能为空"})
    if len(text) > MAX_SCRIPT_CHARS:
        raise ScriptDraftError(
            f"剧本超过 {MAX_SCRIPT_CHARS} 字符上限",
            {"text": f"最多 {MAX_SCRIPT_CHARS} 字符"},
        )

    raw_text = text.replace("\r\n", "\n").replace("\r", "\n").strip()
    scenes: list[dict] = []
    characters: list[dict] = []
    character_by_name: dict[str, dict] = {}
    current: dict | None = None
    current_implicit = False

    def ensure_scene(number: int | None = None) -> dict:
        nonlocal current, current_implicit
        if current is None:
            current = {
                "scene_number": number or 1,
                "location": "",
                "time_of_day": TimeOfDay.DAY,
                "description": "",
                "mood": "",
                "beats": [],
            }
            scenes.append(current)
            current_implicit = True
        return current

    def ensure_character(name: str) -> dict:
        normalized = normalize_character_name(name)
        found = character_by_name.get(normalized)
        if found is not None:
            return found
        character = _new_character(name.strip(), len(characters) + 1)
        characters.append(character)
        character_by_name[normalized] = character
        return character

    for raw_line in raw_text.split("\n"):
        line = raw_line.strip()
        if not line:
            continue
        heading = _parse_scene_heading(line)
        if heading is not None:
            number, rest = heading
            time_of_day, location = _split_time_location(rest)
            # 首个场景标题常跟在剧名/集数等前言行之后；此前若已生成隐式场景 1，
            # 标题只补全该场景元信息，避免与“第1场”撞号（前言行保留为动作）
            if (current_implicit and current is scenes[0]
                    and number == current["scene_number"]):
                current["location"] = location
                current["time_of_day"] = time_of_day
                current_implicit = False
                continue
            current = {
                "scene_number": number,
                "location": location,
                "time_of_day": time_of_day,
                "description": "",
                "mood": "",
                "beats": [],
            }
            scenes.append(current)
            current_implicit = False
            continue

        metadata = _METADATA_LINE.match(line)
        if metadata:
            key, value = metadata.group(1), metadata.group(2).strip()
            if key in _LOCATION_KEYS:
                scene = ensure_scene()
                time_of_day, location = _split_time_location(value)
                if location:
                    scene["location"] = location
                if time_of_day != TimeOfDay.DAY:
                    scene["time_of_day"] = time_of_day
            elif key in _TIME_KEYS:
                scene = ensure_scene()
                time_of_day, rest = _split_time_location(value)
                if time_of_day != TimeOfDay.DAY:
                    scene["time_of_day"] = time_of_day
                if rest and not scene["location"]:
                    scene["location"] = rest
            # 人物/角色/备注/标题属于元信息：不当作对白，也不生成“地点/时间”等假角色。
            continue

        dialogue = _DIALOGUE_LINE.match(line)
        if dialogue and dialogue.group(2).strip():
            name = dialogue.group(1).strip()
            content = dialogue.group(2).strip()
            character = ensure_character(name)
            scene = ensure_scene()
            scene["beats"].append({
                "type": "dialogue",
                "character_key": character["key"],
                "dialogue": content,
            })
            continue

        scene = ensure_scene()
        scene["beats"].append({"type": "action", "action": line})

    if not scenes:
        scenes.append({
            "scene_number": 1,
            "location": "",
            "time_of_day": TimeOfDay.DAY,
            "description": "",
            "mood": "",
            "beats": [{"type": "action", "action": raw_text}],
        })

    for scene in scenes:
        if not scene["beats"]:
            # 空场景补一个占位 action，满足 beats 非空；不猜测对白。
            scene["beats"].append({
                "type": "action",
                "action": scene.get("description") or "（场景无内容）",
            })

    return validate_script_draft({
        "schema_version": SCHEMA_VERSION,
        "source": "imported",
        "characters": characters,
        "scenes": scenes,
    }, require_characters=False, source="imported")


def validate_script_draft(draft, *, require_characters: bool = False,
                          source: str | None = None) -> dict:
    """校验并归一 ScriptDraft；返回只含契约字段的新 dict。"""
    if not isinstance(draft, dict):
        raise ScriptDraftError("ScriptDraft 必须是 JSON 对象", {"draft": "必须是对象"})

    schema_version = draft.get("schema_version", SCHEMA_VERSION)
    if schema_version != SCHEMA_VERSION:
        raise ScriptDraftError(
            f"不支持的 ScriptDraft schema_version: {schema_version}",
            {"schema_version": f"仅支持 {SCHEMA_VERSION}"},
        )

    draft_source = source or draft.get("source") or "generated"
    if draft_source not in ("generated", "imported"):
        draft_source = "generated"

    raw_characters = draft.get("characters")
    if raw_characters is None:
        raw_characters = []
    if not isinstance(raw_characters, list):
        raise ScriptDraftError("characters 必须是数组", {"characters": "必须是数组"})

    characters = []
    keys = set()
    for index, raw in enumerate(raw_characters, start=1):
        if not isinstance(raw, dict):
            raise ScriptDraftError(f"characters[{index}] 必须是对象")
        key = str(raw.get("key") or "").strip()
        name = str(raw.get("name") or "").strip()
        if not key:
            raise ScriptDraftError(f"characters[{index}].key 不能为空")
        if not name:
            raise ScriptDraftError(f"characters[{index}].name 不能为空")
        if key in keys:
            raise ScriptDraftError(f"character.key 重复：{key}")
        keys.add(key)
        characters.append({
            "key": key,
            "name": name,
            "role": normalize_role(raw.get("role")),
            "description": str(raw.get("description") or ""),
            "appearance_prompt": str(raw.get("appearance_prompt") or ""),
            "gender_hint": normalize_gender_hint(raw.get("gender_hint")),
        })

    if require_characters and not characters:
        raise ScriptDraftError("ScriptDraft 缺少 characters", {"characters": "不能为空"})

    raw_scenes = draft.get("scenes")
    if not isinstance(raw_scenes, list) or not raw_scenes:
        raise ScriptDraftError("scenes 不能为空", {"scenes": "至少一个场景"})

    scenes = []
    scene_numbers = set()
    for index, raw in enumerate(raw_scenes, start=1):
        if not isinstance(raw, dict):
            raise ScriptDraftError(f"scenes[{index}] 必须是对象")
        try:
            scene_number = int(raw.get("scene_number") or index)
        except (TypeError, ValueError):
            raise ScriptDraftError(f"scenes[{index}].scene_number 非法")
        if scene_number <= 0:
            raise ScriptDraftError(f"scenes[{index}].scene_number 必须为正数")
        if scene_number in scene_numbers:
            raise ScriptDraftError(f"scene_number 重复：{scene_number}")
        scene_numbers.add(scene_number)

        raw_beats = raw.get("beats")
        if not isinstance(raw_beats, list) or not raw_beats:
            raise ScriptDraftError(f"场景 {scene_number} 缺少 beats")
        beats = []
        for beat_index, beat in enumerate(raw_beats, start=1):
            if not isinstance(beat, dict):
                raise ScriptDraftError(
                    f"场景 {scene_number} beats[{beat_index}] 必须是对象")
            beat_type = str(beat.get("type") or "").strip().lower()
            if beat_type == "dialogue":
                dialogue = str(beat.get("dialogue") or "").strip()
                character_key = str(beat.get("character_key") or "").strip()
                if not dialogue:
                    raise ScriptDraftError(
                        f"场景 {scene_number} beats[{beat_index}] 对白为空")
                if not character_key:
                    raise ScriptDraftError(
                        f"场景 {scene_number} beats[{beat_index}] 缺少 character_key")
                if character_key not in keys:
                    raise ScriptDraftError(
                        f"场景 {scene_number} beats[{beat_index}] "
                        f"character_key 悬空：{character_key}")
                beats.append({
                    "type": "dialogue",
                    "character_key": character_key,
                    "dialogue": dialogue,
                })
            elif beat_type == "action":
                action = str(beat.get("action") or "").strip()
                if not action:
                    raise ScriptDraftError(
                        f"场景 {scene_number} beats[{beat_index}] action 为空")
                beats.append({"type": "action", "action": action})
            else:
                raise ScriptDraftError(
                    f"场景 {scene_number} beats[{beat_index}] 类型非法：{beat_type}")

        scenes.append({
            "scene_number": scene_number,
            "location": str(raw.get("location") or ""),
            "time_of_day": normalize_time_of_day(raw.get("time_of_day")),
            "description": str(raw.get("description") or ""),
            "mood": str(raw.get("mood") or ""),
            "beats": beats,
        })

    return {
        "schema_version": SCHEMA_VERSION,
        "source": draft_source,
        "characters": characters,
        "scenes": scenes,
    }


def script_draft_from_asset(asset) -> dict | None:
    """读 Asset.metadata.script_draft；旧资产只有 text 时构造只读最小 draft。"""
    if asset is None:
        return None
    metadata = asset.metadata or {}
    raw = metadata.get("script_draft")
    if raw is not None:
        try:
            return validate_script_draft(raw)
        except ScriptDraftError:
            return None
    text = str(metadata.get("text") or "").strip()
    if not text:
        return None
    return {
        "schema_version": SCHEMA_VERSION,
        "source": "imported",
        "characters": [],
        "scenes": [{
            "scene_number": 1,
            "location": "",
            "time_of_day": TimeOfDay.DAY,
            "description": "",
            "mood": "",
            "beats": [{"type": "action", "action": text}],
        }],
    }


def draft_to_text(draft: dict) -> str:
    """把 ScriptDraft 还原为可读全文（编辑保存用；导入保留原文不用此函数）。"""
    names = {c["key"]: c["name"] for c in draft.get("characters", [])}
    lines = []
    for scene in draft.get("scenes", []):
        heading = f"第{scene['scene_number']}场"
        if scene.get("location"):
            heading += f" {scene['location']}"
        lines.append(heading)
        for beat in scene.get("beats", []):
            if beat["type"] == "dialogue":
                lines.append(f"{names.get(beat['character_key'], beat['character_key'])}：{beat['dialogue']}")
            else:
                lines.append(beat["action"])
        lines.append("")
    return "\n".join(lines).strip()


def _scene_asset_qs(scene):
    from django.db.models import Q
    return Asset.objects.filter(Q(scene=scene) | Q(shot__scene=scene)).distinct()


@transaction.atomic
def sync_scenes(episode, draft: dict, *, confirm_remove: bool = False):
    """按 scene_number 同步 Scene；删除有下游的 Scene 需 confirm_remove。

    返回 (scenes, removed_scene_numbers)。冲突时抛 SceneRemovalConflict，
    任何 Scene 都未被修改（调用方事务回滚）。
    """
    existing = {s.scene_number: s for s in episode.scenes.all()}
    desired_numbers = {int(scene["scene_number"]) for scene in draft["scenes"]}
    extra = [s for number, s in existing.items() if number not in desired_numbers]
    conflicts = [
        s.scene_number for s in extra
        if s.shots.exists() or _scene_asset_qs(s).exists()
    ]
    if conflicts and not confirm_remove:
        raise SceneRemovalConflict(conflicts)

    synced = []
    for scene_data in draft["scenes"]:
        scene, _ = Scene.objects.update_or_create(
            episode=episode,
            scene_number=int(scene_data["scene_number"]),
            defaults={
                "location": scene_data.get("location", ""),
                "time_of_day": scene_data.get("time_of_day", TimeOfDay.DAY),
                "description": scene_data.get("description", ""),
                "mood": scene_data.get("mood", ""),
            },
        )
        synced.append(scene)

    removed = []
    for scene in extra:
        for asset in _scene_asset_qs(scene):
            if asset.status != AssetStatus.SUPERSEDED:
                asset.mark_superseded_recursive()
        number = scene.scene_number
        scene.delete()
        removed.append(number)

    return synced, sorted(removed)
