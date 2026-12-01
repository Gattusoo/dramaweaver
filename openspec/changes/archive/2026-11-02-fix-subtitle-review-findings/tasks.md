# Tasks

## 1. 实现

- [x] 1.1 `generate_storyboard` 对白变化作废该集 AUTO 字幕轨
- [x] 1.2 `dispatch_subtitle_gen` 加行锁防并发重复
- [x] 1.3 `generate_subtitle` 回调失败回滚新建字幕轨
- [x] 1.4 删除 `dispatch_video_compose` 死代码包装；修复 `generate_subtitle` 的 `.pipeline` 相对导入
- [x] 1.5 回归测试：`test_dialogue_change_supersedes_auto_subtitle`、`test_generate_subtitle_rolls_back_track_on_callback_failure`

## 2. 验证

- [x] 2.1 全量测试 322 项全部通过
- [x] 2.2 `openspec validate --strict` 通过并归档
