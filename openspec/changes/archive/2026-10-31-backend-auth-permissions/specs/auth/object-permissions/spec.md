# Spec Delta

## Purpose

定义对象级权限——Play 归属隔离，用户只能操作自己创建或被授权的 Play 及其子实体。通过 DRF 自定义 Permission 类实现。

## ADDED Requirements

### Requirement: Play 归属隔离

系统 SHALL 确保 producer 只能读取、更新、删除自己 created_by 的 Play。admin 可以访问全部 Play。editor 和 viewer 只能访问被授权的 Play。

#### Scenario: producer 访问自己的 Play

- **WHEN** producer A 请求 GET /api/plays/{play_id}/，该 Play 的 created_by 为 A
- **THEN** 系统返回该 Play 的详情

#### Scenario: producer 访问他人的 Play

- **WHEN** producer A 请求 GET /api/plays/{play_id}/，该 Play 的 created_by 为 producer B
- **THEN** 系统返回 403 Forbidden

### Requirement: 子实体继承 Play 权限

系统 SHALL 对 Episode、Scene、Shot、Asset、Character 等子实体应用与所属 Play 相同的权限规则。子实体的权限通过其所属 Play 的 created_by 或 authorized_users 判定。

#### Scenario: editor 编辑被授权 Play 的场景

- **WHEN** editor 用户请求 PATCH /api/scenes/{scene_id}/，该 Scene 所属 Play 的 authorized_users 包含该 editor
- **THEN** 系统允许更新该 Scene

#### Scenario: editor 编辑未授权 Play 的场景

- **WHEN** editor 用户请求 PATCH /api/scenes/{scene_id}/，该 Scene 所属 Play 未授权给该 editor
- **THEN** 系统返回 403 Forbidden

### Requirement: 自定义 Permission 类

系统 SHALL 提供以下 DRF Permission 类：
- IsAdminOrProducer：仅 admin 和 producer 可操作（用于 Play 创建）
- IsOwnerOrAdmin：仅 Play 的 created_by 或 admin 可操作（用于 Play 更新/删除）
- IsPlayAuthorizedOrAdmin：通过 Play 的 created_by 或 authorized_users 或 admin 判定（用于子实体操作）
- IsAdminOnly：仅 admin 可操作（用于 AIProvider、DistributionChannel 管理）

#### Scenario: IsOwnerOrAdmin 应用

- **WHEN** Play 的 delete 操作应用 IsOwnerOrAdmin 权限类
- **THEN** 仅 created_by 用户和 admin 可以删除该 Play

### Requirement: Play 授权管理

系统 SHALL 提供 POST /api/plays/{id}/authorize/ 端点（仅 Play 的 created_by 或 admin 可调用），将指定用户加入该 Play 的 authorized_users。

#### Scenario: 授权 editor 访问 Play

- **WHEN** producer A 调用 authorize 端点将 editor B 加入 Play 的 authorized_users
- **THEN** editor B 后续可以读取和编辑该 Play 的内容
