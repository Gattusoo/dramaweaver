# Tasks

## 1. 依赖与配置

- [x] 1.1 添加 djangorestframework-simplejwt 到 pyproject.toml
- [x] 1.2 settings.py 配置 SIMPLE_JWT（token 生命周期、黑名单）
- [x] 1.3 settings.py 配置 DRF DEFAULT_AUTHENTICATION_CLASSES / DEFAULT_PERMISSION_CLASSES
- [x] 1.4 运行 uv sync 安装依赖

## 2. User 模型扩展

- [x] 2.1 创建 CustomUser(AbstractUser) 增加 role 字段（choices: admin/producer/editor/viewer）
- [x] 2.2 settings.py 设置 AUTH_USER_MODEL = 'shortplay.User'
- [x] 2.3 Play 模型增加 authorized_users M2M 字段（关联 User, blank=True）
- [x] 2.4 生成并运行迁移

## 3. JWT 端点

- [x] 3.1 实现 POST /api/auth/register/（注册 + 返回 token）
- [x] 3.2 实现 POST /api/auth/login/（验证 + 返回 token）
- [x] 3.3 实现 POST /api/auth/refresh/（刷新 access token）
- [x] 3.4 实现 POST /api/auth/logout/（refresh token 加黑名单）
- [x] 3.5 实现 GET /api/auth/me/（当前用户信息）
- [x] 3.6 配置 URL 路由

## 4. RBAC 角色

- [x] 4.1 定义角色权限映射（admin/producer/editor/viewer）
- [x] 4.2 实现 PUT /api/auth/users/{id}/role/（admin 变更角色）
- [x] 4.3 角色验证：viewer/editor 不能创建 Play

## 5. 对象级权限

- [x] 5.1 创建 shortplay/permissions.py
- [x] 5.2 实现 IsAdminOrProducer
- [x] 5.3 实现 IsOwnerOrAdmin
- [x] 5.4 实现 IsPlayAuthorizedOrAdmin
- [x] 5.5 实现 IsAdminOnly
- [x] 5.6 为各 ViewSet 配置对应 permission_classes
- [x] 5.7 实现 POST /api/plays/{id}/authorize/（授权用户访问 Play）

## 6. 验证

- [x] 6.1 测试注册/登录/刷新/登出流程
- [x] 6.2 测试 4 个角色的权限边界
- [x] 6.3 测试 Play 归属隔离
- [x] 6.4 测试子实体继承权限
- [x] 6.5 测试 authorize 端点

## 依赖关系

- 前置: backend-data-model
- 后续: backend-ai-gateway, backend-pipeline-engine
