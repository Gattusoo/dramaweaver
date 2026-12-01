# 计划 IR、执行约束与恢复：开源 Harness 调研

> 目的：为 `2026-11-29-backend-harness-plan-ir`（P1-3）的阻塞项提供外部证据与可落地选项。
> 日期：2026-11-30。方法：E1=源码/仓库，E2=官方文档；本文只补计划、步骤绑定、恢复与 ASK_USER，审批权限层见 `docs/research/tool-permission-approval-survey.md`。
> 开源对照重点：Pi、Hermes、DeepSeek Harness（DSH）、OpenClaw。其中 Pi/DSH 有源码级计划机制，Hermes 是 prompt-only，OpenClaw 的“计划”是 exec prepared plan 而非任务 IR。
> 结论只借用机制，不照搬威胁模型：本项目没有 shell，计划约束的对象是创作工具/生成/付费动作。

## 1. 结论摘要

1. **成熟 harness 的“计划”分成两个不同物件**：语义计划（plan mode 的方案，人看、可审批）与进度清单（`update_plan`/TodoWrite，模型自维护、软约束）。两者混成一个 IR 是 P1-3 当前最大的概念风险。
2. **Plan Mode 是用户显式进入的只读研究/审批阶段**，不是“模型自动判定任务复杂后强制上锁”。Claude Code、Codex、Gemini CLI、Cline 都要求用户进入/切换；CrewAI 的自动 planning 则是软建议且明确不强制。
3. **计划对模型必须可见**：prompt 注入、计划文件或 `update_plan` 工具至少有一种。不可见的计划 + 硬性 `plan_violation` 在成熟产品里没有先例。
4. **步骤绑定必须显式**：要么由编排器逐条执行（LangGraph），要么由模型显式更新步骤状态（Codex `update_plan`、Claude Task 工具）。按工具名猜步骤在执行层不可靠。
5. **计划审批是“进入执行”的闸门，不替代逐动作审批**。Claude Code 审批计划后仍按权限模式逐编辑确认；OpenClaw 批准的是精确 prepared plan，启动前还要重查 policy。
6. **ASK_USER 是独立问题实体**，不是审批：Claude `AskUserQuestion`、Codex `request_user_input`、Gemini `ask_user` 都是结构化问答；阻塞式输入若不能持久化，重启即丢（AutoGen 文档明确警告）。
7. **恢复依赖 checkpoint/事件日志 + 幂等**：LangGraph checkpointer、OpenAI Agents SDK `RunState`、OpenHands 事件状态；共同结论是“恢复不是重跑整轮”，副作用必须幂等，审批不等于 exactly-once。
8. **风险与预算必须由策略/清单决定**：模型自报风险只能更严；CrewAI 明确 `max_steps` 不强制，是反面样本。
9. **开源实现存在三种强度**：DSH 把 plan mode 做成交互状态（明确不是安全边界）+ `todo_write` 事件溯源；Pi 用扩展切换只读工具面 + 文本/步骤计划；Hermes 只做 prompt-only Markdown 计划。强度必须与威胁模型匹配，不能默认“上 IR = 更安全”。

## 2. 横向对比

| 产品 | 计划形态 | 谁维护/可见性 | 执行约束 | 计划审批 | ASK_USER | 持久化/恢复 | 预算/风险来源 |
|---|---|---|---|---|---|---|---|
| Claude Code | Plan Mode 方案 + TodoWrite/Task 清单 | 模型；方案给用户，清单进消息流 | Plan Mode 只读；清单软约束 | 计划审批后退出 plan mode，仍按权限模式逐工具确认 | `AskUserQuestion` 结构化问答，`canUseTool` 回调 | SDK 会话持久化；`defer` 钩子支持长等待后恢复 | 权限规则/模式；分类器不替代规则 |
| Codex CLI | Plan Mode `<proposed_plan>` + `update_plan` 清单 | 模型；方案在对话，清单工具状态 | Plan Mode 只读；`update_plan` 不强制 | 只有显式 developer 消息才退出 Plan Mode；approved plan 按 markdown/path 字节绑定 | `request_user_input`，Plan Mode 内阻塞、其余异步 | 新 turn 执行 approved plan；active turn 时拒绝准备 | 审批策略 + sandbox；计划不降低 |
| Gemini CLI | Plan Mode + Markdown 计划文件 | 模型；文件落 session 目录 | Plan Mode 只读，写仅限 plans 目录 Markdown | `exit_plan_mode(plan_path)` 正式审批，校验路径/内容；驳回留在 Plan | `ask_user`；审批对话框可反馈/外部编辑 | 计划文件随会话保留（默认 30 天）；`/resume` | policy engine allow/deny/ask_user；非交互 ask→deny |
| Cline | Plan/Act 模式 | 模型；Plan 对话 | Plan 不能改文件/执行命令 | 无正式闸门，用户手动切 Act | 通过 Plan 对话/澄清问题 | 对话上下文延续 | 模式即权限 |
| Aider | architect 两阶段提案 | 主模型提案，editor 转编辑 | 提案非结构化；编辑格式约束 | 无计划审批；`/architect` 切换 | 对话 | 会话 | 无计划预算 |
| LangGraph | 计划 = 字符串列表 | 编排器；prompt 内可见 | executor 逐步执行，replanner 更新 | 无内置；用 interrupt 做审批 | `interrupt()` + `Command(resume=...)` | checkpointer/thread_id；节点从头重跑，要求幂等 | 应用自定 |
| CrewAI | 计划注入任务描述 | planner；crew 级注入 | `max_steps` 不强制；步骤有 iteration/timeout | 无审批 | 无内置 HITL | 状态持久化由应用负责 | 无 token/金额上限；effort 参数 |
| AutoGen | 对话式 | agent/UserProxy | 无计划 IR | 无 | `UserProxyAgent` 阻塞输入 | 阻塞期间状态不可保存/恢复；用 `max_turns` 做轮间暂停 | 应用自定 |
| OpenAI Agents SDK | 无计划 IR（逐调用审批） | 应用/模型 | 无 | 逐工具 `needs_approval` | `interruptions` + 自定义输入 | `RunState` 可序列化；服务端权威、原子消费 | 应用自定 |
| OpenHands | 对话/计划预览 | 模型 | 无计划 IR；confirmation policy 管动作 | 逐动作确认（Always/ConfirmRisky） | 暂停/恢复 + 运行中发消息 | 会话状态；确认暂停跨重启未在文档说明 | security analyzer 分类，未知默认确认 |
| Pi | Plan Mode 文本计划 + durable `submit_plan` 步骤 | 模型；扩展注入/用户审批 | Plan Mode 只读工具集；执行后 `[DONE:n]` 软跟踪 | 用户选 Execute/Stay/Refine；durable 示例 `submit_plan` 终止轮次 | `questionnaire` 扩展工具 | session entry/doc，fork asOf | 扩展/工具面 |
| Hermes | Markdown 计划文件 `.hermes/plans/*.md` | 模型；prompt-only | 无状态机/执行约束 | 无正式审批；执行另起一轮 | 通过普通对话/澄清问题 | 文件随 workspace | 无计划预算 |
| DSH | Plan Mode markdown + `todo_write` 快照 | 模型；mode event + todo event | Plan Mode 无工具白名单（靠 sandbox/approval）；todo 软 | `exit_plan_mode` 用 ask_user 决策卡，仅精确 Approve | ask_user（plan-review intent） | mode/todo 事件溯源；pending mode change 可丢 | preset/sandbox；todo 状态校验 |
| OpenClaw | prepared plan（命令/cwd/env hash） | 宿主生成 | 审批绑定精确计划，编辑丢弃 | exec 审批 | `/approve` 卡片 | 待批在权限变更时作废；启动前重查 | tool policy + exec 模式 |

## 3. 产品逐个

### 3.1 Claude Code / Claude Agent SDK（E2）

- **Plan Mode 是研究与审批闸门**：只读探索，默认不能改源码；批准计划后退出 plan mode，转为 auto 或手动逐编辑确认（`permission-modes.md`）。
- 官方文档明确：在可 bypass 的交互终端里 plan mode 不是硬编辑阻断；`-p`、Agent SDK、VS Code chat 保留阻断。也就是说 plan mode 的强度依赖会话类型，不是天然安全边界。
- **计划审批是模式转换**：批准后仍按权限模式逐工具确认；不存在“批准计划=批准所有动作”。
- **TodoWrite/Task 工具是软清单**：模型创建/激活/完成/删除条目，状态是 `pending/in_progress/completed`；应用从 tool_use 流渲染进度，不构成执行约束（`todo-tracking.md`）。
- **ASK_USER 是独立工具**：`AskUserQuestion` 通过 `canUseTool` 回调交给宿主，1-4 个问题、每题 2-4 选项、支持 free-text；长等待用 `PreToolUse` 的 `defer` 持久化后稍后恢复（`agent-sdk/user-input.md`）。子代理不可用。
- 启示：**计划审批与逐动作审批分层**；进度清单与语义计划分开；问题通道要能持久化。

### 3.2 OpenAI Codex CLI（E1）

- **Plan Mode 模板**（`collaboration-mode-templates/templates/plan.md`）：只做非变更性工具（读、搜、检查、dry run、只影响缓存的测试/构建），不能编辑/打补丁/迁移/生成代码；通过 `request_user_input` 问关键问题；最终把方案放在 `<proposed_plan>` 块；**只有显式 developer 消息结束 Plan Mode 才开始执行**；用户在 Plan Mode 里说“执行”会被当作“规划这个执行”。
- **`update_plan` 是另一个东西**：schema 只有 `explanation?` + `plan[]`，每项 `{step, status ∈ pending/in_progress/completed}`，最多一个 `in_progress`；工具描述明确是 TODO/checklist updater，“不是 plan mode”；Plan Mode 内不可用（`plan_spec.rs`、`plan_tool.rs`、`plan.rs`）。
- **approved plan 精确绑定**（`approved_plan.rs`）：批准的是 markdown 文本；可选 path 必须 round-trip、非 symlink、大小一致、字节一致；不匹配回退 inline；准备新 turn 时若已有 active turn 直接拒绝；没有 revision 字段。
- **`request_user_input`**（`request_user_input.rs`）：questions 带 id/header/options/isOther/isSecret，answers 是 id→值数组；Plan Mode 内 `is_blocking=true`，其他模式非阻塞；关联 `call_id/turn_id`；无响应给模型 cancellation error。
- 启示：**语义计划（人审批、可执行边界）与进度清单（模型自维护、软）必须分开**；计划审批要绑定具体内容；ASK_USER 要有阻塞/异步两种形态。

### 3.3 Gemini CLI（E1/E2）

- **Plan Mode 只读**（`docs/cli/plan-mode.md`）：可读文件/搜索/网页（fetch 需确认）/研究子代理/`ask_user`/只读 MCP；写只允许 plans 目录内 Markdown；Plan Mode 的审批不会带出，Plan Mode 内授予的审批反过来全局生效。
- **`enter_plan_mode` / `exit_plan_mode(plan_path)`**（`docs/tools/planning.md`）：exit 必须给 Markdown plan_path，校验位于项目 plans 目录、存在、非空；批准后模式变 DEFAULT/AUTO_EDIT，驳回留在 PLAN 并把反馈交给模型。
- 审批对话框（`ExitPlanModeDialog.tsx`）是“自动接受编辑/手动接受编辑”二选一；非选项文本作为反馈；可外部编辑器修改计划后重新提交。
- 计划文件在 `~/.gemini/tmp/<project>/<session-id>/plans/`，随会话保留（默认 30 天）；没有独立 plan resume，靠会话恢复。
- 启示：**计划文件/路径校验 + 审批对话框 + 驳回反馈**是可落地的最小闭环；但“Plan Mode 审批全局生效”对本项目过宽，不建议照搬。

### 3.4 Cline / Roo Code（E2）

- Plan mode 只读：不能改文件、不能执行命令；`/deep-planning` 做系统探索、依赖映射、详细计划、澄清问题。
- 没有正式审批闸门：用户对话审阅后手动切 Act，切换即放行；上下文延续；复杂时再切回 Plan。
- 启示：面向普通用户时，**“模式切换”比“每个计划步骤都要签字”更自然**；但后端/自动执行场景仍需要服务端闸门。

### 3.5 Aider（E2）

- `architect` = 主模型提案 + editor 模型转具体编辑；提案不是结构化计划，结构在编辑格式层。
- `ask`/`code` 靠用户手动切换。启示：两阶段“规划模型/执行模型”可以降低执行模型要求，但不提供步骤级约束。

### 3.6 LangGraph（E1 tutorial / E2 docs）

- Plan-and-execute（官方 notebook）：`PlanExecute{input, plan: List[str], past_steps, response}`；planner 生成字符串列表；executor 是一个 ReAct agent，每次只执行 `plan[0]`，返回 `past_steps`；replanner 根据已完成步骤重写剩余计划；顺序执行。notebook 明确局限：步骤是线性列表，并行/DAG 需 LLMCompiler 式改造。
- Interrupts：`interrupt(payload)` 暂停，checkpointer + `thread_id` 持久化；`Command(resume=...)` 恢复；**恢复时节点从头重跑**，interrupt 之前副作用必须幂等；多 interrupt 按调用顺序匹配；审批后要重读外部状态。
- 启示：**编排器逐步执行**可得到硬约束，但要求步骤是可执行任务，不是“工具+参数”的松散声明；恢复必须幂等。

### 3.7 CrewAI（E2）

- Agent 级 `PlanningConfig` 与 Crew 级 `planning=True`；crew plan 注入每个 task 描述，agent plan 保留在执行状态。
- **`max_steps` 不强制**；步骤有 `max_step_iterations`/`step_timeout`；失败步骤低 effort 时可能继续；medium/high 才 review/replan；`max_replans` 限制全量重规划；无结构化计划时回退普通执行；**没有计划审批/人审**。
- 启示：**自动 planning 不强制**；若要做硬约束，必须自己校验并执行，不能只靠 prompt。

### 3.8 AutoGen（E2）

- `UserProxyAgent` 阻塞等待 `input_func`，期间团队处于“不可保存/恢复的不稳定状态”；推荐用 `max_turns` 结束一轮、保存状态，下一轮再输入。
- 启示：**阻塞式人工输入必须可持久化**；否则长等待与重启会丢。

### 3.9 OpenAI Agents SDK（E2）

- `needs_approval` 可按工具/谓词；参数不可安全检查时 fail-closed 要求人工；暂停结果在 `interruptions`，按 call ID 绑定；`approve/reject` 后 resume。
- `RunState` 可 JSON/string 序列化；服务端必须认证审批人、授权到 run、原子消费 pending；**客户端快照不可信**；审批不等于 exactly-once，副作用工具要幂等键，未知结果记 unknown 而不是自动重放。
- 启示：**审批状态是服务端资产**；计划审批同理，不能信任客户端提交的 plan/hash。

### 3.10 OpenHands（E2）

- Confirmation mode：`NeverConfirm/AlwaysConfirm/ConfirmRisky(threshold)`；风险分类 LOW/MEDIUM/HIGH/UNKNOWN，未知默认确认；不匹配任何策略的动作在 `WAITING_FOR_CONFIRMATION`，从事件流取 pending actions；拒绝可带 guidance，循环继续让 agent 换方案；`execute_tool()` 可绕过 analyzer/policy（逃生口，需谨慎）。
- `respond_to_confirmation` API 只有 `accept` + `reason`，按 conversation 隐式定位当前 pending action——**弱绑定**，不如 OpenAI SDK 的 call ID；可作为反例。
- Stuck Detector：相同 action-observation 4+ 次、action-error 3+ 次、连续独白 3+ 条、交替 ping-pong 6+ 轮；检测后自动 halt。
- Pause/Resume：`conversation.pause()` / `run()` 保留状态；可暂停期间 `send_message` 改方向。
- 启示：**恢复动作选择可以确定性化**（stuck detector → STOP/ASK_USER），不要全交给模型。

### 3.11 Pi（E1）

- **Plan Mode 是扩展，不是内核**：`examples/extensions/plan-mode` 用 `/plan`、`--plan`、`Ctrl+Alt+P` 切换；进入后禁用 edit/write，只留 `read/bash/grep/find/ls/questionnaire`，其中 `bash` 只允许 `isSafeCommand` 白名单内的只读命令；提示词要求只研究、不改文件，最终把编号步骤放在 `Plan:` 段。注意这是 examples 扩展（非内核默认），durable 示例也在 test 目录，证据强度是“可行实现”而非“产品默认行为”。
- **执行由用户选择**：模型给出计划后，扩展提供 Execute / Stay / Refine 三选一；Execute 才恢复完整工具面，模型逐步执行并在回复中追加 `[DONE:n]`；扩展从 assistant 文本解析进度，属于软跟踪，不是执行约束。
- **durable 示例给出结构化计划**：`packages/durable/test/examples/26-plan-mode.ts` 定义会话级 `PlanDoc`（可 rewind、可按 `asOf` fork），`submit_plan` 工具提交步骤列表并返回 `control:{terminate:true}` 结束规划轮；plan mode = 扩展选择 + 工具面 `[read, submitPlan]`，退出即恢复默认工具。没有独立计划审批实体，审批就是“用户选择进入执行”。
- **`todo.ts` 是另一个简单清单**：add/toggle/clear，无状态机、无审批、无持久化语义。
- 启示：**工具面切换是计划执行约束的最小实现**；结构化计划（`PlanDoc`）可以和审批解耦，但 Pi 的审批只到“是否执行”一层。

### 3.12 Hermes（E1）

- `agent/plan_prompt.py` 显示 `/plan` 是内建入口，但**完全 prompt-only**：没有计划引擎、没有模型工具、没有状态机；提示词要求 PLAN MODE 只规划，不改文件、不跑变更命令、不做外部动作。
- 交付物是 Markdown 文件 `.hermes/plans/YYYY-MM-DD_HHMMSS-<slug>.md`；步骤要求 2–5 分钟粒度、精确路径/代码/验证方式；写完后回复摘要并询问是否执行，**不在同一轮执行**，执行另起一轮。
- 没有计划状态、计划审批、执行约束或恢复语义；`plan_limits.py` 是计费窗口、`plan_snapshot_sync.py` 是计费快照，**不是任务计划**（命名陷阱）。
- 启示：**面向人的建议式规划不需要 IR**；如果 P1-3 的目标只是“先给用户看方案”，Hermes 证明 prompt + Markdown 足够。只有需要服务端强制/恢复时，才值得上 IR。

### 3.13 DeepSeek Harness（DSH，E1/E2）

- **Plan Mode 是协作状态，不是安全边界**（`.agents/notes/archived/feature/2026-07-07-plan-mode.md`）：通过模式选择器、`/plan` 或 `ctx.modes.set` 进入，下一次请求边界生效；**没有 per-mode 工具白名单**，所有工具仍可用，安全性交给 sandbox/approval；`exit_plan_mode` 始终注册，非 plan mode 调用直接拒绝；计划是带标题的 Markdown，记录在 tool call 里，没有独立文件存储。注意这些是仓库内**归档设计笔记**，可能滞后于当前实现，应作为设计证据而非运行时保证。
- **计划审批走 ask_user 决策卡**（`2026-07-30-plan-review-presentation-intent.md`）：单选问题携带完整计划文本 + free-text；只有精确的 Approve 才算同意，其余（Refuse/Chat about it/关闭）一律 fail-closed；拒绝/继续讨论以 `isError` 返回并原样带回反馈。
- **mode 事件溯源但可能丢**：`mode/set` 只进 log、last-write-wins、fold 恢复；审批通过后安排“下一次边界切回 default”，若进程在 idle 时崩溃，pending mode change 可能丢失。恢复必须把“计划模式切换”也当 durable 事件，而不是内存状态。
- **`todo_write` 是整表快照**（`2026-06-29-todo-write-tool.md`）：参数 `todos:[{content,status}]`，状态 `pending/in_progress/completed`，**无 item ID、无 delta**；按 agent 会话保存，事件溯源 `todo/write`，排除出模型历史，下一轮/新会话开始时清空；空列表、重复项、非法状态被拒绝并返回 `isError` 让模型自纠；并行 `in_progress` 由部署策略控制。
- **动态 workflow 不是计划 IR**（`2026-07-05-dynamic-workflows.md`）：JS 脚本在 sandboxed PTC Node 执行，`meta` + body 调用 `agent/parallel/pipeline/phase`；没有声明式 DAG、没有 runtime 审批闸门，journaling/resume 明确推迟；失败项解析为 `null` 继续。
- **审批 seam**（既有调研）：结果封闭为 `allowed-once/rejected/cancelled/unavailable`；审批只进 durable log、不进模型 transcript；`never` 在 answerer 之前拒绝。
- 启示：**没有 sandbox 时，plan mode 本身不提供安全**；必须用工具面/PolicyEngine 补足，或明确它只是 advisory。计划模式切换、计划审批、todo 状态都必须事件溯源，否则崩溃恢复会回退到“无计划”。

### 3.14 OpenClaw（既有调研，E1/E2）

- exec 审批绑定 prepared plan（command/cwd/env hash/可执行文件 real-path/content hash）；审批后编辑参数丢弃，env 变更 mismatch；启动前重查 policy；允许 once/always 但 always 绑定精确 argv+cwd。
- 启示：**批准的是具体计划，不是“可以”**；计划 hash 必须覆盖会改变副作用的参数；执行前 re-check。

## 4. 模式提炼

### 4.1 两个物件，不要混

- **语义计划（Semantic Plan）**：目标、步骤、依赖、工具、目标资源、验收条件、风险、预算；人可审批；变化需 revision；可进入 prompt。
- **进度清单（Progress/Todo）**：步骤 id + 状态（pending/in_progress/completed）；模型自维护；软约束；用于 UI/恢复/停滞检测。
- 把“状态更新”当计划 revision 会让审批反复失效；把“语义计划”当 todo 则无法约束执行。

### 4.2 计划可见性

成熟实现至少有一条：prompt 段（LangGraph/CrewAI）、计划文件（Gemini）、`update_plan` 工具状态回显（Codex/Claude）。**没有“模型看不到计划却强制它遵守”的先例。**

### 4.3 步骤绑定

- 编排器绑定（LangGraph）：计划步骤是可执行任务，executor 逐步跑；适合 DAG/并行，但改变 agent 架构。
- 模型显式绑定（Codex `update_plan`、Claude Task 工具）：模型声明步骤和状态；适合保持现有工具循环，但只是软约束。
- 模型显式传 `step_id`：本项目的折中——工具调用带 `plan_step_id`，runner 校验该步骤存在、依赖满足、工具匹配；既不改变循环，又能硬校验。
- 按工具名猜（现状 `advance_plan_for_tool`）只能做启发式进度，不能作为执行约束。

### 4.4 审批层次

- 计划审批 = 进入执行/模式的闸门。
- 逐动作审批 = P1-1 PolicyEngine 的 ask，绑定 run/tool_use/args。
- 两者不能互相替代；默认应“计划审批 + 逐动作审批”，只有用户显式选择 auto 模式时才允许计划内动作少问（Claude Code 的 “auto accept edits” 是显式选择）。
- 计划 hash 覆盖语义字段 + 每步规范参数/目标；状态/备注/时间戳不进 hash；语义变化 → revision + 旧审批作废；进度更新不 bump。

### 4.5 ASK_USER

- 独立实体：问题、选项、free-text、call_id/turn_id、回答 map。
- 必须可持久化、可恢复；非交互通道 fail-closed。
- 不适合复用 `WAITING_APPROVAL`（会与“批准/拒绝”语义和消息 409 冲突）。

### 4.6 恢复

- 事件日志/checkpoint 是事实源；恢复从最后完成步骤/游标继续。
- 节点重跑/工具重试要求幂等；审批消费与执行不能假设原子，未知结果转人工。
- 计划游标、pending question、plan approval 都应进 journal/snapshot；DB 是权威，事件可重建。

### 4.7 风险与预算

- 风险：manifest/policy/analyzer 决定；模型自报只能更严；未知风险默认确认（OpenHands ConfirmRisky/unknown）。
- 预算：计划步骤预算是子限额；会话/轮次硬上限仍然是最终约束；planner 的 `max_steps` 只是提示（CrewAI 明示不强制）。

### 4.8 反模式

| 反模式 | 后果 | 证据 |
|---|---|---|
| 计划不可见但硬性拒绝未声明工具 | 模型懵、任务失败、频繁 plan_violation | 所有成熟实现都让计划可见 |
| 按工具名推断步骤完成 | 同工具多步/重试时状态错乱 | 现状 `advance_plan_for_tool` 仅启发式 |
| 计划审批替代逐动作审批 | 一次批准放大到任意参数/多步 | Claude/OpenClaw/OpenAI SDK 均为分层 |
| 计划 hash 不含实际参数/目标 | 批准 A 执行 B | OpenClaw prepared plan 精确绑定 |
| 用频道消息/审批卡承载 free-text 问题 | 语义混淆、无法恢复 | Claude/Codex 独立 question 工具 |
| 阻塞输入不落库 | 重启丢等待 | AutoGen 明示不可保存/恢复 |
| 自动 planning 直接强制 | 用户被意外上锁；模型绕过或频繁违规 | Claude/Codex/Gemini/Cline 都要显式进入 |
| 模型自报风险当安全边界 | 提示注入/误判 | 既有审批调研反模式表 |

### 4.9 开源对照补充结论

- **三种强度并存，选型看威胁模型**：Hermes（prompt-only Markdown）适合“人看建议”；Pi（工具面切换 + 文本计划）适合“单用户交互式 agent”；DSH（mode 事件 + todo 快照 + ask_user 决策卡）适合“有 sandbox 兜底的产品”。DSH 明确说 plan mode 不是安全边界；没有 sandbox 的 P1-3 不能只抄它的 mode，必须把工具面/PolicyEngine 作为约束。
- **计划与 todo 是两套状态**：DSH 的 plan 是 markdown 协作产物，`todo_write` 是整表替换的事件溯源清单；Pi 的 `PlanDoc` 是结构化计划，`[DONE:n]` 是文本进度。P1-3 应保持 PlanIR（语义）与 PlanProgress（状态）分离，避免用 todo 更新触发审批失效。
- **计划审批是模式/轮次闸门**：Pi 的 Execute 选择、DSH 的精确 Approve 都只决定“是否进入执行”，不替代逐动作审批；DSH 只有精确 Approve 才算同意，其余 fail-closed，值得照搬。
- **持久化要覆盖模式本身**：DSH 的 pending mode change 在崩溃时可能丢失，说明只持久化计划内容不够；P1-3 的 journal 必须记录 plan_mode 进入/退出、当前 revision 和待生效切换。
- **不要把 workflow 引擎当计划 IR**：DSH 动态 workflow 是 JS 编排器，无 DAG、无审批、无恢复；P1-3 若以后要做并行/工作流，应作为独立能力，不要混入 PlanIR。

## 5. 对 P1-3 的建议

### 5.1 定位：显式 Plan Mode，而非“复杂度自动上锁”

- 保留现有 `ENABLE_PLANNING` 自动规划为**建议模式**：生成计划、事件、进度，但不做 `plan_violation`。
- 新增显式 `plan_mode`（用户进入/请求规划）才启用 PlanIR 校验、审批与执行约束；新增 `ENABLE_PLAN_IR`（默认 off）作为总开关。
- 显式 Plan Mode 下无合法 IR 时 **fail-closed**（继续规划/提问），不回退到“无计划可写”。自动规划失败则维持现有行为。
- DSH 的 plan mode **没有 per-mode 工具白名单**，靠 sandbox 兜底；本项目没有 shell 沙箱，必须用“工具面收窄 + PolicyEngine”实现 Plan Mode 的只读/受限语义，否则 plan mode 只是 UI 状态。Pi 的扩展式工具面切换（只留 read/grep/find/ls + 只读 bash 白名单）是可借鉴的最小实现。

### 5.2 两个物件

- `PlanIR`（语义）：存 `Plan.ir` JSON 或独立 `PlanIR` 表；`plan_hash` 覆盖 goal/step tool/args/target/deps/acceptance/risk/budget，不覆盖 status/note。
- `PlanProgress`（进度）：步骤状态/当前 step/notes；可由模型通过 `update_plan` 类工具或 runner 根据 `plan_step_id` 更新；进 journal/snapshot。
- 可参考 DSH `todo_write`：整表快照、无 ID/delta、状态校验、事件溯源、排除模型历史、下一轮清除；但 DSH todo 是“每轮重建”的 UI 状态，不能当跨轮计划审批依据。可参考 Pi `PlanDoc`：会话级、可 rewind/fork、步骤为字符串列表；P1-3 先不做 fork，但 revision 模型要留余地。

### 5.3 可见性与绑定

- `system_prompt` 增“当前计划”段：step id、标题、工具、依赖、状态、验收；另提供 `get_plan` 只读工具。DSH todo 明确排除模型历史且下一轮清空，说明“模型自报清单”不能当跨轮记忆；PlanIR 必须显式注入。
- 工具调用带 `plan_step_id`（或包装层注入）；runner 校验：step 存在、依赖完成、工具与 manifest 匹配；否则 `plan_violation`（不执行、不完成步骤）。
- Pi 的 `[DONE:n]` 证明文本标记只能做 UI/软进度；硬校验必须在工具执行前由 `plan_step_id` 完成，不能用执行后文本解析。DSH `todo_write` 同样只是模型自报，不能作为“步骤已完成”的权威。
- `update_plan` 只允许更新状态，不允许改语义；语义变更走 revision。

### 5.4 审批

- 新增计划审批实体：`AssistantPlanApproval` 或 `AssistantApproval.kind=plan` + `plan/revision/plan_hash`，`tool_use_id` 可空；不要合成假 tool_use_id。
- 计划审批**不消费于单次工具尝试**；有效至 revision 变化/TTL/取消。逐动作审批仍由 P1-1 消费。
- API 建议 session 作用域：`GET/POST /api/assistant/sessions/{id}/plan/...`（与现有端点一致）；run 作用域只做“当前轮所属计划”的别名。
- 审批卡展示每步工具、目标、args_summary、风险、成本；批准选项默认“手动逐动作确认”，另有显式“计划内自动放行”模式（类似 Claude Code auto accept）。
- DSH 的计划审批只有**精确 Approve** 才同意，Refuse/Chat about it/关闭一律 fail-closed；拒绝/继续讨论以 `isError` 返回反馈。可借鉴到 `AssistantPlanApproval` 的决策语义：`approved` 必须显式，`chat/refine` 不是批准。
- DSH 审批通过后“下一次边界切模式”，必须 journal；P1-3 的 approve 也要记录 `effective_at`/pending transition，崩溃恢复时不丢。

### 5.5 ASK_USER

- 新增结构化 `request_user_input` 工具 + `WAITING_INPUT` 状态；问题/选项/回答 JSON；`input_required/input_received` 事件；回答通过专用端点恢复（不能靠普通消息，普通消息在等待态仍 409）。
- 非交互/无人值守：直接 deny/stop，返回 `input_unavailable`；子代理不允许提问（Claude Code 同样限制）。
- 超时/取消/错误分别有语义；回答幂等。
- DSH 把 plan review 作为 ask_user 的 intent（`plan-review`），问题携带完整计划；说明计划审批与 ASK_USER 可共用问题通道，但 P1-3 仍需独立实体/状态与恢复端点，不能把计划审批塞进普通问答。Hermes 的 `/plan` 只用普通对话问“是否执行”，没有结构化问题，不适合无人值守/恢复，是反证。

### 5.6 恢复

- 任务增加：`plan_created/plan_revised/plan_step_started/plan_step_completed/plan_approval_*/input_*` 事件；snapshot 折叠 plan_id/revision/plan_hash/cursor/step statuses/pending_question；`resume_state` 从 cursor 继续；崩溃窗口以 DB 计划/审批为权威。
- DSH 的 mode 事件 last-write-wins + fold，且 pending mode change 可能丢；P1-3 的 snapshot 必须包含 `plan_mode` 与 pending transition，恢复时从 DB 重放，不依赖内存。DSH todo 排除模型历史且下一轮清空，PlanProgress 若要跨轮可见必须显式写回 prompt。
- 测试：批准后执行前崩溃、revision 变化后恢复、pending question 跨重启、重复恢复不重放步骤、plan_mode 切换后崩溃恢复。

### 5.7 风险与预算

- validator 从 `tool_manifest` 取 risk/effect/reversible/requires_confirmation；计划声明只能更严；未知工具/无 manifest 的注册表工具默认拒绝（或在 P1-3 明确“计划内不支持注册表工具”）。
- 预算用 `budget_of(session)` 的有效值，不用 `DEFAULT_BUDGET` 当硬上限；步骤预算是子限额；计划总预算跨轮累计，轮次预算仍独立；`tokens` 若保留需新增真实计数源，否则从 PlanStep 去掉。
- 执行前重查 policy/payer/预算/权限（OpenClaw re-check）。
- DSH todo 对空/重复/非法状态返回 `isError` 让模型自纠，可借鉴到 PlanIR validator；但 todo 的 content 是自由文本，不能作为工具绑定依据。DSH plan mode 无工具白名单、风险由 sandbox 兜底；我们没有 sandbox，**manifest/policy 必须是唯一风险源**，计划声明只能更严。

### 5.8 修订与审批失效

- `_maybe_revise` 的自动进度修订与“语义 revision”分开：进度更新只写 `PlanProgress`；语义变更才 bump revision、取消旧计划审批。
- `plan_hash` 稳定序列化（canonical JSON），不含状态/备注/时间；旧 IR 无 hash 时按“无 IR 降级”处理，不能静默放行。
- DSH 的 mode/todo 都是事件溯源，语义 revision 与进度更新分离，与本节一致；Pi `PlanDoc` 的 fork/rewind 说明“计划分支”是产品能力，P1-3 先不做，但 revision 模型要为未来 fork 留余地。

### 5.9 规格与拆分

- 补 MODIFIED spec delta：`assistant/planning`、`assistant/multi-agent`、`assistant/trace`；任务 8.2 改为“归档时生成主 spec”。
- 建议三阶段：
  1. **P1-3a**：IR/校验/hash/持久化、prompt 可见性、`update_plan`/`get_plan`、journal 事件/snapshot、session API、开关默认 off；不做执行约束。
  2. **P1-3b**：显式 Plan Mode、计划审批、revision 失效、ASK_USER/WAITING_INPUT。
  3. **P1-3c**：`plan_step_id` 绑定、工具面约束、预算、四恢复动作、stuck detector、ToT/Reflection 接入。
- 每阶段都可独立回归；避免 40 任务一次性引入行为变更。

## 6. 需要拍板的问题（推荐项）

1. **是否引入显式 Plan Mode？** 推荐引入；自动规划保持建议模式。否则“自动规划 + 硬约束”会同时带来用户意外和模型绕过。
2. **计划与进度是否分开？** 推荐分开（PlanIR + PlanProgress/update_plan）。
3. **步骤绑定方式？** 推荐模型显式 `plan_step_id`，runner 校验；不做按工具名推断；不改为编排器执行。
4. **计划审批与逐动作审批关系？** 推荐“计划闸门 + 默认逐动作审批”，显式 auto 模式才减少询问；计划审批不消费于单次工具调用。
5. **ASK_USER 通道？** 推荐独立 `request_user_input` + `WAITING_INPUT` + 专用恢复端点；不复用审批/普通消息。
6. **计划作用域与 API？** 推荐 session 级计划、session 级 API；run 端点只做别名。
7. **注册表工具是否进计划？** 推荐 P1-3 先拒绝无 manifest 工具；P1-3 或 P2-1 再补动态 manifest。

## 7. 来源

| 来源 | 等级 | 用途 |
|---|---|---|
| https://code.claude.com/docs/en/permission-modes.md | E2 | Plan Mode 只读/审批/退出模式 |
| https://code.claude.com/docs/en/agent-sdk/user-input.md | E2 | AskUserQuestion、canUseTool、defer |
| https://code.claude.com/docs/en/agent-sdk/todo-tracking.md | E2 | Todo/Task 工具软清单 |
| https://github.com/openai/codex/blob/main/codex-rs/collaboration-mode-templates/templates/plan.md | E1 | Codex Plan Mode 只读、proposed_plan、request_user_input |
| https://github.com/openai/codex/blob/main/codex-rs/core/src/tools/handlers/plan_spec.rs | E1 | update_plan schema/描述 |
| https://github.com/openai/codex/blob/main/codex-rs/protocol/src/plan_tool.rs | E1 | update_plan 状态/约束 |
| https://github.com/openai/codex/blob/main/codex-rs/core/src/session/approved_plan.rs | E1 | approved plan 字节绑定/新 turn |
| https://github.com/openai/codex/blob/main/codex-rs/core/src/tools/handlers/request_user_input.rs | E1 | 阻塞/异步、call_id/turn_id |
| https://github.com/google-gemini/gemini-cli/blob/main/docs/cli/plan-mode.md | E1/E2 | Gemini Plan Mode/计划文件/审批 |
| https://github.com/google-gemini/gemini-cli/blob/main/docs/tools/planning.md | E1 | enter/exit_plan_mode、plan_path 校验 |
| https://github.com/google-gemini/gemini-cli/blob/main/packages/cli/src/ui/components/ExitPlanModeDialog.tsx | E1 | 审批选项/反馈/编辑 |
| https://docs.cline.bot/features/plan-and-act | E2 | Plan/Act、只读、手动切换 |
| https://aider.chat/docs/usage/modes.html | E2 | architect 两阶段、无结构化计划 |
| https://docs.langchain.com/oss/python/langgraph/interrupts | E2 | checkpointer、resume、幂等 |
| https://github.com/langchain-ai/langgraph/blob/23961cff61a42b52525f3b20b4094d8d2fba1744/docs/docs/tutorials/plan-and-execute/plan-and-execute.ipynb | E1 | plan-and-execute 的列表计划/逐步执行/replanner |
| https://docs.crewai.com/concepts/planning | E2 | 计划注入、max_steps 不强制、回退 |
| https://microsoft.github.io/autogen/stable/user-guide/agentchat-user-guide/tutorial/human-in-the-loop.html | E2 | 阻塞输入不可恢复、max_turns 暂停 |
| https://openai.github.io/openai-agents-python/human_in_the_loop/ | E2 | 逐调用审批、RunState、服务端权威、非 exactly-once |
| https://docs.openhands.dev/sdk/guides/security.md | E2 | confirmation policy、风险分类、WAITING_FOR_CONFIRMATION |
| https://docs.openhands.dev/sdk/guides/agent-server/api-reference/events/respond-to-confirmation.md | E2 | accept/reason、隐式 pending（弱绑定反例） |
| https://docs.openhands.dev/sdk/guides/agent-stuck-detector.md | E2 | 卡死阈值/自动停止 |
| https://docs.openhands.dev/sdk/guides/convo-pause-and-resume.md | E2 | pause/resume |
| https://github.com/earendil-works/pi/blob/main/packages/coding-agent/examples/extensions/plan-mode/README.md | E1 | Pi Plan Mode 工具面/执行/进度 |
| https://github.com/earendil-works/pi/blob/main/packages/coding-agent/examples/extensions/plan-mode/index.ts | E1 | Pi 只读 bash 白名单、`[DONE:n]`、session entry |
| https://github.com/earendil-works/pi/blob/main/packages/coding-agent/examples/extensions/todo.ts | E1 | Pi todo 简单清单 |
| https://github.com/earendil-works/pi/blob/main/packages/durable/test/examples/26-plan-mode.ts | E1 | Pi `PlanDoc`/`submit_plan`/fork asOf |
| https://github.com/earendil-works/pi/blob/main/packages/durable/src/harness/task-graph.ts | E1 | Pi durable 任务图/计划原语 |
| https://github.com/NousResearch/hermes-agent/blob/main/agent/plan_prompt.py | E1 | Hermes prompt-only `/plan`、Markdown 计划文件 |
| https://github.com/NousResearch/hermes-agent/blob/main/agent/plan_limits.py | E1 | Hermes 计费窗口（非任务计划，命名陷阱） |
| https://github.com/NousResearch/hermes-agent/blob/main/agent/plan_snapshot_sync.py | E1 | Hermes 计费快照（非任务计划） |
| https://github.com/deepseek-ai/deepseek-harness/blob/master/.agents/notes/archived/feature/2026-07-07-plan-mode.md | E1 | DSH Plan Mode 非安全边界、无工具白名单、mode 事件 |
| https://github.com/deepseek-ai/deepseek-harness/blob/master/.agents/notes/archived/feature/2026-07-30-plan-review-presentation-intent.md | E1 | DSH 计划审批决策卡、精确 Approve、fail-closed |
| https://github.com/deepseek-ai/deepseek-harness/blob/master/.agents/notes/archived/feature/2026-06-29-todo-write-tool.md | E1 | DSH `todo_write` 整表快照/状态校验/事件溯源 |
| https://github.com/deepseek-ai/deepseek-harness/blob/master/.agents/notes/archived/feature/2026-07-28-todo-plan-clears-on-next-turn.md | E1 | DSH todo 下一轮清空、排除模型历史 |
| https://github.com/deepseek-ai/deepseek-harness/blob/master/.agents/notes/archived/feature/2026-07-26-todo-parallel-in-progress.md | E1 | DSH 并行 in_progress 策略 |
| https://github.com/deepseek-ai/deepseek-harness/blob/master/.agents/notes/archived/feature/2026-07-05-dynamic-workflows.md | E1 | DSH 动态 workflow 非计划 IR |
| docs/research/tool-permission-approval-survey.md | 内部 | OpenClaw prepared plan、DSH 审批 seam、Hermes/Pi、既有反模式 |
