# Proposal

## Why

短剧生产完成后需要字幕翻译和发布分发。中文字幕从 TTS 对白自动生成，多语言翻译支持出海。发布到抖音/快手/视频号等渠道需要渠道配置、视频上传、平台审核状态追踪。费用账单需要按 Play 聚合统计供数据看板展示。本 change 是后端最后一个 change，完成短剧从生产到分发的完整闭环。

## What Changes

- 实现字幕自动生成：从 Episode 的 TTS 对白 Asset 提取文本，生成 zh-CN SubtitleTrack
- 实现多语言翻译：以 zh-CN 字幕为源，通过 LLM 翻译为 en-US / vi-VN / th-TH 等
- 实现字幕编辑 API：内联编辑 subtitle_data，审核/校对流程
- 实现 DistributionChannel CRUD API（含 format_requirements 配置）
- 实现 Publication 工作流：创建 -> 上传视频 -> 平台审核中 -> 发布成功/被拒
- 实现 CostRecord 聚合查询 API：按 Play / 按 provider / 按 model 统计费用
- 实现数据看板 API 端点：生产统计、费用分析、发布状态汇总

## Capabilities

### New Capabilities

- `distribution/subtitle-management`: 字幕管理——中文字幕自动生成（从 TTS 对白转写）、多语言翻译（LLM）、字幕编辑与校对、subtitle_data 内联预览
- `distribution/publication-workflow`: 发布工作流——DistributionChannel CRUD、Publication 创建/上传/平台审核状态追踪/发布成功或被拒、多渠道并行发布
- `distribution/cost-analytics`: 费用分析——按 Play 聚合总费用、按 provider/model 分组统计、生产统计（生成数量/成功率/平均耗时）、发布状态汇总

### Modified Capabilities

无（新增分发与分析层）

## Impact

- **代码**: `shortplay/distribution/`（新增包: subtitles.py, publication.py, analytics.py）、`shortplay/views.py`（SubtitleTrackViewSet, DistributionChannelViewSet, PublicationViewSet, AnalyticsViewSet）
- **前置**: backend-data-model, backend-auth-permissions, backend-ai-gateway, backend-pipeline-engine, backend-production-steps
