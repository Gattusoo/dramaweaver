# Proposal

## Why

`openspec validate --specs` 对 `auth/rbac-roles` 报 ERROR：`requirements[1].scenarios: Requirement must have at least one scenario`——"保留至少一个管理员"需求缺少 `#### Scenario` 验证点。该需求的行为已在实现中落地（`dvadmin/system/views/auth.py` 的角色变更端点拒绝降级最后一个管理员并返回 400，`apps/creation/tests/test_rbac.py` 有对应回归断言），补一个 Scenario 使 spec 合规、行为可验证。

## What Changes

- `auth/rbac-roles` spec 的"保留至少一个管理员"需求新增 Scenario：降级最后一个管理员被拒绝
- 纯 spec 文档修复，无代码/接口/行为变更

## Non-goals

- 不改动 RBAC 行为或任何端点
- 不新增需求、不删除需求，仅补全既有需求的验证点

## Capabilities

### Modified Capabilities

- `auth/rbac-roles`：补全"保留至少一个管理员"需求的 Scenario 验证点，消除 `validate --specs` 的 ERROR
