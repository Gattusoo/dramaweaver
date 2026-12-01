## ADDED Requirements

### Requirement: 画布运行会话

系统 SHALL 提供画布运行会话，复用 `AssistantRun(scope=canvas)` 作为运行事实源，记录 `canvas_id / node_ids / mode / status / idempotency_key / created_by`。运行 SHALL 由后端 worker 持有，浏览器 SHALL 只通过 API/SSE attach，SHALL NOT 依赖 PTY 或本地终端。创建运行 SHALL 返回 202 与 `run_id / events_url / stream_url`；相同 `idempotency_key` SHALL 返回同一运行。

#### Scenario: 创建运行

- **WHEN** 有写权限的成员提交画布节点运行
- **THEN** 返回 202 与运行 id、事件与流地址

#### Scenario: 重复提交

- **WHEN** 相同幂等键再次提交
- **THEN** 返回已有运行，不重复派发

#### Scenario: 无 PTY 依赖

- **WHEN** 部署与运行画布任务
- **THEN** 不需要终端、PTY 或本地 shell

### Requirement: SSE 与事件

系统 SHALL 提供按 run 的增量事件接口与 SSE 流，支持 `after_seq` 与 `Last-Event-ID`。事件类型 SHALL 至少包含 `run.queued / run.started / node.validated / node.dispatched / task.progress / task.completed / run.completed / run.failed / run.cancelled`。进度事件 SHALL 以 100ms 或 50 条窗口合并，SSE 心跳 SHALL 为 15s；慢消费者 SHALL 可丢弃低优先级进度事件。事件 payload SHALL NOT 包含二进制资产。

#### Scenario: 断线重连

- **WHEN** 客户端带最后事件的 `after_seq` 重连
- **THEN** 只接收之后的事件，不丢不重

#### Scenario: 进度合并

- **WHEN** 100ms 内产生大量进度事件
- **THEN** 合并推送，前端仍能收敛到最新进度

#### Scenario: 慢消费者

- **WHEN** 客户端消费速度低于生产速度
- **THEN** 低优先级进度事件可丢弃，终态事件不丢

### Requirement: 恢复与多端附着

系统 SHALL 支持刷新/断线后从快照与事件重放恢复，SHALL NOT 依赖连接状态。同一 run SHALL 允许多个只读订阅；取消 SHALL 仅允许发起人、属主或具备写权限的成员执行。附着 SHALL 不持有锁；并发订阅 SHALL 有上限。系统 SHALL NOT 提供 CRDT 或离线合并，并发编辑仍由 `revision + 409` 处理。

#### Scenario: 刷新恢复

- **WHEN** 浏览器刷新后重新 attach 运行
- **THEN** 从快照与事件重建进度，不重复消费

#### Scenario: 多端只读

- **WHEN** 两个标签页同时订阅同一运行
- **THEN** 两者都收到事件，只有授权用户可取消

#### Scenario: 取消幂等

- **WHEN** 对已结束或已取消的运行再次取消
- **THEN** 返回当前状态，不产生副作用

#### Scenario: 取消不删资产

- **WHEN** 运行被取消
- **THEN** 已产出资产保留，未开始子任务被取消

### Requirement: 前端消费契约

系统 SHALL 定义画布运行的前端消费契约：节点/边映射、运行浮层（状态/进度/失败/重试/取消）、提案预览与 409 冲突、检查点/撤销时间线、多端只读订阅与取消权限。前端 SHALL 以服务端 journal 为事实源，只做投影；SHALL NOT 依赖本地文件系统或 PTY。

#### Scenario: 提案冲突

- **WHEN** 前端提交的提案 revision 已过期
- **THEN** 展示 409 并提示重新读取画布

#### Scenario: 运行浮层

- **WHEN** 运行进行中
- **THEN** 浮层展示节点状态、进度、失败节点与可用操作

#### Scenario: 检查点时间线

- **WHEN** 用户打开画布历史
- **THEN** 展示检查点与还原提案，确认后才写回
