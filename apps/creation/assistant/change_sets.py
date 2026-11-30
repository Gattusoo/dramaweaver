"""助手原子变更集：创建、聚合预览、原子应用、回滚与反向变更集。

设计要点（openspec change: backend-assistant-change-set）：
- 提案仍是唯一写入单元；变更集只聚合审批、应用顺序与回滚。
- 创建：单事务；任一操作失败零残留。
- 应用：预检后在单事务内按「结构 → 字段/文本 → GENERATION」执行。
- 回滚：点击时按目标当前状态判断能否原地撤销；不能则给 blockers + inverse 出口。
"""
from decimal import Decimal

from django.db import transaction
from django.utils import timezone

from ..models import (
    Asset, AssetStatus, AssetType, Character, Play, Scene, Shot, StoryAsset,
)
from ..permissions import can_write_play
from . import proposal_ops, tools
from .models import (
    AssistantChangeSet, AssistantProposal, ChangeSetStatus, ProposalKind, ProposalStatus,
)
from .proposals import (
    APPLICABLE_STATUSES, CHARACTER_FIELDS, SCENE_FIELDS, SHOT_FIELDS, K, _NO_REDO,
    ProposalError, apply_proposal, current_change_set, discard_proposal, latest_text_asset,
    scene_ids, shot_ids, snapshot, stale_reason,
)

MAX_CHANGE_SET_OPS = 20
MIN_CHANGE_SET_OPS = 2


class ChangeSetError(Exception):
    status_code = 409
    code = "conflict"

    def __init__(self, message, *, problems=None, blockers=None, inverse_available=False, code=None):
        super().__init__(message)
        self.problems = problems
        self.blockers = blockers
        self.inverse_available = inverse_available
        if code:
            self.code = code

    def detail(self):
        data = {"detail": str(self), "code": self.code}
        if self.problems is not None:
            data["problems"] = self.problems
        if self.blockers is not None:
            data["blockers"] = self.blockers
        if self.inverse_available:
            data["inverse_available"] = True
        return data


class ChangeSetForbidden(ChangeSetError):
    status_code = 403
    code = "forbidden"


class ChangeSetNotFound(ChangeSetError):
    status_code = 404
    code = "not_found"


class ChangeSetInvalid(ChangeSetError):
    status_code = 400
    code = "invalid"


class ChangeSetConflict(ChangeSetError):
    status_code = 409
    code = "conflict"


# ── 创建 ────────────────────────────────────────────────────────────────────

def _normalize_operations(operations, allow_single=False):
    minimum = 1 if allow_single else MIN_CHANGE_SET_OPS
    if not isinstance(operations, list):
        raise ChangeSetInvalid("operations 必须是数组")
    if not minimum <= len(operations) <= MAX_CHANGE_SET_OPS:
        raise ChangeSetInvalid(f"变更集需要 {minimum}-{MAX_CHANGE_SET_OPS} 条操作")
    normalized = []
    for index, operation in enumerate(operations, start=1):
        if not isinstance(operation, dict):
            raise ChangeSetInvalid(f"第 {index} 条操作必须是对象")
        kind = str(operation.get("kind") or "").upper()
        if kind not in proposal_ops.KIND_TO_TOOL:
            raise ChangeSetInvalid(f"第 {index} 条操作类型不支持：{operation.get('kind')}")
        args = operation.get("args") or {}
        if not isinstance(args, dict):
            raise ChangeSetInvalid(f"第 {index} 条操作的 args 必须是对象")
        normalized.append((kind, args))
    # GENERATION 固定最后：先内容落库，再在同一事务内创建任务
    return ([item for item in normalized if item[0] != K.GENERATION]
            + [item for item in normalized if item[0] == K.GENERATION])


def _create_change_set(session, message, operations, summary, *, allow_single=False):
    operations = _normalize_operations(operations, allow_single=allow_single)
    if message is not None and message.session_id != session.pk:
        raise ChangeSetInvalid("来源消息不属于该会话")
    with transaction.atomic():
        change_set = AssistantChangeSet.objects.create(
            session=session, message=message, play=session.play, summary=summary or "")
        ctx = tools.ToolContext(session, message)
        with current_change_set(change_set):
            for index, (kind, args) in enumerate(operations, start=1):
                try:
                    proposal_ops.run_operation(ctx, kind, args)
                except tools.ToolError as exc:
                    raise ChangeSetInvalid(f"第 {index} 条操作无效：{exc}") from exc
        proposals = list(change_set.proposals.order_by("position"))
        if len(proposals) != len(operations):
            raise ChangeSetInvalid("变更集提案数与操作数不一致")
        try:
            proposal_ops.reject_conflicts(proposals)
        except tools.ToolError as exc:
            raise ChangeSetInvalid(str(exc), code="conflict") from exc
        _refresh_aggregates(change_set, proposals)
    return change_set


def create_change_set(session, message, operations, summary=""):
    """创建 2-20 条操作的原子变更集。任一操作失败则整个事务回滚。"""
    return _create_change_set(session, message, operations, summary)


# ── 聚合 ────────────────────────────────────────────────────────────────────

def _aggregate_costs(proposals):
    from .cost_estimator import ALERT_THRESHOLD
    from .preview import cost_estimate

    counts = {}
    grouped = {}
    total = Decimal("0")
    requires_confirm = False
    for proposal in proposals:
        estimate = cost_estimate(proposal)
        for asset_type, count in (estimate.get("assets") or {}).items():
            counts[asset_type] = counts.get(asset_type, 0) + int(count)
        try:
            total += Decimal(str(estimate.get("estimated_cost") or "0"))
        except Exception:  # noqa: BLE001 — 单个估算异常不影响整组
            pass
        requires_confirm = requires_confirm or bool(estimate.get("requires_confirm"))
        for row in estimate.get("breakdown") or []:
            asset_type = row.get("asset_type")
            entry = grouped.setdefault(asset_type, {
                "count": 0, "seconds": Decimal("0"), "subtotal": Decimal("0"),
                "unit_cost": row.get("unit_cost"), "per_second": "seconds" in row,
            })
            entry["count"] += int(row.get("count") or 0)
            entry["subtotal"] += Decimal(str(row.get("subtotal") or "0"))
            if "seconds" in row:
                entry["seconds"] += Decimal(str(row.get("seconds") or "0"))
    breakdown = []
    for asset_type in sorted(grouped):
        entry = grouped[asset_type]
        row = {"asset_type": asset_type, "count": entry["count"],
               "unit_cost": str(entry["unit_cost"] or "0"),
               "subtotal": str(entry["subtotal"].quantize(Decimal("0.0001")))}
        if entry["per_second"]:
            row["seconds"] = str(entry["seconds"])
        breakdown.append(row)
    total = total.quantize(Decimal("0.0001"))
    return {"assets": counts, "estimated_cost": str(total), "breakdown": breakdown,
            "requires_confirm": requires_confirm or total >= ALERT_THRESHOLD}


def _refresh_aggregates(change_set, proposals):
    change_set.impacted_asset_ids = sorted({
        asset_id for proposal in proposals for asset_id in (proposal.impacted_asset_ids or [])
    })
    change_set.cost_estimate = _aggregate_costs(proposals)
    change_set.save(update_fields=["impacted_asset_ids", "cost_estimate"])


def preview_change_set(change_set):
    from .preview import proposal_preview

    proposals = list(change_set.proposals.order_by("position"))
    rows = []
    problems = []
    counts = {}
    for proposal in proposals:
        row = proposal_preview(proposal.pk) or {}
        row["position"] = proposal.position
        row["change_set"] = change_set.pk
        rows.append(row)
        counts[proposal.kind] = counts.get(proposal.kind, 0) + 1
        if proposal.status != ProposalStatus.PENDING:
            problems.append({"proposal_id": proposal.pk, "kind": proposal.kind,
                             "reason": f"提案状态为 {proposal.status}"})
            continue
        reason = stale_reason(proposal, for_set=True)
        if reason:
            problems.append({"proposal_id": proposal.pk, "kind": proposal.kind, "reason": reason})
    return {
        "id": change_set.pk,
        "status": change_set.status,
        "summary": change_set.summary,
        "proposals": rows,
        "diff": {"counts": counts,
                 "ops": [{"proposal_id": p.pk, "position": p.position, "kind": p.kind,
                          "summary": p.summary} for p in proposals]},
        "impacted_asset_ids": change_set.impacted_asset_ids,
        "cost_estimate": _aggregate_costs(proposals) if proposals else change_set.cost_estimate,
        "problems": problems,
    }


# ── 应用 ────────────────────────────────────────────────────────────────────

def _apply_order(proposals):
    """结构 → 字段/文本 → GENERATION；同场景删除按镜头号倒序，避免编号顺延时互相干扰。"""
    rank = {
        K.SHOT_DELETE: 0,
        K.SHOT_CREATE: 1, K.SCENE_CREATE: 1, K.CHARACTER_CREATE: 1,
        K.OUTLINE: 2, K.EPISODE_SCRIPT: 2, K.SCENE: 2, K.SHOT: 2,
        K.CHARACTER_EDIT: 2, K.STORY_ASSET: 2,
        K.GENERATION: 3,
    }

    def key(proposal):
        if proposal.kind == K.SHOT_DELETE:
            return (0, -int((proposal.payload or {}).get("shot_number") or 0), proposal.position)
        return (rank.get(proposal.kind, 2), proposal.position, 0)

    return sorted(proposals, key=key)


def _lock_change_set(change_set_id):
    play_id = AssistantChangeSet.objects.filter(pk=change_set_id).values_list("play_id", flat=True).first()
    if play_id is None:
        raise ChangeSetNotFound("变更集不存在")
    play = Play.objects.select_for_update().get(pk=play_id)
    try:
        change_set = AssistantChangeSet.objects.select_for_update().select_related(
            "play", "session").get(pk=change_set_id)
    except AssistantChangeSet.DoesNotExist as exc:
        raise ChangeSetNotFound("变更集不存在") from exc
    return play, change_set


def _set_problems(proposals):
    problems = []
    for proposal in proposals:
        if proposal.status != ProposalStatus.PENDING:
            reason = f"提案状态为 {proposal.status}"
        else:
            reason = stale_reason(proposal, for_set=True)
        if reason:
            problems.append({"proposal_id": proposal.pk, "kind": proposal.kind,
                             "target": _target_label(proposal), "reason": reason})
    return problems


def apply_change_set(change_set_id, user, redo=False):
    """一次审批应用整组。预检失败提交 STALE 后抛 409；运行时异常整组回滚。"""
    problems = []
    change_set = None
    with transaction.atomic():
        play, change_set = _lock_change_set(change_set_id)
        if not can_write_play(user, play):
            raise ChangeSetForbidden("无权修改该短剧")
        if change_set.status != ChangeSetStatus.PENDING:
            raise ChangeSetConflict(f"变更集状态为 {change_set.status}，不能应用")
        proposals = list(change_set.proposals.select_for_update().select_related(
            "target_episode", "target_scene__episode", "target_shot__scene__episode",
        ).order_by("position"))
        if not proposals:
            raise ChangeSetInvalid("变更集没有提案")
        if redo:
            blocked = next((p for p in proposals if p.kind in _NO_REDO), None)
            if blocked is not None:
                raise ChangeSetInvalid(_NO_REDO[blocked.kind])
        non_preview = [p for p in proposals
                       if not (p.kind == K.GENERATION and (p.payload or {}).get("action") == "preview_episode")]
        if non_preview and play.status not in APPLICABLE_STATUSES:
            raise ChangeSetConflict(f"短剧当前状态为 {play.status}，需在审核暂停或完成状态下应用")

        problems = _set_problems(proposals)
        if problems:
            # 组已失效：其余仍 PENDING 的成员也一并过期，避免"组已死但成员看似可批"
            AssistantProposal.objects.filter(
                change_set=change_set, status=ProposalStatus.PENDING).update(status=ProposalStatus.STALE)
            change_set.status = ChangeSetStatus.STALE
            change_set.result = {**(change_set.result or {}), "problems": problems}
            change_set.save(update_fields=["status", "result"])
        else:
            applied_rows, pre_states = [], {}
            try:
                for proposal in _apply_order(proposals):
                    pre_states[proposal.pk] = capture_state(proposal)
                    applied_rows.append(
                        apply_proposal(proposal.pk, user, redo=redo, via_change_set=True))
            except ProposalError as exc:
                # 应用期业务错误（如预览任务冲突）：整组回滚并保持 PENDING
                raise ChangeSetConflict(f"应用失败，已整组回滚：{exc}") from exc
            # post 统一在整组应用完成后捕获：同目标的多条不相交字段编辑
            # 不会把彼此的中间状态误判为“应用后被修改”。
            for applied in applied_rows:
                post = capture_state(applied)
                AssistantProposal.objects.filter(pk=applied.pk).update(
                    applied_snapshot={"pre": pre_states[applied.pk], "post": post,
                                      "applied_at": timezone.now().isoformat()})
            change_set.status = ChangeSetStatus.APPLIED
            change_set.applied_by = user
            change_set.applied_at = timezone.now()
            change_set.result = {
                **(change_set.result or {}),
                "proposal_ids": [p.pk for p in proposals],
                "generation": [{"proposal_id": p.pk, "task_record_ids": (p.result or {}).get("task_record_ids", [])}
                               for p in applied_rows if p.kind == K.GENERATION],
            }
            change_set.save(update_fields=["status", "applied_by", "applied_at", "result"])
    if problems:
        raise ChangeSetConflict("变更集已过期，未应用任何修改", problems=problems)
    return change_set


def discard_change_set(change_set_id, user):
    with transaction.atomic():
        play, change_set = _lock_change_set(change_set_id)
        if not can_write_play(user, play):
            raise ChangeSetForbidden("无权修改该短剧")
        if change_set.status != ChangeSetStatus.PENDING:
            raise ChangeSetConflict(f"变更集状态为 {change_set.status}，不能丢弃")
        try:
            for proposal in change_set.proposals.filter(status=ProposalStatus.PENDING).order_by("position"):
                discard_proposal(proposal.pk, user, via_change_set=True)
        except ProposalError as exc:
            raise ChangeSetConflict(f"丢弃失败，整组未变更：{exc}") from exc
        change_set.status = ChangeSetStatus.DISCARDED
        change_set.save(update_fields=["status"])
    return change_set


# ── 应用快照（回滚依据）────────────────────────────────────────────────────

def _text_state(play, asset_type, episode=None):
    asset = latest_text_asset(play, asset_type, episode)
    if asset is None:
        return {"asset_id": None, "version": None, "text": "", "metadata": {}}
    metadata = dict(asset.metadata or {})
    return {"asset_id": asset.pk, "version": asset.version,
            "text": metadata.get("text", ""), "metadata": metadata}


def _storyboard_state(shot_id):
    asset = Asset.objects.filter(shot_id=shot_id, asset_type=AssetType.STORYBOARD).order_by("-version").first()
    if asset is None:
        return None
    return {"asset_id": asset.pk, "version": asset.version,
            "text": (asset.metadata or {}).get("text", "")}


def _character_refs(character_id):
    return list(Asset.objects.filter(character_id=character_id, asset_type=AssetType.CHARACTER_REF,
                                     status=AssetStatus.READY).order_by("pk").values_list("pk", flat=True))


def _story_asset_state(asset):
    return {"story_asset_id": asset.pk, "name": asset.name, "fields": asset.fields,
            "character_id": asset.character_id, "chapter_ids": sorted(asset.chapter_refs.values_list("pk", flat=True))}


def capture_state(proposal):
    """捕获当前状态；apply 前后各调用一次，用于回滚校验与逆向执行。"""
    p = proposal
    kind = p.kind
    if kind == K.OUTLINE:
        return _text_state(p.play, AssetType.OUTLINE)
    if kind == K.EPISODE_SCRIPT:
        state = _text_state(p.play, AssetType.EPISODE_SCRIPT, p.target_episode_id)
        scenes = {}
        for number in ((p.payload or {}).get("scenes") or {}):
            scene = Scene.objects.filter(episode_id=p.target_episode_id, scene_number=int(number)).first()
            scenes[str(number)] = {
                "scene_id": scene.pk if scene else None,
                "fields": snapshot(scene, SCENE_FIELDS) if scene else None,
            }
        state["scenes"] = scenes
        return state
    if kind == K.SCENE:
        scene = Scene.objects.filter(pk=p.target_scene_id).first()
        return {"scene_id": p.target_scene_id,
                "fields": snapshot(scene, SCENE_FIELDS) if scene else None}
    if kind == K.SHOT:
        shot = Shot.objects.filter(pk=p.target_shot_id).first()
        return {"shot_id": p.target_shot_id,
                "fields": snapshot(shot, SHOT_FIELDS) if shot else None,
                "storyboard": _storyboard_state(p.target_shot_id)}
    if kind == K.SHOT_DELETE:
        shot = Shot.objects.filter(pk=p.target_shot_id).first()
        scene = Scene.objects.filter(pk=p.target_scene_id).first()
        return {"shot_id": p.target_shot_id, "scene_id": p.target_scene_id,
                "shot_number": shot.shot_number if shot else (p.payload or {}).get("shot_number"),
                "fields": snapshot(shot, SHOT_FIELDS) if shot else (p.payload or {}).get("fields"),
                "assets": list(Asset.objects.filter(shot_id=p.target_shot_id).values_list("pk", flat=True)),
                "shot_ids": shot_ids(scene) if scene else []}
    if kind == K.SHOT_CREATE:
        scene = Scene.objects.filter(pk=p.target_scene_id).first()
        shot_id = p.target_shot_id or (p.result or {}).get("shot_id")
        shot = Shot.objects.filter(pk=shot_id).first()
        return {"scene_id": p.target_scene_id, "shot_id": shot_id,
                "shot_ids": shot_ids(scene) if scene else [],
                "fields": snapshot(shot, SHOT_FIELDS) if shot else None}
    if kind == K.SCENE_CREATE:
        scene_id = p.target_scene_id or (p.result or {}).get("scene_id")
        scene = Scene.objects.filter(pk=scene_id).first()
        return {"episode_id": p.target_episode_id, "scene_id": scene_id,
                "scene_ids": scene_ids(p.target_episode) if p.target_episode_id else [],
                "fields": snapshot(scene, SCENE_FIELDS) if scene else None}
    if kind == K.CHARACTER_EDIT:
        character = Character.objects.filter(pk=p.target_character_id).first()
        return {"character_id": p.target_character_id,
                "fields": snapshot(character, CHARACTER_FIELDS) if character else None,
                "refs": _character_refs(p.target_character_id)}
    if kind == K.CHARACTER_CREATE:
        character_id = p.target_character_id or (p.result or {}).get("character_id")
        character = Character.objects.filter(pk=character_id).first()
        return {"character_id": character_id,
                "name": character.name if character else (p.payload or {}).get("name"),
                "fields": snapshot(character, CHARACTER_FIELDS) if character else None,
                "character_refs": _character_refs(character_id) if character else []}
    if kind == K.STORY_ASSET:
        asset = StoryAsset.objects.filter(pk=(p.result or {}).get("story_asset_id")).first()
        if asset is not None:
            return _story_asset_state(asset)
        if (p.payload or {}).get("action") == "update":
            asset = StoryAsset.objects.filter(pk=(p.payload or {}).get("story_asset_id")).first()
            return _story_asset_state(asset) if asset else {"story_asset_id": None}
        return {"story_asset_id": None}
    if kind == K.GENERATION:
        return {"action": (p.payload or {}).get("action"), "target_id": (p.payload or {}).get("target_id"),
                "task_record_ids": list((p.result or {}).get("task_record_ids") or [])}
    return {}


# ── 回滚：点击时判定 ────────────────────────────────────────────────────────

def _target_label(proposal):
    kind = proposal.kind
    if kind == K.OUTLINE:
        return "大纲"
    if kind == K.EPISODE_SCRIPT:
        return f"分集#{proposal.target_episode_id}"
    if kind in (K.SCENE, K.SCENE_CREATE):
        return f"场景#{proposal.target_scene_id or (proposal.result or {}).get('scene_id')}"
    if kind in (K.SHOT, K.SHOT_CREATE, K.SHOT_DELETE):
        return f"镜头#{proposal.target_shot_id or (proposal.result or {}).get('shot_id')}"
    if kind in (K.CHARACTER_EDIT, K.CHARACTER_CREATE):
        return f"角色#{proposal.target_character_id or (proposal.result or {}).get('character_id')}"
    if kind == K.STORY_ASSET:
        return f"设定#{proposal.payload.get('story_asset_id') or (proposal.result or {}).get('story_asset_id')}"
    return kind


def _later_applied_reference(change_set, field, target_id):
    if target_id is None:
        return False
    return AssistantProposal.objects.filter(
        status=ProposalStatus.APPLIED, **{field: target_id},
    ).exclude(change_set_id=change_set.pk).exists()


def _rollback_blocker(change_set, proposal, pre, post):
    kind = proposal.kind
    if kind == K.GENERATION:
        return "生成任务已产生费用，无法直接撤销"
    if not pre or not post:
        return "缺少应用快照，无法安全回滚"
    if kind in (K.OUTLINE, K.EPISODE_SCRIPT):
        asset_type = AssetType.OUTLINE if kind == K.OUTLINE else AssetType.EPISODE_SCRIPT
        current = _text_state(proposal.play, asset_type, proposal.target_episode_id)
        if current.get("asset_id") != post.get("asset_id"):
            return "目标文本在应用后被修改"
        for number, info in (post.get("scenes") or {}).items():
            scene = Scene.objects.filter(pk=info.get("scene_id")).first()
            if scene is None:
                return f"场景 {number} 在应用后被删除"
            fields = info.get("fields") or {}
            if snapshot(scene, fields.keys()) != fields:
                return f"场景 {number} 的字段在应用后被修改"
        return None
    if kind == K.SCENE:
        scene = Scene.objects.filter(pk=pre.get("scene_id")).first()
        if scene is None:
            return "目标场景已被删除"
        if post.get("fields") is None or snapshot(scene, SCENE_FIELDS) != post["fields"]:
            return "目标场景在应用后被修改"
        return None
    if kind == K.SHOT:
        shot = Shot.objects.filter(pk=pre.get("shot_id")).first()
        if shot is None:
            return "目标镜头已被删除"
        if post.get("fields") is None or snapshot(shot, SHOT_FIELDS) != post["fields"]:
            return "目标镜头在应用后被修改"
        if _storyboard_state(pre["shot_id"]) != post.get("storyboard"):
            return "分镜素材在应用后被重新生成"
        return None
    if kind == K.SHOT_DELETE:
        if pre.get("assets"):
            return "被删镜头已有素材，无法原地恢复（请使用反向变更集）"
        scene = Scene.objects.filter(pk=pre.get("scene_id")).first()
        if scene is None:
            return "原场景已被删除"
        if shot_ids(scene) != post.get("shot_ids"):
            return "场景镜头结构在应用后发生变化"
        character_id = (pre.get("fields") or {}).get("dialogue_character_id")
        if character_id and not Character.objects.filter(pk=character_id).exists():
            return "原对白角色已被删除"
        return None
    if kind == K.SHOT_CREATE:
        shot_id = post.get("shot_id") or (proposal.result or {}).get("shot_id")
        shot = Shot.objects.filter(pk=shot_id).first()
        if shot is None:
            return "新建镜头已被删除或替换"
        scene = Scene.objects.filter(pk=pre.get("scene_id")).first()
        if scene is None:
            return "原场景已被删除"
        if shot_ids(scene) != post.get("shot_ids"):
            return "场景镜头结构在应用后发生变化"
        if post.get("fields") is None or snapshot(shot, SHOT_FIELDS) != post["fields"]:
            return "新建镜头在应用后被修改"
        own_boards = Asset.objects.filter(
            shot=shot, asset_type=AssetType.STORYBOARD,
            metadata__proposal_id=proposal.pk)
        if Asset.objects.filter(shot=shot).exclude(pk__in=own_boards.values_list("pk", flat=True)).exists():
            return "新建镜头已产生下游素材"
        if _later_applied_reference(change_set, "target_shot", shot_id):
            return "新建镜头已被后续已应用提案引用"
        return None
    if kind == K.SCENE_CREATE:
        scene_id = post.get("scene_id") or (proposal.result or {}).get("scene_id")
        scene = Scene.objects.filter(pk=scene_id).first()
        if scene is None:
            return "新建场景已被删除或替换"
        if post.get("fields") is None or snapshot(scene, SCENE_FIELDS) != post["fields"]:
            return "新建场景在应用后被修改"
        if scene.shots.exists():
            return "新建场景内已有镜头"
        if scene.assets.exists():
            return "新建场景已产生素材"
        if _later_applied_reference(change_set, "target_scene", scene_id):
            return "新建场景已被后续已应用提案引用"
        return None
    if kind == K.CHARACTER_EDIT:
        character = Character.objects.filter(pk=pre.get("character_id")).first()
        if character is None:
            return "目标角色已被删除"
        if post.get("fields") is None or snapshot(character, CHARACTER_FIELDS) != post["fields"]:
            return "目标角色在应用后被修改"
        if _character_refs(pre["character_id"]) != post.get("refs"):
            return "角色定妆素材在应用后被重新生成"
        return None
    if kind == K.CHARACTER_CREATE:
        character_id = post.get("character_id") or (proposal.result or {}).get("character_id")
        character = Character.objects.filter(pk=character_id).first()
        if character is None:
            return "新建角色已被删除或替换"
        if post.get("fields") is None or snapshot(character, CHARACTER_FIELDS) != post["fields"]:
            return "新建角色在应用后被修改"
        if _character_refs(character_id) != post.get("character_refs"):
            return "新建角色已产生定妆素材"
        if Shot.objects.filter(dialogue_character_id=character_id).exists():
            return "新建角色已被对白引用"
        if Asset.objects.filter(character_id=character_id).exists():
            return "新建角色已产生素材"
        if _later_applied_reference(change_set, "target_character", character_id):
            return "新建角色已被后续已应用提案引用"
        return None
    if kind == K.STORY_ASSET:
        asset_id = post.get("story_asset_id") or (proposal.result or {}).get("story_asset_id")
        asset = StoryAsset.objects.filter(pk=asset_id).first()
        if asset is None:
            return "目标设定已被删除或替换"
        if (proposal.payload or {}).get("action") == "new":
            if _story_asset_state(asset) != post:
                return "新建设定在应用后被修改"
            if asset.chapter_refs.exists():
                return "新建设定已被章节引用"
            return None
        current = _story_asset_state(asset)
        if current != post:
            return "目标设定在应用后被修改"
        return None
    return "该操作类型暂不支持直接回滚"


def direct_rollback_blockers(change_set, proposals=None):
    """返回阻塞项列表；空列表表示可以原地撤销。"""
    proposals = proposals if proposals is not None else list(change_set.proposals.order_by("position"))
    blockers = []
    for proposal in proposals:
        applied = proposal.applied_snapshot or {}
        reason = _rollback_blocker(change_set, proposal, applied.get("pre") or {}, applied.get("post") or {})
        if reason:
            blockers.append({"proposal_id": proposal.pk, "kind": proposal.kind,
                             "target": _target_label(proposal), "reason": reason})
    return blockers


def inverse_available(change_set, proposals=None):
    """是否存在可自动构造的反向操作（用于 409 时是否展示 inverse 入口）。"""
    proposals = proposals if proposals is not None else list(change_set.proposals.order_by("position"))
    for proposal in proposals:
        if proposal.kind in (K.OUTLINE, K.EPISODE_SCRIPT, K.SCENE, K.SHOT, K.SHOT_DELETE,
                             K.SHOT_CREATE, K.CHARACTER_EDIT):
            return True
        if (proposal.kind == K.STORY_ASSET
                and (proposal.payload or {}).get("action") == "update"):
            return True
    return False


def _new_rollback_text_asset(proposal, asset_type, episode_id, state):
    metadata = dict(state.get("metadata") or {})
    metadata["text"] = state.get("text", "")
    metadata["source"] = "assistant_rollback"
    metadata["proposal_id"] = proposal.pk
    asset = Asset(play=proposal.play, episode_id=episode_id, asset_type=asset_type,
                  status=AssetStatus.READY, metadata=metadata)
    asset._skip_pipeline_dispatch = True
    asset.save()
    return asset


def _new_rollback_storyboard(proposal, shot, text):
    asset = Asset(play=proposal.play, episode=shot.scene.episode, scene=shot.scene, shot=shot,
                  asset_type=AssetType.STORYBOARD, status=AssetStatus.READY,
                  metadata={"text": text, "source": "assistant_rollback", "proposal_id": proposal.pk})
    asset._skip_pipeline_dispatch = True
    asset.save()
    return asset


def _rollback_one(proposal, user):
    p = proposal
    applied = p.applied_snapshot or {}
    pre, post = applied.get("pre") or {}, applied.get("post") or {}
    kind = p.kind
    if kind in (K.OUTLINE, K.EPISODE_SCRIPT):
        asset_type = AssetType.OUTLINE if kind == K.OUTLINE else AssetType.EPISODE_SCRIPT
        if kind == K.EPISODE_SCRIPT:
            for info in (pre.get("scenes") or {}).values():
                if info.get("scene_id") and info.get("fields"):
                    Scene.objects.filter(pk=info["scene_id"]).update(
                        **info["fields"], updated_at=timezone.now())
        _new_rollback_text_asset(p, asset_type, p.target_episode_id, pre)
        return
    if kind == K.SCENE:
        Scene.objects.filter(pk=pre["scene_id"]).update(**pre["fields"], updated_at=timezone.now())
        return
    if kind == K.SHOT:
        Shot.objects.filter(pk=pre["shot_id"]).update(**pre["fields"], updated_at=timezone.now())
        board = pre.get("storyboard")
        if board:
            shot = Shot.objects.get(pk=pre["shot_id"])
            _new_rollback_storyboard(p, shot, board.get("text", "{}"))
        return
    if kind == K.SHOT_DELETE:
        scene = Scene.objects.get(pk=pre["scene_id"])
        number = int(pre.get("shot_number") or 1)
        for later in Shot.objects.filter(scene=scene, shot_number__gte=number).order_by("-shot_number"):
            Shot.objects.filter(pk=later.pk).update(shot_number=later.shot_number + 1)
        Shot.objects.create(pk=pre["shot_id"], scene=scene, shot_number=number, **(pre.get("fields") or {}))
        return
    if kind == K.SHOT_CREATE:
        shot_id = post.get("shot_id") or (p.result or {}).get("shot_id")
        shot = Shot.objects.filter(pk=shot_id).first()
        if shot is None:
            raise ChangeSetConflict("新建镜头已不存在，无法回滚")
        scene, number = shot.scene, shot.shot_number
        for asset in Asset.objects.filter(shot=shot):
            asset.mark_superseded_recursive()
        shot.delete()
        for later in Shot.objects.filter(scene=scene, shot_number__gt=number).order_by("shot_number"):
            Shot.objects.filter(pk=later.pk).update(shot_number=later.shot_number - 1)
        return
    if kind == K.SCENE_CREATE:
        Scene.objects.filter(pk=post.get("scene_id") or (p.result or {}).get("scene_id")).delete()
        return
    if kind == K.CHARACTER_EDIT:
        Character.objects.filter(pk=pre["character_id"]).update(
            **pre["fields"], updated_at=timezone.now())
        try:
            from .script_versions import record_character_version
            character = Character.objects.filter(pk=pre["character_id"]).first()
            if character is not None:
                record_character_version(character, changed_fields=list(pre["fields"]), user=user)
        except Exception:  # noqa: BLE001
            pass
        return
    if kind == K.CHARACTER_CREATE:
        Character.objects.filter(pk=post.get("character_id") or (p.result or {}).get("character_id")).delete()
        return
    if kind == K.STORY_ASSET:
        asset_id = post.get("story_asset_id") or (p.result or {}).get("story_asset_id")
        asset = StoryAsset.objects.filter(pk=asset_id).first()
        if asset is None:
            return
        if (p.payload or {}).get("action") == "new":
            asset.delete()
            return
        asset.name = pre.get("name", asset.name)
        asset.fields = pre.get("fields", asset.fields)
        asset.character_id = pre.get("character_id")
        asset.save()
        return
    raise ChangeSetConflict("该操作类型暂不支持直接回滚")


def rollback_change_set(change_set_id, user):
    with transaction.atomic():
        play, change_set = _lock_change_set(change_set_id)
        if not can_write_play(user, play):
            raise ChangeSetForbidden("无权修改该短剧")
        if change_set.status != ChangeSetStatus.APPLIED:
            raise ChangeSetConflict(f"变更集状态为 {change_set.status}，不能回滚")
        if play.status not in APPLICABLE_STATUSES:
            raise ChangeSetConflict(f"短剧当前状态为 {play.status}，需在审核暂停或完成状态下回滚")
        proposals = list(change_set.proposals.select_for_update().select_related(
            "target_episode", "target_scene", "target_shot", "target_character",
        ).order_by("position"))
        blockers = direct_rollback_blockers(change_set, proposals)
        if blockers:
            raise ChangeSetConflict("无法直接撤销该变更集", blockers=blockers,
                                    inverse_available=inverse_available(change_set, proposals))
        # 撤销顺序 = 应用顺序的逆序，确保结构操作先于依赖它的文本/字段恢复
        for proposal in reversed(_apply_order(proposals)):
            _rollback_one(proposal, user)
        AssistantProposal.objects.filter(pk__in=[p.pk for p in proposals]).update(
            status=ProposalStatus.ROLLED_BACK)
        change_set.status = ChangeSetStatus.ROLLED_BACK
        change_set.rolled_back_by = user
        change_set.rolled_back_at = timezone.now()
        change_set.result = {
            **(change_set.result or {}),
            "rollback": {"proposal_ids": [p.pk for p in proposals],
                         "at": change_set.rolled_back_at.isoformat()},
        }
        change_set.save(update_fields=["status", "rolled_back_by", "rolled_back_at", "result"])
    return change_set


# ── 反向变更集 ──────────────────────────────────────────────────────────────

def _inverse_operation(proposal, warnings):
    p = proposal
    applied = p.applied_snapshot or {}
    pre = applied.get("pre") or {}
    post = applied.get("post") or {}
    kind = p.kind
    summary = f"反向撤销提案#{p.pk}：{p.summary}"[:2000]
    if kind == K.OUTLINE:
        return {"kind": K.OUTLINE, "args": {"text": pre.get("text", ""), "summary": summary}}
    if kind == K.EPISODE_SCRIPT:
        if p.target_episode_id is None:
            warnings.append(f"提案#{p.pk}：目标分集已删除，跳过")
            return None
        args = {"episode_number": p.target_episode.episode_number, "summary": summary}
        if pre.get("text"):
            args["text"] = pre["text"]
        scenes = []
        for number, info in (pre.get("scenes") or {}).items():
            if not info.get("fields"):
                continue
            scenes.append({"scene_number": int(number), **info["fields"]})
        if scenes:
            args["scenes"] = scenes
        if "text" not in args and not scenes:
            warnings.append(f"提案#{p.pk}：没有可反向的文本或场景字段，跳过")
            return None
        return {"kind": K.EPISODE_SCRIPT, "args": args}
    if kind == K.SCENE:
        if not Scene.objects.filter(pk=pre.get("scene_id")).exists():
            warnings.append(f"提案#{p.pk}：目标场景已删除，跳过")
            return None
        return {"kind": K.SCENE, "args": {"scene_id": pre["scene_id"], **(pre.get("fields") or {}),
                                          "summary": summary}}
    if kind == K.SHOT:
        if not Shot.objects.filter(pk=pre.get("shot_id")).exists():
            warnings.append(f"提案#{p.pk}：目标镜头已删除，跳过")
            return None
        return {"kind": K.SHOT, "args": {"shot_id": pre["shot_id"], **(pre.get("fields") or {}),
                                         "summary": summary}}
    if kind == K.SHOT_DELETE:
        scene = Scene.objects.filter(pk=pre.get("scene_id")).first()
        if scene is None:
            warnings.append(f"提案#{p.pk}：原场景已删除，跳过")
            return None
        if pre.get("assets"):
            warnings.append(f"提案#{p.pk}：原镜头素材不会随反向变更集自动恢复")
        fields = dict(pre.get("fields") or {})
        fields.setdefault("visual_prompt", "")
        return {"kind": K.SHOT_CREATE,
                "args": {"scene_id": scene.pk,
                         "after_shot_number": max(int(pre.get("shot_number") or 1) - 1, 0),
                         **fields, "summary": summary}}
    if kind == K.SHOT_CREATE:
        shot_id = post.get("shot_id") or (p.result or {}).get("shot_id")
        if not Shot.objects.filter(pk=shot_id).exists():
            warnings.append(f"提案#{p.pk}：新建镜头已不存在，跳过")
            return None
        if Asset.objects.filter(shot_id=shot_id).exclude(
                asset_type=AssetType.STORYBOARD, metadata__proposal_id=p.pk).exists():
            warnings.append(f"提案#{p.pk}：新建镜头已有下游素材，反向删除会将其标记失效")
        return {"kind": K.SHOT_DELETE, "args": {"shot_id": shot_id, "summary": summary}}
    if kind == K.SCENE_CREATE:
        warnings.append(f"提案#{p.pk}：新增场景没有反向工具，需手动删除")
        return None
    if kind == K.CHARACTER_EDIT:
        if not Character.objects.filter(pk=pre.get("character_id")).exists():
            warnings.append(f"提案#{p.pk}：目标角色已删除，跳过")
            return None
        return {"kind": K.CHARACTER_EDIT, "args": {"character_id": pre["character_id"],
                                                    **(pre.get("fields") or {}), "summary": summary}}
    if kind == K.CHARACTER_CREATE:
        warnings.append(f"提案#{p.pk}：新增角色没有反向工具，需手动删除")
        return None
    if kind == K.STORY_ASSET:
        action = (p.payload or {}).get("action")
        if action == "new":
            warnings.append(f"提案#{p.pk}：新增设定没有反向工具，需手动删除")
            return None
        asset_id = post.get("story_asset_id") or (p.result or {}).get("story_asset_id")
        if not StoryAsset.objects.filter(pk=asset_id).exists():
            warnings.append(f"提案#{p.pk}：目标设定已删除，跳过")
            return None
        return {"kind": K.STORY_ASSET,
                "args": {"action": "update", "story_asset_id": asset_id,
                         "name": pre.get("name"), "fields": pre.get("fields") or {},
                         "summary": summary}}
    if kind == K.GENERATION:
        warnings.append(f"提案#{p.pk}：生成任务已产生费用，无法反向执行")
        return None
    warnings.append(f"提案#{p.pk}：类型 {kind} 暂不支持反向")
    return None


def build_inverse_change_set(change_set_id, user):
    """直接撤销被阻止时，生成一个 PENDING 反向变更集供用户审批。"""
    with transaction.atomic():
        try:
            change_set = AssistantChangeSet.objects.select_for_update().select_related("session").get(
                pk=change_set_id)
        except AssistantChangeSet.DoesNotExist as exc:
            raise ChangeSetNotFound("变更集不存在") from exc
        if not can_write_play(user, change_set.play):
            raise ChangeSetForbidden("无权修改该短剧")
        if change_set.status != ChangeSetStatus.APPLIED:
            raise ChangeSetConflict(f"变更集状态为 {change_set.status}，不能生成反向变更集")
        operations, warnings = [], []
        for proposal in change_set.proposals.order_by("position"):
            operation = _inverse_operation(proposal, warnings)
            if operation is not None:
                operations.append(operation)
        if not operations:
            raise ChangeSetInvalid("没有可自动反向的操作，请手动修改", code="no_inverse")
        summary = f"反向变更集（来自变更集#{change_set.pk}）"
        if warnings:
            summary += "；" + "；".join(warnings)
        inverse = _create_change_set(change_set.session, None, operations, summary[:2000],
                                     allow_single=True)
        inverse.result = {"inverse_of": change_set.pk, "skipped": warnings}
        inverse.save(update_fields=["result"])
    return inverse
