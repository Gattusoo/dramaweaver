# auth/rbac-roles Specification

## Purpose
定义 RBAC 角色体系——4 个角色（admin / producer / editor / viewer）及其权限映射，控制用户对 API 资源的操作粒度。

## Requirements

### Requirement: 角色定义

全局身份 SHALL 只分两层：平台管理员（`is_platform_admin` 标记）与普通用户。普通用户注册即可创建 Play。业务内容的访问权 SHALL 全部由剧内成员表（见 `auth/membership`）决定，SHALL NOT 存在 producer/editor/viewer 全局角色。现有全局角色数据迁移 SHALL 把 `role=admin` 用户回填为平台管理员标记，其余角色的业务含义迁移到剧内成员表。

平台管理员的职责 SHALL 限于运营与审核：管理用户（封禁/重置密码）、维护目录与模板、查看全站统计、经审核通道只读查看任意 Play、冻结/解冻 Play；SHALL NOT 具备修改或删除用户内容的权限（需要改内容时由属主将其临时加为成员）。审核查看、冻结/解冻 SHALL 写审计日志。

#### Scenario: 注册用户建剧

- **WHEN** 新注册用户（无平台管理员标记）POST /api/plays/
- **THEN** 创建成功并成为该剧 owner 成员

#### Scenario: 全局 editor 角色退役

- **WHEN** 存量 `role=editor` 用户对未加入的剧发起请求
- **THEN** 判定只看剧内成员表；无成员行即无权限，全局角色不再产生任何业务权限

#### Scenario: 平台管理员标记迁移

- **WHEN** 迁移执行时用户 `role=admin`
- **THEN** 该用户获得 `is_platform_admin=True`，平台管理端点照常可用

#### Scenario: 平台管理员不能修改用户内容

- **WHEN** 平台管理员（非成员）尝试对某剧的剧本内容发起写操作
- **THEN** 返回 403；其只读审核查看经专用端点进行且落审计日志

#### Scenario: 角色权限映射

- **WHEN** 系统初始化权限体系
- **THEN** 平台管理员拥有平台管理端点权限但无业务内容写权限；业务权限全部由剧内成员表按 owner/editor/viewer 三层映射（view=成员、edit=owner/editor、manage=owner）

#### Scenario: 属主被降级

- **WHEN** 某剧属主（owner 成员）转让属主身份后
- **THEN** 其权限随剧内角色收缩（转让后为普通成员或退出），对原剧不再具备 manage 层权限

### Requirement: 角色与 Play 创建权限

系统 SHALL 仅允许 admin 和 producer 角色创建 Play。editor 和 viewer 角色无法创建 Play。

#### Scenario: producer 创建 Play

- **WHEN** producer 用户提交创建 Play 请求
- **THEN** Play 创建成功，created_by 设为该用户

#### Scenario: viewer 尝试创建 Play

- **WHEN** viewer 用户提交创建 Play 请求
- **THEN** 系统返回 403 Forbidden
