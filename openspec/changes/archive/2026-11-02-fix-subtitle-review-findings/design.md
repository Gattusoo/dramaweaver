# Design

## Context

审查发现：①对白变化 redo 时 AUDIO 被 `mark_superseded_recursive` 作废但 `SubtitleTrack`（非 Asset，无 supersede 链）保持 READY，旧字幕烧进新视频；②`dispatch_subtitle_gen` 无行锁，并发素材就绪会创建重复字幕任务；③`generate_subtitle` 先建 READY track 再回调，回调失败留 READY 字幕无合成派发；④`dispatch_video_compose` 包装重构后无调用者；⑤`generate_subtitle` 的 `..pipeline` 相对导入错误（apps.pipeline 不存在）。

## Decisions

- 对白变化作废 AUTO 字幕：在 `generate_storyboard` 检测到 `old.dialogue != fields["dialogue"]` 时，将该集 zh-CN `source_type=AUTO`、`status=READY` 的字幕轨置为 `SUPERSEDED`；后续 `maybe_dispatch_video_compose` 因无 READY 字幕重新派发 `subtitle_gen`。MANUAL/TRANSLATION 字幕不受影响（用户手工内容不自动作废）
- `dispatch_subtitle_gen` 加 `transaction.atomic` + `Episode.objects.select_for_update()`，与 `dispatch_video_compose_once` 一致
- `generate_subtitle` 在 `maybe_dispatch_video_compose` 回调失败时，若本次新建（`created=True`）则删除该 track 并重新抛出，避免 READY 字幕无合成派发
- 删除 `dispatch_video_compose` 包装；`generate_subtitle` 相对导入改 `.pipeline`

## Risks

- 低：作废 AUTO 字幕会在 redo 后多一次字幕生成（行为正确，代价小）；行锁与回滚对齐既有模式
- 未修项（broker 挂卡 PENDING）为既有通用缺陷，记录在案
