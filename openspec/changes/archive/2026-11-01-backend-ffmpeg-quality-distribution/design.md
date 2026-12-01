# Design

## Context

合成入口为 `tasks.compose_video`，所有画面/音频/字幕在 `_build_filtergraph` 生成的单一 filter_complex 中一次编码（见 archive `backend-video-composition-enhancements`）。当前约束：

- 片段时长取 `Shot.duration_estimate or 3`；配音在 `starts[seg]` 处 `adelay` 放入，与画面时长无关联
- 片段只映射 `[i:v]`；视频类片段（图生视频、片头片尾）音轨被丢弃
- `_pick_video_encoder` 选出 nvenc/qsv 后仍统一传 `-crf/-preset`
- 封面 `-ss 0`
- 发布侧 `validate_format` 仅比较 `episode.duration_seconds` 与 `max_duration`
- 测试环境有 ffmpeg 9.0.2（gyan essentials build，含 libx264、loudnorm、xfade、subtitles、drawtext）

## Goals / Non-Goals

**Goals:**
- 时间轴计算保持纯函数（输入时长列表 → 偏移/起点），便于单测
- 渠道转码作为独立 Celery 任务，与母版合成解耦，失败不影响母版

**Non-Goals:**
- 不按渠道生成不同水印/字幕版本（渠道版本由母版转码，内容一致）
- 不做按镜头的环境声/对白分别响度控制，环境声与 BGM 共用一个"背景床"
- 不引入 ffmpeg-python，继续 subprocess

## Decisions

### D1 片段时长由配音驱动

每个正片 Shot 片段：

```
required = td_prev + voice + td_next + tail
duration = max(estimate_or_3, required)
```

`voice` 为 ffprobe 探测的配音文件时长（失败退回 `Asset.metadata.duration_seconds`，再退回 0）；`td_prev`/`td_next` 为该片段与前/后片段的 xfade 重叠（首段 td_prev=0、末段 td_next=0，cut 转场均为 0）；`tail` 为 `style_params.shot_tail_padding`，默认 0.3s。

`_xfade_timeline` 中片段 i 的本地 0 点对应全局 `starts[i] - td_prev`（入场转场开始），`starts[i]` 为入场转场结束；出场转场开始于本地 `duration_i - td_next`，即全局 `starts[i] - td_prev + duration_i - td_next`。配音放在 `starts[i]`，故只要 `duration_i ≥ td_prev + voice + td_next` 就不会与出场转场及下一配音重叠；`tail` 给出呼吸留白。

备选：把配音整体拉伸/变速匹配画面——会改变音色与节奏，否决。

### D2 视频类片段时长归一

视频类片段（图生视频、片头片尾）的真实时长一律用 ffprobe 探测，不信任供应商返回值。片段滤镜追加 `tpad=stop_mode=clone:stop_duration=X,trim=duration=D,setpts=PTS-STARTPTS`，使输出时长严格等于计划时长 D：短于 D 时冻结末帧补齐，长于 D 时（仅图生视频，片头片尾 D=探测值）裁到 D。保证 xfade offset 与实际帧数一致。

### D3 字幕按实际配音重算

`_align_subtitles` 在一一对应路径中，条目时长改为该 Shot 的实际配音时长（无配音时退回原条目时长，下限 0.5s），起点仍为 `starts[seg]`。不匹配兜底路径保持现状。SubtitleTrack 数据本身不改写（导出 SRT/VTT 仍用轨道数据）。

### D4 混音拓扑

```
voice_i ──adelay──┐
                  amix(normalize=0) → loudnorm → [voice] ─┬───────────────┐
clip_amb_k ─atrim/apad/adelay─┐                          │sidechain       │
bgm ─aloop/atrim(body)/afade/adelay(body_start)─┐        ▼                │
                              amix → [bed] → sidechaincompress → [bed_d]  │
intro/outro ─atrim/apad/adelay─→ amix → [free]                            │
                       [voice] + [bed_d] + [free] → amix(normalize=0) → alimiter → apad(total) → [aout]
```

- 环境声（图生视频片段原声）与 BGM 进入 bed，被对白闪避；片头片尾原声进入 free，不闪避
- BGM 仅覆盖正片区间 `[body_start, body_end]`：`body_start` 为首个正片片段起点，`body_end` 为末个正片片段结束（有片尾时为片尾起点 + 转场重叠），在 `body_end - 1s` 淡出
- 末端 `alimiter=limit=0.95` 防止 `normalize=0` 叠加后削波
- 片段是否有音轨用 ffprobe `-show_streams -select_streams a` 判断；无音轨的视频片段不产生音频分支
- 无任何音频分支时不输出音轨（与现状一致）

备选：全部进 bed 统一闪避——片头音乐会被首句对白压低，否决。

### D5 编码参数映射与硬编回退

`_encoder_args(vcodec, crf, preset)` 返回编码器专属参数：

| 编码器 | 质量 | 预设 |
|---|---|---|
| libx264 | `-crf {crf}` | `-preset {preset}` |
| h264_nvenc | `-rc vbr -cq {crf} -b:v 0` | ultrafast/superfast/veryfast→p1/p2/p3，faster/fast→p4，medium→p5，slow→p6，slower/veryslow→p7 |
| h264_qsv | `-global_quality {crf}` | ultrafast/superfast→veryfast，其余同名（qsv 支持 veryfast…veryslow） |

`compose_video` 首次以选定编码器运行；若编码器非 libx264 且 `run_ffmpeg` 抛 `CalledProcessError`，记录警告后用 libx264 参数重跑一次。`RenderCancelled` 与超时不回退。

### D6 封面时间点

`poster_ts = starts[first_body] + min(1.0, dur_first_body / 2)`；无正片片段时退回 0。避开片头与首段入场转场。

### D7 水印

`style_params.watermark`：

```json
{"type": "image", "url": "...", "position": "top_right", "margin": 40,
 "opacity": 0.6, "scale": 0.15}
{"type": "text", "text": "XX 出品", "position": "top_left", "margin": 40,
 "opacity": 0.6, "font_size": 36, "color": "#FFFFFF"}
```

- 图片：作为额外输入 `-loop 1 -i wm.png`，`scale=W*scale:-1,format=rgba,colorchannelmixer=aa=opacity`，`overlay=x:y:enable='between(t,body_start,body_end)'`
- 文字：文本写入临时文件，`drawtext=textfile=...:fontfile=...:alpha=opacity:enable=...`，避免转义问题；字体复用字幕字体解析
- 水印在 subtitles 之后叠加；底部位置时 y 再上移 `margin_v + font_size`，避开字幕区
- 下载/解析失败跳过并 warning

### D8 母版媒体元数据

新增 `_probe_media(path)`（ffprobe JSON：streams + format），返回 `{width, height, fps, duration, bit_rate_kbps, size_bytes, vcodec, acodec, has_audio}`。母版合成后写入 `VIDEO Asset.metadata["media"]`。视频类片段的时长与音轨判断同样复用该函数。

### D9 渠道版本数据与派发

`Publication.rendition`（JSONField，default=dict）：

```json
{"status": "pending|processing|ready|not_needed|failed",
 "url": "...", "media": {...}, "error": "...", "requirements_hash": "..."}
```

选 JSON 字段而非新 Asset：渠道版本不参与资产依赖/失效链，也不能触发 `_after_video_ready`（VIDEO READY 会改写 Episode.video_url）。`TaskType` 新增 `RENDITION`。

`distribution/rendition.py`：
- `evaluate(publication)`：纯判定（读 `video_asset.metadata.media` 与 `format_requirements`），返回 `not_needed | needed | failed(reason)`
- `ensure_rendition(publication, force=False)`：写入状态并在 needed 时 `dispatch_task(RENDITION)`；processing 中拒绝
- 调用点：`PublicationViewSet.create`、`PlayViewSet.publish`、`tasks.trigger_publish`、`POST /publications/{id}/rendition/`
- `advance_status(→UPLOADING)` 前若 `rendition` 为空先同步 `ensure_rendition`；状态非 ready/not_needed 抛 ValueError（视图层转 400）

`DistributionChannelSerializer.validate_format_requirements` 校验键格式。

### D10 渠道转码任务

`tasks.render_channel_version`：下载母版 → `_probe_media` → 计算目标 → 一次转码 → 校验 → 上传。

- 目标尺寸：有 `resolution` 用之；仅有 `aspect_ratio` 时保持母版长边推导；均无则保持母版
- 同宽高比：`scale=W:H:flags=lanczos,setsar=1`
- 异宽高比：`split[a][b];[a]scale=cover,crop,boxblur=20:2[bg];[b]scale=contain[fg];[bg][fg]overlay=center`
- 码率：`cap = min(max_bitrate_kbps, (max_size_mb*8192*0.92/duration) - 128)`；`cap < 500` 判失败；有 cap 时 `-crf 23 -maxrate cap -bufsize 2*cap`
- 响度：两遍 loudnorm（第一遍 `print_format=json` 测量，第二遍带 `measured_*` 与 `linear=true`）；无音轨跳过
- 校验：分辨率精确相等、fps 偏差 ≤0.5、大小 ≤ 上限、时长偏差 ≤1s、响度偏差 ≤1 LU（`ebur128` 复测）

## Risks / Trade-offs

- [配音驱动后整集变长] → 时长校验基准同步改为计划总时长 `total`，不改阈值；渠道 max_duration 超限在适配判定时显式失败
- [硬编回退使渲染时间翻倍] → 仅在运行失败时触发一次，并记录警告便于排查驱动问题
- [两遍 loudnorm 增加转码耗时] → 仅渠道指定 `loudness_lufs` 时执行
- [MemoryStore/本地 broker 下转码任务同步执行阻塞请求] → 视图只派发不等待；本地 eager 模式下由开发者自行接受
- [模糊填充对超宽目标画面主体过小] → 属渠道选择问题，记录在渠道格式要求说明中

## Migration Plan

1. 迁移：`Publication.rendition` 新增（default=dict）、`TaskType` choices 增加 `RENDITION`（仅 choices，无表结构变更）
2. 存量 Publication rendition 为空，首次推进上传时按 D9 同步判定，无需数据回填
3. 存量 VIDEO Asset 无 `metadata.media`，判定为"需要转码"（若渠道有限制），转码任务会重新探测
4. 回滚：反向迁移删除字段；合成侧改动无数据依赖，可直接回退代码
