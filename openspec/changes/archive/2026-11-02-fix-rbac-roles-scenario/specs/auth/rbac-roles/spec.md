# Spec Delta

## MODIFIED Requirements

### Requirement: 保留至少一个管理员

系统 SHALL 拒绝降级最后一个有效 admin（返回 400），避免无人可变更角色。

#### Scenario: 降级最后一个管理员被拒绝

- **WHEN** admin 用户将唯一一个 role=admin 的用户降为 viewer
- **THEN** 系统返回 400 Bad Request，该用户仍为 admin
