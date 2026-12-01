# auth/jwt-authentication Specification

## Purpose
定义 JWT 认证体系——基于 SimpleJWT 的 access token + refresh token 机制，提供注册、登录、刷新、登出（黑名单）、当前用户信息端点，适配 React SPA 前端的无状态鉴权需求。

## Requirements

### Requirement: 用户注册

系统 SHALL 提供 POST /api/auth/register/ 端点，接受 username、password、email、role（可选，默认 viewer）参数，创建用户并返回 access_token 和 refresh_token。role 参数仅 admin 角色可指定非 viewer 值。password SHALL 通过密码强度校验（最短长度、不能过于常见、不能是纯数字、不能与用户名过于相似），不通过时返回 400，`data.errors.password` 列出不满足的规则，且不创建用户。

#### Scenario: 普通用户注册

- **WHEN** 访客提交 username="zhangsan"、password="Xk8#mPq2vL"、email="zs@test.com" 到注册端点
- **THEN** 系统创建 User 记录 role=viewer，返回 access_token 和 refresh_token

#### Scenario: admin 指定角色注册

- **WHEN** admin 用户提交注册请求并指定 role=producer
- **THEN** 系统创建 User 记录 role=producer，返回 token

#### Scenario: 弱密码被拒绝

- **WHEN** 访客提交 username="zhangsan"、password="123456"
- **THEN** 返回 400，`data.errors.password` 说明密码过短、过于常见、为纯数字，不创建用户

### Requirement: 用户登录

系统 SHALL 提供 POST /api/auth/login/ 端点，接受 username 和 password，验证成功后返回 access_token（有效期可配置，默认 15 分钟）和 refresh_token（默认 7 天）。

#### Scenario: 正确凭据登录

- **WHEN** 用户提交正确的 username 和 password
- **THEN** 系统返回 access_token 和 refresh_token，token 中包含 user_id 和 role

#### Scenario: 错误凭据登录

- **WHEN** 用户提交错误的 password
- **THEN** 系统返回 401 Unauthorized，不签发任何 token

### Requirement: Token 刷新

系统 SHALL 提供 POST /api/auth/refresh/ 端点，接受有效的 refresh_token，返回新的 access_token。

#### Scenario: 刷新 access token

- **WHEN** 用户提交有效的 refresh_token
- **THEN** 系统返回新的 access_token，refresh_token 不变

### Requirement: 登出与黑名单

系统 SHALL 提供 POST /api/auth/logout/ 端点（需认证），接受当前 refresh_token，将其加入黑名单，使该 refresh_token 后续无法用于刷新。

#### Scenario: 登出使 refresh 失效

- **WHEN** 已认证用户提交 refresh_token 到 logout 端点
- **THEN** 该 refresh_token 被加入黑名单，后续刷新请求返回 401

### Requirement: 当前用户信息

系统 SHALL 提供 GET /api/auth/me/ 端点（需认证），返回当前登录用户的 id、username、email、role 信息。

#### Scenario: 获取当前用户

- **WHEN** 用户携带有效 access_token 请求 /api/auth/me/
- **THEN** 系统返回用户信息（id, username, email, role）
