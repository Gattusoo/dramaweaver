# production/video-composition Specification

## Purpose
定义生产链路第 6 步——视频合成：将一集的图像（或图生视频片段）、配音、BGM、音效、字幕、片头片尾、调色与水印在单一 filtergraph 中一次编码为单集竖屏母版，并记录媒体元数据与合成时间轴供分发与衍生品使用。

## Requirements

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

### Requirement: 字幕内容时效性

系统 SHALL 确保视频合成烧录的字幕内容与当前分镜对白一致。当分镜重做导致某 Shot 的对白变化时，系统 SHALL 作废该集自动字幕轨（AUTO），使其在合成前重新生成；手动/翻译字幕不受影响。

#### Scenario: 对白变化作废自动字幕

- **WHEN** 某 Shot 的分镜重做使 dialogue 改变
- **THEN** 该集 zh-CN AUTO 字幕轨 status 变为 SUPERSEDED，且合成派发前重新生成

### Requirement: 媒体文件剧归属校验

系统 SHALL 在保存短剧私有生成产物（角色参考图、镜头图、镜头配音、成片母版与衍生品）时以 `play{pk}_` 前缀命名文件；在读取本地 `/media/` 私有产物时系统 SHALL 校验文件归属——文件名带剧前缀且不属于当前短剧时，系统 SHALL NOT 使用该文件，合成/转码/衍生品任务 SHALL 报错而非引用他剧文件。无剧前缀文件（历史数据、共享素材库资源）SHALL 不做剧归属校验，保持向后兼容。

#### Scenario: 同剧前缀文件可用

- **WHEN** 读取带剧前缀且前缀与当前短剧一致的本地媒体文件
- **THEN** 文件可正常使用

#### Scenario: 跨剧前缀文件拒绝

- **WHEN** 读取带剧前缀但前缀属于其他短剧的本地媒体文件
- **THEN** 任务 SHALL 报错（ValueError），不使用该文件

#### Scenario: 无前缀文件向后兼容

- **WHEN** 读取无剧前缀的本地媒体文件（历史数据或共享素材库资源）
- **THEN** 不做剧归属校验，文件可正常使用

### Requirement: 出站下载连接对端校验

系统 SHALL 在建立出站连接后、读取响应体前，校验实际连接对端 IP：非白名单主机（`SAFE_FETCH_ALLOWED_HOSTS` / `STORAGE_OSS_ENDPOINT`）的请求对端为非公网 IP 时 SHALL 中断下载（抛 UnsafeURLError），防止 DNS rebinding 检查-使用时间差读取内网；白名单主机与拿不到对端信息时 SHALL 不做强制。连接前系统 SHALL 继续以 getaddrinfo 校验。

#### Scenario: 内网对端中断

- **WHEN** 连接建立后实际对端 IP 为非公网，且主机不在白名单
- **THEN** 下载中断（UnsafeURLError），不读取响应体

#### Scenario: 白名单主机放行

- **WHEN** 主机在 `SAFE_FETCH_ALLOWED_HOSTS` 或为对象存储端点（内网存储）
- **THEN** 不做公网强制，下载正常

#### Scenario: 公网对端正常下载

- **WHEN** 实际对端 IP 为公网地址
- **THEN** 下载正常，不误伤
