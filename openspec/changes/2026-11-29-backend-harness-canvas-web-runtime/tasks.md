# Tasks

## 1. 运行会话

- [ ] 1.1 `canvas_runtime.py`：`CanvasRun` 服务（复用 `AssistantRun(scope=canvas)`）
- [ ] 1.2 创建运行：校验画布/节点/权限/幂等键
- [ ] 1.3 运行摘要：状态、节点、进度、错误
- [ ] 1.4 运行生命周期接入 P1-2 journal
- [ ] 1.5 单测：创建、摘要、幂等

## 2. API

- [ ] 2.1 `POST /api/assistant/canvas-runs/` → 202
- [ ] 2.2 `GET /api/assistant/canvas-runs/{id}/`
- [ ] 2.3 `GET .../events?after_seq=&limit=`
- [ ] 2.4 `GET .../stream` SSE + `Last-Event-ID`
- [ ] 2.5 `POST .../cancel`
- [ ] 2.6 `POST .../presence`（TTL 30s）
- [ ] 2.7 权限：读 `can_view_play`、写 `can_write_play`、非成员 404
- [ ] 2.8 串行化：字段、状态、错误码

## 3. 事件与推送

- [ ] 3.1 事件类型：queued/started/validated/dispatched/progress/completed/failed/cancelled
- [ ] 3.2 100ms 或 50 条批量合并
- [ ] 3.3 SSE 心跳 15s
- [ ] 3.4 `X-Accel-Buffering: no`
- [ ] 3.5 背压：慢消费者丢弃低优先级进度
- [ ] 3.6 单测：顺序、合并、心跳、断线

## 4. 恢复与多端

- [ ] 4.1 刷新/断线按 `after_seq` 恢复
- [ ] 4.2 快照 + 重放重建
- [ ] 4.3 多标签/多设备只读订阅
- [ ] 4.4 取消仅发起人/属主/写成员
- [ ] 4.5 并发订阅上限
- [ ] 4.6 单测：重连、多端、权限、上限

## 5. 取消

- [ ] 5.1 幂等取消
- [ ] 5.2 取消未开始子任务
- [ ] 5.3 已生成任务按既有取消语义
- [ ] 5.4 写 `run.cancelled`，不删资产
- [ ] 5.5 单测：取消中/已结束/无权限

## 6. 前端契约

- [ ] 6.1 画布节点/边映射说明
- [ ] 6.2 运行浮层（状态/进度/失败/重试/取消）
- [ ] 6.3 提案预览与 409 冲突
- [ ] 6.4 检查点/撤销时间线
- [ ] 6.5 多端只读订阅与取消权限
- [ ] 6.6 明确无 PTY/本地文件依赖

## 7. 配置与测试

- [ ] 7.1 配置：批量窗口、心跳、保留期、订阅上限
- [ ] 7.2 `test_canvas_web_runtime.py` 集成
- [ ] 7.3 回归：canvas/director/timeline + assistant realtime
- [ ] 7.4 压测：50 订阅/1000 事件
- [ ] 7.5 `docs/API.md` 更新
- [ ] 7.6 `openspec/specs/assistant/canvas-web-runtime/spec.md`
