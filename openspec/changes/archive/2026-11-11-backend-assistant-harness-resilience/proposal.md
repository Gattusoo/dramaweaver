# Proposal

## Why

当前助手 agent 循环（`apps/creation/assistant/runner.py`）相比成熟 harness 架构存在两类短板：

**可观测性**：只有 `logger` + 事件流 + `TaskRecord`。一次轮次里模型调用了几次、每次哪个模型消耗多少 token/费用、哪个工具调用触发的下游成本，全部无法归因；没有 span/trace 把「一次轮次」拆成可分析的调用树；也没有 eval 钩子在关键节点做质量抽样。出问题时只能翻日志。

**韧性**：工具异常被 `run_tool` 一律兜成 `is_error` 结果回给模型，完全靠模型自己重试。缺少 harness 层的确定性重试——而盲目重试是危险的：schema 校验失败（确定性错误）重试必然再失败、白烧 token；网络/超时类瞬时错误不重试则白白失败。同样缺少参数自动修复、降级到备用工具，以及**硬终止条件**（现有 `max_iterations`/`max_tool_calls` 只在迭代边界检查，单个工具内部反复失败缺少统一的尝试上限，存在无限调用风险）。

## What Changes

**可观测性**
- 新增轻量 trace 模块：一次轮次生成一个 trace，内部为「模型调用」「工具调用」建 span（父子关系、起止时间、状态、属性）
- 模型调用 span 记录 provider/model/usage（input/output tokens）/cost；工具调用 span 记录 tool 名/入参摘要/是否 is_error/耗时/该轮由此触发的模型 token 归因
- trace 落库到 `TaskRecord.output_summary.trace`（复用现有 JSONField，不加迁移）+ 关键 span 作为 `span` 事件推入事件流
- eval 钩子：在轮次结束、proposal 生成等关键点触发可注册的评估函数，结果写入 trace 并 emit `eval` 事件（失败不阻断主流程）

**韧性（确定性重试 + 终止）**
- 新增错误分类：把工具/模型异常归为 `TRANSIENT`（可重试：网络、超时、限流）/ `PERMANENT`（不可重试：schema 校验、未找到、权限、未知工具、确定性业务错误）
- harness 层确定性重试：仅对 `TRANSIENT` 错误按退避重试，带**每次调用尝试上限**（`max_tool_attempts`）和全局尝试预算
- 参数自动修复：`PERMANENT` 中「schema 校验失败」类，先尝试一次确定性修复（类型纠正、剥离未声明字段、截断超长），修复后重校验；仍失败才作为错误返回
- 降级到备用工具：工具可声明 `fallback`，主工具确定性失败时尝试备用工具
- 终止条件：明确「停止」判定——`PERMANENT` 且无法修复/降级、达到 `max_tool_attempts`、达到全局工具尝试预算、预算/迭代耗尽、用户取消。所有终止都有明确 outcome 与事件，**不允许无限调用**

## Non-goals

- 不引入外部 tracing/OTel SDK（保持零新依赖，trace 落 JSONField）
- 不改写 proposal 人审门控、ask_user、预算三重上限的既有语义
- 不改 gateway 层已有的熔断/限流/降级（本变更只管 agent 循环内的工具/模型调用韧性）
- eval 钩子本期只提供框架 + 默认空注册表，不实现具体评估指标

## Capabilities

### New Capabilities

- `assistant/trace`: 轮次级 trace 与 span（模型/工具调用树、token/费用归因、落库与事件推送）
- `assistant/eval-hooks`: 关键节点 eval 钩子框架（注册表、触发点、结果落 trace、失败不阻断）

### Modified Capabilities

- `assistant/session`: 工具调用增加 harness 层确定性重试、错误分类、参数自动修复、降级备用工具与硬终止条件（新增需求 + 修改既有「预算与取消」）

## Impact

- **代码**: apps/creation/assistant/（新增 trace.py、resilience.py；改 runner.py、tools.py、events.py）
- **数据**: 复用 TaskRecord.output_summary JSONField 存 trace，无迁移
- **测试**: apps/creation/tests/ 新增 trace 归因、错误分类重试、参数修复、降级、终止条件用例
- **风险**: 重试会增加单轮耗时/token 消耗——由 `max_tool_attempts` + 全局尝试预算 + 既有预算硬约束
