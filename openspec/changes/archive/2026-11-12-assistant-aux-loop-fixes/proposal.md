# Proposal: 助手规划/分支摘要/会话树 三处收尾修复

## Why

`/code-review` 在 Phase 1 收尾审查中报出三处**已上线能力未真正闭环**的问题。它们不影响单测通过（单测只覆盖各模块自身），但使能力在真实运行中达不到设计意图：

1. **规划生命周期是死代码**：`PlanningEngine.mark_step` / `update_plan` / `should_update_plan` 已实现并有单测，但 runner 从不调用。计划创建后步骤状态永远是 `PENDING`，`GET /plan/` 永远显示 0% 进度，`should_update_plan` 的动态修订永不触发。规划等于"创建完即闲置"。
2. **分支摘要到不了模型**：`BranchSummarizer.summarize_branch` 把摘要挂在**分叉点下作为兄弟叶节点**（`parent_id=fork_point.id`），而 `get_active_branch()` 只走 `active_entry_id` 到根的路径——摘要不在该路径上，永远不会进入模型上下文。花了 LLM 费用生成的摘要被白白丢弃。
3. **/tree 重建导致 UUID 漂移**：`ENABLE_CONTEXT_COMPACTION` 关闭时，会话树不随轮次落盘。`GET /tree/` 每次调用 `get_or_create` 从 DB 重建，`SessionEntry.id` 是 `uuid4()` 随机生成——每次请求拿到一套全新 ID。前端拿着上一次的 `entry_id` 调 `tree/navigate/` 必然 404，导航功能在 flag-off 场景下不可用。

## What Changes

### 1. 规划步骤推进接入 runner 循环（assistant/planning）

- 在 runner 工具调用后，将工具与当前活跃计划的步骤做**启发式映射**并推进状态：
  - 只读工具（`get_*`/`list_*`）→ 当前首个 `PENDING` 且依赖已满足的步骤置 `IN_PROGRESS`
  - 提案类工具（`propose_*`）或某步骤关联的写操作成功 → 置 `COMPLETED`
- 步骤推进后调用 `should_update_plan` / `update_plan`：完成过半或出现 `FAILED` 步骤时触发一次修订（复用已有 `PlanRevision` 机制）。
- 进度变化 `events.emit("plan_progress", ...)`，前端可实时展示执行到哪一步。
- 全部步骤终态时 `finish_plan(plan, COMPLETED/FAILED)`。
- 失败静默：映射/推进任一异常不得影响主轮次（与现有 `_planning_bootstrap` 一致）。

### 2. 分支摘要注入模型上下文（assistant/tree-session）

- 摘要条目**仍在分叉点下落盘**（保留树结构的真实性，便于 `/tree` 可视化回溯"这个分支当初做了什么"）。
- 但不再依赖"摘要恰好落在活动路径上"——改为在 `runner` 构建模型请求时，**主动收集活动路径分叉点下的 `branch_summary` 兄弟条目**，作为一条 `user` 角色的上下文前缀注入（类似 compaction 摘要的注入方式）。
- 注入内容需标注来源（"此前另一分支的探索摘要"），避免模型误认为是当前分支历史。
- 注入失败静默，不阻断轮次。

### 3. /tree 重建 ID 稳定化（assistant/tree-session）

- `_rebuild_from_db` 不再用 `uuid4()` 生成 `SessionEntry.id`，改用**确定性 ID**：以底层 `AssistantMessage.pk` 派生（如 `msg-{pk}`），保证同一会话多次重建得到相同 ID。
- `GET /tree/` 在 flag-off 重建后**落盘一次**（或确保 navigate 用同一重建逻辑），使 `entry_id` 跨请求稳定，`tree/navigate/` 可用。
- compaction 开启（树正常落盘）的场景不受影响：真实条目仍用 `uuid4()`，仅 DB 重建路径用确定性 ID。

## Non-goals

- 不重构 `PlanningEngine` 的步骤模型或 `PlanRevision` 结构（复用现有）。
- 不改变分支摘要的落盘位置（仍是分叉点子节点），只改**注入模型的方式**。
- 不引入向量检索/工作内存等复杂机制（遵循项目"不引入复杂设计"原则）。
- 不改动辅助 LLM 调用入账（已在本次会话中单独完成，`task_record` 已贯穿 plan/reflect/compact/review）。

## Capabilities

### Modified Capabilities

- **assistant/planning**：新增"步骤推进接入执行循环"与"进度事件"要求（原 spec 的"计划进度追踪"仅声明了状态机，未要求 runner 实际驱动）。
- **assistant/tree-session**：
  - 新增"分支摘要注入模型上下文"要求（原 spec 只说"摘要挂分叉点下使新分支可见"，未定义可见的实现路径——实际不可见）。
  - 新增"重建 ID 稳定"要求（原 spec 未覆盖 flag-off 下 DB 重建的 ID 一致性）。

## Impact

### 代码影响

- `apps/creation/assistant/runner.py`：`_loop` 中工具结果处理后增加 `_advance_plan(...)`；构建模型请求处增加分支摘要注入。
- `apps/creation/assistant/planning.py`：新增 `advance_plan_for_tool(session, tool_name, is_error)` 封装映射+推进+修订+发事件。
- `apps/creation/assistant/session_tree.py`：`_rebuild_from_db` 改确定性 ID；新增 `collect_branch_summaries_for_active(tree)` 供注入用。
- `apps/creation/assistant/views.py`：`tree` action 重建后落盘（flag-off 场景）。

### 前端影响

- 会话界面可消费 `plan_progress` 事件展示步骤进度（后端先行，前端面板可延后）。

### 测试影响

- 新增：步骤推进映射（只读→IN_PROGRESS、提案→COMPLETED、全完成→finish）、修订触发、进度事件。
- 新增：分支摘要注入到模型消息、flag-off 下 /tree ID 稳定 + navigate 可用。
- 回归：现有 planning(37)/tree-session(35) 单测须保持通过。

### 风险

- 步骤↔工具映射是启发式，可能误判（缓解：失败静默 + 保守推进，宁可不推进也不错误标记完成）。
- 分支摘要注入增加每轮 prompt 长度（缓解：仅注入被放弃分支的摘要，通常很短，且只在发生过分支切换时存在）。
