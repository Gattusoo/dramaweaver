# Proposal

## Why

数据模型已建立但无鉴权体系。B 端平台需要完整的身份认证和权限控制：用户登录获取 token、不同角色看到不同功能、用户只能操作自己的短剧。JWT 适配 React SPA 前端，RBAC + 对象级权限保障数据隔离。

## What Changes

- 集成 djangorestframework-simplejwt 实现 JWT 认证（access + refresh token）
- 定义 4 个 RBAC 角色：admin / producer / editor / viewer
- 为 Play 及其子实体实现对象级权限（用户只能操作自己创建的 Play）
- 创建 DRF 自定义 Permission 类（IsProducerOrReadOnly / IsOwnerOrAdmin 等）
- 扩展 User 模型增加 role 字段和 profile 信息
- 提供 /api/auth/ 端点：login / refresh / logout / register / me
- 配置 DRF 全局认证和权限默认值

## Capabilities

### New Capabilities

- `auth/jwt-authentication`: JWT 认证——access token 签发与刷新、token 黑名单（logout）、注册与登录端点、当前用户信息端点
- `auth/rbac-roles`: RBAC 角色体系——4 个角色（admin 全权 / producer 创建管理短剧 / editor 编辑剧本素材 / viewer 只读），角色与权限映射，角色变更接口
- `auth/object-permissions`: 对象级权限——Play 归属隔离（created_by），producer 只能操作自己的 Play，editor 只能编辑被授权的 Play，admin 可操作全部，DRF 自定义 Permission 类

### Modified Capabilities

无（新增鉴权层，不修改 data-model 的实体定义）

## Impact

- **代码**: `shortplay/permissions.py`（权限类，新增）、`shortplay/serializers.py`（AuthSerializer）、`shortplay/views.py`（AuthViewSet）
- **模型**: User 模型扩展 role 字段
- **配置**: settings.py（SIMPLE_JWT 配置、DRF DEFAULT_AUTHENTICATION_CLASSES / DEFAULT_PERMISSION_CLASSES）、pyproject.toml（djangorestframework-simplejwt）
- **依赖**: djangorestframework-simplejwt
- **前置**: backend-data-model
