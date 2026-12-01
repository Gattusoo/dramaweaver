# Design

## 4xx 不触发熔断

### 问题

`_try_provider` 的 `except` 对 `_invoke` 抛出的任何异常都 `record_failure`。适配器用 `httpx.raise_for_status()` 抛 `HTTPStatusError`（带 `.response.status_code`），4xx 也被计为服务故障并参与重试。

### 判定

`getattr(getattr(exc, "response", None), "status_code", None)`：

- `400 <= status_code < 500`：服务可达但拒绝——`record_success`（熔断视为健康，清错误计数），不熔断
  - `429`：退避重试（`continue` 让循环自然结束，共 `retry_count+1` 次）
  - 其他 4xx：不重试（同样错误会再失败），`limiter.release` + `return None, exc`（降级到下一候选）
- 其他异常（5xx / 网络 / 连接错误）：原逻辑 `record_failure` + 指数退避重试，达阈值打开熔断

### 依据

4xx 表示服务端点存活并给出业务性拒绝（限流、鉴权、参数错误），不是服务不可用；熔断的意义是检测"服务挂掉/持续故障"，4xx 不应触发。429 限流是瞬时状态，退避后重试可成功。
