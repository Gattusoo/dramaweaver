# Proposal: Phase 2（助手成熟度升级）max 级审查缺陷修复

## Why

对已归档的 Phase 2 四个能力变更（多 Agent 协作 / 经验学习 / 多模态视觉 / 提案树与剧本版本）做 `/code-review max` 深审，确认 10 处缺陷（9 项 CONFIRMED、1 项 PLAUSIBLE）。按影响面分四组：

### A. 协议与状态一致性（用户可达，可能整轮失败或丢上下文）

1. **多 Agent 工具配对破坏**（CONFIRMED）：`Agent.run` 对超出单轮上限（`MAX_AGENT_TOOL_CALLS=6`）的 `tool_use` 直接丢弃，但同一条 assistant 消息已包含这些块；下一次模型调用因此出现"有 `tool_use` 无 `tool_result`"，Anthropic/OpenAI 供应商会 400 拒绝，整角色失败降级。主循环 `runner` 已有补错结果逻辑，`multi_agent` 未对齐。
2. **协作轮用户消息丢失于压缩历史**（CONFIRMED）：`_loop` 里补用户消息进会话树的逻辑在 `_maybe_collaborate` 之后；协作路径提前 return，导致本轮用户 goal 只在 DB、不在会话树。`ENABLE_CONTEXT_COMPACTION` 下历史树缺当前用户请求，模型上下文不完整。

### B. 过期/合并/选择正确性（提案与版本系统）

3. **场景删除被合并成空场景**（CONFIRMED）：`merge_versions` 对 `scenes` 只按字段级 pick：一方删除场景、另一方未改时，删除方的缺失被当作 `{}`，合并结果保留一个空字段场景，剧情结构被静默改写。
4. **对比接口恒为空 diff/cost**（CONFIRMED）：`compare_proposals` 把 `AssistantProposal` 对象传给只接受主键的 `proposal_preview`，`filter(pk=<obj>)` 抛 `TypeError` 被静默吞掉，`diff` 与 `cost_estimate` 恒为 `None`。
5. **`apply_selected` 的 `discard_others=False` 是死参数**（CONFIRMED）：`apply_proposal` 成功后无条件把同目标 PENDING 提案置 STALE，无视同组备选保留语义；用户选择"保留其他候选"不可能生效。
6. **编辑目标场景被删除不判过期**（CONFIRMED）：`stale_reason` 计算编辑场景快照时用 `by_number.get(number)` 后跳过缺失场景，场景被删后快照集仍可能相等；`_apply_changes` 再遇缺失场景抛裸异常（500）而非 409/STALE。

### C. 学习与可见性

7. **启发式兜底用单字符触发条件**（CONFIRMED）：`heuristic_experience` 无关键词时把用户文本前 20 个字逐字符做触发条件；检索打分 `hits*1.0` 下任意中文消息都会命中，压过真正的关键词技能。
8. **全局技能对非管理员不可见**（CONFIRMED）：技能库列表用 `play_id__in=可访问剧 id` 过滤，SQL `IN` 永不匹配 `play_id IS NULL` 的 GLOBAL 技能；非管理员看不到、也用不上全局技能。

### D. 预算与入参

9. **视觉预算不累计**（CONFIRMED）：`review_asset` 只在 `max_vision_cost<=0` 时跳过；非零上限完全不约束 analyze/compare/suggest 三步，单次质检可花上限的 3 倍。
10. **字符串布尔翻转**（PLAUSIBLE）：协作 `competitive` 与实验 `outcome.success` 经 `bool()` 解析，表单编码的 `"false"` 变成 `True`（预算/竞争/成败语义反向）。

## What Changes

### A. 协议与状态一致性

- `multi_agent.Agent.run`：超出单轮工具上限或角色无权限的 `tool_use` 一律补 `{"error": ...}` 且带 `is_error=True` 的 `tool_result`，保证每个 `tool_use` 都被应答（与主循环一致）。
- `runner._maybe_collaborate`：协作成功后按单 Agent 路径同步会话树——先补本轮用户消息、再 append assistant 消息，保留树内顺序，最后一次落盘。

### B. 过期/合并/选择正确性

- `script_versions.merge_versions`：场景层先判存在性——双方一致删除则移除；一方删除而另一方与 base 相同则删除胜出；删除 vs 修改产生 `scenes.{n}` 冲突，支持 `resolutions` 的 `ours`/`theirs`/dict；双方均存在时退回字段级合并。
- `proposals.compare_proposals`：`proposal_preview(pk)` 传主键。
- `proposals.apply_proposal/apply_selected`：成功路径对同目标 PENDING 提案置 STALE 时，`keep_alternatives=True` 排除同 `alternative_group`；`apply_selected(discard_others=False)` 透传该语义。
- `proposals.stale_reason/_apply_changes`：编辑场景任一被删除即返回"编辑的目标场景已被删除"；应用侧再遇缺失场景抛 `ProposalError`（409）而不是 KeyError。

### C. 学习与可见性

- `learning.heuristic_experience`：通用兜底返回空 `trigger_conditions`（`extract_experience` 末尾仍用技能名补一条多字符触发）。
- `AssistantSkillLibraryViewSet.get_queryset`：非管理员用 `Q(play_id__in=可访问) | Q(play__isnull=True)`，显式纳入 GLOBAL 技能；显式 `?play=` 过滤仍只返回该剧技能。

### D. 预算与入参

- `vision.review_asset`：质检开始记 `baseline`，每步调用后用 LLM 累计费用增量与 `max_vision_cost` 对账；超限即停止后续视觉调用并标记 `budget_stopped`。
- `views`：新增 `_strict_bool`（只认 bool 与 `"true"/"false"`）；`competitive` 非法值 400；`outcome.success` 非法值 400，缺省仍按旧契约 `False`。

## Non-goals

- 不改变 Phase 2 任何功能开关的默认值（仍全部默认关闭）。
- 不重构多 Agent 的分工编排、学习策略算法、视觉模型路由或提案树数据模型。
- 不处理需要真实环境验证的 Redis / Edge TTS 相关路径。
- 前端消费契约不变（仅修复后端返回值缺失与 409/400 语义）。

## Impact

- 代码：`apps/creation/assistant/{multi_agent,runner,proposals,script_versions,learning,vision,views,tools}.py`
- 测试：`apps/creation/tests/{test_multi_agent,test_learning,test_vision,test_proposal_tree}.py`
- 行为兼容：`competitive="false"` 由"按 true 处理"改为按 false；`outcome.success` 缺省仍为 false；编辑场景被删的提案由 500 改为 409 + STALE。
