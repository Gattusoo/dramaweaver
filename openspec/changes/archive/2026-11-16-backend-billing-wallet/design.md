# Design: 积分钱包与计费体系

## Context

见 `proposal.md`。关键约束：

- 决策 17：**积分 = 分**。钱包与流水存整数分；`assistant_budget`（¥）、`max_collab_cost`（¥1.00 默认）、成本估算/预测全链路**零迁移零换算**——预算是"单任务 ¥ 上限"（会话配置），余额是"账户总额度"（钱包），两者正交，唯一交点是"预扣时同时检查余额与预算"
- 只追加流水的铁律：WalletEntry 无 UPDATE/DELETE 权限（无暴露端点可改）；balance 由 entry 链推，`balance_after` 冗余存储但以事务内累加写入，reconcile 任务可校验（本期不做 reconcile，留结构）
- SQLite 单写者 + Celery 并发：预扣必须走 `select_for_update`（SQLite 退化为全库锁，可接受——当前规模；生产 PG 后无此问题）

## D1. 数据模型

```
Wallet:            user FK unique, balance int(分)
WalletEntry:       wallet FK, type ∈ {grant, hold, settle, refund, adjust, fee, meter},
                   amount int(正负分), ref_kind + ref_id（TaskRecord/Experiment/手动发放）,
                   balance_after int, note, created_at
                   —— 只追加；无更新端点；hold 行带 expires_at
UserQuotaOverride: user unique, max_concurrent_render, max_concurrent_ai,
                   daily_render_seconds, override_enabled
```

- `meter` 类型：存储计量事件（GB·月第二期结算，先记量）
- amount 符号约定：grant/adjust+/refund/hold释放 = 正（加余额）；hold/settle扣/fee = 负（减余额）；`balance_after` = 前值 + amount，全链可重放

## D2. 三段式预扣核心

```
billing/service.py
  hold_for_task(owner, task_ref, estimate_points, expires_at) -> entry | InsufficientPoints
  settle_task(hold_entry, actual_points, breakdown)  # 差额 refund / 补扣 fee
  refund_hold(hold_entry, reason)                     # 失败整额退
  expire_stale_holds()                               # Celery 周期任务
```

- **预扣额来源**：复用现有 `estimate_task_cost`（¥）→ `round(¥ * 100)` 分；¥→分用 Decimal 乘 100 后 quantize，**禁 float**
- **幂等**：hold 按 `ref_kind+ref_id` 唯一约束（同任务重复派发不重复扣）；settle/refund 校验目标 hold 仍是未结算态，已结算的重复调用 no-op 返回既有结果
- **过期回收**：`expire_stale_holds` 每分钟扫 `type=hold and expires_at < now and 未结算`，转 refund；防止任务丢失后余额永久挂死（对齐 Redis 槽位泄漏的教训——不留"永远占着的额度"）

## D3. 派发闸与槽位-预扣顺序（压测缺口 E 的落地）

```
任务派发路径统一插入：
  1. 并发槽位闸（Redis/DB 计数）：拿不到 → 排队（Celery 延迟重投），不预扣
  2. hold_for_task：余额不足 → 402/4001，释放槽位
  3. 派发 Celery
```

- **先槽位后预扣**：预扣失败立即释放槽位（finally）；杜绝"预扣了额度但任务永远派不出去"的持有泄漏与"槽位被预扣失败者占住"的互相卡死
- 槽位计数属限流层（复用/临近 Redis 并发计数的既有实现）——但**不复用其滑动清零逻辑**（已知缺陷：600s 空闲清零泄漏）；计数 key 带任务级 TTL，任务结束原子释放（finally 路径 + 过期兜底双保险）
- 每日渲染时长：属主日累计（Redis INCR + 当日 key TTL），超限当日 4029

## D4. 赠金与发放

- 注册信号（post_save on CustomUser create）事务内 `grant(ref=注册, amount=REGISTER_GRANT_POINTS)`；`REGISTER_GRANT_POINTS=0` 即关闭
- 管理端点：`POST /api/admin/wallets/{user}/adjust/`（amount 可正负、必填 note）→ `adjust` 入流水 + AuditLog；查询端点 `GET /api/admin/wallets/`（余额+近期流水）
- 防重：注册赠金以 `ref_kind=signup, ref_id=user_id` 唯一——幂等，重复信号不重复发

## D5. 双轨展示与回退开关

- 降级链节点（凭证变更已带 source）+ 本变更补 `price_points`（平台模型：cost_config 折分；我的渠道：SERVICE_FEE_PER_CALL）
- `ENABLE_CROSS_ROUTE_FALLBACK`（默认 false）：解析配方降级链时，链上出现"平台→我的渠道"方向回退且开关关 → 该节点跳过并记录 `cross_route_blocked`；反方向（我的渠道→平台）默认允许
- 每次降级：事件 `route_fallback`（model、source、price、from→to）+ TaskRecord 已有降级记录复用

## D6. 业务码族（压测缺口 B12 核查结果）

- 现有信封 CODE_* 用 `40x0` 段（4000/4010/4030/4040/4050/4090/4290/5000）——业务码 **4001/4003/4029 与之无冲突**（4003 已在成员变更登记；4001 积分不足、4029 渲染额度用完归本变更）
- 信封渲染：`{code: 402, msg, data: {errors, reason: "insufficient_points", ...}}`——`reason` 键（前科：`code` 业务键与信封冲突被丢弃，已确立 reason 惯例）
- docs/API.md 错误码表补 4001/4029（4003 由成员变更补）

## D7. 测试策略（对齐"测试必须经真实写入路径"的审查教训）

- 钱包断言全部经 `billing/service.py` 真实路径产生数据（不直插 WalletEntry 行）；并发用例用真事务 + select_for_update 断言
- 余额不足/预扣/结算/退款/过期各态：先 hold 真实 entry 再断言链上 balance_after 连续性（reconcile 视角）
- 402 边界：预扣恰好等于余额 → 成功且余额归零；预扣 +1 分 → 402
- 赠金幂等：双发注册信号只产生一笔

## Decisions

| # | 决策 | 理由 |
|---|---|---|
| D1 | 分为最小单位、amount 带符号、balance_after 可重放 | 决策 17；只追加流水的可审计性 |
| D2 | hold 唯一约束 + 过期回收 Celery | 幂等防重扣；不留永久挂死额度（对齐 Redis 槽位教训） |
| D3 | 先槽位后预扣，失败互不持有 | 消除顺序死锁面 |
| D4 | 赠金走 ref 唯一幂等 | post_save 重放不重复发钱 |
| D5 | 回退开关默认关、单向允许 | 决策 9 原文 |
| D6 | 业务码与信封 40x0 段错开 + reason 键 | 前科：code 键被信封丢弃 |
| D7 | 测试经真实服务路径 | Phase 1 max 审查确立的修复原则 |

## Migration / Rollout

- 新 app billing：0001_initial（Wallet/WalletEntry/UserQuotaOverride）；无存量回填
- 预扣闸分模块灰度：先 assistant（会话任务）→ pipeline/production（Celery 长任务）；每步独立可回滚（闸关闭开关 `ENABLE_BILLING_HOLD`，默认开但可配置关闭应急）
- 与 Phase 3.3（成本优化）衔接：SmartCache/动态模型选择的成本节省未来以 `settle` 实际额下降体现，无需改本设计

## Testing

- `apps/billing/tests/test_wallet.py`：三段式/幂等/过期/并发
- `test_grant.py`：注册赠金/幂等/管理员 adjust
- `test_quota_gates.py`：槽位-预扣顺序/每日时长/覆盖表
- 回归：assistant（402 路径）/ pipeline / production 分批
