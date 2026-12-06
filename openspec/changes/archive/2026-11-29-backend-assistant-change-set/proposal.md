# Proposal: 助手原子变更集（跨实体一次提案、一次审批、可回滚）

> 产品级缺口：当前 11 个 `propose_*` 工具按实体逐个生成提案、逐个审批。一个创作意图（如"第三集雨夜戏整体压缩，删两个镜头并同步改对白"）会被拆成 N 张待审卡片，用户需要 N 次点击，且可能只应用其中一部分，留下自相矛盾的半成品状态。

## Why

- **一个意图 → N 次审批**：跨大纲、场景、镜头、角色的协同修改没有统一的审阅单位，前端无法展示"这次改动整体是什么"。
- **部分应用导致不一致**：每个提案独立 apply；用户应用了镜头删除却漏掉对白改写时，数据合法但创作意图不完整；失败也没有整组回退。
- **没有聚合影响面与成本**：用户看不到整组改动会影响多少已生成素材、要重做多少镜头、花多少钱。
- **没有回滚**：应用后发现方向不对，只能靠再次提案反向修改，链路长且容易漏。
- **LLM 被迫当编排器**：为完成一个跨实体意图，模型需要连续调用多个低层工具，token、延迟、失败面都被放大；这正是"把 CRUD 封装成工具让模型绕弯子"的根因。

本变更新增**内容变更集**：把多条内容提案装进一个原子事务组，一次预览、一次审批、全有或全无、可回滚。它不是新的 CRUD 工具，而是把现有提案能力提升到"意图"粒度。

## What Changes

### 1. 新增 `AssistantChangeSet`

`apps/creation/assistant/models.py`：

| 字段 | 类型 | 说明 |
|------|------|------|
| `session` | FK AssistantSession | 来源会话 |
| `message` | FK AssistantMessage (nullable) | 来源轮次 |
| `play` | FK Play | 所属短剧 |
| `summary` | Text | 整组修改说明 |
| `status` | str | `PENDING / APPLIED / DISCARDED / ROLLED_BACK / STALE` |
| `impacted_asset_ids` | JSON list | 子提案影响资产并集（去重排序） |
| `cost_estimate` | JSON dict | 聚合费用估算（assets/estimated_cost/breakdown/requires_confirm） |
| `applied_by / applied_at` | FK / datetime | 审批人/时间 |
| `rolled_back_by / rolled_back_at` | FK / datetime | 回滚人/时间 |
| `result` | JSON | 应用/回滚结果（proposal_ids、失败点、回滚快照摘要） |
| `created_at` | datetime | 创建时间 |

`AssistantProposal` 增加：

- `change_set` FK（SET_NULL，related_name="proposals"）
- `position` 正整数（组内顺序）
- `applied_snapshot` JSON（apply 时捕获的 pre/post 状态，供回滚校验与反向执行）
- `ProposalStatus.ROLLED_BACK` 状态

迁移 `0031_assistant_change_set`。

### 2. 服务层 `change_sets.py`

- `create_change_set(session, message, operations, summary)`：2-20 个提案操作，**创建即原子**（任一操作校验失败则整个事务回滚，不留下半组提案）。
- `preview_change_set(change_set)`：逐提案复用 `proposal_preview`，聚合 `diff / impacted / cost_estimate / stale_reason`。
- `apply_change_set(change_set_id, user, redo=False)`：权限 → 状态门禁 → 全组 stale 预检 → 在**单个数据库事务**内按「结构 → 字段/文本 → 生成」顺序应用；生成提案在同一事务内创建 TaskRecord（defer_send），异步执行失败不回滚内容。
- `discard_change_set(change_set_id, user)`：整组丢弃。
- `rollback_change_set(change_set_id, user)`：按**回滚时**的目标状态判断能否直接撤销；可撤就逆序恢复文本/字段/结构，已产生下游素材或后续修改则整组拒绝并给出原因。
- `build_inverse_change_set(change_set_id, user)`：直接撤销被阻止时，生成一个 PENDING 的反向变更集供用户审阅，而不是让用户自己手写反向操作。
- `stale_reasons(change_set, for_set=True)`、`direct_rollback_blockers(change_set)`。

### 3. 新增 `proposal_ops.py` 适配层

不复制工具的校验逻辑：按 `kind` 把操作路由到既有 `propose_*` 工具处理器，收集它创建的提案。工具仍是唯一的参数校验入口，避免两套校验漂移。变更集接受全部 11 类提案操作；`GENERATION` 固定排在最后：内容先在事务内落库，再创建生成任务（`defer_send=True`），事务提交后才真正发送。任务执行失败不回滚内容，由任务状态与既有重试入口承接。

### 4. 新 Agent 工具 `propose_change_set`

- 输入：`{operations: [{kind, args}], summary}`；2-20 条；`kind` 为全部 11 类提案类型（含 `GENERATION`，固定最后执行）。
- 一个事务内构造并保存全部提案 + 变更集，返回 `{change_set_id, proposal_ids, impacted_asset_count, cost_estimate, warnings}`。
- 开关 `ENABLE_CHANGE_SETS` 默认 `false`；关闭时工具不暴露，现有 `propose_*` 行为完全不变。
- 开启时 system prompt 增加一句：多实体/协同修改优先用 `propose_change_set`，单实体小改仍用原工具。

### 5. API

- `GET /api/assistant/change-sets/`（按 play/session/status 过滤）
- `GET /api/assistant/change-sets/{id}/`
- `GET /api/assistant/change-sets/{id}/preview/`
- `POST /api/assistant/change-sets/{id}/apply/ {redo?}`
- `POST /api/assistant/change-sets/{id}/discard/`
- `POST /api/assistant/change-sets/{id}/rollback/`
- `POST /api/assistant/change-sets/{id}/inverse/`（直接撤销被阻止时创建反向变更集）

`/api/assistant/proposals/` 默认排除已归入变更集的子提案（可用 `?include_change_set=true` 调试），避免旧前端把子提案当独立卡片审批。

## Non-goals

- 不自动撤销已经发生的付费生成或已落盘的媒体文件；这类回滚会被阻止并给出反向变更集出口。
- 不保证"内容和生成同生共死"：内容原子落库，生成异步执行，失败不回滚内容。
- 不实现跨短剧变更集。
- 不做整组自动应用（渐进自主仍按单提案策略；变更集始终人工审批）。
- 不替代现有单实体提案工具；单实体小改继续走原路径。
- 直接撤销仅在目标状态允许时执行；不承诺在已有下游素材/后续修改时仍能原地撤回。

## Capabilities

- ADDED `assistant/change-set`：变更集模型、原子创建/审批、聚合预览、回滚、Agent 工具与 API。

## Impact

- 新增 `apps/creation/assistant/change_sets.py`、`proposal_ops.py`。
- 修改 `models.py`（新模型 + 3 字段 + 新状态）、`proposals.py`（`create_proposal` 增加 `auto_approve/change_set/position`，apply/discard 增加变更集归属守卫）、`tools.py`（新工具 + 复用 op builder）、`serializers.py`、`views.py`、`runner.py`（prompt 提示）、`application/settings.py`、`conf/env.example.py`。
- 迁移 `0031`；不改变现有表结构语义。
- 新增 `apps/creation/tests/test_change_sets.py`；回归 proposal/assistant/toolset 套件。
- `docs/API.md` 新增变更集契约。

## Acceptance

- [ ] 2-20 条提案操作（含 `GENERATION`）可组成一个变更集；任一操作非法时零提案、零变更集落库。
- [ ] 一次 apply 要么内容全部生效、要么零变化；任一子提案 stale/权限/状态失败时整组不落库。
- [ ] `GENERATION` 与内容在同一审批卡内：内容与 TaskRecord 同事务落库，异步任务失败不回滚内容。
- [ ] 同一场景的删镜头 + 改另一个镜头可在一个变更集内完成；仅真矛盾（同一镜头删+改、互斥字段值、锚点被删）被拒绝。
- [ ] 聚合影响资产为子提案并集去重，聚合费用为子项之和（含生成预估）。
- [ ] 变更集子提案不能被单提案 apply/discard 端点绕过（409）。
- [ ] 回滚在点击时按目标状态判定：无下游变化时字段/文本/可安全恢复的结构操作均可撤销；有下游素材或后续修改时整组 409，并给出反向变更集入口。
- [ ] `ENABLE_CHANGE_SETS=false` 时工具面与现有行为完全一致，既有 assistant 测试全绿。
- [ ] `openspec validate --all --strict` 通过。

## Risks

| 风险 | 缓解 |
|------|------|
| 长事务/锁顺序：一次 apply 锁住 play + N 个提案 | 统一锁顺序（play → change_set → proposals 按 position）；限制 20 条；预检尽量在持锁前完成 |
| 回滚复杂：结构化删除/插入可能已有下游素材 | 回滚时按目标状态判定；可安全恢复就原地撤销，否则 409 + 反向变更集；不假装能撤销已生成媒体 |
| 生成异步失败 | 内容事务不回滚；TaskRecord 状态与既有重试入口承接，变更集详情聚合任务状态 |
| 变更集操作触碰 11 个现有工具 | `proposal_ops` 复用工具 handler，不复制校验；工具输出不变，用现有工具测试做回归门 |
| 旧前端把子提案当独立卡片 | `/proposals/` 默认排除子提案；开关默认关闭，功能开启时前端需同步消费变更集 |
| 自动审批与变更集冲突 | 变更集内一律 `auto_approve=False`，整组只走一次人工 apply |

## Dependencies

- 无。复用现有 `AssistantProposal` / `proposal_preview` / `apply_proposal`，不依赖 P0-1，也不依赖 harness 改造。
- 后续可在 P0-1 工具清单中把 `propose_change_set` 登记为 job-level 工具。
