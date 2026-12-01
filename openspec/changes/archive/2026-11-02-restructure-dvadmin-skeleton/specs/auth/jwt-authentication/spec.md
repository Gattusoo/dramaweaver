# Spec Delta

## MODIFIED Requirements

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
