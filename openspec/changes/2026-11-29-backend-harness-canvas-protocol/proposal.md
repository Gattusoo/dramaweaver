# Proposal: P3 画布能力协议（Agent 可读可写可运行）

> ❄️ **冻结待重审（2026-12-07）**：MVP 期间不实施本变更任何任务；待 `2026-12-07-backend-shortplay-agent-mvp` 结论落地后按「成片贡献导向」裁决 keep/重写/废弃。见 D-032。

> 父计划：Agent Harness 跨领域改造（P3-1）。依赖 P0-1 工具清单、P1-1 审批、P1-2 事件日志、P1-3 计划 IR。

## Why

P3 的画布不是新造，底座已经存在：

- `Canvas` / `CanvasNode`（`apps/creation/models/novel.py:251/278`）
- `DirectorScene` / `DirectorElement` / `ShotDirecting`（:343/:375/:434）
- `Composition` / `Track` / `Clip`（:493/:521/:555）
- 迁移 `0028_canvas_board` / `0029_director_stage` / `0030_timeline_editing`
- `CanvasNodeViewSet.generate`（`apps/creation/views/novel.py:173`）已走既有派发闸

但 Agent 目前**看不见也改不了画布**：

- 没有画布上下文读取工具，模型只能靠用户文字描述。
- 没有批量操作协议，逐节点 CRUD 会产生大量往返与不一致。
- 没有预检，生成到一半才发现冻结/计费/在跑/锚点缺失。
- 没有检查点/撤销，Agent 改坏画布无法回滚。
- 画布写入没有走提案，绕过了 stale/impacted/alternatives 体系。

## What Changes

### 1. 画布上下文读取

新增只读工具 `canvas_get_context`：

- 输入：`canvas_id`、可选 `viewport`（x/y/width/height）、`selection`（node ids）、`include_versions`。
- 输出：画布元信息、节点列表（含类型/坐标/父子/引用锚/资产版本摘要）、边/布局、选区、可执行动作、版本 revision。
- 受 `can_view_play` 约束；非成员 404；大画布分页（默认 200 节点，上限 500）。

### 2. 提案式批量操作

新增工具 `canvas_apply_ops`，**不直接落库**，而是创建 `AssistantProposal(kind=CANVAS_OPS)`：

```json
{
  "canvas_id": 12,
  "base_revision": 7,
  "ops": [
    {"op_id": "op-1", "type": "node.create", "payload": {...}},
    {"op_id": "op-2", "type": "node.move", "payload": {"node_id": 3, "x": 100, "y": 200}},
    {"op_id": "op-3", "type": "node.link_asset", "payload": {...}}
  ],
  "summary": "把第 3 场拆成 5 个分镜节点"
}
```

操作类型：

| 类型 | 语义 |
|------|------|
| `node.create` | 创建节点（类型/坐标/引用锚） |
| `node.update` | 更新标题/参数/引用锚 |
| `node.move` | 更新坐标/父节点 |
| `node.delete` | 删除节点（级联子节点需显式 `cascade`） |
| `node.link_scene / link_character / link_asset` | 绑定引用锚 |
| `canvas.layout` | 批量布局（节点坐标） |

约束：

- 单批 1..200 个 op；`op_id` 批内唯一；按数组顺序确定性执行。
- `base_revision` 必须等于当前 `Canvas.revision`，否则 409 `stale_canvas`。
- apply 时在事务内重新校验：节点存在、类型合法、引用锚属于本剧、删除级联显式、无环（父子）。
- 失败整体回滚，返回 `failed_op_id` 与原因。
- 提案复用既有 stale / impacted assets / alternatives / trust 自动应用语义。

### 3. 画布 revision

`Canvas` 增加 `revision` 正整数：

- 每次 apply 成功 `revision += 1`。
- 提案记录 `base_revision`；stale 判定优先用 revision，`updated_at` 仅作兜底。
- 迁移可空默认 1，旧画布自动补齐。

### 4. 预检与运行

新增工具：

- `canvas_validate_run(canvas_id, node_ids, mode)`：只读预检，返回 `runnable / skipped / blocking`（冻结 4003、计费不足、在跑去重、锚点缺失、资产已就绪、循环依赖）。
- `canvas_run_nodes(canvas_id, node_ids, mode, idempotency_key)`：逐节点复用 `CanvasNodeViewSet.generate` 的派发语义（`dispatch_image_and_tts` / `dispatch_character_ref`），返回 `run_id + dispatched + skipped`；不新增守卫。
- `canvas_cancel_run(run_id)`：取消画布运行；已派发任务按既有取消语义处理。

运行必须复用 P1-2 的 `AssistantRun` 与事件日志；画布运行只是 run 的一种 `scope=canvas`。

### 5. 检查点、撤销与候选

- `canvas_checkpoint(canvas_id, label)`：保存画布 + 节点快照（保留 20 个）。
- `canvas_undo(canvas_id, checkpoint_id)`：**生成还原提案**，不直接覆盖；apply 后 revision 前进。
- `canvas_select_candidate(node_id, asset_id)`：在节点版本序列中选择当前候选；写节点 `params.selected_asset_id`，不删除历史版本。
- `canvas_confirm_writeback(canvas_id, proposal_id)`：把提案结果写回画布当前视图；仅允许已 apply 的提案。

### 6. 权限与安全

- 读：`can_view_play`；写/运行：`can_write_play`。
- 冻结剧：运行返回 4003；提案可创建但 apply 拒绝。
- 所有写操作走提案；Agent SHALL NOT 直接改 `CanvasNode`。
- 工具结果只含节点/资产元数据与 URL，不返回二进制。
- 每个 op 记录 `op_id` 与参数 hash，进入审计（P2-3）。

## Non-goals

- 不新建图数据库；复用 `Canvas/CanvasNode` 与 `parent` 布局关系。
- 不重写渲染器；运行复用既有派发与合成。
- 不做 CRDT/多人实时协同编辑（P3-2 只做运行态 attach）。
- 不做桌面端/PTY。
- 不改变既有画布 REST CRUD 语义。

## Capabilities

- ADDED `assistant/canvas-tools`：画布上下文、提案式批量操作、预检/运行、检查点/撤销/候选。
- MODIFIED `assistant/proposal`：新增 `CANVAS_OPS` 提案类型与 apply 校验。
- MODIFIED `assistant/tool-registry`：画布工具纳入清单与 profile。
- MODIFIED `production/canvas-board`：画布 revision 与 Agent 操作契约。

## Impact

- `apps/creation/models/novel.py`：`Canvas.revision`、`CanvasCheckpoint`。
- 新迁移 `0031_canvas_agent_protocol`（revision + checkpoint 表）。
- `apps/creation/assistant/tools.py`：6 个画布工具。
- `apps/creation/assistant/proposals.py`：`CANVAS_OPS` 创建/apply/stale/impacted。
- `apps/creation/assistant/canvas_ops.py`（新）：op 校验与事务执行。
- `apps/creation/views/novel.py`：复用生成入口，补内部调用服务层。
- `apps/creation/tests/test_canvas_agent.py`（新）。
- `docs/API.md`：提案类型与画布运行契约。
- 前端契约：已迁移至 `shortplayweb` `frontend-canvas-runtime-consumption`（2026-12-02）；本仓不代写前端。

## Acceptance

- [ ] Agent 能读取画布上下文（节点/引用/版本摘要/选区）。
- [ ] 批量操作只创建提案，不直接改库；apply 前 revision 变化返回 409。
- [ ] 任一 op 失败整体回滚，返回 `failed_op_id`。
- [ ] 预检能列出冻结/计费/在跑/锚点/已就绪/循环依赖。
- [ ] 运行复用既有派发闸，不绕过计费/冻结/去重。
- [ ] 检查点可恢复；撤销生成还原提案而非直接覆盖。
- [ ] 候选选择不删除历史版本。
- [ ] 非成员 404、只读成员写 403、冻结剧运行 4003。

## Risks

| 风险 | 缓解 |
|------|------|
| 大画布上下文超 token | 分页 + 选区 + 版本摘要，不返回全量资产 |
| 批量 op 不一致 | 事务 + 全量校验 + 失败回滚 |
| revision 冲突频繁 | 409 后重新读取上下文再提案 |
| Agent 改坏画布 | 提案 + 检查点 + 撤销提案 |
| 运行重复派发 | `idempotency_key` + 既有在跑去重 |
| 迁移影响旧画布 | revision 可空默认 1，旧数据自动补齐 |

## Dependencies

- P0-1 工具清单（画布工具登记）。
- P1-1 审批（运行/写回需要时）。
- P1-2 事件日志（run 与进度）。
- P1-3 计划 IR（多步画布编辑计划）。
