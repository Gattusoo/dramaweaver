# Tasks

## 1. 字幕自动生成

- [x] 1.1 实现 generate_subtitle Celery task
- [x] 1.2 从 Episode 的所有 Shot 的 AUDIO Asset 提取 dialogue 文本
- [x] 1.3 根据音频时长生成时间轴字幕 [{start, end, text}]
- [x] 1.4 创建 SubtitleTrack (language=zh-CN, source_type=AUTO, status=READY)
- [x] 1.5 subtitle_data 内联字幕内容（便于前端预览）

## 2. 多语言翻译

- [x] 2.1 实现 translate_subtitle Celery task
- [x] 2.2 读取源语言 SubtitleTrack (status=READY) 的 subtitle_data
- [x] 2.3 通过 AI Gateway 调用 LLM 翻译
- [x] 2.4 创建目标语言 SubtitleTrack (source_type=TRANSLATION)
- [x] 2.5 支持多语言并行翻译

## 3. 字幕编辑

- [x] 3.1 实现 PUT /api/subtitle-tracks/{id}/ edit 端点
- [x] 3.2 编辑 subtitle_data 中的字幕条目
- [x] 3.3 编辑后 status 变为 REVIEW, review_count 递增
- [x] 3.4 实现 approve 端点（审核通过后 status=READY）
- [x] 3.5 实现 export 端点（导出 .srt/.vtt 文件）

## 4. 发布渠道管理

- [x] 4.1 实现 DistributionChannelViewSet CRUD (IsAdminOnly)
- [x] 4.2 format_requirements JSON 校验（aspect_ratio, max_duration 等）

## 5. 发布工作流

- [x] 5.1 实现 PublicationViewSet (list/retrieve)
- [x] 5.2 实现 POST /api/publications/ 创建 Publication
- [x] 5.3 实现视频上传逻辑（调用平台 API）
- [x] 5.4 实现平台审核状态轮询（或 webhook 回调）
- [x] 5.5 状态更新：PENDING -> UPLOADING -> REVIEWING -> PUBLISHED/REJECTED
- [x] 5.6 记录 platform_video_id, platform_url, reject_reason

## 6. 费用分析 API

- [x] 6.1 实现 GET /api/analytics/plays/{id}/cost/（按 Play 聚合总费用）
- [x] 6.2 实现 GET /api/analytics/cost/by-provider/（按供应商分组）
- [x] 6.3 实现 GET /api/analytics/cost/by-model/（按模型分组）
- [x] 6.4 实现 GET /api/analytics/production/stats/（生产统计：数量/成功率/平均耗时）
- [x] 6.5 实现 GET /api/analytics/publications/summary/（发布状态汇总）

## 7. 验证

- [x] 7.1 测试字幕自动生成
- [x] 7.2 测试多语言翻译
- [x] 7.3 测试字幕编辑/导出
- [x] 7.4 测试发布工作流状态流转
- [x] 7.5 测试费用分析 API
- [x] 7.6 测试生产统计 API

## 依赖关系

- 前置: backend-data-model, backend-auth-permissions, backend-ai-gateway, backend-pipeline-engine, backend-production-steps
- 本 change 是后端最后一个 change
