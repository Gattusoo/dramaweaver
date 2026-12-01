# Design

## Overview

完成短剧从生产到分发的闭环：字幕生成与翻译、发布渠道管理、发布工作流、费用与生产数据分析 API。

## 字幕流程

    Episode TTS 对白 Asset (AUDIO, 含 dialogue 文本)
         |
         v
    SubtitleTrack (zh-CN, AUTO)
    从对白文本生成时间轴字幕
         |
    用户审核/编辑 (status: REVIEW)
         |
    status = READY
         |
    +----+----+----+
    v    v    v    v
    en   vi   th   ... (TRANSLATION, LLM 翻译, 并行)

## 发布工作流

    Publication 创建 (PENDING)
         |
         v
    视频上传到平台 (UPLOADING)
         |
         v
    平台审核中 (REVIEWING)
         |
    +----+----+
    v         v
    PUBLISHED  REJECTED
    (上线)     (记录拒绝原因)

## 数据看板 API

    GET /api/analytics/plays/{id}/cost/     - 按 Play 聚合费用
    GET /api/analytics/cost/by-provider/    - 按供应商分组
    GET /api/analytics/cost/by-model/       - 按模型分组
    GET /api/analytics/production/stats/    - 生产统计
    GET /api/analytics/publications/summary/ - 发布状态汇总

## 文件影响

- shortplay/distribution/__init__.py
- shortplay/distribution/subtitles.py (字幕生成+翻译)
- shortplay/distribution/publication.py (发布工作流)
- shortplay/distribution/analytics.py (费用+生产分析)
- shortplay/views.py (ViewSet 扩展)
- shortplay/tasks.py (字幕生成/翻译 Celery tasks)
