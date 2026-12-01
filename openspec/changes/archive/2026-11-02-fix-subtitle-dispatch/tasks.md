# Tasks

## 1. 实现

- [x] 1.1 TaskType 新增 `SUBTITLE_GEN`；`dispatcher.TASK_NAME_MAP` 映射到 `shortplay.tasks.generate_subtitle`
- [x] 1.2 dispatcher 新增 `_episode_has_subtitle` / `dispatch_subtitle_gen` / `maybe_dispatch_video_compose`；`_after_material_ready` 与 `resume_dispatch(ASSETS)` 改走新编排
- [x] 1.3 `generate_subtitle` 任务生成字幕轨后回调 `maybe_dispatch_video_compose`
- [x] 1.4 回归测试 `SubtitleOrchestrationTests`（无字幕先派字幕、字幕后合成、防重）通过
- [x] 1.5 补 `dvadmin/system/__init__.py`（restructure 迁移遗漏，namespace 包致 system 测试在全量中被静默跳过）；`manage.py test dvadmin.system` 发现 9 个测试

## 2. 验证

- [x] 2.1 全量测试 320 项全部通过
- [x] 2.2 `openspec validate --strict` 通过并归档
