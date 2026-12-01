# Design

## Context

视频合成当前实现在 `shortplay/tasks.py` 的 `compose_video` / `_make_clip` / `_probe_duration` / `run_ffmpeg`（backend-production-steps 已落地）。现状：每个 Shot 用 zoompan 单独编码为中间 mp4，再 `concat` 拼接，最后 `scale/pad` 到 1080x1920 并叠加 `volume=0.3` 的 BGM——两次有损编码、信箱黑边、无字幕、无转场、无片头片尾、`-shortest` 会截断视频、时长用 `ffmpeg -i` 正则解析、无进度/取消/校验。参见 proposal.md - Why 与 specs/production/video-composition/spec.md。

本 change 只改视频合成（Step 6），不触碰前 5 步与发布链路。

## Goals

- 把"逐段编码 + concat + 二次编码"重构为**单一 filter_complex 一次编码**
- 落地字幕烧录、xfade 转场、片头片尾、图生视频接线
- 音频侧链闪避 + 响度归一 + BGM 循环裁剪（修 `-shortest`）
- cover-crop 去黑边、faststart、编码质量档位、封面抽帧
- ffprobe 时长、进度/取消、成品校验

## Non-Goals

- 实现 Kling / Hailuo 的 `image_to_video` 供应商 API（只接线，供应商留 TODO）
- 软字幕（可切换轨道）容器封装——本次只做硬字幕烧录
- 前 5 步流程、发布/分发链路、多语言翻译的改动
- 不新增第三方依赖（沿用 ffmpeg CLI 或已声明的 ffmpeg-python，二选一并保持一致）

## Decisions

### 决策 1：单 filter_complex 一次编码（替代逐段编码 + concat）

所有输入（图片循环片段 / 图生视频片段 / 片头片尾 / 字幕 / BGM）在一个 filtergraph 内排布，用 `xfade` 链连接视频流、`amix`/`sidechaincompress` 混音频流，末尾统一 `libx264` 编码。

- **备选**：保留 concat + 每段 fade in/out —— 改动小但仍是二次编码、转场仅限淡入淡出、无法做 xfade slide/wipe。被否。
- **理由**：一次编码消除画质损失与额外耗时，且 xfade/字幕/混音都必须在单 graph 内完成；复杂度增加但集中、可测。

### 决策 2：字幕烧录用 `subtitles=` 滤镜 + 临时 .ass 文件

把 `SubtitleTrack.subtitle_data` 渲染为临时 ASS 文件（含 `subtitle_style` 的字体/字号/颜色/位置），作为 `subtitles=...:fontsdir=...` 滤镜输入，烧录进画面。

- **备选**：`drawtext` 逐条叠加 —— 需逐条算时间轴、难以做多行/自动换行，被否。
- **理由**：ASS 支持样式与时间轴，`subtitles=` 是 FFmpeg 原生方案；字体缺失时回退默认中文字体并告警。

### 决策 3：音频 graph = 对白 loudnorm + BGM 侧链闪避

对白流 `loudnorm` 归一；BGM 流经 `sidechaincompress`（以对白为 sidechain）自动闪避，无对白时恢复；BGM 用 `-stream_loop -1` 循环、`atrim` 裁剪到视频长度、末尾 `afade out` 收尾。

- **备选**：固定 `volume=0.3`（现状）—— 无动态、对白被音乐盖住或音乐缺失层次，被否。
- **理由**：短剧以对白为主，闪避是行业标配；`-shortest` 会截视频，故改为裁音频。

### 决策 4：cover-crop 填充 + faststart + 编码档位

`scale=1080:1920:force_original_aspect_ratio=increase,crop=1080:1920` 居中裁切去黑边；`-movflags +faststart`；`-crf/-preset` 从 `style_params.encode_preset` 读取（默认 crf 23 / preset medium），`style_params.hw_encode` 时用 `h264_nvenc`（Linux 回退 `h264_qsv`，再回退 libx264）。

### 决策 5：ffprobe + 进度/取消 + 校验

- 时长用 `ffprobe -v error -show_entries format=duration -of default=nw=1:nk=1`
- `run_ffmpeg` 增加 `-progress pipe:1` 回调解析上报进度；Celery 任务 `task.is_cancelled()` / 请求取消信号时 `proc.terminate()`
- 合成后 `-err_detect` 校验 + 时长对比各 Shot 之和（阈值 ±1.5s），失败抛异常标记 FAILED

### 决策 6：Ken Burns 多样性 + 图生视频接线

`_make_clip` 从 `style_params.kenburns_variety` 读取方向集，按 Shot 序号轮转生成不同 zoompan 表达式；`config.video_model` 非空时走 `gateway.call("VIDEO", ...)` 的 `image_to_video`，未实现则捕获降级 zoompan 并 `logger.warning`。

## Risks / Trade-offs

- [单 filtergraph 输入数多、命令行长] → 用 `-filter_complex_script` 写临时文件，避免 Windows 命令行长度限制
- [xfade 要求各段同分辨率/帧率/像素格式] → 每段先统一 `scale/crop/fps/setsar/format=yuv420p` 再进 xfade
- [硬字幕烧录后不可关] → 接受：本 change 只做硬字幕，软字幕列入 Non-Goals
- [字体缺失导致字幕乱码] → 系统字体解析（Windows `C:\Windows\Fonts`、Linux `fc-match`），缺失回退默认并告警
- [硬件加速在不同环境不可用] → 运行时探测编码器（`ffmpeg -encoders`），不可用回退 libx264
- [进度上报增加 I/O] → 低频采样（每 ~1s 一行），失败不影响主流程

## Migration Plan

1. 先在 `style_params` 增加新键约定（transition_style / subtitle_style / kenburns_variety / encode_preset / cover_crop / bgm_ducking），缺省行为与现状等价（保守）
2. 重构 `compose_video` / `_make_clip` / `_probe_duration` / `run_ffmpeg`，新增 `_build_filtergraph` / `_render_subtitle_ass` / `_probe_encoder` 辅助
3. 新增封面抽帧与校验，写回 `Episode.poster_url` / 失败标记
4. 回滚：保留旧 `compose_video` 为 `compose_video_legacy`，按 settings 开关切换，异常时回退

## Open Questions

- 封面抽帧取哪一帧（第 0 帧 vs 时长中位帧）—— 实现时按效果选，不影响 spec
- `style_params.encode_preset` 的档位枚举（fast/medium/slow）与 crf 默认值 —— 实现时定，不影响行为
