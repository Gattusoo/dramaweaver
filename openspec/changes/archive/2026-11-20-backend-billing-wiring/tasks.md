# Tasks: 计费派发闸接线与限流槽位租约化

## 1. 限流租约化（ai-gateway）

- [x] 1.1 store 接口扩展：RedisStore 与 MemoryStore 补 `zadd/zremrangebyscore/zcard/zrem` 四方法（`redis_client.py`），MemoryStore dict 仿真同语义；验证：单测两实现行为一致
- [x] 1.2 RateLimiter 并发槽改租约：acquire 清过期成员→ZCARD 检查→ZADD 唯一成员，release 按 token ZREM（`rate_limiter.py`）；try_acquire 返回 token/None（成功/拒绝，空串=不限并发的成功），gateway 与 `_throttle` 调用方已同步适配；验证：过期回收/换代 no-op/幂等单测
- [x] 1.3 `RATE_LIMIT_LEASE_SECONDS` 进 settings + conf/env.example.py（默认 600）；验证：静态开关一致性测试通过
- [x] 1.4 限流租约测试：test_redis_store（双 store 一致性 + 崩溃泄漏回收 + 换代 no-op）+ test_ai_gateway（租约语义 6 用例）；ai_gateway 151/151 全绿

## 2. dispatch_gate 接线（billing）

- [x] 2.1 `dispatch_task` 插闸：TaskRecord 创建后调用 `dispatch_gate(play.created_by, ("task_record", pk), estimate, slot_kind)`；QuotaExceeded/InsufficientPoints 置 FAILED + error_message，不发送消息；`_SLOT_KINDS` 任务类别映射（渲染类 render / 生成类 ai / PUBLISH 不占位）；验证：闸通过/槽位满/余额不足三态单测
- [x] 2.2 预扣估算：`_billing_gate` 内联封装 estimate_task_cost + yuan_to_points，估算异常 0 预扣 + warning；hold 返回写入 `input_summary["billing_hold"]`（entry_id/amount，零迁移）；验证：估算失败不阻断 + 幂等重放不重复预扣
- [x] 2.3 每日渲染限额：渲染类派发前 `check_daily_render`，任务成功对账时按 output 的 duration_seconds `consume_daily_render`；验证：超限 FAILED（4029 语义）+ 完成累计
- [x] 2.4 三终态对账：`_finish` 单点收敛（SUCCESS → TaskOutcome.success 按 record.cost 结算差额；FAILED → failure 整额退回）、`_mark_cancelled` 独立挂 `_billing_settle_safe`（取消整额退回）；hold 从 input_summary 读，缺失/已终态 no-op；验证：成功结算差额/失败取消整额退回单测
- [x] 2.5 助手轮次接线：`_assistant_billing_gate(record)` 两派发点共用（messages + collaborate），余额不足 → 402 + reason="insufficient_points"，槽位满 → 409 + reason="quota_exceeded"（record 置 FAILED 落审计）；验证：API 测试两态
- [x] 2.6 `expire_stale_holds` 调度：新增 `shortplay.billing.expire_stale_holds` Celery 任务薄包装（apps/billing/tasks/expire_holds.py），docs/DEPLOY.md 明示 beat 配置示例与 local 无 beat 语义（settle/refund 幂等不影响对账）；验证：文档更新

## 3. 测试与回归

- [x] 3.1 接线端到端测试：test_billing_wiring 19 用例（dispatch_task 闸三态、幂等重放、每日渲染超限、PUBLISH 不占槽、三终态对账、助手 402/409/202、闸旁路、local 短路）；全绿
- [x] 3.2 既有套件回归（分批全绿）：billing 55 + ai_gateway 151 + dvadmin 13 + distribution 15 + test_local_worker/test_billing_wiring 39 + creation 分批约 1500（assistant 56/harness+multi 82/realtime+pipeline 42/toolset+prereqs+harness 70/registry 115/backlog+derivatives+integration 76/planning+evaluation+learning 163/compaction+tree 102/workspace+review 80 等）；**接线引发的适配三处**：`_throttle` bool→token 语义（真实回归 bug）、两 fixture 补 grant 余额（渲染预扣数千分）、input_summary 断言纳入 billing_hold
- [x] 3.3 `openspec validate 2026-11-20-backend-billing-wiring --strict` + `openspec validate --all`；验证：通过且总数 63→64
- [x] 3.4 docs/API.md：messages 端点 402/409 语义补充；docs/DEPLOY.md：ENABLE_BILLING_HOLD 接线说明与 beat 调度、限流租约化说明
