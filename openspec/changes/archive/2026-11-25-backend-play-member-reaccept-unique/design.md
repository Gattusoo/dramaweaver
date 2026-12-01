# Design: 被移除成员重新加入的成员行激活

## 决策 D1：accept 路径用 update_or_create，而不是删行重建

`PlayMember` 的 `(play, user)` 唯一约束是成员身份的单行模型（owner 行镜像 `created_by` 也依赖它）。接受邀请时应把该用户的成员行「激活/改角色」，而不是删除历史行再插入：

```python
with transaction.atomic():
    invitation.status = InvitationStatus.ACCEPTED
    invitation.save(update_fields=["status"])
    PlayMember.objects.update_or_create(
        play=invitation.play, user_id=request.user.pk,
        defaults={
            "role": invitation.role,
            "status": MemberStatus.ACTIVE,
            "invited_at": invitation.created_at,
            "accepted_at": timezone.now(),
        },
    )
    _audit(...)
```

`update_or_create` 在 `create()` 与 `update()` 两个分支都经过唯一约束；由于键就是约束列，不会触发冲突。保留原 `update(status=REMOVED)` 再 create 的写法被直接替换。

备选方案与取舍：

| 方案 | 结论 |
| --- | --- |
| 删除旧行后 create | ❌ 丢失成员加入历史与审计关联；`_deactivate_removed` 等按行查询的历史语义受影响 |
| `save(update_fields=...)` 手写分支 | 可用但重复约束键逻辑；`update_or_create` 更直白 |
| 把唯一约束改为 `(play,user,status)` | ❌ 会产生同用户多条 active 行，破坏权限判定唯一性 |

## 决策 D2：重新加入不复活旧提案

移除时 `_deactivate_removed` 已把该用户在该剧的 PENDING 提案置 `STALE`。重新加入是新的成员周期，不回溯已作废提案（避免旧上下文悄悄生效）；重新加入后可凭新提案继续。会话历史按既有语义可读，新消息以 active 成员身份恢复写入能力。

## 决策 D3：并发与上限

- `update_or_create` 位于既有 `transaction.atomic()` 内；同一邀请被并发接受时，`invitation.status` 已先置 ACCEPTED，但当前实现没有对邀请行加锁——本次不扩大改动范围（既有行为），仅在任务 1.3 记录该风险供后续加锁评估。
- 成员上限检查在激活前统计 active 行数；`removed` 行不计入，重新加入不会虚增上限。

## 测试策略

- 新增后端用例覆盖完整生命周期：invite(editor) → accept → remove → invite(editor) → accept，断言：
  - 两次 accept 均 200，第二次 detail=已加入；
  - 该剧该用户仅一行，status=active，role 为第二次邀请角色（可覆盖 editor→viewer 改角色）；
  - `accepted_at` 更新；`invited_at` 为第二次邀请时间；
  - 审计含两条 `member_accept`（同一 target 不同 invitation）；
  - 成员列表只回显一行。
- 回归：既有成员/邀请/转让用例全绿；移除后旧提案保持 STALE。

## 风险

- 极低：改动集中在单一路径，且只替换写库写法；接口形状不变。
- 前端已按「重新邀请同一 user_id」提交，无兼容问题。