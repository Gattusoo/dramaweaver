# Design

## Overview

为 B 端平台提供完整的 JWT 认证和 RBAC 权限体系。基于 SimpleJWT 实现无状态鉴权，4 个角色控制功能粒度，对象级权限保障 Play 归属隔离。

## 架构

    React SPA
      | Authorization: Bearer <access_token>
      v
    +----------------------------------+
    | DRF Authentication Layer         |
    |  SIMPLE_JWT                       |
    |  - JWTAuthentication (全局默认)   |
    |  - access: 15min / refresh: 7d   |
    +------------------+---------------+
                       | request.user
                       v
    +----------------------------------+
    | DRF Permission Layer             |
    |  - IsAdminOrProducer             |
    |  - IsOwnerOrAdmin                |
    |  - IsPlayAuthorizedOrAdmin       |
    |  - IsAdminOnly                   |
    +------------------+---------------+
                       | allowed?
                       v
    +----------------------------------+
    | ViewSet / Business Logic         |
    +----------------------------------+

## 关键设计决策

### 1. User 模型扩展方式

通过继承 AbstractUser 创建 CustomUser 模型，增加 role 字段（CharField choices）。需要在 settings.py 中设置 AUTH_USER_MODEL。

### 2. JWT 配置

- SIMPLE_JWT_ACCESS_TOKEN_LIFETIME = timedelta(minutes=15)
- SIMPLE_JWT_REFRESH_TOKEN_LIFETIME = timedelta(days=7)
- SIMPLE_JWT_BLACKLIST_AFTER_ROTATION = True
- Token payload 包含 user_id 和 role

### 3. 权限类分层

全局默认 IsAuthenticated，各 ViewSet 按需覆盖 permission_classes。安全操作（list/retrieve）和生产操作（create/update/delete）使用不同权限类。

### 4. Play.authorized_users

在 Play 模型上增加 authorized_users M2M 字段（关联 User），用于 producer 显式授权 editor/viewer 访问。子实体权限通过 parent Play 的 authorized_users 判定。

## 文件影响

- shortplay/models.py - User 模型扩展, Play 增加 authorized_users
- shortplay/permissions.py - 4 个自定义 Permission 类（新增文件）
- shortplay/serializers.py - AuthSerializer, UserSerializer
- shortplay/views.py - AuthViewSet (register/login/refresh/logout/me)
- shortplaygenerating/settings.py - SIMPLE_JWT 配置, AUTH_USER_MODEL, DRF 默认认证/权限
- pyproject.toml - djangorestframework-simplejwt
