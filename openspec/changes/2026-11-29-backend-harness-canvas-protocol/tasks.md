# Tasks

## 1. 模型与迁移

- [ ] 1.1 `Canvas.revision` 正整数，默认 1
- [ ] 1.2 `CanvasCheckpoint`：canvas、label、snapshot、revision、created_by、created_at
- [ ] 1.3 迁移 `0031_canvas_agent_protocol`（可回滚，旧画布补 1）
- [ ] 1.4 `Canvas.revision` 在 apply 成功时原子递增

## 2. 画布上下文

- [ ] 2.1 `canvas_get_context` 工具：canvas 元信息 + 节点 + 布局 + 选区
- [ ] 2.2 分页：默认 200、上限 500；大画布摘要模式
- [ ] 2.3 资产版本摘要（不返回二进制）
- [ ] 2.4 权限：`can_view_play`；非成员 404
- [ ] 2.5 单测：分页、选区、版本摘要、权限

## 3. 批量操作

- [ ] 3.1 `canvas_ops.py`：op 类型与 schema 校验（1..200、op_id 唯一）
- [ ] 3.2 `node.create/update/move/delete/link_*` 与 `canvas.layout`
- [ ] 3.3 引用锚属于本剧校验
- [ ] 3.4 删除级联必须显式 `cascade`
- [ ] 3.5 父子无环校验
- [ ] 3.6 事务执行：任一失败整体回滚，返回 `failed_op_id`
- [ ] 3.7 单测：每类 op、非法 op、回滚、级联

## 4. 提案接入

- [ ] 4.1 `AssistantProposal.kind=CANVAS_OPS`
- [ ] 4.2 `create_proposal` 记录 `canvas_id / base_revision / ops / summary`
- [ ] 4.3 stale：revision 不等于当前值 → `stale_canvas`
- [ ] 4.4 impacted assets：受影响的场景/镜头/资产
- [ ] 4.5 apply 时重新校验并事务执行
- [ ] 4.6 复用 trust 自动应用（critical op 不自动）
- [ ] 4.7 单测：提案不直接落库、409、apply 成功、自动应用边界

## 5. 预检与运行

- [ ] 5.1 `canvas_validate_run`：冻结/计费/在跑/锚点/已就绪/循环依赖
- [ ] 5.2 `canvas_run_nodes`：复用 `dispatch_image_and_tts` / `dispatch_character_ref`
- [ ] 5.3 `run_id` 绑定 `AssistantRun(scope=canvas)`
- [ ] 5.4 `idempotency_key` 去重
- [ ] 5.5 `canvas_cancel_run`
- [ ] 5.6 单测：预检六类、运行不绕闸、重复提交、取消

## 6. 检查点/撤销/候选

- [ ] 6.1 `canvas_checkpoint` 快照（保留 20）
- [ ] 6.2 `canvas_undo` 生成还原提案
- [ ] 6.3 `canvas_select_candidate` 写 `params.selected_asset_id`
- [ ] 6.4 `canvas_confirm_writeback` 仅允许已 apply 提案
- [ ] 6.5 单测：恢复、撤销提案、候选不删历史、写回权限

## 7. 工具清单与 profile

- [ ] 7.1 6 个画布工具登记 `ToolManifest`
- [ ] 7.2 `chat/script/storyboard` profile 可见只读与提案工具
- [ ] 7.3 `generation` profile 可见运行工具
- [ ] 7.4 覆盖率测试通过

## 8. 测试与文档

- [ ] 8.1 `test_canvas_agent.py` 集成用例
- [ ] 8.2 回归：`test_canvas_board` / `test_director_stage` / `test_timeline_editing`
- [ ] 8.3 `docs/API.md`：提案类型、运行、错误码
- [ ] 8.5 `openspec/specs/assistant/canvas-tools/spec.md`

> 原 8.4 前端契约已迁移至 `shortplayweb` 仓库 `frontend-canvas-runtime-consumption`（2026-12-02）；本仓不再保留前端任务。
