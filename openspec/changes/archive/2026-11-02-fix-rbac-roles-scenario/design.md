# Design

## Context

"保留至少一个管理员"需求已在实现中满足：`dvadmin/system/views/auth.py` 的角色变更端点（PUT /api/auth/users/{id}/role/）在校验降级时统计 `role=admin` 用户数，若目标用户是最后一个有效 admin 则返回 400 `"不能降级最后一个管理员"`。`apps/creation/tests/test_rbac.py` 已有对应回归断言（降级最后一个 admin 返回 400）。

## Decisions

- 仅补 spec 的 Scenario 验证点，与既有实现行为一致，无任何实现变更
- Scenario 断言：降级最后一个 admin 返回 400，且该用户仍为 admin

## Risks

- 无。spec 与现有实现对齐，仅消除 `validate --specs` 的 ERROR。
