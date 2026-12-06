---
paths:
  - "apps/billing/**/*.py"
---

# Billing 子系统规则

- 金额一律用 `Decimal` / 现有 wallet 服务计算；禁止 float 直接累加或手写四舍五入。
- 所有余额变更必须走 `apps/billing/services/wallet.py`；扣费/预扣/释放必须经 `services/gate.py`，不得直接改 `Wallet.balance`。
- hold/capture/release 必须幂等：使用既有 `ref_kind`/`ref_id` 或等价幂等键，重复请求返回同一结果，不重复扣费。
- 事务边界：余额检查 + hold + 扣费放在 `transaction.atomic()` + `select_for_update()` 内，禁止 check-then-act 跨事务。
- 额度/钱包查询必须按用户或剧的可见范围过滤；跨用户读取一律 403/404，不暴露他人余额。
- 测试覆盖：零余额、余额不足、刚好够、并发 hold、hold 过期释放、重复请求；金额断言用精确 Decimal，不用 approximate。
