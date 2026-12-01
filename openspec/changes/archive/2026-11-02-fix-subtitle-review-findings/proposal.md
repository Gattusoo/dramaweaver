# Proposal

## Why

`/code-review max` 对 `fix-subtitle-dispatch` 编排的审查发现 5 个缺陷，其中 4 个真实需修（1 个为既有通用缺陷不在此修）。核心正确性问题：分镜重做导致对白变化时，旧自动字幕未被作废，会把旧对白烧进重新合成的视频；另有 SUBTITLE_GEN 并发重复、回调失败留 READY 字幕、死代码包装等。另连带发现 `generate_subtitle` 的合成回调存在错误的 `..pipeline` 相对导入（该路径此前从未被测试真实执行）。

## What Changes

- `generate_storyboard`（tasks.py）：对白变化的 redo 作废该集 zh-CN AUTO 字幕轨（status=SUPERSEDED），使合成前重新生成——避免旧字幕烧进新视频
- `dispatch_subtitle_gen`（dispatcher.py）：加 `select_for_update` 行锁防并发重复（与 `dispatch_video_compose_once` 对齐）
- `generate_subtitle`（tasks.py）：合成编排回调失败时回滚新建字幕轨，避免 READY 字幕却无合成派发的 stall
- 删除死代码 `dispatch_video_compose` 包装（dispatcher.py，重构后无调用者）
- 修复 `generate_subtitle` 的 `..pipeline` 相对导入（应为 `.pipeline`，此前未真实执行故未暴露）
- 新增回归测试：对白变化作废自动字幕、回调失败回滚字幕轨

## Non-goals

- 不修"broker 不可用致 TaskRecord PENDING 空 celery_task_id 永久阻塞"：经核实排除空 id 会误伤 `defer_send` 的正常进行中状态（on_commit 前 celery_task_id 为空），且该缺陷为既有通用模式（`dispatch_video_compose_once` 同样存在），需通用机制（如 `_send_record` 失败标记）统一处理，非本变更范围
- 不改 `translate_subtitle`（仍为可选功能）

## Capabilities

### Modified Capabilities

- `production/video-composition`：新增"字幕内容时效性"需求——合成烧录的字幕须与当前分镜对白一致，对白变化时作废自动字幕
