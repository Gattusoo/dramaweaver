# Tasks

## 1. 模型与迁移

- [x] 1.1 `models.py` 新增 `ChangeSetStatus` 与 `AssistantChangeSet`（session/message/play/summary/status/impacted_asset_ids/cost_estimate/applied_by/applied_at/rolled_back_by/rolled_back_at/result/created_at）
- [x] 1.2 `AssistantProposal` 增加 `change_set`（SET_NULL）、`position`、`applied_snapshot`；`ProposalStatus` 增加 `ROLLED_BACK`
- [x] 1.3 生成迁移 `0031_assistant_change_set` 并应用
- [x] 1.4 `manage.py check` 与 `makemigrations --check` 干净

## 2. 提案操作抽取

- [x] 2.1 新增 `apps/creation/assistant/proposal_ops.py`：`run_operation(ctx, kind, args)` 与 `KIND_TO_TOOL`（11 类，含 GENERATION）
- [x] 2.2 复用 11 个既有提案工具的校验/构造逻辑（不复制第二套校验），变更集只通过适配层调用
- [x] 2.3 适配层对非法参数抛 `ToolError`，错误文案与现有工具一致
- [x] 2.4 实现冲突检测：稳定 ID 定位；只拒绝真矛盾（同一镜头删+改、互斥字段值、插入锚点被删、字段重叠且值冲突）；允许删一个镜头+改另一个镜头
- [x] 2.5 回归现有 proposal 工具测试，输出与改造前一致
- [x] 2.6 实现 `stale_reason(..., for_set=True)`：校验目标 ID 与字段快照，忽略组内结构操作引起的 shot_ids/scene_ids 列表变化

## 3. 变更集服务

- [x] 3.1 新增 `apps/creation/assistant/change_sets.py`：`ChangeSetError/ChangeSetForbidden/ChangeSetInvalid/ChangeSetConflict`、`MAX_CHANGE_SET_OPS=20`、`SUPPORTED_KINDS`
- [x] 3.2 `create_change_set(session, message, operations, summary)`：单事务构造全部提案 + 变更集，任一失败整体回滚
- [x] 3.3 聚合逻辑：`impacted_asset_ids` 并集去重排序；`cost_estimate` 按 asset_type 合并、Decimal 累加、`requires_confirm=any`
- [x] 3.4 `preview_change_set`：逐提案复用 `proposal_preview`，返回 problems/stale_reason/聚合 diff/cost
- [x] 3.5 `create_proposal` 增加 `change_set/position/auto_approve` 参数；变更集路径强制 `auto_approve=False`
- [x] 3.6 `create_proposal` 置旧 PENDING 提案 STALE 时，若命中 PENDING 变更集，同步把变更集置 STALE
- [x] 3.7 `apply_change_set`：锁顺序 play → change_set → proposals；按「结构 → 字段/文本 → GENERATION」排序，预检后逐条调用 `apply_proposal(via_change_set=True)`
- [x] 3.8 预检失败时提交 `STALE` 标记后抛 409（不在事务内回滚标记）；运行时异常整组回滚并保持 `PENDING`
- [x] 3.9 `GENERATION` 与内容同事务创建 TaskRecord（defer_send），提交后发送；异步失败由 TaskRecord 状态承接，不回滚内容
- [x] 3.10 `discard_change_set`：整组丢弃，子提案 `DISCARDED`
- [x] 3.11 `apply_proposal` / `discard_proposal` 增加归属守卫：PENDING 变更集子提案的单条操作 409，`via_change_set=True` 放行
- [x] 3.12 `redo` 仅当全部子提案支持时允许，否则 400

## 4. 回滚

- [x] 4.1 `capture_state(proposal)` + blocker 对比：文本资产记录 asset_id/version/text；字段记录字段值；结构记录 shot_ids/scene_ids/新建实体 id
- [x] 4.2 `direct_rollback_blockers(change_set)`：回滚时检查目标变更、下游素材/版本、引用链、结构恢复可行性；返回 blockers 而非创建时的布尔标签
- [x] 4.3 `apply_change_set` 在应用前/后写入 `applied_snapshot={"pre":..., "post":...}`
- [x] 4.4 `rollback_change_set`：状态/权限/play 状态校验 → blockers → 逆序恢复 → 子提案 `ROLLED_BACK`
- [x] 4.5 文本回滚新建一个版本（`source="assistant_rollback"`），不删除应用版本；镜头有分镜资产时新建回滚版本
- [x] 4.6 冲突返回 409 + `blockers: [{proposal_id, target, reason}]`，不做部分回滚
- [x] 4.7 回滚结果写入 `change_set.result.rollback`，保留 ReviewLog 与 `applied_snapshot`
- [x] 4.8 结构原地撤销：删镜头按原 ID/顺序重建并重排编号；新增镜头/场景/角色在无素材/引用时删除
- [x] 4.9 `build_inverse_change_set`：直接撤销被阻止时生成 PENDING 反向变更集（字段/文本反向编辑、结构重建/删除、GENERATION 不逆向并在 summary 说明）

## 5. Agent 工具与开关

- [x] 5.1 新增 `@tool("propose_change_set")`，schema：`operations[{kind, args}]` 2-20 条（含 GENERATION）+ `summary`
- [x] 5.2 `tool_specs()` 在 `ENABLE_CHANGE_SETS=false` 时过滤该工具；handler 内二次校验
- [x] 5.3 `runner.system_prompt` 在开关开启时追加"多实体修改优先用变更集、生成固定最后"提示；关闭时零改动
- [x] 5.4 工具把子提案加入 `ctx.proposals`，返回 `change_set_id/proposal_ids/impacted/cost`
- [x] 5.5 `application/settings.py` 与 `conf/env.example.py` 增加 `ENABLE_CHANGE_SETS`（默认 false）

## 6. API 与序列化

- [x] 6.1 `AssistantChangeSetSerializer`（列表聚合字段；详情嵌套 proposals）
- [x] 6.2 `AssistantChangeSetViewSet`：list/retrieve + preview/apply/discard/rollback/inverse actions
- [x] 6.3 注册路由 `/api/assistant/change-sets/`
- [x] 6.4 `AssistantProposalViewSet` 默认排除 `change_set` 非空子提案，支持 `?include_change_set=true`
- [x] 6.5 `AssistantProposalSerializer` 增加只读 `change_set/position`
- [x] 6.6 权限与错误契约：非成员 404；只读成员 403；业务错误带 `problems/blockers` 与 `inverse_available`

## 7. 测试与回归

- [x] 7.1 创建成功：3 条操作 → 1 个 PENDING 变更集 + 3 条按 position 排序的提案
- [x] 7.2 创建原子性：第 2 条非法 → 无提案/无变更集/旧 PENDING 提案未被 STALE
- [x] 7.3 真矛盾拒绝（同镜头删+改）；混合操作允许（删镜头 3 + 改镜头 5）；`GENERATION` 可入组且排最后
- [x] 7.4 应用成功：全组 APPLIED、ReviewLog 逐条、impacted/cost 聚合
- [x] 7.5 应用原子性：一条 stale → 整组零变化、组/过期子提案 STALE
- [x] 7.6 单提案 apply/discard 被 409 拦截；`via_change_set=True` 放行
- [x] 7.7 回滚成功：字段/文本恢复、状态 ROLLED_BACK、审计保留
- [x] 7.8 回滚冲突：应用后修改目标 → 409，零部分回滚
- [x] 7.9 结构回滚：无下游素材时 SHOT_DELETE/SHOT_CREATE 可原地撤销；有素材时 409 + blockers + inverse_available
- [x] 7.13 反向变更集：inverse 端点创建 PENDING 组，预览/apply 走普通流程
- [x] 7.14 生成组：内容与 TaskRecord 同事务，异步失败不回滚内容
- [x] 7.10 开关关闭：工具面不含 `propose_change_set`，现有工具面无变化
- [x] 7.11 回归 `test_proposal_tree` / `test_assistant` / `test_assistant_toolset` / `test_compaction` / `test_tool_registry`
- [x] 7.12 `openspec validate --all --strict` 通过

## 8. 文档

- [x] 8.1 `docs/API.md` 新增 change-sets 七端点、错误码、子提案可见性说明
- [x] 8.2 前端消费清单：列表/详情/预览/apply/discard/rollback/inverse；回滚按钮常显，409 时展示 blockers 与反向入口；子提案默认隐藏
- [x] 8.3 `conf/env.example.py` 开关注释与默认值
