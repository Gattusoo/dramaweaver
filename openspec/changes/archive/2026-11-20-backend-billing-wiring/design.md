# Design: 计费派发闸接线与限流槽位租约化

## D1. dispatch_gate 插入点：dispatch_task 单点 vs 三处派发口

**决策：插在 `dispatch_task` 单点**（pipeline/dispatcher.py），不分散到各 `dispatch_*` 动作。

理由：
- 所有 pipeline 任务派发都经 `dispatch_task`（动作函数只补状态推进与去重）；助手轮次是唯一旁路（views.py 直接 TaskRecord.create + send_task），单独挂同一 gate
- 单点保证"TaskRecord 创建成功 → 闸通过 → 发消息"时序，失败路径不用清理已建记录——闸失败时 TaskRecord 置 FAILED 落库审计，消息不发出
- `defer_send` 分支：闸检查在事务内（create 后立即），on_commit 只挂发送——闸拒绝则不挂 on_commit，事务提交后无消息

风险：`dispatch_task` 调用方（审核恢复 resume_dispatch 等）不感知闸失败——闸失败时返回已置 FAILED 的 record（truthy），调用方继续循环不受影响；FAILED 记录进事件流可被前端看到。

## D2. 闸失败的表达：抛出 vs 置 FAILED

**决策：`dispatch_task` 内 QuotaExceeded/InsufficientPoints 置 TaskRecord=FAILED + 落 error_message，不向上抛**；助手轮次（views.py）改为向前端返回 402/409 语义（复用 messages 端点既有错误信封）。

理由：
- pipeline 派发深处（post_save 信号 → handle_asset_ready → dispatch_*）无法向用户传 HTTP 错误；抛异常会中断级联派发（后续镜头全不派），置 FAILED 保留记录与事件可见性
- 助手轮次是同步 HTTP 入口，用户需要即时反馈：余额不足返回 402 + reason="insufficient_points"（信封键用 reason，不用 code——渲染器冲突教训）
- TaskRecord.error_message 是既有审计通道（broker 不可用 FAILED 同构）

## D3. 预扣估算的量纲与失败语义

- `estimate_task_cost(play, task_type, **ctx)` 返回 `{"estimated_cost": "0.0123"}`（字符串 ¥）；`yuan_to_points` 转分（Decimal 量化，只入不舍）
- ctx 规模数据：ASSISTANT_TURN 无前置 ctx → 落 estimate_task_cost 的默认规模（3k tokens/60s/8 shots），估算偏保守（宁多预扣不少扣）
- **估算失败不阻断**：CostEstimateError/异常时 estimate=0 照常派发（记 warning 日志）。计价数据缺失是配置问题，不应中断创作流程；0 预扣的 hold 后端已处理（跳过 hold 只占槽位）
- 幂等：hold ref = `("task_record", record.pk)`，`hold_for_task` 内部按 ref 幂等——重复派发同一 record 不重复预扣

## D4. 结算挂点：_mark_success/_mark_failed/_mark_cancelled 三终态

tasks.py `_run` 包装器与 run_local_worker 均收敛到 `_mark_*`：

- SUCCESS → `TaskOutcome.success(hold, actual_points)`：actual = `yuan_to_points(record.cost)`；record.cost 为空记 0（settle 差额退回）
- FAILED → `TaskOutcome.failure(hold)`（整额 refund）
- CANCELLED → `TaskOutcome.failure(hold)`（取消即未消费，整额 refund）

hold 传递：`dispatch_task` 返回的 record 挂 `record._billing_hold`（HoldResult 或 None）；worker 侧从 TaskRecord 重取后需透传。**简化**：hold 结果不落 TaskRecord（避免 schema 变更），终态对账用 ref 反查——`settle_task/refund_hold` 支持按 ref 幂等，我们新增 `hold_result_for(ref)` 薄查询（WalletEntry 最新 HOLD 行）……**审查后否决**：查行再对账会引入"settle 已发生"竞态。**最终决策**：hold 结果存 TaskRecord 既有 JSONField `input_summary["billing_hold"] = {entry_id, amount}`（派发侧写、终态侧读，无迁移），settle/refund 内部幂等兜底重复调用。

## D5. 槽位释放时机：派发完成即释放（不占任务全程）

保持 billing 变更原语义：`release_after_dispatch` 在消息发出后立即释放槽位——槽位约束的是"派发并发"（消息入队速率），不是任务执行时长。执行并发由供应商侧 RPM/并发限流与 worker 并发度约束。这与 quotas spec"预扣成功但任务取消 SHALL 归还槽位与预扣"一致（取消发生在任务内，settle/refund 管预扣；槽位在派发时已释放）。

## D6. 限流租约化：ZSET 成员语义

- key：`rl:{provider_id}:conc`（不变，ZSET 化）
- 成员：`{uuid4}`，score = 过期时间戳（now + RATE_LIMIT_LEASE_SECONDS）
- acquire：`ZREMRANGEBYSCORE(key, -inf, now)` → `ZCARD` ≥ max 拒绝 → 否则 `ZADD`
- release：`ZREM(key, member)`——**acquire 返回 token，调用方持有并在 release 时出示**；Gateway 只持 provider_id，改为 gateway 侧维护 `provider_id → {member}` 映射？否——**Gateway 每次 _try_provider 独立 acquire/release，token 用参数直传**（同一函数作用域内，无需跨进程）
- 超时后 token 换代：租约被清后续 release 是 no-op（ZREM 找不到成员），不会误减新持有者——这正是租约相对计数的核心收益
- MemoryStore：dict[key] = list[(member, expire_ts)]，四方法同语义；`reset_store()` 清空

## D7. 兼容与降级

- store 无 ZSET 方法（第三方自定义 store）→ RateLimiter 回退 INCR/DECR + 启动 warning？**不做**——store 接口由本项目 redis_client.py 单点定义，非公共契约；直接实现，不留双路径
- Redis 断连：既有降级路径（RedisStore 失败逐次落内存）不变；租约方法在 MemoryStore 上同样可用
- `RATE_LIMIT_LEASE_SECONDS` 进 settings + env.example.py（默认 600，缺省与现 TTL 一致）

## D8. 测试策略

- **接线**：dispatch_task 闸通过/槽位满/余额不足/估算失败零预扣/幂等重放（重复派发同一 record）；_run 三终态对账（settle 差额/refund 整额/取消 refund）；assistant messages 端点 402
- **租约**：过期回收（写入过期成员后 acquire 清理）、release 幂等、租约换代后旧 release 不误减、MemoryStore/RedisStore 行为一致
- **回归**：billing 55 + ai_gateway 套件 + pipeline/test_local_worker + assistant messages 相关；既有测试中 gate 默认关闭验证（无 ENABLE_BILLING_HOLD 干扰项——默认 True，测试需显式关或补余额）

**既有测试冲击**：gate 默认开（`ENABLE_BILLING_HOLD=True`）+ 注册赠金 1000 分——多数测试用户默认有余额，但槽位默认渲染 2/AI 10 可能撞满；同用户批量派发测试若超 10 个并发 AI 任务会 FAILED。测试 fixture 需 UserQuotaOverride 放开或分批断言——优先在测试 setUp patch `gate` 模块级常量而非逐个放数据。
