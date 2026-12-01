# Design

## 出站下载连接对端校验（防 DNS rebinding）

### 问题

`check_url` 的连接前 `getaddrinfo` 校验与 `httpx` 实际连接之间是检查-使用窗口：攻击者控制 DNS 时，校验后域名可重解析为内网 IP（DNS rebinding / TTL 0），请求落到内网并读回响应。

### 方案：连接后对端校验（读响应体前）

httpcore 1.0 不支持 `sni_hostname` extension（SNI 由 URL host 决定），把 host 重写为已解析 IP 会破坏 TLS 证书校验，无法连接前固定解析。故采用业界常见的连接后校验：

1. **连接前**：`check_url`（现有）getaddrinfo 校验，拦明显内网 / 元数据地址
2. **连接后、读响应体前**：`check_peer(host, peer)` 用已建立 socket 的 `getpeername()` 校验真实对端

### 对端来源

`httpx` 响应透传 httpcore 的 `extensions["network_stream"]`；`get_extra_info("server_addr")` 返回 `socket.getpeername()` = `(ip, port)`。

### 判定

- 主机在白名单（`SAFE_FETCH_ALLOWED_HOSTS` / `STORAGE_OSS_ENDPOINT`）→ 放行（内网 MinIO 等平台自有地址）
- 对端为公网 IP → 放行
- 对端非公网（私有/环回/链路本地/保留/未指定）→ 抛 `UnsafeURLError`，读响应体前中断
- 拿不到对端信息（`network_stream` 缺失 / `server_addr` 为 None）→ 放行（保守，交由连接前校验把关）

### 覆盖

`_download` 每跳（含重定向）均先 `check_url` 再 `check_peer`，重定向链上每跳都校验。
