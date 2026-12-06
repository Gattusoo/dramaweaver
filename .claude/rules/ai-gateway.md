---
paths:
  - "apps/ai_gateway/**/*.py"
---

# AI Gateway 子系统规则

- 协议/供应商改动先读 `openspec/specs/ai-gateway/` 对应 capability 的 spec；新增协议先走 OpenSpec change，不在代码里顺手定义契约。
- 所有外发请求必须走 `apps/ai_gateway/http.py` 与 `security.py` 的 SSRF/超时/重试边界；不要在 views 或适配器里直接 `httpx.get/post`。
- 凭证只经 `apps/ai_gateway/credentials.py` 解密使用；日志、事件、API 响应、异常消息禁止出现密钥或完整请求头。
- 模型/供应商选择走 `router.py` 与 `model_catalog.py`；不要在业务层硬编码供应商模型名或绕过故障转移。
- 每次真实调用必须记录到既有成本/用量链路；不要新增绕过 `CostRecord`/gateway 计费的旁路。
- 测试用 fake adapters/`respx` 或本地 mock，不打真实外网；新增适配器至少覆盖成功、供应商错误、超时、限流四类契约。
