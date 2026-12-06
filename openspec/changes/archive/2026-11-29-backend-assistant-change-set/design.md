# Design: 助手原子变更集

## D1 为什么新增变更集，而不是复用 parent / alternative_group

- `parent` 表达提案链（一个提案基于上一个提案），不表达"同一批必须一起生效"。
- `alternative_group` 表达互斥备选（多方案选一），不表达"必须同时生效"。
- `change_set` 表达**事务组**：组内全部成功才落库。三者正交，可并存但 v1 不允许同一个提案同时属于 alternative_group 与 change_set（避免"选一个备选但整组原子"的语义冲突）。

## D2 数据模型

```python
class ChangeSetStatus(models.TextChoices):
    PENDING = "PENDING", "待审批"
    APPLIED = "APPLIED", "已应用"
    DISCARDED = "DISCARDED", "已丢弃"
    ROLLED_BACK = "ROLLED_BACK", "已回滚"
    STALE = "STALE", "已过期"


class AssistantChangeSet(models.Model):
    session = FK(AssistantSession, CASCADE, related_name="change_sets")
    message = FK(AssistantMessage, SET_NULL, null=True, related_name="change_sets")
    play = FK("creation.Play", CASCADE, related_name="assistant_change_sets")
    summary = TextField(blank=True)
    status = CharField(choices=ChangeSetStatus, default=PENDING)
    impacted_asset_ids = JSONField(default=list)
    cost_estimate = JSONField(default=dict)
    applied_by = FK(user, SET_NULL, null=True)
    applied_at = DateTimeField(null=True)
    rolled_back_by = FK(user, SET_NULL, null=True)
    rolled_back_at = DateTimeField(null=True)
    result = JSONField(default=dict, blank=True)
    created_at = DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "shortplay_assistant_change_set"
        ordering = ["-created_at"]
```

`AssistantProposal` 新增：

```python
change_set = FK(AssistantChangeSet, SET_NULL, null=True, blank=True, related_name="proposals")
position = PositiveSmallIntegerField(default=0)
applied_snapshot = JSONField(default=dict, blank=True)
```

`ProposalStatus` 增加 `ROLLED_BACK`。迁移 `0031_assistant_change_set`。

## D3 创建：一个事务内完成校验与落库

### 3.1 `proposal_ops.py` 操作适配层

现有 11 个提案工具的校验与构造逻辑保持不变（工具仍是唯一校验源）；新增适配层按
`kind → tool_name` 复用它们，避免复制出第二套校验：

```python
KIND_TO_TOOL = {
    "OUTLINE": "propose_outline_edit",
    "EPISODE_SCRIPT": "propose_episode_script_edit",
    ...
    "STORY_ASSET": "story_asset_propose",
    "GENERATION": "request_generation",
}

def run_operation(ctx, kind, args):
    before = len(ctx.proposals)
    result, is_error = tools.run_tool(ctx, KIND_TO_TOOL[kind], args)
    if is_error:
        raise tools.ToolError(result["error"])
    return ctx.proposals[before]  # 每个操作恰好产生一条提案
```

`run_operation` 只执行既有工具、收集其创建的提案；`create_proposal` 仍是唯一写入口。
工具输出与改造前逐字一致，现有工具测试即回归门。

### 3.2 `create_change_set`

```python
MAX_CHANGE_SET_OPS = 20
SUPPORTED_KINDS = {...}  # 含 GENERATION，固定最后执行

def create_change_set(session, message, operations, summary):
    if not 2 <= len(operations) <= MAX_CHANGE_SET_OPS:
        raise ChangeSetInvalid(...)
    operations = _generation_last(operations)
    with transaction.atomic():
        change_set = AssistantChangeSet.objects.create(
            session=session, message=message, play=session.play, summary=summary)
        ctx = ToolContext(session, message)
        with current_change_set(change_set):  # 组内提案自动归属、跳过自动审批
            for kind, args in operations:
                proposal_ops.run_operation(ctx, kind, args)
        proposals = list(change_set.proposals.order_by("position"))
        proposal_ops.reject_conflicts(proposals)
        _refresh_aggregates(change_set, proposals)  # impacted 并集 + 费用聚合
        change_set.save()
    return change_set
```

关键点：

- **任一操作失败 → 整个事务回滚**，不会留下半组提案，也不会把旧 PENDING 提案误标 STALE（`create_proposal` 的 stale 更新在同一事务内）。
- `auto_approve=False`：变更集内禁止渐进自主单条自动应用，整组只走一次人工审批。
- **稳定 ID 优先**：所有操作按目标主键定位，不按编号；删镜头 3 后，原镜头 5 的 ID 不变，同组的"改镜头 5"仍然有效。
- **只拒绝真矛盾**：同一镜头删+改、同一字段两个互斥值、插入锚点在同一组被删除、`EPISODE_SCRIPT` 的 `scenes` 字段与同场景 `SCENE` 编辑字段重叠且值冲突。其他组合允许，包括同一场景删一个镜头 + 改另一个镜头。冲突返回 400 `conflict` 并列出位置。
- **组内 stale 重算**：apply 预检对组内成员使用 `for_set=True` 的 stale 判定——校验目标 ID 仍存在、字段快照仍匹配，但忽略组内结构操作引起的 `shot_ids` / `scene_ids` 列表变化；否则第一条删除会让第二条永远 stale。
- **执行顺序**：结构操作（删除/插入/场景创建/角色创建）→ 字段/文本编辑 → `GENERATION`。生成固定最后，保证它看到内容应用后的结构。
- `alternative_group` 在变更集内一律为空；`parent` 允许（用于记录改写链），但 v1 不主动设置。
- 变更集创建后，旧前端仍可能从 `/proposals/` 看到子提案；服务端默认排除，见 D7。

## D4 应用：预检 + 单事务 + 全有或全无

### 4.1 锁顺序

`Play` → `AssistantChangeSet` → `AssistantProposal`（按 `position`）。所有路径统一该顺序，避免与单提案 apply 的死锁。

### 4.2 `apply_change_set`

```python
def apply_change_set(change_set_id, user, redo=False):
    problems = []
    with transaction.atomic():
        play = Play.objects.select_for_update().get(pk=...)
        change_set = AssistantChangeSet.objects.select_for_update().get(pk=...)
        if not can_write_play(user, play): raise ChangeSetForbidden(...)
        if change_set.status != PENDING: raise ChangeSetConflict(...)
        if play.status not in APPLICABLE_STATUSES: raise ChangeSetConflict(...)
        proposals = list(change_set.proposals.select_for_update().order_by("position"))
        if not proposals: raise ChangeSetInvalid(...)
        if redo and any(p.kind in _NO_REDO for p in proposals): raise ChangeSetInvalid(...)

        ordered = _apply_order(proposals)  # 结构 → 字段/文本 → GENERATION
        problems = stale_reasons(change_set, for_set=True)  # 稳定 ID；忽略组内结构变化
        if problems:
            _mark_set_stale(change_set, proposals, problems)  # 组 STALE + 过期子提案 STALE
        else:
            for p in ordered:
                pre = capture_state(p)
                apply_proposal(p.pk, user, redo=redo, via_change_set=True)
                post = capture_state(p)
                AssistantProposal.objects.filter(pk=p.pk).update(
                    applied_snapshot={"pre": pre, "post": post})
            change_set.status = APPLIED
            change_set.applied_by, change_set.applied_at = user, timezone.now()
            change_set.result = {"proposal_ids": [p.pk for p in proposals]}
            change_set.save(...)
    if problems:
        raise ChangeSetConflict("变更集已过期", problems)
    return change_set
```

- **预检全部通过才应用第一条**；任何 stale/非 PENDING 都不落库。
- 应用阶段若发生意外异常，外层事务回滚全部子提案与变更集状态，继续保持 PENDING（用户可修复后重试）。
- `via_change_set=True` 绕过"子提案必须通过变更集审批"的守卫（D4.3）。
- 复用 `apply_proposal` 的全部既有语义：权限、play 状态、stale、ReviewLog、trust、redo、同目标旧 PENDING 提案失效。
- `GENERATION` 与内容在同一事务内创建 TaskRecord（`defer_send=True`），提交后才发送；异步执行失败不回滚内容。变更集 `result.generation` 记录任务 id，失败状态由既有 TaskRecord 查询/重试入口承接。

### 4.3 单提案端点守卫

`apply_proposal` / `discard_proposal` 开头增加：

```python
if proposal.change_set_id and proposal.change_set.status == PENDING and not via_change_set:
    raise ProposalError("该提案属于待审批变更集，请通过变更集操作")
```

- 直接调用服务层（测试/内部）也受守卫；`apply_change_set` 传 `via_change_set=True`。
- 已 APPLIED / ROLLED_BACK 的变更集子提案不允许再次单条 apply；已 DISCARDED 同理。

### 4.4 stale 传播

`create_proposal` 把同目标旧 PENDING 提案置 STALE 时，若其中任何一个属于 PENDING 变更集，则把这些变更集一并置 STALE。否则用户会看到一个"仍待审批但内部子提案已过期"的变更集，前端无法自解释。

## D5 聚合预览

`preview_change_set` 返回：

```json
{
  "id": 12,
  "status": "PENDING",
  "summary": "...",

  "proposals": [
    {"id": 91, "position": 0, "kind": "SHOT_DELETE", "summary": "...",
     "before": {}, "after": {}, "diff": {}, "cost_estimate": {},
     "stale_reason": null, "impacted_count": 3}
  ],
  "diff": {"counts": {"SHOT_DELETE": 1, "SHOT": 2}, "ops": [...]},
  "impacted_asset_ids": [1, 2, 3],
  "cost_estimate": {
    "assets": {"IMAGE": 3, "AUDIO": 2},
    "estimated_cost": "0.19",
    "breakdown": [...],
    "requires_confirm": false
  },
  "problems": []
}
```

- `impacted_asset_ids`：子提案并集、去重、排序。
- `cost_estimate`：按 `asset_type` 合并 counts/breakdown，`estimated_cost` 用 Decimal 累加（禁止 float），`requires_confirm = any(子项)`。
- `problems`：子提案 stale/非 PENDING、重复作用域、空组。
- 预览只读，不锁库；apply 时重新预检，避免 TOCTOU。

## D6 回滚：点击时判定，而不是创建时贴标签

### 6.1 直接撤销的安全检查

回滚按钮始终可见。`rollback_change_set` 先做四项检查：

1. 变更集 `APPLIED`、用户有写权限、play 处于可应用状态。
2. 每个子提案目标自应用后未被修改（当前状态 vs `applied_snapshot.post`）。
3. 下游没有不可逆副作用：目标镜头/场景/角色是否有新生成素材、被后续操作引用、或素材版本已更新。
4. 结构恢复可确定：删镜头能按原 ID/顺序恢复；新增实体可安全删除且不破坏引用。

任一项不通过 → 整组 409，返回 `blockers` 与 `inverse_available: true`，不做部分回滚。全部通过才原地撤销。

### 6.2 可原地撤销的操作

| 类型 | 方式 | 阻止条件 |
|------|------|----------|
| OUTLINE / EPISODE_SCRIPT | 用 `pre` 文本新建回滚版本 | 应用后目标文本又被改写 |
| SCENE / SHOT / CHARACTER_EDIT | 字段写回 `pre`；角色记录版本；镜头有分镜资产时新建回滚版本 | 字段被后续修改，或分镜资产版本已更新 |
| SHOT_DELETE | 按 `pre` 快照重建镜头、恢复原位置与编号；素材仅在无更新版本时恢复 | 已生成新素材或引用链已变化 |
| SHOT_CREATE | 删除新建镜头并重排编号 | 该镜头已生成素材或被引用 |
| SCENE_CREATE | 删除新建场景 | 场景内已有镜头/素材 |
| CHARACTER_CREATE | 删除新建角色 | 已被对白/定妆照引用 |
| STORY_ASSET（new/update） | 删除无引用新设定 / 字段写回 `pre` | 已被章节/角色引用 |
| GENERATION | 不原地撤销（费用已发生） | 始终阻止，交给反向变更集说明 |

### 6.3 `rollback_change_set`

```python
with transaction.atomic():
    play = select_for_update(...)
    change_set = select_for_update(...)
    if change_set.status != APPLIED: raise ChangeSetConflict(...)
    if play.status not in APPLICABLE_STATUSES: raise ChangeSetConflict(...)
    blockers = direct_rollback_blockers(change_set)  # 目标变更/下游素材/引用/结构不可恢复
    if blockers:
        raise ChangeSetConflict("无法直接撤销", blockers)
    for p in reversed(proposals.order_by("position")):
        rollback_one(p)  # 文本新版本、字段回写、结构重建/删除
    proposals.update(status=ProposalStatus.ROLLED_BACK)
    change_set.status = ROLLED_BACK
    change_set.rolled_back_by, rolled_back_at = user, now()
    change_set.result["rollback"] = {"proposal_ids": [...], "at": now().isoformat()}
```

- **冲突检测**：文本比较当前最新 asset id 与 `post.asset_id`；字段比较当前值与 `post.fields`。任一不同 → 409，列出冲突提案与目标，不做部分回滚。
- **逆序执行**：后应用的先回滚。
- **审计**：子提案状态 `ROLLED_BACK`；`applied_snapshot` 保留；ReviewLog 不删除；回滚事件写入 `change_set.result.rollback`。

### 6.4 反向变更集出口

直接撤销被阻止时，`POST /api/assistant/change-sets/{id}/inverse/` 创建一个新的 `PENDING` 变更集：

- 字段/文本 → 反向编辑（写回 `pre` 值）；
- 删镜头 → 按快照重建（标注不可恢复的素材/引用）；
- 新增 → 删除（有引用则标注需人工处理）；
- `GENERATION` → 不逆向（费用已发生），在 `summary` 中说明。

反向变更集与普通变更集走同一套预览/审批/应用；用户看到一张反向卡片，确认后才执行，不做隐式写入。

## D7 API 与兼容

### 7.1 ViewSet

`AssistantChangeSetViewSet`（List/Retrieve + actions）：

- `get_queryset`：`play_id__in=get_accessible_play_ids(user)`；支持 `play / session / status` 查询参数。
- `apply` / `discard` / `rollback` / `inverse`：`self.get_object()` 无权限 404；业务错误按 `ChangeSetError.status_code` 返回，响应带 `problems` / `blockers`。
- `preview`：只读聚合。

### 7.2 子提案可见性

`AssistantProposalViewSet.get_queryset` 默认排除 `change_set__isnull=False` 的提案；`?include_change_set=true` 时包含。原因：旧前端会把子提案渲染成独立卡片，单条 apply 会被 409 拒绝，体验断裂。开关默认关闭，因此未启用变更集时无行为变化；启用后前端必须消费 `/change-sets/`。

### 7.3 序列化

`AssistantChangeSetSerializer`：

- 列表：`id / play / session / summary / status / proposal_count / impacted_asset_count / created_at / applied_at`。
- 详情：额外 `proposals`（复用 `AssistantProposalSerializer`，按 position 排序）、`cost_estimate`、`result`。
- `AssistantProposalSerializer` 增加 `change_set`、`position`（只读）。

## D8 Agent 工具

```python
@tool("propose_change_set",
      "把多条内容修改合并为一个原子变更集：一次预览、一次审批、全有或全无；"
      "适用于跨场景/镜头/角色的协同修改。生成请求固定最后执行，异步失败不回滚内容",
      {"operations": {"type": "array", "minItems": 2, "maxItems": 20,
                      "items": {"type": "object",
                                "properties": {"kind": {"type": "string", "enum": SUPPORTED_KIND_NAMES},
                                               "args": {"type": "object", "additionalProperties": {}}},
                                "required": ["kind", "args"]}},
       "summary": _SUMMARY},
      ["operations", "summary"])
def propose_change_set(ctx, operations, summary):
    if not _change_sets_enabled():
        raise ToolError("变更集未启用")
    try:
        cs = create_change_set(ctx.session, ctx.message, operations, summary)
    except ChangeSetError as exc:
        raise ToolError(str(exc)) from exc
    return {"change_set_id": cs.pk, "status": cs.status,
            "proposal_ids": list(cs.proposals.order_by("position").values_list("pk", flat=True)),
            "impacted_asset_count": len(cs.impacted_asset_ids or []),
            "cost_estimate": cs.cost_estimate,
            "note": "变更集需用户整体确认后一次应用；请勿声称已修改"}
```

- `tool_specs()`：`ENABLE_CHANGE_SETS` 关闭时过滤该工具。
- `runner.system_prompt`：开关开启时追加提示；关闭时零改动。
- 操作数量下限 2：单条修改走原有 `propose_*`，避免用变更集包装单条 CRUD。
- 工具返回 `change_set_id` 后，本轮 proposals 列表仍会通过 `ctx.proposals` 推给前端？`create_change_set` 直接建提案，不经过 `_proposed`；需要把子提案加入 `ctx.proposals`，或前端从 change set 详情读取。设计：工具把子提案 append 到 `ctx.proposals`，但前端应按 `change_set` 去重。

## D9 配置与迁移

- `application/settings.py`：`ENABLE_CHANGE_SETS = _env("ENABLE_CHANGE_SETS", "false")...`
- `conf/env.example.py`：同步键与注释。
- 迁移 `0031_assistant_change_set`：新表 + `change_set/position/applied_snapshot` + `ProposalStatus` choices（choices 变更不改 schema）。
- 既有数据：`change_set` 为 null，`position=0`，`applied_snapshot={}`，行为不变。

## D10 风险与取舍

| 风险 | 取舍 |
|------|------|
| 变更集操作触碰 11 个现有工具 | 不复制校验：`proposal_ops` 直接复用工具 handler，工具输出/测试完全不变，用现有 proposal 测试做回归门 |
| 长事务 | 限制 20 条；预览不锁；apply 预检后事务内只做写入；锁顺序固定 |
| `apply_proposal` 内已有 `select_for_update` + 嵌套事务 | 外层事务 + 内层 savepoint，失败整体回滚；不改单提案语义 |
| 回滚不是"删除版本"而是"新建回滚版本" | 保留完整审计链；文本资产版本只增不删，符合既有资产模型 |
| 结构变更可能已有下游素材 | 回滚时按目标状态判定；可安全恢复则原地撤销，否则 409 + 反向变更集；不假装能撤销已生成媒体 |
| 生成异步失败 | 内容事务不回滚；TaskRecord 状态与既有重试入口承接，变更集详情聚合任务状态 |
| 旧前端兼容 | 开关默认关闭；启用后 `/proposals/` 默认隐藏子提案，前端需同步接入 change-sets |
| 自动审批 | 变更集内强制 `auto_approve=False`；整组人工审批，避免单条自动应用破坏原子性 |
