# Proposal: �费派发闸接线与限流槽位租约化

> 两项基础设施接线遗留收尾：billing 变更（2026-11-16）落地的但未插入派发路径的 `dispatch_gate`，以及 ai-gateway 限流并发槽的崩溃泄漏。

## Why

**① dispatch_gate 零调用**。`apps/billing/services/gate.py` 提供了完整的"槽位-预扣顺序闸"（acquire_slot → hold_for_task → TaskOutcome），但全仓生产路径零调用：`dispatch_task`（pipeline/dispatcher.py）与助手轮次派发（assistant/views.py）都直接派发任务，槽位限额与余额预扣从未真正生效。billing 变更 design D3 写明的灰度计划（先 assistant 后 pipeline/production）停在"代码已提供"阶段。

**② 限流并发槽泄漏**。`apps/ai_gateway/rate_limiter.py` 的并发计数用 INCR/DECR + 每次 acquire 都刷新的 `expire(600)` 兜底：持续流量下 TTL 不断顺延，worker 崩溃（进程被杀、OOM）泄漏的槽位永不回收——限流逐渐收紧直到供应商侧全部拒绝；反之单请求超过 600s 时计数被误清零，又会超发并发。RPM 固定窗口不受影响。

## What Changes

### A. dispatch_gate 接线（billing/quotas spec）

**任务侧挂点**：`dispatch_task` 创建 TaskRecord 成功后、发送消息前调用 `dispatch_gate(owner, ("task_record", record.pk), estimate, slot_kind=...)`；`QuotaExceeded` → TaskRecord 置 FAILED（error_message 记槽位类别），`InsufficientPoints` → TaskRecord 置 FAILED（记余额不足），均不发送消息。任务三终态（`_mark_success` / `_mark_failed` / `_mark_cancelled`）调用 `TaskOutcome.success/failure` 对账。

**灰度开关**：复用 `ENABLE_BILLING_HOLD`（默认开）——关闭即旁路，行为回到接线前；local 模式 gate 已返回 None（工作台 C1 决议），零影响。

**范围**：
- **槽位类别**：渲染类（VIDEO_COMPOSE/PREVIEW_RENDER/RENDITION）→ "render"；其余生成类（IMAGE/TTS/CHARACTER_REF/BGM/SUBTITLE/OUTLINE/EPISODE_SCRIPT/STORYBOARD/ASSISTANT_TURN/DERIVATIVES）→ "ai"；PUBLISH 不占槽
- **预扣估算**：`estimate_task_cost` 结果 `yuan_to_points` 取整；估算失败（CostEstimateError/无单价）记 0 费用照常派发（不因计价数据缺失阻断创作）
- **每日渲染限额**：渲染类派发前 `check_daily_render`；完成时按实际时长 `consume_daily_render`（无时长记 0）
- **owner 归属**：`play.created_by`（决策 3 属主计费）

**不在范围**：assistant 会话内二次预算判定（已有 assistant_budget/over_budget，双闸并存各管各的）；hold 过期回收的 Celery beat 调度（`expire_stale_holds` 已有但无调度——local 无 beat 进程，shared 部署侧配置，文档明示）。

### B. 限流槽位租约化（ai-gateway 新 capability: rate-limit）

- **并发槽改 ZSET 租约**：`acquire` 时先 `ZREMRANGEBYSCORE` 清过期成员，`ZCARD` 读数，未满 `ZADD` 成员（唯一 token + 过期时间戳）；`release` 按 token `ZREM`（幂等，找不到成员即 no-op）。成员 TTL 兜底崩溃泄漏：租约到期即自动失效，且不依赖请求流量维持（每请求滑动清一次，无全量过期风暴）
- **租约时长**：固定 600s 兜底（与现 TTL 一致），进配置 `RATE_LIMIT_LEASE_SECONDS`（默认 600）
- **store 接口扩展**：RedisStore 补 `zadd/zremrangebyscore/zcard/zrem`；MemoryStore 用 dict 仿真同语义（单进程 local 场景）；两实现行为一致（`redis_client.py` 单接口）
- **RPM 不变**：固定窗口语义保持
- **降级保护**：新 store 方法抛异常时记日志并放行（限流不可用不应阻断调用——与熔断器降级语义一致）

## Impact

- **shared**：槽位限额（默认渲染 2/AI 10）与余额预扣首次真正生效；此前无钱包预扣拦截，此后余额不足将拒绝派发（402 语义落入 TaskRecord.error_message，不抛 API——派发多由后台事件触发）
- **local**：`dispatch_gate` 已短路，无行为变化；限流租约化对 MemoryStore 同样生效（local 本就是 MemoryStore 用户）
- **回滚**：`ENABLE_BILLING_HOLD=false` 关闸回到接线前；限流改动单文件可 revert
- **测试**：接线端到端（派发被拒/槽位满/三终态对账/幂等重放）+ 租约语义（过期回收/精确释放/崩溃模拟）；既有 billing/gateway 套件回归
