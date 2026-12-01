# Proposal

## Why

`shortplay.tasks.generate_subtitle` / `translate_subtitle` 定义了但从未被派发——没有任何端点或流水线编排调用它们。后果：素材齐备后流水线直接派发 `video_compose`，而合成在无字幕轨时**静默不带字幕**（`compose_video` 的 `_load_subtitle_track` 读不到 zh-CN READY 字幕轨就跳过烧录），成片无字幕且不报错。需在素材齐备后先派发字幕生成，字幕轨就绪后再派发合成，确保成片烧录字幕。

## What Changes

- pipeline dispatcher：素材齐备后若无 READY zh-CN 字幕轨，先派发 `subtitle_gen` 任务（不直接合成）；字幕轨就绪后由任务回调派发 `video_compose`
- TaskType 新增 `SUBTITLE_GEN`，`TASK_NAME_MAP` 映射到 `shortplay.tasks.generate_subtitle`
- `generate_subtitle` 任务生成字幕轨后回调 dispatcher 继续合成编排
- `resume_dispatch`（素材审核点通过）同样走"先字幕后合成"编排
- 补 `dvadmin/system/__init__.py`（restructure 骨架迁移遗漏）：缺失使 `dvadmin.system` 成为 namespace 包，`unittest discover` 崩溃、该应用 9 个测试在全量中被静默跳过，导致此前"全量测试通过"未真实覆盖 system 应用

## Non-goals

- 不改字幕内容生成逻辑（`build_auto_subtitles` / `generate_subtitle_track` 不变）
- 不新增手动触发生成/翻译字幕的 API 端点（字幕自动生成随流水线）
- 不改 `translate_subtitle`（翻译轨仍为可选功能，未纳入自动编排）

## Capabilities

### Modified Capabilities

- `pipeline/task-dispatcher`：素材齐备后的合成编排补"字幕轨先就绪"步骤
