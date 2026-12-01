# Design

## Context

母版合成入口 `tasks.compose_video` 在单一 filter_complex 中一次编码（见 archive `2026-11-01-backend-ffmpeg-quality-distribution`）。当前约束：

- 画布尺寸为模块常量 `W/H/FPS/_COVER`，被 Ken Burns、cover-crop、ASS PlayRes、水印缩放直接引用；测试通过 patch 这些常量把画面缩到 180x320
- VIDEO Asset 变为 READY 会经 post_save 信号触发 `_after_video_ready`（剧集置 COMPLETED、汇总短剧状态）；任何"非母版"成片都不能用 VIDEO 类型
- 配音时长由 ffprobe 探测原始文件，TTS 首尾静音计入画面时长
- 合成不记录片段与镜头的对应关系，事后无法定位"某个镜头在成片哪一段"
- libx264 默认关键帧间隔由场景切换决定，HLS 无重编码切片时分片长度不可控

## Goals / Non-Goals

**Goals:**
- 新增逻辑中可计算部分（挑选、滤镜字符串、参数）保持纯函数，放在 `media.py`
- 衍生品与预览均为独立 Celery 任务，失败不影响母版与流水线状态
- 所有新增 ffmpeg 路径都有真实 ffmpeg 小尺寸冒烟测试

**Non-Goals:**
- 不做画面内容理解（预告挑选只用分镜情绪标签、对白与标点启发式）
- HLS 不做多码率阶梯与加密
- 不改变母版默认观感：`color_grade`、`sound_effects`、字幕新样式均为可选，未配置时滤镜图与现状等价（去静音默认开启，属行为修正）

## Decisions

### D1 画布参数化

新增 `_canvas(preview=False)` 返回 `{"w", "h", "fps", "scale"}`，运行时读取模块常量 `W/H/FPS`（保持测试 patch 有效）；预览时按 `style_params.preview_scale`（默认 1/3）缩小并取偶数。`_kenburns_zoompan`、cover-crop、`_fit_duration_filter`、`_make_segment`、`_video_input_segment`、水印尺寸/边距/字号增加 `canvas` 参数，缺省等于全尺寸画布。`_COVER` 常量保留并仅在全尺寸时使用（兼容既有 patch）。ASS 的 `PlayResX/Y` 固定为全尺寸，libass 自动按输出尺寸缩放字幕，预览与母版字幕版式一致。

### D2 配音去静音

合成前对每段配音执行：

```
silenceremove=start_periods=1:start_threshold=-50dB:start_silence=0.05,
areverse,silenceremove=start_periods=1:start_threshold=-50dB:start_silence=0.05,areverse
```

输出 48kHz wav 临时文件，再以 ffprobe 探测时长驱动 D1（上一 change）的片段时长。去静音失败、产物无法探测或剩余时长 < 0.2s 时回退原文件并记录警告。`style_params.voice_trim_silence=false` 关闭。双 areverse 是 ffmpeg 去尾部静音的标准做法（`stop_periods` 对尾部判定不稳定）。

### D3 音效总线

`Shot.sound_effects`：`[{"library_id"| "url", "offset": 秒, "volume": 0-2, "duration": 可选秒}]`。纯函数 `media.normalize_sound_effects` 规范化（非法条目丢弃）。每条音效放在 `starts[seg] + offset`，裁剪到该镜头可见区间末尾（出场转场开始）与 `duration` 的较小值。音效经 `aresample,volume,atrim,adelay` 后汇入 `sfx` 总线，与 free 总线一样不经 sidechaincompress（音效是叙事信号，不应被对白压低），最终进 alimiter。素材加载失败跳过该条并警告。

### D4 调色

`style_params.color_grade`：`{"lut": url, "intensity": 0-1, "brightness", "contrast", "saturation", "vignette": 0-1, "grain": 0-100}`，`media.parse_color_grade` 规范化并钳制范围。仅作用于正片片段（片头片尾为品牌素材，不调色），追加在片段滤镜之后、xfade 之前：

```
eq=brightness=..:contrast=..:saturation=..,
split[a][b];[b]lut3d=file=..[l];[a][l]blend=all_expr='A*(1-I)+B*I',     # intensity<1 时
vignette=angle=PI/5*v, noise=alls=g:allf=t
```

intensity=1 时直接 `lut3d`，不 split。LUT 下载失败只跳过 LUT，其余调色照常。`lut3d`/`blend` 后补 `format=yuv420p`，保证 xfade 两侧像素格式一致。

### D5 字幕样式

`subtitle_style` 新增 `outline_color`、`shadow`、`bold`、`box`（BorderStyle=3 底框，底框色取 `box_color`）、`karaoke`、`highlight_color`。逐字高亮用 ASS `\k`：每字时长 = 条目时长平均分配（厘秒，余数补到末字），未唱部分用 SecondaryColour、已唱部分用 PrimaryColour（highlight_color）。文本中的 `{` `}` 转为全角，避免被 libass 当作覆盖标签（同时修复现有路径）。ASS 生成逻辑移入 `media.render_ass`（纯函数）。

### D6 时间轴元数据与关键帧

母版 `metadata.timeline`：`[{"index", "role", "shot_id", "start", "end", "emotion", "dialogue"}]`，`start` 为片段可见起点 `starts[i]`，`end` 为出场转场开始（末段为总时长）。编码追加 `-force_key_frames expr:gte(t,n_forced*G)`，`G = style_params.gop_seconds`（默认 2），对 libx264/nvenc/qsv 均生效，使 HLS 以 `-c copy` 切片时分片边界可控。

### D7 预告片挑选

纯函数 `media.select_trailer_clips(timeline, target=(15, 30), max_clip=6.0)`：

- 评分：情绪标签命中强情绪词（愤怒/震惊/反转/哭/吼/打/吻/怒/惊…）+3；有对白 +1；对白含 `！` `？` +1
- 片段长度取 `min(end-start, max_clip)`，从片段可见起点截取
- 按分数降序（同分按时间先后）贪心累加至 ≥ target_min 且不超过 target_max；正片总长 < target_min 时取全部正片
- 选中片段按时间先后排序，首段改为最高分片段作为钩子（短剧投放惯例：开头 3 秒抓眼球）

渲染：每个片段一个 `-ss/-t` 输入（输入侧快速 seek），`setpts/fps/format` 归一后 `concat`，片段间不做转场（硬切节奏），音频每段 30ms 淡入淡出防爆音，末段 0.5s 淡出到黑；母版无音轨时 `concat a=0`。一次 libx264 编码。

### D8 封面候选与 GIF

封面候选：从正片片段中按 D7 评分取前 K（默认 4）个不同镜头，按时间排序；每个候选在片段可见区间内以 `thumbnail=n` 选代表帧（n = min(帧数, 90)）。候选列表写入母版 `metadata.derivatives.posters`；`POST /api/episodes/{id}/poster/` 只接受候选列表中的 URL，写入 Episode.poster_url 与母版 `poster_url`。

GIF：取预告片（无预告则母版正片首段）前 `gif_seconds`（默认 3）秒，`fps=10,scale=320:-2:flags=lanczos,split[a][b];[a]palettegen=stats_mode=diff[p];[b][p]paletteuse=dither=bayer`。

### D9 HLS

`ffmpeg -i master -c copy -f hls -hls_time 4 -hls_playlist_type vod -hls_segment_filename seg_%03d.ts index.m3u8`。所有文件上传到 `hls/ep{n}_v{asset_id}/`，m3u8 内为相对文件名，同目录即可解析。URL 写入母版 `metadata.derivatives.hls_url`。

### D10 衍生品任务与产出物

- `TaskType.DERIVATIVES` → `shortplay.tasks.generate_derivatives`，`input_summary={"video_asset_id", "kinds"}`；kinds ⊆ {trailer, gif, posters, hls}，默认取 `style_params.derivatives` 或全部
- 预告片写入新 `AssetType.TRAILER`（Episode 级，独立版本链），与母版建立 `AssetDependency(relation_type=VIDEO_TO_DERIVATIVE)`，母版被 SUPERSEDED 时级联
- 其余衍生品写入母版 `metadata.derivatives`，使用 `select_for_update` + `QuerySet.update` 合并写入：不触发 post_save（避免重复执行 `_after_video_ready`），不覆盖并发写入的其他键
- 任务开始与写回前检查母版仍为 READY，否则放弃（母版已被重做）
- 各 kind 独立 try/except，结果记录 `{kind: url | error}`；全部失败才标记任务 FAILED
- `POST /api/episodes/{id}/derivatives/`（写权限）派发；同一母版已有 PENDING/RUNNING 任务时返回 400

### D11 预览渲染

`compose_video` 主体抽为 `_compose(record, preview=False)`；`render_preview` 任务（`TaskType.PREVIEW_RENDER`）调用 `preview=True`：画布按 D1 缩小、libx264 `-preset ultrafast -crf 30`（不用硬编、不回退）、不写 timeline、不生成衍生品，产出 `AssetType.PREVIEW`（存 `previews/`），不更新 Episode 字段。`handle_asset_ready` 不处理 PREVIEW，流水线状态不变。`POST /api/episodes/{id}/preview/`（写权限）派发，同集已有进行中预览返回 400。

### D12 入库校验

`_validate_media_bytes(data, kind)`：写临时文件 → `_probe_media` → 音频要求有音轨且时长 > 0，图像要求有视频流且宽高 > 0。`generate_tts` 产出 `audio_bytes` 时校验失败抛错（任务 FAILED），成功则 `metadata.duration_seconds` 取探测值并写 `metadata.media`；`_save_image_result` 仅在保存字节时校验。只返回 URL 的供应商不下载校验（避免生成链路引入网络下载），记录 `metadata.media_validated=false`。

## Risks / Trade-offs

- [去静音默认开启改变既有镜头时长] → 仅去除 -50dB 以下的首尾静音并保留 50ms，可通过 `voice_trim_silence=false` 关闭
- [逐字高亮按平均分配，与真实发音不同步] → 已知近似；TTS 返回字级时间戳后可替换为精确时间（非本次范围）
- [HLS 依赖母版关键帧间隔] → 旧母版无固定 GOP 时切片仍可用，只是分片长短不均
- [预览与母版共用合成代码，参数化引入回归风险] → 全尺寸路径滤镜字符串由既有测试断言保护，新增预览尺寸断言
- [衍生品写母版 metadata 与其他写入竞争] → 行锁 + 键级合并

## Migration Plan

一次迁移：`Shot.sound_effects`（default=list）、`AssetType`/`TaskType`/`RelationType` choices 扩展。旧母版无 `timeline` 时预告片任务失败并提示重新合成，封面候选与 HLS 不依赖 timeline（候选退化为均匀取帧）。
