# Proposal: Phase 1（P0 核心认知能力）max 级审查缺陷修复

## Why

对已归档的 Phase 1（`2026-11-11-agent-maturity-upgrade` 的 1.1–1.8，项目记忆 / 树状会话 / 上下文压缩 / 分支摘要 / 规划引擎 / 成本预测 / 提案预览 / Agent 辅助审查）做 `/code-review max` 专项深审，确认 15 处缺陷。

Phase 1 此前只有一次收尾 `/code-review`（3 项，产出 `2026-11-12-assistant-aux-loop-fixes`）和一次 `/simplify`，从未以阶段为单位做过 max 级专项审查；全仓 max 审查命中的是 ai_gateway / 字幕 / 调度路径，Phase 0 max 审查覆盖的是 memory / planning / tree / compaction / evaluation 的"首轮"缺陷。本轮是 Phase 1 的第一次专项深审。

其中 6 项会让 Phase 1 的能力**静默失效或直接 500**，且多数不是"新代码有 bug"，而是"测试只覆盖了自己构造的形状"——生产写入形状与测试形状不一致，所以套件全绿。最严重的一项（会话树快照判断）是 Phase 0 max 修复 4.4 引入的回归。

## What Changes

### A. 会话树与压缩（用户可达，静默丢失上下文/永久压不了）

- **`/tree/` 快照判断把压缩树整个抹掉**：过期判断只统计 `user_message`/`tool_result` 条目，却与**全部** `AssistantMessage` 比较，因此任何有 assistant 回复的会话都恒判过期 → 每次前端刷新都从数据库重建并覆盖 JSONL，**删除 compaction 与 branch_summary 条目、重置 `active_entry_id`**。压缩静默失效（上下文退回全量、token 爆炸），被放弃分支的摘要丢失，用户的导航指针消失。该刷新逻辑本应只在树不随轮次落盘（`ENABLE_CONTEXT_COMPACTION=false`）时生效。
- **压缩分组读错字段导致切割点退化**：`_tool_call_groups` 读 `entry.content["tool_use_id"]`，但生产写入是 `{"blocks":[...]}`、id 嵌在 block 内，故 `tuid` 恒 `None`、`open_use` 永不弹出，此后所有条目被并进上一个工具组。切割点远比设计粗，当前轮的用户请求永远无法独立成组。测试之所以全绿，是因为 `test_compaction.py` 手工构造了生产从不写的顶层形状。
- **单组时永久拒绝压缩**：`find_cutoff_point` 对"唯一/最后一组"返回该组起始索引，单组时即 `0`，而 `compact()` 把 `0` 当作"无需压缩"哨兵。首次压缩后若待压缩池只剩一个工具组，会话此后**每一轮都压不了**，直到供应商报上下文超长。
- **导航判定在第二轮就失效**：`_tree_navigated` 用 `active_entry_id != entries[-1].id` 推断，但本轮消息 append 后导航点即成为尾条目 → 恒 False → 回落全量 `build_history`，被放弃的分支重新进入上下文（违反 tree-session 现行 spec）。且 `_merge_current_turn` 只并当前运行轮次，导航后已完成的轮次丢失。
- **分支摘要从上线起就是空的**：`_extract_clues` 查 `type == "tool_call"` 与 `content["lesson"]`，但 runner 只写 `user_message`/`assistant_message`/`tool_result`，反思条目写的是 `lessons_learned`。所有摘要都是"在另一个分支中进行了一些探索"，Phase 1.4 的能力实际未生效。
- **摘要注入产生连续两条 user 消息**：注入消息是 `user` 且未与本轮用户消息合并，Anthropic 要求严格角色交替 → Claude 供应商 400（OpenAI 兼容供应商容忍，故未暴露）。

### B. 成本安全门（用户可达，最贵的操作被显示为免费）

- **新剧提案预览估 0 元**：`cost_estimate` 在 `impacted_asset_ids` 为空时返回 `estimated_cost="0"` 且 `requires_confirm=False`，而受影响资产只统计 `status=READY` —— 全新短剧正是这个状态。用户看到"免费"就批准了产品里最贵的操作，`request_generation` 的确认流程被绕过。
- **任务级估算忽略规模**：`estimate_task_cost` 忽略全部 `ctx` 参数、永远按 `count=1` 一个平铺单价计价。`PREVIEW_RENDER` 把整集预览按**1 秒视频**计价；`ASSISTANT_TURN` 按 1k tokens 计价（实测低报约 16 倍），逐轮预算检查与成本预测系统性偏低。

### C. 规划生命周期（能力静默卡死）

- **写优先的计划永远停在 0%**：写工具只能把"已 `IN_PROGRESS`"的步骤置 `COMPLETED`，只有只读工具能把 `PENDING` 提升为 `IN_PROGRESS`。首个动作是 `propose_*` 的计划永不推进、永不修订/收尾，且因计划仍为 ACTIVE 而**挡住该会话后续所有新计划**。
- **停滞检测被自己刷新**：`mark_step` 对 note-only 变更也刷新 `updated_at`，而每次工具失败都会写 note → 重试同一坏工具的 agent 无限刷新自己的停滞时钟，放弃/重建路径永不触发。另外 `AGENT_PLAN_STALL_TURNS=0`（文档语义为禁用）被 `or PLAN_STALL_TURNS` 变成 50，`turns<=0` 分支不可达。
- **重复步骤 id 重分配会撞后续 id**：`while sid in seen_ids: sid += 100` 可能跳到后面某步已使用的真实 id，且 `depends_on` 从不重映射 → 依赖指向错误的步骤，真正的步骤不可达。

### D. 记忆与审查（500 与"清不掉"）

- **记忆永远清不掉**：`get_or_create_memory` 在 `content` 为空时重新灌模板，主动清空记忆后下次读取即被恢复，返回的 revision 立刻过期，下一次 `memory_save` 必冲突。
- **主观审查解析崩溃**：`_normalize_review` 假定 `dimensions` 是对象，模型返回 `null`/数组/字符串时抛 `AttributeError`，且该调用位于 `review_episode_llm` 的 try 之外 → `GET /api/assistant/review/` 返回 500。

### E. 共享 LLM 输出解析（付费输出被丢弃）

- **JSON 提取贪婪到最后一个括号**：`_JSON_RE = r'\{.*\}|\[.*\]'` 会吞到响应里最后一个括号，JSON 之后只要出现含 `{}`/`[]` 的说明文字（或又一个示例块）就解析失败 → 付费输出被丢弃，规划分解、反思、审查、经验提取、分支摘要全部降级到启发式。

### F. 会话树导航端点权限（越权 + 未计费）

- **`tree/navigate` 缺写权限与轮次守卫**：既无 `can_write_play` 也无 `active_task` 检查（`messages`/`compact` 都有），且会执行一次**未计入预算、无限流**的分支摘要 LLM 调用。已被降级为只读的用户仍能拿到 200 并触发付费调用；轮次进行中导航会被 runner 的整树落盘静默覆盖。

### G. 工具韧性与技能加载（模型/用户输入直接击穿整轮）

- **参数自动修复会抛异常并击穿整轮**：`auto_repair` 的整数分支用 `v.strip().lstrip("-").isdigit()` 判定（会剥掉**全部**前导负号），却用 `int(v.strip())` 转换。`"--5"` 通过判定后 `int("--5")` 抛 `ValueError`，而 `_validate` 的调用点在 `ToolExecutor.run` 内**任何 try 之外**。异常经 `recorder.span`（trace 的 span 会 re-raise）传播到 `_loop`，仅被 `run_assistant_turn` 的兜底 except 捕获 → 一个畸形模型参数（模型输出属不可信输入）使**整轮失败为 `outcome=error`**，丢弃本轮已收集的全部工具结果，违反 `run` 自己声明的「永不抛异常；所有失败都以 is_error 结果返回给模型」。
- **一个畸形自定义技能文件让助手整体不可用**：`_compile_triggers` 只捕获 `re.error`。当 `skill.md` 的 `triggers: [1, 2]` 经 `_parse_scalar` 的 `json.loads` 变成整数时，`re.compile(1)` 抛 `TypeError`。该调用链是 `skill_registry(refresh=True)` / `match()` → `system_prompt()` → `_skills_section`，位于 `runner` 任何 try 之前。`ENABLE_SKILLS` 开启时，**每个会话的每一轮**都在构建 system prompt 时崩溃，`GET /api/assistant/skills/` 也 500。用户自建文件的一处笔误即可拖垮整个能力。

### H. 评估口径与成本错误分支（指标失真 + 错误被当成免费）

- **自动过期被计为用户拒绝**：`record_user_satisfaction` 把 `STALE` 计入「已决议」，但 `create_proposal` 在**更新的提案指向同一目标时会自动**把旧提案置为 STALE。实测 1 条 APPLIED + 2 条自动过期 = 接受率 0.333，而用户其实应用了唯一看到的那条提案。agent 自身的取代行为被记成用户不满，指标系统性偏低。
- **成本估算的错误分支被当作正常结果返回**：`estimate_generation_cost` 在目标不存在或跨剧时返回 `{"error": ...}` 字典，视图直接把它塞进 `Response` → HTTP 200 + `estimated_cost: "0"` 且无 `requires_confirm`。前端据此把一次非法操作渲染成「免费」。

## Capabilities

### New Capabilities

- `assistant/cost-prediction`：任务级与提案级成本预测的估算口径（规模参数、无 READY 资产时的结构化兜底、确认阈值可达性）。此前 1.8.2 的成本预测从未写成主 spec。
- `assistant/llm-output-parsing`：从付费 LLM 输出中提取结构化 JSON 的健壮性要求（容忍前后说明文字与围栏、不得因尾部括号丢弃输出、失败降级而非崩溃）。

### Modified Capabilities

- `assistant/tree-session`：快照刷新仅在树不落盘时生效；导航判定不得因本轮追加而失效且需并入导航后完成的轮次；分支摘要线索须取自实际写入的条目类型；摘要注入须与本轮用户消息合并以满足角色交替。
- `assistant/session`：`tree/navigate` 须校验写权限与无运行中轮次，其分支摘要 LLM 调用须计入轮次预算并受限流约束；参数自动修复须在韧性层的降级边界内执行，修复失败按 VALIDATION 处理而非抛穿整轮。
- `assistant/planning`：写工具须能推进首个 `PENDING` 步骤；停滞时钟只由状态变化刷新且阈值 0 表示禁用；重复 id 重分配须避开后续真实 id 并同步重映射 `depends_on`。
- `assistant/memory`：空内容是合法状态，主动清空后不得自动重新灌入模板。
- `assistant/review`：主观审查输出规整须对 `dimensions` 非对象健壮，解析失败降级而非 500。
- `assistant/skills`（新建）：技能注册表须对自定义技能文件的畸形字段容错，单个文件的问题不得使提示词构建或技能列表接口失败。
- `assistant/evaluation`：提案接受率须排除系统自动过期；指标口径须只反映用户的真实决定。

## Impact

### 代码影响

- `apps/creation/assistant/views.py`：`tree` 快照刷新条件；`tree_navigate` 权限/轮次守卫与限流。
- `apps/creation/assistant/compaction.py`：`_tool_call_groups` 读 block 内 `tool_use_id`；`find_cutoff_point` 单组语义（`0` 哨兵冲突）。
- `apps/creation/assistant/runner.py`：`_tree_navigated` 判定基准；`_merge_current_turn` 轮次范围；分支摘要注入与本轮用户消息合并。
- `apps/creation/assistant/session_tree.py`：`BranchSummarizer._extract_clues`/`collect_cumulative`/`should_summarize` 对齐真实条目类型；`branch_summary_inject_messages` 角色合并。
- `apps/creation/assistant/planning.py`：`advance_plan_for_tool` 写优先路径；`mark_step` 停滞时钟；`_plan_stalled` 阈值 0；`_normalize_steps` 重复 id 与 `depends_on` 重映射。
- `apps/creation/assistant/project_memory.py`：`get_or_create_memory` 不再以空内容判为未初始化。
- `apps/creation/assistant/agent_review.py`：`_normalize_review` 对 `dimensions` 非对象健壮，移入降级边界。
- `apps/creation/assistant/preview.py`：`cost_estimate` 无受影响资产时的结构化兜底。
- `apps/creation/assistant/cost_estimator.py`：`estimate_task_cost` 使用 `ctx`（镜头数/时长/token）。
- `apps/creation/assistant/llm_text.py`：JSON 提取改为括号配平（复用 `apps/creation/tasks.py` 已有实现）。
- `apps/creation/assistant/resilience.py`：`auto_repair` 整数判定与转换口径一致；`_validate` 纳入降级边界。
- `apps/creation/assistant/skills.py`：`_compile_triggers` 与 `_load_skill_file` 对非字符串/非法字段容错。
- `apps/creation/assistant/evaluation.py`：`record_user_satisfaction` 排除自动过期。
- `apps/creation/assistant/views.py`：成本估算错误分支返回 4xx 而非 200 零费用。

### 测试影响

需修正"测试构造了生产从不写入的形状"这一类失真：`test_compaction.py` 的工具组构造、`test_session_tree.py` 的分支摘要构造、`test_planning.py` 的计划推进构造须改为经真实写入路径产生数据。新增回归覆盖：快照刷新不得在 compaction 开启时覆盖树、单组可压缩、导航跨轮次生效、写优先计划可达终态、空记忆可清空、`dimensions` 非对象不 500、JSON 尾部说明可解析、`tree/navigate` 只读成员 403、畸形参数不抛穿整轮、畸形技能文件不使提示词构建失败、自动过期不计入接受率。

### 契约与兼容性

- `tree/navigate` 对只读成员由 200 改为 403，对运行中轮次由 200 改为 409 —— 与 `messages`/`compact` 现有语义一致，属修正而非破坏。
- `estimate_task_cost` 的返回值数值会变化（更接近真实费用），`breakdown` 结构保持兼容。
- `/api/assistant/cost/` 对不存在/跨剧目标由 200 零费用改为 4xx —— 属修正。
- 无数据库迁移，无新增依赖，无前端契约变更（前端只需处理原本就该处理的 4xx）。

## Non-goals

- 不审也不改 1.8.3 的确定性审查部分（`review.py`）——该文件本轮未产生确认缺陷。
- 不重构会话树的存储格式（JSONL 结构不变），只修判断与提取逻辑。
- 不把分支摘要改为向量检索或独立表。
- 不改变 `skills.py` 的功能设计（解析规则、渐进式披露、匹配打分），只补健壮性。
- 不改动 Phase 2 已归档能力的行为；本轮命中的 `multi_agent.py` 预算记账缺陷已拆至 `2026-11-15-phase2-multi-agent-budget-remediation`。
- 不处理需要真实模型/Redis 环境才能验证的路径（真实模型下的摘要质量、Anthropic 供应商 400 的线上复现）。
