# Spec Delta

## Purpose

定义 RBAC 角色体系——4 个角色（admin / producer / editor / viewer）及其权限映射，控制用户对 API 资源的操作粒度。

## ADDED Requirements

### Requirement: 角色定义

系统 SHALL 定义 4 个角色：
- admin：全部操作权限，可管理用户和供应商配置
- producer：创建 Play、管理自己的 Play 及其子实体、启动/控制生产流水线
- editor：编辑被授权 Play 的剧本、分镜、素材，不能删除 Play 或修改 Play 配置
- viewer：只读访问被授权的 Play 及其内容

#### Scenario: 角色权限映射

- **WHEN** 系统初始化角色权限
- **THEN** admin 拥有全部 model 的全部操作权限；producer 拥有 Play 的 create/read/update/delete（限自己的）和子实体的全部操作；editor 拥有 Play 的 read（限被授权的）和 Scene/Shot/Asset 的 update；viewer 拥有 Play 的 read（限被授权的）

### Requirement: 角色变更

系统 SHALL 仅允许 admin 用户变更其他用户的角色。角色变更通过 PUT /api/auth/users/{id}/role/ 端点实现。

#### Scenario: admin 变更角色

- **WHEN** admin 用户将 user B 的 role 从 viewer 改为 producer
- **THEN** user B 的 role 更新为 producer，立即获得 producer 权限

#### Scenario: 非 admin 尝试变更角色

- **WHEN** producer 用户尝试变更其他用户的角色
- **THEN** 系统返回 403 Forbidden

### Requirement: 角色与 Play 创建权限

系统 SHALL 仅允许 admin 和 producer 角色创建 Play。editor 和 viewer 角色无法创建 Play。

#### Scenario: producer 创建 Play

- **WHEN** producer 用户提交创建 Play 请求
- **THEN** Play 创建成功，created_by 设为该用户

#### Scenario: viewer 尝试创建 Play

- **WHEN** viewer 用户提交创建 Play 请求
- **THEN** 系统返回 403 Forbidden
