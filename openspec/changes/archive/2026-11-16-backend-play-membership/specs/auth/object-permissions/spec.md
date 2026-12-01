# Spec Delta

## MODIFIED Requirements

### Requirement: Play 归属隔离

系统 SHALL 以剧内成员表（PlayMember，status=active）作为 Play 及其子实体权限的唯一判定来源：view 层要求 active 成员；edit 层要求 owner 或 editor；manage 层要求 owner。权限判定 SHALL NOT 参考全局角色（平台管理员标记不赋予业务接口访问权）。平台管理员对任意剧的查看 SHALL 走专用审核端点并强制写审计日志，SHALL NOT 经业务 ViewSet 放行。

#### Scenario: producer 访问自己的 Play

- **WHEN** 某用户请求 GET /api/plays/{play_id}/，该 Play 有该用户的 owner 成员行
- **THEN** 系统返回该 Play 的详情

#### Scenario: producer 访问他人的 Play

- **WHEN** 用户 U 请求 GET /api/plays/{play_id}/，该剧无 U 的 active 成员行（无论 U 的全局身份）
- **THEN** 系统返回 403 Forbidden

#### Scenario: 平台管理员经业务接口被拒

- **WHEN** 平台管理员请求 GET /api/plays/{id}/（非成员）
- **THEN** 返回 403；其审核查看走 GET /api/admin/plays/{id}/review/ 且落审计日志

#### Scenario: 冻结剧拒绝生成与发布

- **WHEN** 剧被平台管理员冻结，属主成员触发生成或发布任务
- **THEN** 返回业务码 4003 并附冻结原因；解冻后恢复

### Requirement: 子实体继承 Play 权限

系统 SHALL 对 Episode、Scene、Shot、Asset、Character 等子实体应用与所属 Play 相同的成员表权限规则。子实体的权限通过其所属 Play 的 PlayMember（status=active）判定。

#### Scenario: editor 编辑被授权 Play 的场景

- **WHEN** editor 成员请求 PATCH /api/scenes/{scene_id}/，该 Scene 所属 Play 有该成员的 active 行
- **THEN** 系统允许更新该 Scene

#### Scenario: editor 编辑未授权 Play 的场景

- **WHEN** viewer 成员请求 PATCH /api/scenes/{scene_id}/，或成员被移除后请求其曾编辑的场景
- **THEN** 系统返回 403 Forbidden

### Requirement: 自定义 Permission 类

系统 SHALL 提供以下 DRF Permission 类（判定全部基于剧内成员表，SHALL NOT 含全局角色分支）：

- IsPlayAuthorizedOrAdmin：解析所属 Play 后按 view / edit / manage 三层判定（view=active 成员、edit=owner/editor、manage=owner）；ViewSet 通过 manage_actions 声明哪些 action 需要 manage 层。用于 Play 及其子实体
- IsAdminOnly：仅平台管理员可操作（用于 AIProvider、DistributionChannel、审核通道等平台管理端点族）
- AssetLibraryPermission：公共素材所有认证用户可读；私有素材仅 owner（素材属主）可读可写；公共化需走审核（结构预留）

写入时请求体中所有指向 Play 树的外键（play/episode/scene/shot/character/upstream/downstream/video_asset/subtitle_track）都须通过对应层的权限校验。

#### Scenario: Play 删除

- **WHEN** 用户请求 DELETE /api/plays/{id}/
- **THEN** 仅该剧 owner 成员可以删除；editor/viewer 成员与平台管理员均返回 403

#### Scenario: 素材库按属主判定

- **WHEN** 非属主用户请求读取他人私有素材
- **THEN** 返回 403；公共素材所有认证用户可读；平台管理员不再天然可写他人素材

## REMOVED Requirements

### Requirement: Play 授权管理

原 `authorized_users` 无角色授权字段 SHALL 由剧内成员表（`auth/membership` 的邀请-接受制生命周期）取代；原 authorize/revoke 端点 SHALL 退役（410）。

#### Scenario: 授权 editor 访问 Play

- **WHEN** 属主邀请 editor 用户且对方接受
- **THEN** 该用户获得该 Play 的 active editor 成员行，后续可以读取和编辑该 Play 的内容（通过成员生命周期端点，非原 authorize 端点）
