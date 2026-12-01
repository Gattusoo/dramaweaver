# Proposal

## Why

`backend-production-steps` 已实现 Step 6 视频合成，但 FFmpeg 能力远未发挥：规范声明了**字幕烧录、转场、片头片尾、图生视频**，实现里却只有 zoompan Ken Burns + concat 硬切 + BGM 固定音量；同时存在 `-shortest` 截视频、二次有损编码、信箱黑边、`ffmpeg -i` 正则探测时长、无进度/取消/成品校验等工程债。短剧 AIGC 平台已把 FFmpeg 驱动的自动剪辑、音频闪避、竖屏 cover-crop、web 优化输出作为行业标配，本 change 补齐差距、提升成品质量与渲染可靠性。

## What Changes

- **字幕真正烧录**：在合成 filtergraph 中把 zh-CN SubtitleTrack 渲染到画面底部（`subtitles=` 滤镜 + 字体解析），替代当前只生成数据记录、成品无字幕的现状
- **转场效果**：用 `xfade` 滤镜链替换 concat 硬切（fade / slide / wipe，由 `style_params.transition_style` 配置）
- **片头片尾**：从 AssetLibrary 拉取 INTRO / OUTRO 拼接到首尾
- **图生视频接线**：`_make_clip` 检查 `AgentConfig.video_model`，非空时经 VideoAdapter 走 `image_to_video`（供应商实现仍留 TODO）
- **音画对齐增强**：BGM 侧链闪避（`sidechaincompress`）压低音乐突出对白、语音 `loudnorm`、BGM `-stream_loop -1` 循环并裁剪到视频长度（修复 `-shortest` 截视频）、收尾淡出
- **单滤镜图一次编码**：所有输入 + xfade 链 + 字幕 + 混音合成一个 filter_complex，一次编码，消除二次有损编码
- **成品质量**：cover-crop 填充（`increase + crop`，去黑边）、`-movflags +faststart`、`-crf/-preset` 质量档位、可选硬件加速（h264_nvenc/h264_qsv）
- **封面/海报帧**：ffmpeg 抽帧生成封面图存 OSS，写入 Episode 供分发使用
- **可靠性**：`ffprobe` 探测时长（替代 `ffmpeg -i` 正则）、`-progress pipe:1` 上报进度与取消、`-err_detect` 成品校验（时长≈各 Shot 之和）
- **Ken Burns 多样性**：按 `style_params` 配置推拉/平移方向与速度，替代固定中心缩放

## Capabilities

### New Capabilities

无（本 change 只修改既有视频合成能力，不引入新 capability）

### Modified Capabilities

- `production/video-composition`: 视频合成 FFmpeg 能力增强——把已声明但未落地的字幕烧录、转场、片头片尾、图生视频落地；并新增音频闪避/响度、BGM 时长处理、cover-crop 填充、封面抽帧、编码质量档位、ffprobe 时长探测、进度/取消、成品校验、Ken Burns 多样性

## Impact

- **代码**: `shortplay/tasks.py`（`compose_video`、`_make_clip`、`_probe_duration`、`run_ffmpeg` 重构）、`shortplay/distribution/subtitles.py`（字幕渲染文件生成/字体解析）、`shortplay/storage.py`（封面帧存储）
- **依赖**: 无新增（ffmpeg-python 已在依赖中，本次或启用其 API，或继续 subprocess CLI——实现时二选一并保持一致性）
- **配置**: `settings.py`（FFmpeg/编码档位/字体路径）、`AgentConfig.style_params` 约定 `transition_style / subtitle_style / kenburns_variety / encode_preset / cover_crop / bgm_ducking` 等键
- **前置**: backend-production-steps（其 video-composition 能力是本 change 的基线）
