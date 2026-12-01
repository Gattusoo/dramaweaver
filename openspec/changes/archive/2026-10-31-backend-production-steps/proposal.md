# Proposal

## Why

生产链路的 7 个步骤需要具体实现：大纲生成、分集剧本、角色定妆照、分镜拆解、素材生成（图+音+BGM）、视频合成、发布触发。每一步调用 AI Gateway 获取 AI 能力，产出写入 Asset，由 Pipeline Engine 驱动流转。本 change 是整个平台的核心业务逻辑。

## What Changes

- 实现 Step 1 大纲生成：LLM 调用，产出 Play 级 OUTLINE Asset
- 实现 Step 2 分集剧本生成：LLM 调用（并行 group），产出 Episode 级 EPISODE_SCRIPT Asset
- 实现 Step 3 角色定妆照生成：ImageAdapter 调用（IP-Adapter 参考图），产出 CHARACTER_REF Asset
- 实现 Step 4 分镜拆解：LLM 结构化输出，产出 Shot 级 STORYBOARD Asset
- 实现 Step 5a 图像生成：ImageAdapter 调用（带角色参考图），产出 IMAGE Asset
- 实现 Step 5b 语音合成：TTSAdapter 调用，产出 AUDIO Asset
- 实现 Step 5c BGM 选择：从 AssetLibrary 匹配或 AI 生成，产出 BGM Asset
- 实现 Step 6 视频合成：图像动态化 + 音画对齐 + 拼接 + 字幕 + 转场，产出 VIDEO Asset
- 实现 Step 7 发布触发：调用 distribution-subtitle 的 Publication API

## Capabilities

### New Capabilities

- `production/script-generation`: 剧本生成——大纲生成（Play 级）、分集剧本生成（Episode 级，并行）、角色定妆照生成、分镜拆解（LLM 结构化输出），均通过 AI Gateway 调用 LLM/ImageAdapter
- `production/asset-generation`: 素材生成——图像生成（ImageAdapter + 角色参考图 IP-Adapter）、TTS 语音合成、BGM 选择/生成，产出 IMAGE/AUDIO/BGM Asset
- `production/video-composition`: 视频合成——图像动态化（Ken Burns 或图生视频）、音画时间轴对齐、片段拼接、字幕叠加、转场效果、片头片尾，使用 FFmpeg 产出单集 VIDEO Asset

### Modified Capabilities

无（新增生产步骤实现，依赖 data-model + ai-gateway + pipeline-engine）

## Impact

- **代码**: `shortplay/production/`（新增包: script.py, assets.py, video.py, publish.py）、`shortplay/tasks.py`（Celery task 函数实现）
- **依赖**: ffmpeg-python 或 moviepy（视频合成）、Pillow（图片处理）
- **配置**: settings.py（FFmpeg 路径、OSS/COS 存储配置）
- **前置**: backend-data-model, backend-auth-permissions, backend-ai-gateway, backend-pipeline-engine
