# Tasks

## 1. 会话树快照与权威来源（A 组 · tree-session）

- [x] 1.1 `views.tree` 按 `ENABLE_CONTEXT_COMPACTION` 区分权威来源：开关开启时直接返回已落盘树、不做数据库重建；开关关闭时保留"数据库领先则重建"逻辑
  - 验证：新增用例——compaction 开启且会话已有 compaction 与 branch_summary 条目时，连续两次 `GET /tree/` 后压缩条目仍在、`active_entry_id` 保持用户导航位置；`test_compaction`/`test_session_tree` 既有用例仍绿
- [x] 1.2 compaction 关闭时的过期判定改为树中可映射条目数与数据库消息数的正确比较（重建路径线性一一对应，不再因 assistant 回复恒判过期）
  - 验证：既有 `test_tree_grows_with_new_messages` 仍绿；新增用例——compaction 关闭且会话含 assistant 回复时不触发重建（条目 id 集合稳定）
- [x] 1.3 `find_cutoff_point` 返回值改为 `Optional[int]`（`None` = 无可压缩内容），`compact()` 与所有调用方按新语义判断；单组超过保留阈值时压缩其之前历史而非返回 0
  - 验证：新增用例——待压缩区间仅剩一个超阈值工具组时仍产出有效压缩；全部内容在保留阈值内时返回 `None` 且不产出压缩条目；既有 `OversizedEntryCompactionTests` 与 `test_cutoff_keeps_recent` 仍绿
- [x] 1.4 `_tool_call_groups` 从 `content["blocks"]` 内的 `tool_result` 块取 `tool_use_id`（兼容顶层旧形状）；两者都取不到时并入紧邻前一条目，不再永久粘合后续条目
  - 验证：新增用例——按生产写入形状（`append_message` 真实写入）构造 `tool_use → reflection → tool_result → user_message`，断言工具组仅含前三条、用户消息独立成组；顶层旧形状用例仍绿
- [x] 1.5 修正 `test_compaction.py` 中手工构造顶层 `tool_use_id` 的失真：改为经 `SessionTreeManager.append_message` 写入真实形状
  - 验证：`test_compaction` 全套在改动后的生产形状下通过（不再依赖测试私有形状）

## 2. 分支摘要与导航（A 组 · tree-session）

- [x] 2.1 `BranchSummarizer._extract_clues` / `collect_cumulative` / `should_summarize` 对齐真实条目类型：工具调用取自 `assistant_message` 的 `tool_use` 块（名称 + input），反思取 `reflection` 条目的 `lessons_learned`（兼容 `lesson`），判定类型集合改为实际写入的 `user_message`/`assistant_message`/`tool_result`/`reflection`/`plan`
  - 验证：新增用例——被放弃分支含 `propose_episode_script_edit` 调用与一条反思时，摘要包含工具名与反思教训，不是通用占位文本
- [x] 2.2 修正 `test_session_tree.py` 中分支摘要相关用例的构造，改用真实写入路径
  - 验证：`test_session_tree` 全套在真实形状下通过
- [x] 2.3 `_history_for_llm` 组装完成后合并首条注入摘要与其后的用户消息，保证发给模型的消息不出现相邻同角色
  - 验证：新增用例——存在分支摘要注入且本轮有用户消息时，构造出的 messages 角色序列无相邻 user；无注入时序列不变
- [x] 2.4 导航状态改为显式标记（`_meta` 行持久化 `navigated_at`），`_tree_navigated` 读标记而非比较 `active_entry_id` 与 `entries[-1].id`；旧文件缺该字段时视为未导航
  - 验证：新增用例——导航后 append 一条消息，`_tree_navigated` 仍为真；从未导航的会话为假；旧格式 JSONL（无 `navigated_at`）加载后视为未导航
- [x] 2.5 `_merge_current_turn` 改为并入"活动分支之外"的消息（以活动分支末端 `message_id` 的 seq 为界），覆盖导航后已完成轮次与运行中轮次；找不到基准消息时退回仅并 running record
  - 验证：新增用例——导航到第 1 轮后完成第 3 轮，第 4 轮模型历史包含第 3 轮内容且不含第 2 轮

## 3. 成本估算（B 组 · cost-prediction）

- [x] 3.1 `preview.cost_estimate` 在 `impacted_asset_ids` 为空时按提案类型与目标结构推算待生成资产（GENERATION 类按目标场景/分集的镜头数与对白情况），返回非零费用与 `basis: "estimated"`；纯文本字段修改类返回零费用并带 `no_generation_cost: true`
  - 验证：新增用例——全新短剧（无 READY 资产）的 redo_scene 提案预览得到非零费用，超过阈值时 `requires_confirm` 为真；纯字段修改提案返回零费用且标记无生成费用；有 READY 资产时口径不变
- [x] 3.2 `cost_estimator.estimate_task_cost` 实际使用 `ctx`（`shot_count`/`duration_s`/`input_tokens`/`output_tokens`），缺省时按任务类型取默认规模；`PREVIEW_RENDER` 按整集规模、`ASSISTANT_TURN` 按 token 量计价，`breakdown` 标明所用计数与单位
  - 验证：新增用例——`PREVIEW_RENDER` 提供时长时按秒计价而非 1 秒；`ASSISTANT_TURN` 提供 16k tokens 时估算约为原值的 16 倍；未提供规模时使用默认规模且 `breakdown` 可见
- [x] 3.3 更新 `test_cost_estimator` / `test_preview` 中受数值口径变化影响的既有断言
  - 验证：两个套件全绿

## 4. 规划生命周期（C 组 · planning）

- [x] 4.1 `advance_plan_for_tool` 写分支：无 `IN_PROGRESS` 时把首个 `PENDING` 且依赖满足的步骤直接置 `COMPLETED`（带 note），使写优先的计划可达终态
  - 验证：新增用例——计划首步为改写类工作，连续三次 `propose_*` 成功后首步为 `COMPLETED`、进度非 0；只读优先路径既有用例仍绿
- [x] 4.2 `mark_step` 仅在 `status` 实际变化时刷新 `updated_at`，note-only 写入不刷新
  - 验证：新增用例——计划长时间无状态变化、其间多次失败工具写入 note，`_plan_stalled` 仍判为停滞
- [x] 4.3 `_plan_stalled` 阈值读取改用显式 `None` 判断，配置为 `0` 或负值表示禁用
  - 验证：新增用例——`AGENT_PLAN_STALL_TURNS=0` 时长时间无进度的计划不被判定为停滞
- [x] 4.4 `_normalize_steps` 重复 id 改为分配"计划内最小未占用正整数"，并维护映射重写 `depends_on`；指向不存在 id 的依赖被丢弃
  - 验证：新增用例——ids `[1,1,101,102]` 且 102 依赖 101 时，重复者得到既非 101 也非 102 的 id，102 的依赖仍指向原 101；规整后所有依赖指向存在的 id

## 5. 记忆与主观审查（D 组）

- [x] 5.1 `project_memory.get_or_create_memory` 仅在记忆从未初始化时灌模板（以 `created` 或显式初始化标记判定），读取路径不写库
  - 验证：新增用例——保存空内容后再次读取得到空内容与原版本号、不恢复模板；用该版本号保存新内容成功不冲突；首次访问仍灌模板
- [x] 5.2 `agent_review._normalize_review` 对 `data`/`dimensions` 做类型守卫（非 dict 按空处理），并把调用移入 `review_episode_llm` 的降级边界，异常返回 `degraded: true` 的可辨识结果
  - 验证：新增用例——`dimensions` 为 `null`/数组/字符串时接口返回 200 而非 500；模型输出完全不可解析时结果与"评分为 0 的正常结果"可区分

## 6. LLM 输出解析（E 组 · llm-output-parsing）

- [x] 6.1 `llm_text.extract_json` 改为括号配平扫描（跳过字符串字面量内的括号，失败后从下一位置重试），并从 `apps/creation/tasks.py` 抽出共用实现
  - 验证：新增用例——JSON 后跟含 `{}`/`[]` 的说明、后跟示例代码块、前缀含方括号三种情形均成功提取；纯散文返回 `None` 不抛异常
- [x] 6.2 核对所有结构化输出调用点（计划分解 / 反思 / 审查 / 经验提取 / 分支摘要）在提取失败时走各自降级路径且记录日志
  - 验证：新增或补强用例——至少两个调用点在提取失败时降级而非抛异常，日志可见

## 7. 会话树导航端点权限与预算（F 组 · session）

- [x] 7.1 `views.tree_navigate` 增加 `can_write_play` 校验（403）与 `active_task` 守卫（409），与 `messages`/`compact` 一致
  - 验证：新增用例——只读成员调用导航返回 403 且树不变、无模型调用；轮次运行中调用返回 409
- [x] 7.2 导航触发的分支摘要模型调用计入会话预算并受限流约束
  - 验证：新增用例——导航产生分支摘要时该调用写入 `CostRecord` 并关联会话费用；超过限流阈值时返回 429

## 8. 工具韧性：参数自动修复不击穿轮次（G 组 · session）

- [x] 8.1 `resilience.auto_repair` 的整数分支改用与转换一致的判定（`int()` 置于 try 内，成功即采用），去掉 `lstrip("-")` 预判
  - 验证：新增用例——`auto_repair({"shot_id": {"type":"integer"}}, {"shot_id": "--5"})` 不抛异常（返回 `None` 或原值）；`"12"` 仍修复为 12
- [x] 8.2 `_validate` 纳入降级边界：修复阶段的异常被捕获并按校验失败处理，`ToolExecutor.run` 对任意畸形入参不抛异常
  - 验证：新增用例——`executor.run(ctx, "get_shot", {"shot_id": "--5"})` 返回 `is_error` 结果而非抛异常；`multi_agent` 路径同样不抛
- [x] 8.3 端到端回归：一轮中先成功调用一个工具、再传入畸形参数，断言该轮 `outcome` 不是 `error` 且已收集的工具结果仍在
  - 验证：新增集成用例（走真实 `_loop` 路径）

## 9. 技能注册表容错（G 组 · skills）

- [x] 9.1 `_compile_triggers` 捕获范围扩到非字符串/非正则触发条件（`re.error` 之外的类型错误），无法编译者按子串匹配处理或跳过
  - 验证：新增用例——`triggers: [1, 2]` 的技能文件加载成功，`match()` 不抛异常
- [x] 9.2 `_load_skill_file` 整体隔离失败：单个文件解析异常返回 `None` 被 `_scan` 跳过，并记 warning 日志
  - 验证：新增用例——`MEDIA_ROOT/skills` 中放入一个畸形文件 + 一个合法文件，`skill_registry(refresh=True)` 返回合法技能且不抛异常；`GET /api/assistant/skills/` 返回 200
- [x] 9.3 `system_prompt()` 在存在坏技能文件时正常构建（`ENABLE_SKILLS=true` 下）
  - 验证：新增用例——`override_settings(ENABLE_SKILLS=True)` 且存在坏文件时 `system_prompt(session)` 正常返回并含合法技能条目

## 10. 评估口径与成本错误分支（H 组）

- [x] 10.1 `record_user_satisfaction` 分母改为 APPLIED + DISCARDED，STALE 不计入（数量保留在 metadata）
  - 验证：新增用例——1 APPLIED + 2 自动 STALE 时接受率为 1.0 而非 0.333；用户显式 DISCARD 仍计入分母
- [x] 10.2 `estimate_generation_cost` 的目标不存在/跨剧/未知动作改为抛业务异常，视图返回 4xx 而非 200 零费用
  - 验证：新增用例——不存在的 `target_id`、跨剧 `target_id`、未知 `action` 三种情形均返回 4xx 且响应不含 `estimated_cost`

## 11. 集成验证

- [x] 11.1 分组运行受影响套件并记录通过数（2026-11-18 实际：compaction+session_tree 102、planning+memory+review 150、cost+preview+evaluation 88、assistant+llm_text 68、toolset+skills 49，共 457/457）：`test_compaction` / `test_session_tree` / `test_planning` / `test_project_memory` / `test_agent_review` / `test_cost_estimator` / `test_preview` / `test_assistant` / `test_assistant_toolset` / `test_skills` / `test_evaluation`
  - 验证：全部通过，记录每个套件的用例数
- [x] 11.2 `apps.creation` 全量回归（分批运行：A1 91、A2 100、A3 62、A4 198、A5 97、A6 41 共 589/589；与 11.1 合并覆盖全部 32 个测试模块，全绿）
  - 验证：全量通过，无新增失败
- [x] 11.3 `openspec validate 2026-11-15-phase1-max-review-remediation --strict` 与 `validate --all`
  - 验证：均通过
- [x] 11.4 更新 `2026-11-11-agent-maturity-upgrade/tasks.md` 的代码审查历史表与进度汇总，追加本变更的归档路径
  - 验证：审查历史表该行的归档列由"未归档，待实施"更新为归档路径，进度汇总可追溯
