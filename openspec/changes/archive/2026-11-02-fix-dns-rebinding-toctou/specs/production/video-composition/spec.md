# Spec Delta

## ADDED Requirements

### Requirement: 出站下载连接对端校验

系统 SHALL 在建立出站连接后、读取响应体前，校验实际连接对端 IP：非白名单主机（`SAFE_FETCH_ALLOWED_HOSTS` / `STORAGE_OSS_ENDPOINT`）的请求对端为非公网 IP 时 SHALL 中断下载（抛 UnsafeURLError），防止 DNS rebinding 检查-使用时间差读取内网；白名单主机与拿不到对端信息时 SHALL 不做强制。连接前系统 SHALL 继续以 getaddrinfo 校验。

#### Scenario: 内网对端中断

- **WHEN** 连接建立后实际对端 IP 为非公网，且主机不在白名单
- **THEN** 下载中断（UnsafeURLError），不读取响应体

#### Scenario: 白名单主机放行

- **WHEN** 主机在 `SAFE_FETCH_ALLOWED_HOSTS` 或为对象存储端点（内网存储）
- **THEN** 不做公网强制，下载正常

#### Scenario: 公网对端正常下载

- **WHEN** 实际对端 IP 为公网地址
- **THEN** 下载正常，不误伤
