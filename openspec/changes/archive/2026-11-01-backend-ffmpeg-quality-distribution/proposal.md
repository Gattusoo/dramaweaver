# Proposal

## Why

`backend-video-composition-enhancements` 已把 FFmpeg 合成主链路落地，但仍有四个直接影响成片质量的缺陷：画面时长按 `duration_estimate` 估算而非 TTS 实际时长，配音被截断或串到下一镜（违反 `音画对齐` 场景"Shot 1 画面 + 语音(0-2.1s)"）；图生视频与片头片尾的原声被丢弃；硬件编码时 `-crf` 不生效导致画质不可控；封面固定取第 0 帧（片头或转场黑帧）。同时成片只有一个 1080x1920 母版，发布前只校验时长，无法满足各渠道的分辨率/码率/体积/响度要求，也没有品牌水印。这些问题决定成片能否发布，需优先修复。

## What Changes

- **音画时长对齐**：用 ffprobe 探测每个 Shot 配音实际时长，片段时长 = max(预估, 配音时长 + 转场重叠 + 尾部留白)；图生视频片段短于所需时长时冻结末帧补齐；烧录字幕时间按实际配音起止重算
- **保留片段原声**：图生视频片段与片头片尾的音轨进入混音；镜头环境声与 BGM 同属"背景床"，随对白闪避；片头片尾音频独立、不闪避，BGM 仅覆盖正片区间
- **编码器质量参数映射**：同一质量档位按编码器映射为 libx264 `-crf/-preset`、h264_nvenc `-rc vbr -cq/-preset p1-p7`、h264_qsv `-global_quality`；硬件编码运行失败自动回退 libx264 重试一次
- **封面取正片帧**：封面帧取首个正片 Shot 片段中部，避开片头与转场
- **渠道分发适配**（新能力）：按 `DistributionChannel.format_requirements` 判断母版是否达标；不达标时异步转码生成渠道版本（分辨率/宽高比、帧率、码率上限、体积上限、响度目标），发布记录在渠道版本就绪前不得进入上传；母版合成后记录 ffprobe 媒体元数据供校验使用
- **水印**：`style_params.watermark` 配置图片或文字水印（位置、边距、透明度、缩放），仅覆盖正片区间，不覆盖片头片尾

## Capabilities

### New Capabilities

- `distribution/format-adaptation`: 渠道格式适配——母版媒体元数据、按渠道格式要求判定与转码、渠道版本状态与发布前置条件

### Modified Capabilities

- `production/video-composition`: 音画对齐改为以实际配音时长驱动片段时长；视频拼接保留片段原声；成品质量与封面增加编码器参数映射、硬编回退、封面取正片帧、母版媒体元数据；新增水印要求
- `distribution/publication-workflow`: Publication 创建时触发渠道适配；渠道版本未就绪时不得进入 UPLOADING

## Impact

- **代码**: `shortplay/tasks.py`（片段时长、混音图、编码参数、封面、水印、新增渠道转码任务）、`shortplay/distribution/publication.py`（适配判定、上传前置校验）、`shortplay/views.py`（Publication 创建后派发转码）、`shortplay/pipeline/dispatcher.py`（派发入口）
- **数据模型**: `Publication` 新增 `rendition` JSON 字段（状态/URL/媒体元数据/错误）；`TaskType` 新增 `RENDITION`；需一次迁移
- **配置**: `style_params` 新增 `watermark`、`shot_tail_padding`、`quality`；`format_requirements` 约定 `resolution / aspect_ratio / fps / max_bitrate_kbps / max_size_mb / loudness_lufs / max_duration`
- **依赖**: 无新增（继续使用 subprocess 调用 ffmpeg/ffprobe）
- **前置**: backend-video-composition-enhancements、backend-distribution-subtitle
- **非目标**: 预告片剪辑、多帧封面候选、LUT 调色、音效、HLS 切片、预览渲染（留待后续批次）
