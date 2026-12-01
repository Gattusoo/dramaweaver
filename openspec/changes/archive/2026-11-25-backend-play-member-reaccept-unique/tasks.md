# Tasks

## 1. 接受邀请路径修复

- [x] 1.1 `apps/creation/views/play.py` `accept_invitation` 普通邀请分支：删去 `filter(...).update(status=REMOVED)` + `create` 组合，改为 `PlayMember.objects.update_or_create(play=..., user_id=..., defaults={role, status=ACTIVE, invited_at, accepted_at})`，保持在原 `transaction.atomic()` 内
  - 验证：邀请 → 接受 → 移除 → 再邀请 → 接受，两次均 200；第二次不再 500
- [x] 1.2 重新加入语义：单行 `(play,user)` 的 role 更新为最新邀请角色、status=ACTIVE、accepted_at/invited_at 刷新；`removed` 行被就地激活而非新增行
  - 验证：数据库仅一行；成员列表仅一行；role 与第二次邀请一致
- [x] 1.3 风险登记：接受邀请并发场景未对 `PlayInvitation` 行加锁（既有行为）；在测试注释中说明，后续如需强一致再评估 `select_for_update`
  - 验证：设计文档 D3 与测试注释一致

## 2. 回归测试

- [x] 2.1 `apps/creation/tests/` 新增「移除后可重新加入」用例（覆盖 editor 再次邀请、角色改为 viewer 两种）
  - 验证：pytest 目标用例通过
- [x] 2.2 既有成员体系用例全绿：邀请未接受无权限、成员上限 429、过期邀请 409、移除后提案 STALE、转让发起/接受
  - 验证：`pytest apps/creation/tests/test_play_membership*.py`（或既有等价文件）通过
- [x] 2.3 审计：重新加入写新的 `member_accept`（target 为第二次邀请），不覆盖首次记录
  - 验证：AuditLog 两条记录，invitation target 不同

## 3. 文档

- [x] 3.1 `docs/API.md`：`/plays/{id}/invite/` 与 `/plays/invitations/accept/` 段落补「被移除成员可重新受邀加入；成员行就地激活」
  - 验证：文档抽查与实现一致