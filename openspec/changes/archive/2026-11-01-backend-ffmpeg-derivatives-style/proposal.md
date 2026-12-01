# Proposal

## Why

`backend-ffmpeg-quality-distribution` 修复了成片质量缺陷并补上渠道适配与水印，成片已可发布。但成片之后的运营环节与画面/声音的风格化仍缺失：投放需要的 15-30 秒预告、动图预览、多张封面候选都要人工剪；Web 端只能整文件下载母版播放；所有短剧画面都是同一种原始色调，字幕只有单一描边样式；配音首尾的静音会被计入时长，拉长镜头、拖慢节奏；镜头无法添加音效；素材审核点（ASSETS）只能看单张图和单段音频，审核人看不到合成效果，只能等全分辨率合成完成后再整集重做。

## What Changes

- **运营衍生品**（新能力）：基于母版与合成时间轴，按镜头情绪与对白自动挑选高光镜头剪辑 15-30 秒预告片；从预告片生成 GIF 动图预览；从不同正片镜头中抽取多张封面候选，可选定其一作为 Episode 封面；将母版切片为 HLS（m3u8 + ts）供 Web 端边下边播。衍生品由独立任务生成，失败不影响母版
- **快速预览渲染**（新能力）：以低分辨率与最快编码档位渲染整集草稿，生成独立的 PREVIEW 产出物，不推进剧集状态、不触发发布，供 ASSETS 审核点使用
- **画面风格**：`style_params.color_grade` 支持 LUT 调色（.cube，可调强度）、亮度/对比度/饱和度、暗角、胶片颗粒，仅作用于正片片段；字幕样式增加描边颜色、阴影、粗体、底框与逐字高亮（卡拉 OK）效果
- **音频增强**：合成前去除配音首尾静音，以去静音后的时长驱动画面时长；镜头可配置音效（`Shot.sound_effects`，引用素材库 SFX 或 URL，含偏移与音量），音效独立成总线、不被对白闪避
- **素材入库校验**：TTS 与图像生成产出字节时用 ffprobe 校验可解码，写入媒体元数据（音频以探测时长为准）；不可解码时任务失败而非产出 READY 素材
- **合成时间轴元数据**：母版 VIDEO Asset 记录每个片段的镜头、角色、起止时间与情绪标签，供衍生品使用；编码固定关键帧间隔以便 HLS 无重编码切片

## Capabilities

### New Capabilities

- `production/promo-derivatives`: 运营衍生品——预告片、GIF 预览、封面候选与选定、HLS 切片
- `production/preview-render`: 快速预览渲染——低分辨率草稿合成，独立产出物，不影响流水线状态

### Modified Capabilities

- `production/video-composition`: 音画对齐增加配音去静音；视频拼接增加音效总线；字幕叠加增加描边/阴影/底框/逐字高亮样式；成品存储增加时间轴元数据与固定关键帧间隔；新增画面调色要求
- `production/asset-generation`: 图像与 TTS 产出入库时 ffprobe 校验并写入媒体元数据

## Impact

- **代码**: `shortplay/media.py`（调色滤镜、字幕样式、预告挑选、HLS 参数等纯函数）、`shortplay/tasks.py`（画布参数化、去静音、音效总线、调色、时间轴元数据、预览模式、新增衍生品任务、入库校验）、`shortplay/views.py`（Episode 预览 / 衍生品 / 选定封面端点）、`shortplay/pipeline/dispatcher.py`（任务映射）
- **数据模型**: `AssetType` 新增 `PREVIEW / TRAILER / SFX`；`TaskType` 新增 `PREVIEW_RENDER / DERIVATIVES`；`Shot` 新增 `sound_effects` JSON 字段；一次迁移
- **配置**: `style_params` 新增 `color_grade`、`voice_trim_silence`、`gop_seconds`、`derivatives`；`subtitle_style` 新增 `outline_color / shadow / bold / box / karaoke / highlight_color`
- **依赖**: 无新增（ffmpeg 内置 lut3d / vignette / noise / thumbnail / palettegen / hls muxer）
- **前置**: backend-ffmpeg-quality-distribution
- **非目标**: 基于画面内容的 AI 高光识别（预告只用分镜情绪标签与对白启发式）；HLS 多码率自适应（仅单码率）；分镜 LLM 自动生成音效建议；按渠道定制预告片
