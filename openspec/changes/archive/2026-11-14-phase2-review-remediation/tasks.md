# Tasks: Phase 2 max 级审查缺陷修复

## A. 协议与状态一致性

- [x] A.1 **多 Agent 工具配对**：`Agent.run` 对超出 `MAX_AGENT_TOOL_CALLS` 或无权限的 `tool_use` 补 `is_error` 的 `tool_result`，保证 assistant 消息内每个 `tool_use` 都被应答
  - 验证：`AgentToolCapPairingTests.test_excess_tool_uses_get_error_results`（8 个 tool_use → 8 个 tool_calls、2 个 error、第二次调用 8 个 tool_result）✓
- [x] A.2 **协作轮会话树同步**：`_maybe_collaborate` 成功路径先补本轮用户消息、再 append assistant 文本，最后一次 `_save_tree`；与单 Agent 路径一致
  - 验证：`CollaborateTreeSyncTests.test_user_goal_synced_before_assistant`（树含 user goal 与协作最终文本，user 在 assistant 之前）✓

## B. 过期 / 合并 / 选择正确性

- [x] B.1 **场景删除合并**：`merge_versions` 先按场景存在性合并（双方删除 → 移除；一方删除且另一方未改 → 删除胜出；删除 vs 修改 → `scenes.{n}` 冲突，支持 ours/theirs/对象 resolution），双方存在时退回字段级合并
  - 验证：`MergeSceneDeletionTests`×3（删除胜出 / 删除对修改冲突与按 ours 解决 / 双方删除为 clean）✓
- [x] B.2 **对比接口**：`compare_proposals` 改为 `proposal_preview(p.pk)`
  - 验证：`ComparePreviewFixTests.test_compare_rows_have_diff_and_cost`（每行 diff 与 cost_estimate 非 None）✓
- [x] B.3 **保留备选**：`apply_proposal(keep_alternatives=...)` 在成功路径排除同 `alternative_group`；`apply_selected(discard_others=False)` 透传
  - 验证：`ApplySelectedKeepAlternativesTests.test_discard_others_false_keeps_group_siblings` ✓
- [x] B.4 **编辑场景删除判过期**：`_scene_snapshots` 任一场景缺失返回 `None`；`stale_reason` 返回"编辑的目标场景已被删除"；`_apply_changes` 防御性抛 `ProposalError`
  - 验证：`DeletedSceneProposalTests.test_deleted_target_scene_marks_stale_and_raises`（409 类错误 + 提案 STALE）✓

## C. 学习与可见性

- [x] C.1 **启发式触发条件**：通用兜底返回空 `trigger_conditions`；`extract_experience` 末尾仍以技能名补一条多字符触发
  - 验证：`HeuristicTriggerFixTests`×2 + 既有 `ExtractTests.test_heuristic_generic_when_no_keyword` 更新为断言空列表 ✓
- [x] C.2 **全局技能可见性**：非管理员列表显式 `Q(play__isnull=True)`；`?play=` 过滤仍只返回该剧技能
  - 验证：`GlobalSkillVisibilityTests`×2 ✓

## D. 预算与入参

- [x] D.1 **视觉预算累计**：`review_asset` 以基线增量对账 `max_vision_cost`，超限停止后续 analyze/compare/suggest 并标记 `budget_stopped`
  - 验证：`VisionBudgetAccumulationTests`×2（0.05 上限 + 每次 0.04 → 2 次调用后停止；10 上限 → 3 步全跑）✓
- [x] D.2 **字符串布尔**：新增 `_strict_bool`；`collaborate.competitive` 与 `experiments.outcome.success` 非法值 400，`"false"` 按 false；`success` 缺省保持 false 契约
  - 验证：`CollaborateBoolValidationTests`×2 + `StrictBoolOutcomeTests`×3 ✓

## E. 收尾

- [x] E.1 受影响套件全绿（test_multi_agent / test_learning / test_vision / test_proposal_tree）
  - 验证：147 tests OK ✓
- [x] E.2 扩展回归套件全绿（test_assistant / test_preview / test_compaction / test_session_tree / test_planning / test_code_review_max / test_assistant_toolset / test_assistant_harness）
  - 验证：277 tests OK ✓
- [x] E.3 `apps.creation` 全量测试绿
  - 验证：774 tests OK；末次新增的 `_apply_changes` 竞态兜底用例随后单独运行 2/2 OK ✓
- [x] E.4 `openspec validate 2026-11-14-phase2-review-remediation --strict` 通过
  - 验证：`Change ... is valid` ✓
