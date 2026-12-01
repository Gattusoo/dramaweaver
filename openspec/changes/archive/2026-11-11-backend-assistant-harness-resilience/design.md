# Design

## Overview

两块能力，均落在 `apps/creation/assistant/`：
- **可观测性**（`trace.py` + `eval_hooks.py`）：轮次级 trace/span 树、token/费用归因、eval 钩子框架
- **韧性**（`resilience.py`）：工具调用错误分类 → 确定性重试 / 参数自动修复 / 降级备用工具 / 硬终止

零新增依赖。trace 复用 `TaskRecord.output_summary` JSONField 存 `trace`，无迁移。

## 一、Trace 与 Span（trace.py）

### 数据结构

一次轮次 = 一个 trace。span 用**扁平列表 + parent_id**（便于序列化与增量追加）：

```json
{
  "trace_id": "uuid4",
  "started_at": "iso", "finished_at": "iso", "outcome": "done",
  "totals": {"model_calls": 3, "tool_calls": 6, "tool_retries": 1, "tool_repairs": 1,
             "input_tokens": 4200, "output_tokens": 1800, "cost": "0.063"},
  "spans": [
    {"span_id": "s1", "parent_id": null, "kind": "turn", "name": "assistant_turn",
     "started_at": "iso", "duration_ms": 8300, "status": "ok", "attributes": {}},
    {"span_id": "s2", "parent_id": "s1", "kind": "model_call", "name": "deepseek-v3",
     "started_at": "iso", "duration_ms": 2100, "status": "ok",
     "attributes": {"provider": "deepseek", "model": "deepseek-v3", "iteration": 0,
                    "input_tokens": 900, "output_tokens": 700, "cost": "0.021",
                    "triggered_by_tool": null}},
    {"span_id": "s3", "parent_id": "s1", "kind": "tool_call", "name": "get_scene",
     "started_at": "iso", "duration_ms": 45, "status": "ok",
     "attributes": {"tool": "get_scene", "args_summary": {"scene_id": 12},
                    "is_error": false, "attempts": 1, "retries": 0, "repaired": false,
                    "error_class": null}},
    {"span_id": "s4", "parent_id": "s1", "kind": "model_call", "...": "...",
     "attributes": {"triggered_by_tool": "get_scene", "input_tokens": 2400, "...": "..."}}
  ]
}
```

### 关键归因

- **token/费用归因到模型调用**：每个 `model_call` span 记 `input_tokens`/`output_tokens`/`cost`（来自 gateway.chat 的 usage + CostRecord）。
- **「按工具调用拆解」**：每个 `model_call` span 带 `triggered_by_tool`（该次模型调用前最后一个工具名）。工具返回大结果会撑大下一次 `input_tokens`——通过 `triggered_by_tool` + `input_tokens` 可定位「哪个工具的结果导致 token 膨胀」。
- **重试/修复可见**：`tool_call` span 记 `attempts`/`retries`/`repaired`/`error_class`。

### 实现

`TraceRecorder` 类：`start_turn()` / `span(kind, name, parent_id, attributes)`（上下文管理器，记录起止与状态）/ `finish(outcome)`。span 结束即追加进 `self._spans`。`finish()` 计算 totals 并返回 trace dict，由 runner 写入 `TaskRecord.output_summary["trace"]`（在 `_finish`）。

每个 `tool_call` / `model_call` span 结束时额外 `events.emit(sid, "span", {...})` 推送关键 span（沿用现有事件流；推送失败只记日志，见 events.py:140）。

## 二、Eval 钩子（eval_hooks.py）

- 注册表 `register(point, fn)`：`point ∈ {"turn_end", "proposal_created"}`（本期仅这两点，留扩展）。
- fn 签名 `fn(context: dict) -> dict | None`，context 含 `{session, record, trace, proposals}`。
- runner 在对应点调用 `run_evals(point, context)`：逐个执行，**单点异常吞掉只记日志**（eval 失败绝不阻断主流程）；结果聚合为 `{"point": ..., "results": [{"name", "ok", "detail"}]}`，写入 `trace["evals"]` 并 `events.emit(sid, "eval", ...)`。
- 默认注册表为空——本期只交付框架，指标后续加。

## 三、韧性：错误分类 + 重试/修复/降级/终止（resilience.py）

### 错误分类 `classify(exc) -> ErrorClass`

| ErrorClass | 含义 | 处置 |
|---|---|---|
| `TRANSIENT` | 瞬时故障，重试可能成功 | 确定性退避重试（上限内） |
| `VALIDATION` | 入参 schema 校验失败（确定性） | 先参数自动修复一次；仍失败 → 停止 |
| `PERMANENT` | 未找到/权限/未知工具/确定性业务错误 | 停止（不重试）；可尝试降级备用工具 |

判定依据：
- `TRANSIENT`：`httpx.TimeoutException`/`httpx.TransportError`、`django.db.OperationalError`、celery broker `OperationalError`、以及 `run_tool` 内标记为瞬时的一类。
- `VALIDATION`：`run_tool` 中 `validate()` 抛出的 `ToolError`（在 `tools.py:128` 处打标）。
- 其余 `ToolError` 与未知异常 → `PERMANENT`。
- 未知工具（`tools.py:126`）→ `PERMANENT`（重试无意义）。

### 工具调用状态机（替换 `run_tool` 单次调用）

```
run_tool_resilient(ctx, name, raw_input):
  attempts = 0
  loop:
    if attempts >= max_tool_attempts:  return 终止(达到单工具尝试上限)
    if global_tool_attempts >= max_total_tool_attempts: return 终止(达到全局尝试预算)
    attempts++; global_tool_attempts++
    校验 raw_input:
       VALIDATION 失败 且 未修复过:
           repaired = auto_repair(schema, raw_input)   # 确定性修复
           if repaired: raw_input = repaired; repaired=True; continue(重校验，不计为新 attempt)
           else: 尝试降级；无降级 → 终止(PERMANENT 校验失败且不可修复)
    result, is_error, exc = 执行 handler（savepoint 内）
    if not is_error: return 成功(result)
    klass = classify(exc)
    if klass == TRANSIENT and attempts < max_tool_attempts:
        sleep(backoff(attempts)); continue            # 确定性重试
    if klass in (PERMANENT, VALIDATION):
        fb = fallback_tool(name)
        if fb and fb not in tried: tried.add(name); name=fb; attempts=0; continue  # 降级备用工具
        return 终止(klass)                             # 停止，不重试
    # 其他未知：按终止处理（保守，避免无限）
    return 终止(UNKNOWN)
```

**核心不变量：所有 continue 路径都受 `max_tool_attempts`（单工具，默认 3）或 `max_total_tool_attempts`（整轮全局，默认 = max_tool_calls × 2）硬上限约束；两个计数器单调递增，因此状态机必然在有限步内到达某个终止分支——不存在无限调用。** 重试/修复/降级都消耗计数，不会绕过上限。

### 参数自动修复 `auto_repair(schema, value)`

仅做**确定性**纠正（不猜业务语义），任一生效即返回修复值，否则 None：
- 字符串数字 → 整数（`"12"` → `12`，仅当目标 schema 为 integer 且字符串是纯数字）
- 剥离 schema 未声明且 `additionalProperties=false` 的字段
- 超长 string 按 `maxLength` 截断
- `[x]` → `x`（目标为非 array 却收到单元素数组时）

修复后**重新走完整 `validate()`**，通过才用；不通过返回 None（进入降级/终止）。修复动作记入 span 的 `repaired=true`。

### 降级备用工具

工具装饰器扩展 `@tool(..., fallback="other_tool")`；`fallback_tool(name)` 查表。降级时 `attempts` 重置（备用工具是新的调用），但**全局计数器不重置**（仍受全局预算约束），且记录 `tried` 防环。

### 终止语义

每个终止分支返回 `is_error=True` 的 tool_result（带 `error_class` 与原因）回给模型，**不再重试**；同时 span.status=`error`、记 `error_class`。终止后控制权交回模型/主循环，主循环仍受既有 `max_iterations`/`max_tool_calls`/预算/取消约束。事件流额外 emit `tool_error`（含 error_class），便于前端区分「重试中 / 已终止」。

## 四、runner 集成点

- `_loop`：创建 `TraceRecorder`；模型调用包成 `model_call` span（记 usage/cost/`triggered_by_tool`）；`run_tool` 换成 `run_tool_resilient`，包成 `tool_call` span。
- proposal 生成处触发 `run_evals("proposal_created", ...)`；`_finish` 触发 `run_evals("turn_end", ...)` 并写 trace 到 `output_summary`。
- 新增 `ToolContext` 字段承接修复/重试计数（或封装进 resilience 模块的返回值，避免污染 ToolContext）。

## 五、预算字段

`assistant_budget` 新增可选键（缺省用默认，向后兼容）：
- `max_tool_attempts`（单工具尝试上限，默认 3）
- `max_total_tool_attempts`（整轮全局工具尝试上限，默认 `max_tool_calls * 2`）
- `tool_retry_backoff_ms`（退避基数，默认 250，指数 ×2）

均沿用 `budget_of()` 的合并逻辑（runner.py:41）。
