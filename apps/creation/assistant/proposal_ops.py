"""变更集操作层：把 11 类提案操作映射到既有工具校验，并做组内真矛盾检测。

工具仍持有唯一的参数校验与 create_proposal 调用；本模块只负责：
- 按 kind 找到对应的提案工具并执行，收集它创建的提案；
- 在不写入业务数据的前提下，判断组内操作是否互相矛盾。
"""
from ..models import Scene
from . import tools
from .models import ProposalKind

K = ProposalKind

KIND_TO_TOOL = {
    K.OUTLINE: "propose_outline_edit",
    K.EPISODE_SCRIPT: "propose_episode_script_edit",
    K.SCENE: "propose_scene_edit",
    K.SHOT: "propose_shot_edit",
    K.SHOT_CREATE: "propose_shot_insert",
    K.SHOT_DELETE: "propose_shot_delete",
    K.SCENE_CREATE: "propose_scene_create",
    K.CHARACTER_EDIT: "propose_character_edit",
    K.CHARACTER_CREATE: "propose_character_create",
    K.STORY_ASSET: "story_asset_propose",
    K.GENERATION: "request_generation",
}
SUPPORTED_KINDS = tuple(KIND_TO_TOOL)


def run_operation(ctx, kind, args):
    """执行一个提案操作，返回它创建的 AssistantProposal。

    非法参数/目标抛 tools.ToolError（文案与直接调用工具一致）。
    调用方负责外层事务：任一操作失败应整组回滚。
    """
    tool_name = KIND_TO_TOOL.get(kind)
    if tool_name is None:
        raise tools.ToolError(f"不支持的变更集操作类型：{kind}")
    before = len(ctx.proposals)
    result, is_error = tools.run_tool(ctx, tool_name, args or {})
    if is_error:
        raise tools.ToolError((result or {}).get("error") or "操作被拒绝")
    created = ctx.proposals[before:]
    if len(created) != 1:
        raise tools.ToolError(f"操作 {kind} 没有生成唯一提案")
    return created[0]


# ── 冲突检测 ────────────────────────────────────────────────────────────────

def _values_conflict(items):
    """同一目标的多条字段编辑：字段被重复修改即冲突（各提案基于同一旧快照）。

    未重叠字段允许并存；重复字段即使值相同也会让第二条在应用后 stale。
    """
    seen = set()
    for proposal in items:
        for field in (proposal.payload or {}):
            if field in seen:
                return field
            seen.add(field)
    return None


def _conflict(kind, target, reason):
    return {"kind": kind, "target": target, "reason": reason}


def reject_conflicts(proposals):
    """只拒绝真矛盾；允许同场景删一个镜头 + 改另一个镜头等组合。

    返回 None，矛盾时抛 tools.ToolError（文案带目标与原因）。
    """
    problems = []
    by_shot, by_scene, by_character = {}, {}, {}
    shot_deletes = []
    for p in proposals:
        if p.kind in (K.SHOT, K.SHOT_DELETE):
            by_shot.setdefault(p.target_shot_id, []).append(p)
        elif p.kind == K.SCENE:
            by_scene.setdefault(p.target_scene_id, []).append(p)
        elif p.kind == K.CHARACTER_EDIT:
            by_character.setdefault(p.target_character_id, []).append(p)
        if p.kind == K.SHOT_DELETE:
            shot_deletes.append(p)

    # 同一镜头：删除与编辑互斥；多条编辑仅重叠字段值不同才矛盾
    for shot_id, items in by_shot.items():
        deletes = [p for p in items if p.kind == K.SHOT_DELETE]
        edits = [p for p in items if p.kind == K.SHOT]
        if len(items) > 1 and (deletes or len(edits) > 1):
            if deletes:
                problems.append(_conflict(K.SHOT_DELETE, f"镜头#{shot_id}", "同一镜头不能既删除又修改"))
            else:
                field = _values_conflict(edits)
                if field:
                    problems.append(_conflict(K.SHOT, f"镜头#{shot_id}", f"字段 {field} 被多条操作重复修改"))

    for scene_id, items in by_scene.items():
        if len(items) > 1:
            field = _values_conflict(items)
            if field:
                problems.append(_conflict(K.SCENE, f"场景#{scene_id}", f"字段 {field} 被多条操作重复修改"))

    for character_id, items in by_character.items():
        if len(items) > 1:
            field = _values_conflict(items)
            if field:
                problems.append(_conflict(K.CHARACTER_EDIT, f"角色#{character_id}",
                                          f"字段 {field} 被多条操作重复修改"))

    # 全文/整集改写：同一目标只能有一条（第二条会基于旧版本，必然 stale）
    for kind in (K.OUTLINE, K.EPISODE_SCRIPT):
        seen = {}
        for p in proposals:
            if p.kind != kind:
                continue
            key = p.target_episode_id if kind == K.EPISODE_SCRIPT else None
            if key in seen:
                problems.append(_conflict(kind, f"分集#{key}" if key else "大纲",
                                          "同一目标只能有一个文本提案"))
            seen[key] = p

    # 新增类：同名角色/设定互斥
    names = set()
    for p in proposals:
        if p.kind == K.CHARACTER_CREATE:
            name = (p.payload or {}).get("name")
            if name in names:
                problems.append(_conflict(K.CHARACTER_CREATE, name, "同一变更集不能重复新增同名角色"))
            names.add(name)
    asset_names = set()
    asset_updates = set()
    for p in proposals:
        if p.kind != K.STORY_ASSET:
            continue
        pay = p.payload or {}
        if pay.get("action") == "new":
            key = (pay.get("type"), pay.get("name"))
            if key in asset_names:
                problems.append(_conflict(K.STORY_ASSET, str(key), "同一变更集不能重复新增同名设定"))
            asset_names.add(key)
        elif pay.get("action") == "update":
            asset_id = pay.get("story_asset_id")
            if asset_id in asset_updates:
                problems.append(_conflict(K.STORY_ASSET, f"设定#{asset_id}",
                                          "同一变更集不能重复修改同一条设定"))
            asset_updates.add(asset_id)

    # 同一场景多个插入：锚点编号会互相顺延，v1 不支持
    inserts_by_scene = {}
    for p in proposals:
        if p.kind == K.SHOT_CREATE:
            inserts_by_scene.setdefault(p.target_scene_id, []).append(p)
    for scene_id, items in inserts_by_scene.items():
        if len(items) > 1:
            problems.append(_conflict(K.SHOT_CREATE, f"场景#{scene_id}",
                                      "同一变更集暂不支持在同一场景插入多个镜头"))

    # 删除镜头会让同场景插入锚点编号漂移；锚点或被删镜头即矛盾
    for insert in [p for ps in inserts_by_scene.values() for p in ps]:
        after = int((insert.payload or {}).get("after_shot_number") or 0)
        for deleted in shot_deletes:
            if deleted.target_scene_id != insert.target_scene_id:
                continue
            deleted_number = int((deleted.payload or {}).get("shot_number") or 0)
            if after and deleted_number <= after:
                problems.append(_conflict(
                    K.SHOT_CREATE, f"镜头#{deleted.target_shot_id}",
                    "删除镜头会改变插入锚点编号，请拆分变更集"))
                break

    # 剧本 scene 字段与独立场景编辑字段重叠且值冲突
    scene_edits = []
    for p in proposals:
        for number, fields in ((p.payload or {}).get("scenes") or {}).items():
            if p.kind != K.EPISODE_SCRIPT:
                continue
            scene = Scene.objects.filter(episode=p.target_episode, scene_number=int(number)).first()
            if scene is not None:
                scene_edits.append((scene.pk, fields))
    for scene_id, fields in scene_edits:
        for edit in by_scene.get(scene_id, []):
            overlap = set(fields) & set(edit.payload or {})
            if overlap:
                problems.append(_conflict(
                    K.SCENE, f"场景#{scene_id}",
                    f"字段 {sorted(overlap)[0]} 与剧本场景编辑重复修改"))
                break

    # 生成请求的目标不能被同组删除；同 action/target 不能重复
    generations = {}
    deleted_ids = {p.target_shot_id for p in shot_deletes}
    for p in proposals:
        if p.kind != K.GENERATION:
            continue
        action = (p.payload or {}).get("action")
        target_id = (p.payload or {}).get("target_id")
        if action == "redo_shot" and target_id in deleted_ids:
            problems.append(_conflict(K.GENERATION, f"镜头#{target_id}", "生成目标镜头在同一变更集中被删除"))
        key = (action, target_id)
        if key in generations:
            problems.append(_conflict(K.GENERATION, f"{action}:{target_id}", "重复的生成请求"))
        generations[key] = p

    if problems:
        detail = "；".join(f"{item['target']}：{item['reason']}" for item in problems)
        raise tools.ToolError(f"变更集存在互相矛盾的操作：{detail}")
    return None
