# Spec Delta

## MODIFIED Requirements

### Requirement: 音画对齐

系统 SHALL 将每个 Shot 的语音片段和 BGM 按时间轴对齐。BGM 作为背景音轨贯穿正片区间，语音片段按 Shot 顺序排列。每个 Shot 的画面时长 SHALL 由其配音的实际时长驱动：画面时长不得短于"与上一片段的转场重叠时长 + 配音实际时长 + 与下一片段的转场重叠时长 + 尾部留白"（配音在入场转场结束时开始），且不得短于该 Shot 的预估时长；配音实际时长 SHALL 通过探测音频文件获得，探测失败时退回配音元数据中的时长并记录警告。系统 SHALL 在合成前默认去除配音首尾静音（style_params.voice_trim_silence=false 时关闭），配音实际时长以去静音后的音频为准；去静音失败或去除后几乎无声时 SHALL 回退原始配音并记录警告。任一 Shot 的配音 SHALL NOT 在其画面开始前播放，且 SHALL NOT 与下一 Shot 的配音重叠。烧录字幕的起止时间 SHALL 与对应配音在成片中的实际起止一致。系统 SHALL 混音：BGM 在语音存在时通过 sidechaincompress 侧链闪避自动压低、无语音时恢复；对白 SHALL 经 loudnorm 响度归一。BGM SHALL 循环（-stream_loop）并裁剪到视频长度；视频时长 SHALL NOT 因 BGM 短于视频而被截断（不得以 -shortest 截断视频）。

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

#### Scenario: 配音首尾静音去除

- **WHEN** Shot 1 的配音文件为 0.6 秒静音 + 1.5 秒语音 + 0.8 秒静音
- **THEN** 合成使用去静音后约 1.5 秒的配音，画面时长按约 1.5 秒配音计算

#### Scenario: 去静音失败回退

- **WHEN** 配音去静音处理失败或处理后时长不足 0.2 秒
- **THEN** 使用原始配音，合成继续，日志记录警告

#### Scenario: BGM 闪避

- **WHEN** Shot 1 有语音、Shot 2 无语音，BGM 贯穿整集
- **THEN** 语音期间 BGM 音量被侧链压低，无语音期间 BGM 恢复，不使用固定 volume

#### Scenario: BGM 短于视频不截断

- **WHEN** BGM 时长 30 秒、视频总时长 60 秒
- **THEN** BGM 循环至 60 秒并裁剪，输出视频仍为 60 秒，不被截断

### Requirement: 视频拼接

系统 SHALL 将所有 Shot 的动态视频片段按顺序拼接为单集完整视频。拼接 SHALL 使用 xfade 滤镜链添加转场效果（AgentConfig.style_params.transition_style 配置：fade / slide / wipe / cut）。系统 SHALL 在视频开头添加片头、结尾添加片尾（从 AssetLibrary 获取 INTRO / OUTRO）。含音轨的片段（图生视频片段、片头、片尾）的原声 SHALL 保留进成片：图生视频片段的原声作为环境声与 BGM 一起随对白闪避；片头片尾的原声 SHALL 原样播放、不被闪避，且 BGM SHALL NOT 覆盖片头片尾区间。系统 SHALL 支持按 Shot 配置音效（Shot.sound_effects，引用素材库 SFX 素材或 URL，含相对镜头起点的偏移与音量）：音效 SHALL 在镜头可见区间内播放、超出部分裁剪，SHALL NOT 被对白闪避；无法加载的音效 SHALL 被跳过并记录警告，合成不得失败。无音轨的片段 SHALL NOT 导致合成失败。所有输入 SHALL 在单一 filter_complex 中一次编码输出，不得逐段编码后再二次编码。输出 SHALL 设置 -movflags +faststart。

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

#### Scenario: 镜头音效

- **WHEN** Shot 2 配置音效"门铃"，偏移 0.5 秒，音量 0.8，Shot 2 在成片 4-8 秒可见
- **THEN** 成片 4.5 秒起播放门铃音效，音效不随对白压低，且不超出 Shot 2 可见区间

#### Scenario: 音效素材缺失

- **WHEN** Shot 2 引用的音效素材不存在或无法下载
- **THEN** 跳过该音效，合成成功，日志记录警告

#### Scenario: 单次编码

- **WHEN** 3 个 Shot 动态片段就绪
- **THEN** 所有片段经单一 filter_complex 一次编码，无中间二次编码

### Requirement: 字幕叠加

系统 SHALL 将字幕叠加到视频上。字幕来源为 SubtitleTrack（zh-CN, AUTO 类型）的对白转写。字幕 SHALL 在合成时烧录进画面（subtitles= 滤镜），位置 / 字体 / 字号 / 颜色由 AgentConfig.style_params.subtitle_style 配置；subtitle_style SHALL 支持描边颜色、阴影、粗体、底框与逐字高亮（卡拉 OK）效果，未配置这些项时字幕样式与此前一致。字幕文本中的花括号 SHALL 按字面显示，不得被解释为样式标签。字体 SHALL 通过系统字体解析，缺失时 SHALL 使用默认字体并记录警告。合成完成后成品视频画面中 SHALL 可见字幕。

#### Scenario: 叠加中文字幕

- **WHEN** Episode 1 的视频合成完成，有 zh-CN SubtitleTrack
- **THEN** FFmpeg 将字幕烧录到视频画面底部

#### Scenario: 字幕烧录进画面

- **WHEN** Episode 1 有 zh-CN AUTO SubtitleTrack
- **THEN** 合成 filtergraph 含 subtitles= 滤镜，字幕渲染于画面底部，成品 mp4 画面可见字幕

#### Scenario: 字体缺失降级

- **WHEN** subtitle_style.font 指定的字体不存在
- **THEN** 使用系统默认中文字体，合成成功，日志记录警告

#### Scenario: 底框与阴影

- **WHEN** subtitle_style 配置 box=true、shadow=2
- **THEN** 字幕以半透明底框样式渲染并带阴影

#### Scenario: 逐字高亮

- **WHEN** subtitle_style 配置 karaoke=true，字幕条目"你好吗"时长 1.5 秒
- **THEN** 三个字依次高亮，每字约 0.5 秒，最后一字在条目结束时高亮完成

#### Scenario: 字幕含花括号

- **WHEN** 字幕文本为"{内心}我不信"
- **THEN** 画面显示花括号与其中文字，不被吞掉

### Requirement: 成品存储

系统 SHALL 将合成后的视频文件上传到 OSS/COS，artifact_url 指向云端路径。产出写入 VIDEO Asset（Episode 级），同时更新 Episode.video_url 和 Episode.duration_seconds。VIDEO Asset 元数据 SHALL 记录合成时间轴：每个片段的角色（片头/正片/片尾）、对应 Shot、在成片中的可见起止时间、情绪标签与对白，供衍生品使用。成片 SHALL 以固定间隔插入关键帧（style_params.gop_seconds，默认 2 秒），以便无重编码切片。

#### Scenario: 视频合成完成

- **WHEN** Episode 1 的视频合成完成
- **THEN** 上传 .mp4 到 OSS，创建 VIDEO Asset status=READY，Episode.video_url 更新，Episode.duration_seconds 记录实际时长

#### Scenario: 记录合成时间轴

- **WHEN** 成片含片头与 2 个正片 Shot
- **THEN** VIDEO Asset 元数据时间轴含 3 项，正片项记录 Shot id 与起止时间，起止时间与成片中该 Shot 的可见区间一致

#### Scenario: 固定关键帧间隔

- **WHEN** gop_seconds=2，成片 10 秒
- **THEN** 成片在 0、2、4、6、8 秒处为关键帧

## ADDED Requirements

### Requirement: 画面调色

系统 SHALL 支持通过 AgentConfig.style_params.color_grade 配置正片画面风格：LUT 调色（.cube 文件，强度 0-1）、亮度 / 对比度 / 饱和度、暗角强度、胶片颗粒强度。调色 SHALL 仅作用于正片片段，SHALL NOT 作用于片头片尾。超出范围的参数 SHALL 被钳制到有效范围。LUT 文件无法加载时系统 SHALL 跳过 LUT 并保留其余调色项，记录警告，合成不得失败。未配置 color_grade 时成片画面 SHALL 与未调色时一致。

#### Scenario: LUT 半强度调色

- **WHEN** color_grade 配置 LUT 文件，intensity=0.5
- **THEN** 正片画面为原画面与 LUT 调色结果各半的混合，片头片尾画面不变

#### Scenario: 暗角与颗粒

- **WHEN** color_grade 配置 vignette=0.5、grain=10
- **THEN** 正片画面四周压暗并带动态颗粒

#### Scenario: LUT 加载失败

- **WHEN** color_grade 的 LUT 文件无法下载，同时配置了 saturation=1.2
- **THEN** 跳过 LUT，饱和度调整照常生效，合成成功，日志记录警告

#### Scenario: 参数越界

- **WHEN** color_grade 配置 saturation=10
- **THEN** 饱和度被钳制到上限 3，合成成功
