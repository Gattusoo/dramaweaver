# Proposal

## Why

`/code-review max` 指出的"broker 不可用致 TaskRecord PENDING 空 celery_task_id 永久阻塞"经核实为既有通用缺陷（`dispatch_subtitle_gen` 与 `dispatch_video_compose_once` 共有）：broker 不可用时 `send_task` 返回 None，TaskRecord 停留 PENDING 且 celery_task_id 为空，被 dedup 当作"进行中任务"永久阻塞后续派发，流水线卡死且无自动恢复。修复需通用机制而非单点排除。

## What Changes

- `_send_record`（dispatcher.py）：`send_task` 返回 None（broker 不可用）时，把该 TaskRecord 标记为 FAILED（error_message 记录原因），保留审计；此后 dedup（PENDING/RUNNING/RETRYING）不再把该记录当作进行中任务，broker 恢复后重试可重新派发
- 通用生效：所有经 `dispatch_task` 派发的任务类型（含 video_compose、subtitle_gen）在消息未发出时不再永久阻塞
- 新增回归测试：发送失败标记 FAILED、FAILED 记录不阻塞重派

## Non-goals

- 不改 broker 重连/重试机制（Celery 层）
- 不新增任务级别的自动重试调度

## Capabilities

### Modified Capabilities

- `pipeline/task-dispatcher`：新增"消息发送失败可重派"需求
