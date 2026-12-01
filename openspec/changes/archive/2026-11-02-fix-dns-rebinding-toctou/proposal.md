# Proposal

## Why

`check_url` 用 `getaddrinfo` 预校验 URL 指向公网，但校验与 `httpx` 实际连接之间域名可能被重新解析为内网 IP（DNS rebinding 的检查-使用时间差）：攻击者控制 DNS 时可在校验后让连接落到内网（读取云元数据 / 探测内网），当前实现拦不住。httpcore 不支持 SNI 注入（IP 直连会破坏 TLS 证书校验），无法连接前固定解析，故采用连接后对端校验作务实缓解。

## What Changes

- `dvadmin/utils/url_safety.py` 新增 `check_peer(host, peer)`：连接建立后、读响应体前，用已建立 socket 的 `getpeername()` 校验实际对端 IP——非白名单主机且对端非公网时抛 `UnsafeURLError`（中断，拿不到响应体）；白名单主机 / 拿不到对端信息时放行（保守）
- `_download`（tasks.py）httpx 分支：`resp.extensions["network_stream"].get_extra_info("server_addr")` 取真实对端，每跳（含重定向）在 `raise_for_status` 前调用 `check_peer`
- 新增回归测试：`check_peer` 内网对端拒绝 / 白名单放行 / 公网放行 / None 放行；`_download` 集成——内网对端中断、公网对端正常下载

## Non-goals

- 不改连接前 `check_url` 的 getaddrinfo 预校验（保留）
- 不实现连接前 DNS 固定（httpcore 不支持 SNI 注入，需换客户端或底层重写，留待后续）
- 不新增 IP 白名单（沿用 `SAFE_FETCH_ALLOWED_HOSTS` / `STORAGE_OSS_ENDPOINT`）

## Capabilities

### Modified Capabilities

- `production/video-composition`：新增"出站下载连接对端校验"需求
