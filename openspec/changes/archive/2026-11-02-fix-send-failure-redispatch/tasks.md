# Tasks

## 1. 实现

- [x] 1.1 `_send_record` 在 send_task 返回 None 时标记 TaskRecord 为 FAILED（error_message 记录原因）
- [x] 1.2 回归测试：发送失败标记 FAILED、FAILED 记录不阻塞重派

## 2. 验证

- [x] 2.1 全量测试通过
- [x] 2.2 `openspec validate --strict` 通过并归档
