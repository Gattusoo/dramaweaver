# auth/membership Specification

## Purpose
定义短剧成员制权限架构：PlayMember 三级角色（owner/editor/viewer，active 成员行是判定唯一来源）、邀请接受制加入、属主转让发起-接受、注销校验与审计日志；平台管理员跨剧查看走审核通道（review/freeze/unfreeze），全局身份不天然获得业务访问权。

## Requirements

### Requirement: 剧内成员表

系统 SHALL 以 `PlayMember`（play / user / role ∈ {owner, editor, viewer} / status ∈ {invited, active, removed}，(play, user) 唯一）作为剧内权限的唯一来源。owner 行 SHALL 与 `Play.created_by` 保持一致；属主转让 SHALL 在同一事务内更新两者。系统 SHALL 在 `authorized_users` 存量数据迁移时为每个被授权用户创建 `role=editor, status=active` 的成员行（不静默降权），迁移完成后 SHALL NOT 再读取 `authorized_users`。

#### Scenario: 成员三层判定

- **WHEN** role 分别为 owner / editor / viewer 的用户对所属剧发起请求
- **THEN** owner 具备 view / edit / manage 三层权限；editor 具备 view / edit；viewer 仅 view

#### Scenario: 非成员无权限

- **WHEN** 非成员用户（含平台管理员）经业务接口访问该剧
- **THEN** 全部返回 403（平台管理员的跨剧查看走审核通道，不经业务接口）

#### Scenario: 存量迁移不降权

- **WHEN** 迁移执行时某剧 `authorized_users` 含用户 U
- **THEN** U 获得 `role=editor, status=active` 成员行，迁移前的可写能力保持不变

### Requirement: 邀请接受制成员生命周期

成员加入 SHALL 采邀请-接受制：仅 owner 可发起邀请，被邀人显式接受后才创建 active 成员行。邀请 SHALL 7 天过期；每剧成员数与每日邀请数 SHALL 受配置上限约束。成员退出或被移除后：其在该剧的助手会话 SHALL 转为只读，待处理提案 SHALL 批量作废，已在运行的任务 SHALL 不被中断。属主转让 SHALL 仅可转让给现有 active editor 且需对方接受，转让与成员移除 SHALL 写审计日志。账号注销前 SHALL 先转让或删除其属主剧。

被移除成员 SHALL 可重新受邀加入同一剧组。接受邀请 SHALL 按 `(play, user)` 就地激活成员行（已有行含 `removed` 时更新 role / status / accepted_at / invited_at，无行时新建），SHALL NOT 删除历史成员行，SHALL NOT 因唯一约束返回 5xx。重新加入 SHALL NOT 复活该用户此前已作废（STALE）的提案。

#### Scenario: 邀请未接受无权限

- **WHEN** owner 邀请用户 U，U 未接受
- **THEN** U 对该剧无任何权限；7 天后邀请过期，接受端点返回 409

#### Scenario: 超出邀请或成员上限

- **WHEN** 每日邀请数或成员数达到配置上限
- **THEN** 再发邀请返回 429

#### Scenario: 成员退出后的处置

- **WHEN** active 成员 U 退出或被移除
- **THEN** U 的历史会话可读、新消息 403、待处理提案全部置为 expired、运行中任务跑完

#### Scenario: 属主转让

- **WHEN** owner 把剧转让给 active editor E 且 E 接受
- **THEN** E 成为 owner（created_by 与成员行同事务更新）、原属主降为普通成员或退出，审计日志记录双方

#### Scenario: 被移除成员重新受邀加入

- **WHEN** owner 移除成员 U 后再次邀请 U，U 接受
- **THEN** 返回 200；`(play, user)` 仅一行且 status=active、role 为最新邀请角色、accepted_at 刷新；不产生 500；重新加入不改变旧提案的 STALE 状态
