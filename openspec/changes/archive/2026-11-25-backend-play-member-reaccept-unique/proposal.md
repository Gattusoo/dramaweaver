# Proposal: 被移除成员重新受邀后接受 500（成员行唯一约束冲突）

> 由前端会话在 `frontend-play-membership-consumption` 5.1 真实后端验收中发现并按「后端改动落后端 openspec，由后端实现」惯例立项：只写规划文档，不改 .py / 迁移。前端对应变更：`shortplayweb/openspec/changes/frontend-play-membership-consumption`。

## Why

真实后端验收（隔离 Django + 临时 sqlite，2026-11-25）复现：

1. owner 邀请用户 U 为 editor，U 接受 → 建 active 成员行；
2. owner 移除 U（`PlayMember.status` 置 `removed`，行保留）；
3. owner 再次邀请 U（`POST /api/plays/{id}/invite/` 返回 201），U 接受 → **HTTP 500**，响应 `{"code":5000,"msg":"服务器内部错误"}`。

根因在 `apps/creation/views/play.py` 的 `accept_invitation`（约 213-222 行）：

```python
with transaction.atomic():
    invitation.status = InvitationStatus.ACCEPTED
    invitation.save(update_fields=["status"])
    PlayMember.objects.filter(
        play=invitation.play, user_id=request.user.pk
    ).update(status=MemberStatus.REMOVED)
    PlayMember.objects.create(
        play=invitation.play, user_id=request.user.pk, role=invitation.role,
        status=MemberStatus.ACTIVE, ...
    )
```

`PlayMember` 有 `UniqueConstraint(fields=["play", "user"])`（`models/membership.py:50-52`）。`update(status=REMOVED)` 只改状态不删行，随后 `create` 同 (play, user) → `IntegrityError` → 500。

影响：被移除成员**永远无法重新加入**该剧（成员生命周期不可逆），邀请-接受制的「重新邀请」语义缺失；前端成员页对此只能显示通用「服务器错误」，无法提示可重试。真实后端全量验收的其他 39 项均通过，该缺陷是阻断任务 5.1 闭环的唯一后端问题。

## What Changes

- `accept_invitation`（普通邀请路径）改为按 `(play, user)` upsert 成员行：
  - 已有行（含 `removed`）→ `role=invitation.role`、`status=active`、`accepted_at=now`、`invited_at=invitation.created_at`；
  - 无行 → 新建；
  - 保持事务内「邀请置 ACCEPTED + 成员行激活 + 审计」原子性。
- 保留 `_deactivate_removed` 对重新激活成员的历史提案不追溯（重新加入后旧提案仍为 STALE，不复活）。
- 补回归测试：邀请 → 接受 → 移除 → 再邀请 → 接受，断言 200、单行 `(play,user)`、role 与邀请一致、status active、审计新增 `member_accept`。
- `docs/API.md` 邀请/接受段落补「被移除成员可重新受邀加入」语义。

## Non-goals

- 不删除成员行（保留历史与审计关联），不改唯一约束。
- 不改属主转让路径（`_accept_transfer` 用 `update`，不涉及 create）。
- 不改邀请上限/过期/每日限额逻辑。
- 不新增迁移（现有唯一约束与列足够）。

## Capabilities

- `auth/membership`（MODIFIED：邀请接受制成员生命周期——补「被移除成员可重新受邀加入」场景）

## Impact

- `apps/creation/views/play.py`：`accept_invitation` 普通邀请分支。
- 测试：`apps/creation/tests/` 中成员体系用例新增重新加入场景。
- 无 API 形状变化；前端无需改动（`PlayAccessPage` 已支持重新邀请同一用户 ID）。