# Spec Delta

## MODIFIED Requirements

### Requirement: 音画对齐

系统 SHALL 将每个 Shot 的语音片段和 BGM 按时间轴对齐。BGM 作为背景音轨贯穿正片区间，语音片段按 Shot 顺序排列。每个 Shot 的画面时长 SHALL 由其配音的实际时长驱动：画面时长不得短于"与上一片段的转场重叠时长 + 配音实际时长 + 与下一片段的转场重叠时长 + 尾部留白"（配音在入场转场结束时开始），且不得短于该 Shot 的预估时长；配音实际时长 SHALL 通过探测音频文件获得，探测失败时退回配音元数据中的时长并记录警告。任一 Shot 的配音 SHALL NOT 在其画面开始前播放，且 SHALL NOT 与下一 Shot 的配音重叠。烧录字幕的起止时间 SHALL 与对应配音在成片中的实际起止一致。系统 SHALL 混音：BGM 在语音存在时通过 sidechaincompress 侧链闪避自动压低、无语音时恢复；对白 SHALL 经 loudnorm 响度归一。BGM SHALL 循环（-stream_loop）并裁剪到视频长度；视频时长 SHALL NOT 因 BGM 短于视频而被截断（不得以 -shortest 截断视频）。

#### Scenario: 音画时间轴对齐

- **WHEN** Shot 1 的语音为 2.1 秒，Shot 2 的语音为 1.5 秒，BGM 为 60 秒
- **THEN** 视频时间轴：Shot 1 画面 + 语音(0-2.1s) -> Shot 2 画面 + 语音(2.1-3.6s)，BGM 从 0 开始贯穿

#### Scenario: 配音长于预估时长

- **WHEN** Shot 1 预估时长 3 秒、实际配音 5.2 秒，转场为 fade 0.5 秒，尾部留白 0.3 秒
- **THEN** Shot 1 画面时长不少于 6.0 秒，Shot 1 配音完整播放且不与 Shot 2 配音重叠，Shot 1 字幕在 5.2 秒配音结束时结束

#### Scenario: 图生视频片段短于配音

- **WHEN** Shot 1 为图生视频片段 3 秒，实际配音 4.5 秒
- **THEN** 片段以末帧静止补齐至所需时长，配音完整播放

#### Scenario: 配音时长探测失败

- **WHEN** Shot 1 的音频文件无法被探测
- **THEN** 使用配音元数据中的时长计算画面时长，合成继续，日志记录警告

#### Scenario: BGM 闪避

- **WHEN** Shot 1 有语音、Shot 2 无语音，BGM 贯穿整集
- **THEN** 语音期间 BGM 音量被侧链压低，无语音期间 BGM 恢复，不使用固定 volume

#### Scenario: BGM 短于视频不截断

- **WHEN** BGM 时长 30 秒、视频总时长 60 秒
- **THEN** BGM 循环至 60 秒并裁剪，输出视频仍为 60 秒，不被截断

### Requirement: 视频拼接

系统 SHALL 将所有 Shot 的动态视频片段按顺序拼接为单集完整视频。拼接 SHALL 使用 xfade 滤镜链添加转场效果（AgentConfig.style_params.transition_style 配置：fade / slide / wipe / cut）。系统 SHALL 在视频开头添加片头、结尾添加片尾（从 AssetLibrary 获取 INTRO / OUTRO）。含音轨的片段（图生视频片段、片头、片尾）的原声 SHALL 保留进成片：图生视频片段的原声作为环境声与 BGM 一起随对白闪避；片头片尾的原声 SHALL 原样播放、不被闪避，且 BGM SHALL NOT 覆盖片头片尾区间。无音轨的片段 SHALL NOT 导致合成失败。所有输入 SHALL 在单一 filter_complex 中一次编码输出，不得逐段编码后再二次编码。输出 SHALL 设置 -movflags +faststart。

#### Scenario: 拼接单集视频

- **WHEN** Episode 1 有 3 个 Shot 的动态视频片段就绪
- **THEN** FFmpeg 拼接 3 个片段 + 转场 + 片头片尾，输出单集 .mp4（9:16 竖屏）

#### Scenario: xfade 转场

- **WHEN** Episode 1 有 3 个 Shot，transition_style=fade
- **THEN** 输出含 2 处 xfade 淡入淡出转场，无硬切

#### Scenario: 片头片尾拼接

- **WHEN** AssetLibrary 存在 INTRO / OUTRO 素材
- **THEN** 输出以 INTRO 开头、OUTRO 结尾

#### Scenario: 片头原声保留且不被 BGM 覆盖

- **WHEN** INTRO 素材含 3 秒片头音乐，本集配置了 BGM
- **THEN** 成片 0-3 秒播放片头原声，BGM 从正片第一个 Shot 开始

#### Scenario: 图生视频环境声随对白闪避

- **WHEN** Shot 1 为含环境声的图生视频片段且有配音
- **THEN** 环境声保留进成片，配音期间环境声与 BGM 一同被压低

#### Scenario: 单次编码

- **WHEN** 3 个 Shot 动态片段就绪
- **THEN** 所有片段经单一 filter_complex 一次编码，无中间二次编码

### Requirement: 成品质量与封面

系统 SHALL 将画面以 cover-crop 方式填充 1080x1920（increase 缩放 + crop 居中裁切，无信箱黑边）。系统 SHALL 使用可配置编码质量档位（AgentConfig.style_params.encode_preset 与 crf，可选硬件加速 h264_nvenc / h264_qsv）；同一质量档位 SHALL 按所选编码器映射为该编码器实际生效的质量参数，不得向硬件编码器传递其不支持的质量参数。硬件编码运行失败时系统 SHALL 自动以软件编码器重试一次，重试成功则合成成功并记录警告。系统 SHALL 在合成后从首个正片 Shot 片段内部（避开片头与转场区间）抽取一帧生成封面图并上传 OSS，写入 Episode 供分发使用。系统 SHALL 在合成后记录成片的媒体元数据（分辨率、帧率、时长、码率、文件大小、视频与音频编码），供渠道格式适配使用。

#### Scenario: cover-crop 无黑边

- **WHEN** 源图像为 16:9
- **THEN** 输出 1080x1920 全画面填充，无上下黑边

#### Scenario: 封面抽帧

- **WHEN** 单集视频合成完成
- **THEN** 抽帧生成封面图上传 OSS，Episode 记录 poster_url

#### Scenario: 封面避开片头

- **WHEN** 成片含 3 秒片头，首个正片 Shot 位于 3-8 秒
- **THEN** 封面帧取自 3-8 秒区间内部，不取片头画面或转场帧

#### Scenario: 硬件编码质量参数

- **WHEN** style_params.hw_encode=true 且 h264_nvenc 可用，crf=23
- **THEN** 编码参数使用 nvenc 的恒定质量参数表达该档位，不传递 -crf

#### Scenario: 硬件编码失败回退

- **WHEN** 选用 h264_nvenc 但编码运行失败
- **THEN** 以 libx264 重试一次，合成成功，日志记录警告

#### Scenario: 记录媒体元数据

- **WHEN** 单集视频合成完成
- **THEN** VIDEO Asset 元数据包含分辨率、帧率、时长、码率、文件大小与编码信息

## ADDED Requirements

### Requirement: 水印

系统 SHALL 支持通过 AgentConfig.style_params.watermark 配置品牌水印，类型为图片或文字，可配置位置（四角）、边距、透明度与相对画面宽度的缩放比例（图片）或字号（文字）。水印 SHALL 仅覆盖正片区间，SHALL NOT 出现在片头片尾上，且 SHALL 叠加在字幕之上、不遮挡底部字幕区域。未配置水印时成片 SHALL 与无水印时一致。水印素材无法加载时系统 SHALL 跳过水印并记录警告，合成不得失败。

#### Scenario: 图片水印

- **WHEN** style_params.watermark 配置图片水印，位置右上角，透明度 0.6，缩放 0.15
- **THEN** 成片正片区间右上角叠加宽度约为画面 15% 的半透明水印

#### Scenario: 水印不覆盖片头片尾

- **WHEN** 成片含片头与片尾且配置了水印
- **THEN** 片头片尾区间无水印，正片区间有水印

#### Scenario: 文字水印

- **WHEN** style_params.watermark 配置文字水印 "XX 出品"，位置左上角
- **THEN** 成片正片区间左上角显示该文字

#### Scenario: 水印素材缺失

- **WHEN** 图片水印地址无法下载
- **THEN** 合成成功且无水印，日志记录警告
