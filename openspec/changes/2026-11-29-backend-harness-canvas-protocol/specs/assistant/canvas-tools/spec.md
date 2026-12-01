## ADDED Requirements

### Requirement: 画布上下文读取

系统 SHALL 提供只读工具 `canvas_get_context`，返回画布元信息、节点列表、布局关系、选区、引用锚与资产版本摘要，并支持视口/选区过滤与分页（默认 200、上限 500）。读取 SHALL 受 `can_view_play` 约束，非成员 SHALL 返回 404。响应 SHALL NOT 包含二进制资产。

#### Scenario: 读取画布上下文

- **WHEN** 有读权限的成员请求某画布上下文
- **THEN** 返回节点、布局、选区与版本摘要

#### Scenario: 大画布分页

- **WHEN** 画布节点数超过 200
- **THEN** 按分页返回，单页不超过 500

#### Scenario: 非成员不可见

- **WHEN** 非剧成员请求画布上下文
- **THEN** 返回 404，不泄露画布存在性

### Requirement: 提案式批量操作

系统 SHALL 提供 `canvas_apply_ops` 工具，将批量操作封装为 `AssistantProposal(kind=CANVAS_OPS)`，SHALL NOT 直接修改画布。每批 SHALL 为 1..200 个 op，`op_id` 批内唯一，按数组顺序确定性执行。提案 SHALL 记录 `canvas_id / base_revision / ops / summary`。apply 时 SHALL 在事务内重新校验节点存在性、类型、引用锚归属、级联删除显式性与父子无环；任一 op 失败 SHALL 整体回滚并返回 `failed_op_id`。`base_revision` 与当前 `Canvas.revision` 不一致时 SHALL 返回 409 `stale_canvas`。

#### Scenario: 创建提案不落库

- **WHEN** Agent 调用 `canvas_apply_ops`
- **THEN** 只创建 `CANVAS_OPS` 提案，画布节点不变

#### Scenario: 过期提案

- **WHEN** 提案的 `base_revision` 与当前 revision 不一致
- **THEN** 返回 409 `stale_canvas`，不执行任何 op

#### Scenario: 批量失败回滚

- **WHEN** 第 3 个 op 引用不存在节点
- **THEN** 前 2 个 op 回滚，返回 `failed_op_id=op-3` 与原因

#### Scenario: 级联删除需显式

- **WHEN** 删除存在子节点的节点但未传 `cascade=true`
- **THEN** 拒绝该 op，不删除任何节点

### Requirement: 预检与运行

系统 SHALL 提供 `canvas_validate_run`、`canvas_run_nodes` 与 `canvas_cancel_run`。预检 SHALL 只读返回 `runnable / skipped / blocking`，至少覆盖冻结剧、计费不足、在跑去重、锚点缺失、资产已就绪与循环依赖。运行 SHALL 复用既有派发闸（计费/冻结/去重/指纹），SHALL NOT 新增或绕过守卫，并 SHALL 以 `idempotency_key` 去重。运行 SHALL 绑定 `AssistantRun(scope=canvas)` 并写入事件日志。

#### Scenario: 冻结剧预检阻断

- **WHEN** 剧已冻结时预检运行
- **THEN** 返回 `blocking` 且业务码 4003，不派发任务

#### Scenario: 运行复用派发闸

- **WHEN** 运行一个已就绪节点
- **THEN** 返回 `skipped=already_ready`，不重复派发

#### Scenario: 重复提交

- **WHEN** 相同 `idempotency_key` 再次创建运行
- **THEN** 返回已有 `run_id`，不重复派发

#### Scenario: 取消运行

- **WHEN** 授权用户取消运行
- **THEN** 未开始子任务被取消，已产出资产保留

### Requirement: 检查点、撤销与候选

系统 SHALL 提供 `canvas_checkpoint`、`canvas_undo`、`canvas_select_candidate` 与 `canvas_confirm_writeback`。检查点 SHALL 保存画布与节点快照并保留最近 20 个。撤销 SHALL 生成还原提案，SHALL NOT 直接覆盖画布。候选选择 SHALL 只更新节点 `params.selected_asset_id`，SHALL NOT 删除历史版本。写回 SHALL 仅允许已 apply 的提案。

#### Scenario: 检查点恢复

- **WHEN** Agent 在批量修改前创建检查点
- **THEN** 后续可基于该快照生成还原提案

#### Scenario: 撤销不直接覆盖

- **WHEN** 用户执行撤销
- **THEN** 系统创建还原提案，确认后才改变画布

#### Scenario: 候选不删历史

- **WHEN** 用户选择某资产版本作为当前候选
- **THEN** 节点记录选中版本，其他版本仍可回看

#### Scenario: 未应用提案不可写回

- **WHEN** 对未 apply 的提案执行写回
- **THEN** 请求被拒绝
