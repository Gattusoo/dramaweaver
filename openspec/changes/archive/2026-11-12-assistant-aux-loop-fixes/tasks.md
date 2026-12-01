# Tasks

## Phase A: 规划步骤推进接入 runner（assistant/planning）✅ **已完成（2026-11-12）**

- [x] A.1 `planning.py` 新增 `advance_plan_for_tool(session, tool_name, is_error)`：
  - 取活跃计划（无则返回 None）；`ENABLE_PLANNING` 门控（与 `_planning_bootstrap`/`_emit_reflection` 一致）
  - 启发式映射：只读工具（`_ADV_READ_TOOLS`）→ 首个 `PENDING` 且依赖已满足的步骤置 `IN_PROGRESS`（`_first_runnable_step`）
  - 提案/写工具成功（`_ADV_WRITE_TOOLS`）→ 当前 `IN_PROGRESS` 步骤置 `COMPLETED`
  - 工具失败（`is_error=True`）→ 当前 `IN_PROGRESS` 步骤记 `note`（不轻易置 FAILED，避免噪声）
  - 复用 `PlanningEngine.mark_step`；验证：单测覆盖三种映射（9 个 AdvancePlanTests）
- [x] A.2 每次工具后跑 `should_update_plan`/`update_plan`（不与 changed 门控，否则停滞 FAILED/过半永不修订）；`_maybe_revise` 返回是否实际修订；验证：单测断言 FAILED 步骤触发 PlanRevision
- [x] A.3 全部步骤终态时 `_maybe_finish`：有 `FAILED`→`FAILED`，否则 `COMPLETED`，emit `plan_finished`；验证：单测断言终态
- [x] A.4 进度变化 `events.emit("plan_progress", {plan_id, steps, progress})`；验证：单测断言事件（变更才发，纯闲聊工具不发）
- [x] A.5 `runner._loop` 工具结果处理后调用 `advance_plan_for_tool`（失败静默）；验证：2 个 RunnerPlanAdvanceTests 集成测试（复用 AssistantFixtureMixin 真实 fixtures）断言读→提案推进 0.5、flag-off 不推进
- [x] A.6 回归：planning 49（原 37 + 新 12）+ 全量 apps.creation 563 通过
- 修正：`mark_step` 改为 note 即使状态未变也写入（错误路径保持 IN_PROGRESS 仅记 note 时原会被丢弃）

## Phase B: 分支摘要注入模型上下文（assistant/tree-session）✅ **已完成（2026-11-12）**

- [x] B.1 `session_tree.py` 新增 `collect_branch_summaries_for_active(tree)`：遍历活动路径各条目的子节点，收集 `type == "branch_summary"` 的兄弟叶节点（挂分叉点下、`get_active_branch` 取不到的）；验证：5 个 BranchSummaryInjectTests
- [x] B.2 新增 `branch_summary_inject_messages(tree)` → `{"role":"user","content":[{"type":"text","text":"[另一分支探索摘要]...不是当前对话历史"}]}`，标注来源前缀 `BRANCH_SUMMARY_INJECT_PREFIX`；验证：单测断言含前缀 + "不是当前对话历史"
- [x] B.3 `runner._history_for_llm` 经新增 `_branch_summary_prefix(session, tree)` 在压缩路径与旧路径的 messages 首部都注入；`ENABLE_BRANCH_SUMMARY=False` 或无摘要不注入；验证：2 个 BranchSummaryInjectRunnerTests 集成（模型首条消息含前缀 / flag-off 不含）
- [x] B.4 `_branch_summary_prefix` 整体 try/except，失败 emit 日志返回 []，不阻断轮次
- [x] B.5 摘要**仍挂分叉点下落盘**（`summarize_branch` 未改落盘位置，仅新增注入读取）
- [x] B.6 回归：session_tree 42（原 35 + 新 7）+ 全量 apps.creation 570 通过
- 注意：本类集成测试向 media/sessions/{play}/{session}.jsonl 落盘 branch_summary，AssistantFixtureMixin 用确定性低 pk 会跨测试类泄漏——已加 `addCleanup` 删本会话 JSONL

## Phase C: /tree 重建 ID 稳定化（assistant/tree-session）✅ **已完成（2026-11-12）**

- [x] C.1 `SessionTree.append` 加 `entry_id` 可选参数；`_rebuild_from_db` 传 `f"msg-{msg.pk}"`（替代 `uuid4()`）——同一会话两次重建得到相同 ID 集合；验证：`test_rebuild_ids_deterministic`
- [x] C.2 compaction 开启时真实追加条目仍用 `uuid4()`（`append` 默认 `entry_id or uuid4()`，仅 `_rebuild_from_db` 传确定性 ID）；验证：`test_append_still_uses_uuid`
- [x] C.3 `views.tree` action 在 flag-off 重建（JSONL 不存在）后 `SessionStorage.save` 一次，使 active_entry_id 跨请求稳定；验证：`test_tree_endpoint_ids_stable_across_requests`（GET 两次 id 集合 + active_entry_id 相同）
- [x] C.4 `tree/navigate/` 用重建的确定性 ID 成功（修复 404）；验证：`test_navigate_with_rebuilt_id_succeeds`
- [x] C.5 回归：session_tree 46（原 42 + 新 4）+ 全量 apps.creation 574 通过

## Phase D: 收尾 ✅ **已完成（2026-11-12）**

- [x] D.1 全量 `manage.py test apps.creation` 574 通过
- [x] D.2 更新 `openspec-development-progress.md` 记忆（三项从"未修"移到"已完成"）
- D.3 前端消费 `plan_progress` 事件：已迁至前端 openspec `frontend-assistant-p0-consumption`（前端 2026-11-14 实现）
