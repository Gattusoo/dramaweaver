# Tasks

## 1. Trace 与 Span（trace.py）

- [x] 1.1 新建 apps/creation/assistant/trace.py：`TraceRecorder`（start_turn / span 上下文管理器 / finish 计算 totals）
- [x] 1.2 span 扁平列表结构：span_id / parent_id / kind / name / started_at / duration_ms / status / attributes
- [x] 1.3 totals 聚合：model_calls / tool_calls / tool_retries / tool_repairs / input_tokens / output_tokens / cost
- [x] 1.4 model_call span 记 provider / model / usage / cost / triggered_by_tool（token 费用归因）
- [x] 1.5 tool_call span 记 tool / args_summary / is_error / attempts / retries / repaired / error_class
- [x] 1.6 span 结束时 events.emit(sid, "span", ...) 推送关键 span（失败只记日志）
- [x] 1.7 runner._loop 创建 recorder；模型调用与工具调用分别包 span
- [x] 1.8 runner._finish 写 trace 到 TaskRecord.output_summary["trace"]
- [x] 1.9 GET /api/assistant/sessions/{id}/turns/{record_id}/trace/ 查询端点（会话属主/管理员，读 output_summary["trace"]；运行中无 trace 返回 status 非 404）

## 2. Eval 钩子（eval_hooks.py）

- [x] 2.1 新建 eval_hooks.py：register(point, fn) 注册表 + run_evals(point, context)
- [x] 2.2 run_evals 单点异常吞掉只记日志，聚合 {point, results:[{name, ok, detail}]}
- [x] 2.3 结果写入 trace["evals"] 并 events.emit(sid, "eval", ...)
- [x] 2.4 runner 接入触发点：proposal_created（提案生成处）、turn_end（_finish）
- [x] 2.5 默认注册表为空，交付框架

## 3. 错误分类（resilience.py）

- [x] 3.1 新建 resilience.py：ErrorClass 枚举（TRANSIENT / VALIDATION / PERMANENT / UNKNOWN）
- [x] 3.2 classify(exc) 判定：httpx 超时/TransportError、db.OperationalError → TRANSIENT
- [x] 3.3 validate() 抛出的 ToolError 打标为 VALIDATION（tools.py 校验处）
- [x] 3.4 其余 ToolError / 未知工具 / 未知异常 → PERMANENT（未知工具、确定性业务错误）

## 4. 参数自动修复

- [x] 4.1 auto_repair(schema, value)：字符串数字→整数、剥离未声明字段、超长截断、单元素数组解包
- [x] 4.2 修复后重新走完整 validate()，通过才用；否则返回 None
- [x] 4.3 修复动作记入 span.repaired

## 5. 降级备用工具

- [x] 5.1 @tool 装饰器扩展 fallback 参数；get_tool(name) 查表
- [x] 5.2 降级时 attempts 重置、全局计数不重置、tried 集合防环

## 6. 韧性状态机

- [x] 6.1 ToolExecutor.run(ctx, name, raw_input)：整合校验/修复/执行/分类/重试/降级/终止
- [x] 6.2 TRANSIENT 且未达上限 → 退避重试（backoff 指数 ×2）
- [x] 6.3 VALIDATION → 先 auto_repair 一次；仍失败 → 降级或终止
- [x] 6.4 PERMANENT → 不重试，降级或终止
- [x] 6.5 硬上限：max_tool_attempts（单工具）、max_total_tool_attempts（全局）；两计数单调递增保证终止
- [x] 6.6 每个终止分支返回 is_error tool_result（带 error_class）+ span.status=error + emit tool_error
- [x] 6.7 runner._loop 的工具调用替换为 executor.run

## 7. 预算字段

- [x] 7.1 assistant_budget 新增可选 max_tool_attempts / max_total_tool_attempts / tool_retry_backoff_ms
- [x] 7.2 budget_of() 合并新默认值（向后兼容）

## 8. 测试

- [x] 8.1 trace：模型调用 span 记录 token/cost、triggered_by_tool 归因、totals 正确
- [x] 8.2 trace：工具 span 记录 attempts/retries/repaired/error_class
- [x] 8.3 eval：turn_end / proposal_created 触发；eval 异常不阻断主流程
- [x] 8.4 错误分类：TRANSIENT / VALIDATION / PERMANENT 判定正确
- [x] 8.5 TRANSIENT 退避重试后成功；重试耗尽后终止
- [x] 8.6 VALIDATION 自动修复成功；不可修复降级或终止
- [x] 8.7 PERMANENT 不重试直接降级/终止
- [x] 8.8 降级备用工具生效；tried 防环
- [x] 8.9 终止条件：达 max_tool_attempts / 全局预算即停，不无限调用
- [x] 8.10 预算/取消/迭代上限既有语义不回归（RunnerTests 全绿）

## 依赖关系

- 无前置变更依赖
- 无后端迁移（复用 TaskRecord.output_summary JSONField）
