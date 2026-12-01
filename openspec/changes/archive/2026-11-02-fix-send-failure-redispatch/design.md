# Design

## Context

`_send_record` 在 `send_task` 返回 None 时静默返回，TaskRecord 停留 PENDING + 空 celery_task_id。`dispatch_subtitle_gen` / `dispatch_video_compose_once` 的 dedup 检查 `status__in=(PENDING, RUNNING, RETRYING)`，把这类记录当作进行中任务，永久返回 None → 该集流水线卡死。

## Decisions

- `_send_record` 在 `send_task` 返回 None 时，将记录 status 置为 FAILED 并写入 error_message（"发送 Celery 消息失败（broker 不可用）"）
- FAILED 不在 dedup 的进行中集合内 → 下次触发（`_after_material_ready` / `resume_dispatch` / `maybe_dispatch_video_compose`）可重新 `dispatch_task` 派发
- 保留 FAILED 记录作审计（不删除），成本/重试历史不丢失
- 该修复在 `_send_record` 通用层生效，所有任务类型统一受益

## Risks

- 低：消息未发出标 FAILED 语义准确（任务确实未执行）；非 broker 挂的 send_task 返回 None 罕见
- defer_send 场景：`_send_record` 在 on_commit 执行，标记对调用方返回的 record 状态无影响（调用方不再依赖 status）
