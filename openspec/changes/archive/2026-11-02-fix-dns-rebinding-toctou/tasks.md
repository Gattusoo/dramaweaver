# Tasks

## 1. 实现

- [x] 1.1 `url_safety.check_peer(host, peer)`：连接后校验实际对端 IP（白名单放行 / 非公网拒绝 / None 放行）
- [x] 1.2 `_download` httpx 分支连接后、读响应体前调用 `check_peer`（每跳含重定向）
- [x] 1.3 回归测试：`check_peer` 4 项 + `_download` 集成 2 项

## 2. 验证

- [x] 2.1 全量测试通过
- [x] 2.2 `openspec validate --strict` 通过并归档
