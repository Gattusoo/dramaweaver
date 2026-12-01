# Design

## Context

素材齐备（`_episode_materials_ready`）后，原编排直接 `dispatch_video_compose_once`。合成任务 `_load_subtitle_track` 读不到 zh-CN READY 字幕轨时 `subtitle_path=None`，成片无字幕且不报错。修复目标：确保视频合成时 zh-CN 字幕轨已就绪。

## Decisions

- 素材齐备后引入 `maybe_dispatch_video_compose(episode)`：
  - 素材未齐 → 返回
  - 素材齐 + 无 READY zh-CN 字幕轨 → 派发 `subtitle_gen`（防重，`defer_send`），不派合成
  - 素材齐 + 有字幕轨 + 无进行中合成 → 推进 COMPOSING，派发 `video_compose`
- `generate_subtitle` 任务生成字幕轨后调用 `maybe_dispatch_video_compose` 继续（字幕完成回调）
- `_after_material_ready` 与 `resume_dispatch`（ASSETS）都改走 `maybe_dispatch_video_compose`
- `dispatch_subtitle_gen` 复用 `dispatch_task` 的防重模式（有进行中任务则不重复创建）

## Risks

- 低：新增一个编排步骤，素材齐后合成略有延迟（等字幕任务完成），无并发重复（防重）
- 已有字幕轨的场景直接合成，行为不变
