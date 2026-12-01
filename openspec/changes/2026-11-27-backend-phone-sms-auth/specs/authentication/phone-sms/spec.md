# authentication/phone-sms Specification Delta

## ADDED Requirements

### Requirement: 短信验证码发送

系统 SHALL 提供 `POST /api/auth/sms/send/`，接受合法中国大陆手机号并发送 6 位验证码，成功返回建议重发间隔。系统 SHALL 限制发送频率且不得通过响应或普通日志暴露验证码。

#### Scenario: 发送成功

- **WHEN** 客户端提交合法手机号且未触发限流
- **THEN** 系统通过短信服务商发送验证码并返回 `{retry_after: 60}`

#### Scenario: 请求过于频繁

- **WHEN** 同一手机号或 IP 超过发送频率限制
- **THEN** 系统返回 429 和统一错误信封，不再次发送短信

### Requirement: 手机号验证登录

系统 SHALL 提供 `POST /api/auth/sms/login/`，验证手机号和一次性验证码，成功后返回既有 AuthResponse。验证码 SHALL 过期、限制失败次数并在成功使用后失效。

#### Scenario: 已有账号登录

- **WHEN** 已绑定手机号的用户提交有效验证码
- **THEN** 系统登录原账号并返回 access、refresh 和 user

#### Scenario: 首次验证自动注册

- **WHEN** 未注册手机号提交有效验证码
- **THEN** 系统在事务内创建普通用户、绑定唯一手机号并返回登录凭证

#### Scenario: 验证码不可用

- **WHEN** 验证码错误、过期、已使用或超过失败次数
- **THEN** 系统拒绝登录并返回不泄露验证码状态的错误
