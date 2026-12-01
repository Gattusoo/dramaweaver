# Spec Delta

## Purpose

增强 `production/video-composition` 的 FFmpeg 合成能力：落地规范已声明但未实现的字幕烧录、转场、片头片尾、图生视频，并提升音频质量、成品兼容性与渲染可靠性。

## MODIFIED Requirements

### Requirement: 图像动态化

系统 SHALL 对每个 Shot 的静态图片进行动态化处理。默认使用 FFmpeg zoompan 滤镜实现 Ken Burns 效果。Ken Burns 的方向与速度 SHALL 由 AgentConfig.style_params.kenburns_variety 配置（推近 / 拉远 / 横移 / 斜移），不得所有 Shot 使用同一固定中心缩放。当 AgentConfig.video_model 不为 null 时，系统 SHALL 通过 AI Gateway 调用 VideoAdapter.image_to_video 进行图生视频（效果更好但成本更高），提交任务、轮询状态并获取动态视频片段；供应商未实现时 SHALL 降级为 Ken Burns 并记录警告，合成不得失败。

#### Scenario: Ken Burns 动态化

- **WHEN** AgentConfig.video_model 为 null，Shot 1 有静态图片
- **THEN** 使用 FFmpeg zoompan 滤镜生成动态视频片段

#### Scenario: 图生视频

- **WHEN** AgentConfig.video_model 指向可灵 API，Shot 1 有静态图片
- **THEN** 调用 VideoAdapter.image_to_video 提交任务，轮询状态，获取动态视频片段

#### Scenario: Ken Burns 按样式变化

- **WHEN** style_params.kenburns_variety 配置为 ["zoom_in", "pan_left"]，Shot 1 与 Shot 2 均有静态图片
- **THEN** Shot 1 使用推近、Shot 2 使用横移，方向按配置轮转，非全片同一方向

#### Scenario: 图生视频降级

- **WHEN** AgentConfig.video_model 非空但对应 VideoAdapter.image_to_video 未实现
- **THEN** 该 Shot 降级为 Ken Burns，合成成功，日志记录警告

### Requirement: 音画对齐

系统 SHALL 将每个 Shot 的语音片段和 BGM 按时间轴对齐。BGM 作为背景音轨贯穿整集，语音片段按 Shot 顺序排列。系统 SHALL 混音：BGM 在语音存在时通过 sidechaincompress 侧链闪避自动压低、无语音时恢复；对白 SHALL 经 loudnorm 响度归一。BGM SHALL 循环（-stream_loop）并裁剪到视频长度；视频时长 SHALL NOT 因 BGM 短于视频而被截断（不得以 -shortest 截断视频）。

#### Scenario: 音画时间轴对齐

- **WHEN** Shot 1 的语音为 2.1 秒，Shot 2 的语音为 1.5 秒，BGM 为 60 秒
- **THEN** 视频时间轴：Shot 1 画面 + 语音(0-2.1s) -> Shot 2 画面 + 语音(2.1-3.6s)，BGM 从 0 开始贯穿

#### Scenario: BGM 闪避

- **WHEN** Shot 1 有语音、Shot 2 无语音，BGM 贯穿整集
- **THEN** 语音期间 BGM 音量被侧链压低，无语音期间 BGM 恢复，不使用固定 volume

#### Scenario: BGM 短于视频不截断

- **WHEN** BGM 时长 30 秒、视频总时长 60 秒
- **THEN** BGM 循环至 60 秒并裁剪，输出视频仍为 60 秒，不被截断

### Requirement: 视频拼接

系统 SHALL 将所有 Shot 的动态视频片段按顺序拼接为单集完整视频。拼接 SHALL 使用 xfade 滤镜链添加转场效果（AgentConfig.style_params.transition_style 配置：fade / slide / wipe / cut）。系统 SHALL 在视频开头添加片头、结尾添加片尾（从 AssetLibrary 获取 INTRO / OUTRO）。所有输入 SHALL 在单一 filter_complex 中一次编码输出，不得逐段编码后再二次编码。输出 SHALL 设置 -movflags +faststart。

#### Scenario: 拼接单集视频

- **WHEN** Episode 1 有 3 个 Shot 的动态视频片段就绪
- **THEN** FFmpeg 拼接 3 个片段 + 转场 + 片头片尾，输出单集 .mp4（9:16 竖屏）

#### Scenario: xfade 转场

- **WHEN** Episode 1 有 3 个 Shot，transition_style=fade
- **THEN** 输出含 2 处 xfade 淡入淡出转场，无硬切

#### Scenario: 片头片尾拼接

- **WHEN** AssetLibrary 存在 INTRO / OUTRO 素材
- **THEN** 输出以 INTRO 开头、OUTRO 结尾

#### Scenario: 单次编码

- **WHEN** 3 个 Shot 动态片段就绪
- **THEN** 所有片段经单一 filter_complex 一次 libx264 编码，无中间二次编码

### Requirement: 字幕叠加

系统 SHALL 将字幕叠加到视频上。字幕来源为 SubtitleTrack（zh-CN, AUTO 类型）的对白转写。字幕 SHALL 在合成时烧录进画面（subtitles= 滤镜），位置 / 字体 / 字号 / 颜色由 AgentConfig.style_params.subtitle_style 配置；字体 SHALL 通过系统字体解析，缺失时 SHALL 使用默认字体并记录警告。合成完成后成品视频画面中 SHALL 可见字幕。

#### Scenario: 叠加中文字幕

- **WHEN** Episode 1 的视频合成完成，有 zh-CN SubtitleTrack
- **THEN** FFmpeg 将字幕烧录到视频画面底部

#### Scenario: 字幕烧录进画面

- **WHEN** Episode 1 有 zh-CN AUTO SubtitleTrack
- **THEN** 合成 filtergraph 含 subtitles= 滤镜，字幕渲染于画面底部，成品 mp4 画面可见字幕

#### Scenario: 字体缺失降级

- **WHEN** subtitle_style.font 指定的字体不存在
- **THEN** 使用系统默认中文字体，合成成功，日志记录警告

## ADDED Requirements

### Requirement: 成品质量与封面

系统 SHALL 将画面以 cover-crop 方式填充 1080x1920（increase 缩放 + crop 居中裁切，无信箱黑边）。系统 SHALL 使用可配置编码质量档位（AgentConfig.style_params.encode_preset 与 crf，可选硬件加速 h264_nvenc / h264_qsv）。系统 SHALL 在合成后抽取一帧生成封面图并上传 OSS，写入 Episode 供分发使用。

#### Scenario: cover-crop 无黑边

- **WHEN** 源图像为 16:9
- **THEN** 输出 1080x1920 全画面填充，无上下黑边

#### Scenario: 封面抽帧

- **WHEN** 单集视频合成完成
- **THEN** 抽帧生成封面图上传 OSS，Episode 记录 poster_url

### Requirement: 渲染可靠性

系统 SHALL 使用 ffprobe 探测视频时长（不得用 ffmpeg -i stderr 正则解析）。系统 SHALL 支持渲染进度上报与取消（-progress pipe:1，任务取消时终止 ffmpeg 进程并清理临时文件）。系统 SHALL 在合成后校验输出：时长与各 Shot 时长之和的偏差在阈值内且编码无错误（-err_detect），校验失败时 SHALL 标记任务失败，不得静默产出 READY Asset。

#### Scenario: ffprobe 探测时长

- **WHEN** 探测单集视频时长
- **THEN** 使用 ffprobe -show_entries format=duration 返回秒，失败不得静默返回 0

#### Scenario: 进度上报与取消

- **WHEN** 渲染进行中且任务被取消
- **THEN** ffmpeg 进程被终止，临时文件清理，任务标记为 CANCELLED

#### Scenario: 成品校验失败

- **WHEN** 输出时长与各 Shot 时长之和偏差超阈值
- **THEN** 合成标记为 FAILED，不产出 READY Asset

## REMOVED Requirements

无

## RENAMED Requirements

无
