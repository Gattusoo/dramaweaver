# Spec Delta

## Purpose

定义生产链路第 6 步——视频合成，将一集的所有图像、语音、BGM 合成为单集竖屏视频。

## ADDED Requirements

### Requirement: 图像动态化

系统 SHALL 对每个 Shot 的静态图片进行动态化处理。默认使用 FFmpeg zoompan 滤镜实现 Ken Burns 效果（缓慢推/拉/平移）。当 AgentConfig.video_model 不为 null 时，系统 SHALL 通过 AI Gateway 调用 VideoAdapter.image_to_video 进行车生视频（效果更好但成本更高）。

#### Scenario: Ken Burns 动态化

- **WHEN** AgentConfig.video_model 为 null，Shot 1 有静态图片
- **THEN** 使用 FFmpeg zoompan 滤镜生成 3 秒动态视频片段

#### Scenario: 图生视频

- **WHEN** AgentConfig.video_model 指向可灵 API，Shot 1 有静态图片
- **THEN** 调用 VideoAdapter.image_to_video 提交任务，轮询状态，获取动态视频片段

### Requirement: 音画对齐

系统 SHALL 将每个 Shot 的语音片段和 BGM 按时间轴对齐。BGM 作为背景音轨贯穿整集，语音片段按 Shot 顺序排列。系统 SHALL 混音（BGM 音量降低，语音为主）。

#### Scenario: 音画时间轴对齐

- **WHEN** Shot 1 的语音为 2.1 秒，Shot 2 的语音为 1.5 秒，BGM 为 60 秒
- **THEN** 视频时间轴：Shot 1 画面 + 语音(0-2.1s) -> Shot 2 画面 + 语音(2.1-3.6s)，BGM 从 0 开始贯穿，音量降低为背景

### Requirement: 视频拼接

系统 SHALL 将所有 Shot 的动态视频片段按顺序拼接为单集完整视频。拼接时 SHALL 添加转场效果（AgentConfig.style_params.transition_style 配置：fade / cut / slide）。系统 SHALL 在视频开头添加片头、结尾添加片尾（从 AssetLibrary 获取 INTRO / OUTRO）。

#### Scenario: 拼接单集视频

- **WHEN** Episode 1 有 3 个 Shot 的动态视频片段就绪
- **THEN** FFmpeg 拼接 3 个片段 + 转场 + 片头片尾，输出单集 .mp4（9:16 竖屏）

### Requirement: 字幕叠加

系统 SHALL 将字幕叠加到视频上。字幕来源为 SubtitleTrack（zh-CN, AUTO 类型）的对白转写。字幕样式由 AgentConfig.style_params.subtitle_style 配置（字体/大小/颜色/位置）。

#### Scenario: 叠加中文字幕

- **WHEN** Episode 1 的视频合成完成，有 zh-CN SubtitleTrack
- **THEN** FFmpeg 将字幕烧录到视频画面底部

### Requirement: 成品存储

系统 SHALL 将合成后的视频文件上传到 OSS/COS，artifact_url 指向云端路径。产出写入 VIDEO Asset（Episode 级），同时更新 Episode.video_url 和 Episode.duration_seconds。

#### Scenario: 视频合成完成

- **WHEN** Episode 1 的视频合成完成
- **THEN** 上传 .mp4 到 OSS，创建 VIDEO Asset status=READY，Episode.video_url 更新，Episode.duration_seconds 记录实际时长
