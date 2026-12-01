# Tasks

> Phase 3.4 轨道 2 第三项（范围见 proposal 覆盖映射：3.4.1/3.4.2/3.4.3/3.4.4 最小形态/3.4.5；3.4.6/3.4.7 指标型验证留企业扩展期）。主计划 `agent-maturity-upgrade/tasks.md` 的 Phase 3 任务不因本变更勾选或删除。无前端消费项（纯后端上下文能力）。

## 1. 重要性评分与压缩保护

- [x] 1.1 实现 `score_importance(entry)`（memory_save 1.0 / 提案 apply 结果 0.9 / user 0.8 / plan·reflection·tot 0.7 / 首次工具调用 0.5 / 其余 0.3；compaction 条目不参与）；验证：各类型分值单测 + 纯函数同输入同输出。
- [x] 1.2 `Compactor.find_cutoff_point` 重要性保护：高分组（≥ `MEMORY_IMPORTANT_THRESHOLD`）不作为切割边界（组边界/总量语义不变）；全组高分的兜底退回纯位置切割；压缩条目记 `protected_groups`；验证：高分组保留/兜底可压/开关关闭路径与现状逐项一致三组用例。
- [x] 1.3 settings/env 模板：`ENABLE_LAYERED_MEMORY`（默认 False）+ `MEMORY_IMPORTANT_THRESHOLD=0.8` + `MEMORY_L3_TIERS="3,5,8"` + `MEMORY_SETTLE_MAX_RECORDS=3`；验证：FeatureFlagWiring 静态测试（定义存在、默认值正确、不触碰 removed 列表）。

## 2. MemoryRecord 实体与工具

- [x] 2.1 新增 `MemoryRecord` 模型（play FK 索引、kind 三选、content ≤2000、importance 0-1、content_sha256 + `(play, kind, content_sha256)` 唯一、source_session SET_NULL、is_active、时间戳）+ 迁移 `0019_memoryrecord`；验证：迁移前滚/回滚、`makemigrations --check` 干净、重复内容去重（update_or_create 语义）。
- [x] 2.2 内置工具 `memory_record_save {kind, content, importance?}` / `memory_record_search {query, limit?}`：写本剧、关键词命中 + importance 加权排序、停用条目不可见；开关关闭时两工具不进 `tool_specs()` 且执行按未知工具处理；验证：保存/检索/去重/停用/开关零暴露五组用例 + runner E2E（模型轮内实际调用）。

## 3. 分层检索与动态窗口

- [x] 3.1 实现 `retrieve_context(session, query, complexity)`：L1 build_history / L2 compaction+branch_summary / L3 MemoryRecord 检索 / L4 search_skills 全部复用既有函数；L3 条数按复杂度三档（`MEMORY_L3_TIERS`）；L3 注入块沿用主文档记忆的定界符隔离；验证：三档条数差异、L1/L2/L4 与现状一致、注入隔离（逃逸测试）。
- [x] 3.2 runner 上下文组装接线：system prompt 的记忆段改经 `retrieve_context` 取 L3（`_latest_user_text` 作 query、`estimate_task_complexity` 作复杂度）；开关关闭时组装路径与现状逐项一致；验证：开关开/关两态的 prompt 快照对比 + 既有 assistant 套件回归。

## 4. 跨会话沉淀

- [x] 4.1 实现 `_settle_memory_records(session, record)`：触发条件（outcome=done 且 提案被 apply / memory_save 成功 / user 确认信号词）；LLM 提取（复用 learning 的 gateway 注入 + task_record 归因，计入预算）→ 启发式降级 → 静默失败；单轮 ≤ `MEMORY_SETTLE_MAX_RECORDS` 条；验证：触发/不触发/降级/静默失败/上限五组用例 + 预算入账断言。

## 5. 兼容、文档与回归

- [x] 5.1 开关关闭零回归：压缩切割点、上下文组装、工具面、沉淀四路径全关；验证：关闭态与建设前行为逐项一致（含库中有 MemoryRecord 数据时）；既有 compaction/session_tree/memory/learning 套件全绿。
- [x] 5.2 docs/API.md：memory_record_save/search 工具契约、与 memory_save 分工说明、L3 注入边界与动态条数、开关与阈值说明；验证：文档与实现一致。
- [x] 5.3 回归与验收：新增套件全绿 + assistant 相关既有套件分批全绿（沿用分批策略）+ `python manage.py check` + `makemigrations --check` + `openspec validate --strict` 通过。
