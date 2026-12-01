# Tasks

## 1. 配置与约定

- [x] 1.1 settings.py 增加 FFmpeg 字体目录探测（Windows C:\Windows\Fonts / Linux fc-match 回退），暴露 FONT_DIR；验证：`python -c "from django.conf import settings; print(settings.FONT_DIR)"` 返回非空路径
- [x] 1.2 `style_params` 键约定文档化：transition_style / subtitle_style / kenburns_variety / encode_preset / cover_crop / bgm_ducking；缺省行为与现状等价；验证：无 style_params 时合成结果与现状一致（回归）
- [x] 1.3 `run_ffmpeg` 增加 `-progress pipe:1` 进度解析回调与取消钩子；验证：单测 mock 进度行被回调、取消时 proc.terminate 被调用
- [x] 1.4 编码器探测 `_probe_encoder`（h264_nvenc → h264_qsv → libx264），不可用回退；验证：单测返回当前环境可用编码器且含 libx264

## 2. 时长探测

- [x] 2.1 新增 `_probe_duration_ffprobe` 用 `ffprobe -v error -show_entries format=duration -of default=nw=1:nk=1`；验证：对测试 mp4 返回秒数
- [x] 2.2 `_probe_duration` 改为调用 ffprobe 实现，失败时记录日志而非静默返回 0；验证：单测坏文件抛/记警告而非返回 0
- [x] 2.3 移除 `ffmpeg -i` stderr 正则解析；验证：grep 无 `Duration:\s*` 残留

## 3. 单滤镜图构建

- [x] 3.1 新增 `_build_filtergraph(clips, xfades, subtitle, audio)` 生成单一 filter_complex 脚本；验证：单测生成字符串含 xfade 链与 subtitles
- [x] 3.2 每段输入统一 scale/crop/fps/setsar/format=yuv420p 后再进 xfade；验证：单测 filtergraph 各分支含 setsar=1 与 format=yuv420p
- [x] 3.3 `-filter_complex_script` 写临时文件避免命令行过长；验证：单测输出脚本文件而非内联参数
- [x] 3.4 重构 `compose_video`：所有输入一次编码，删除 concat 中间编码；验证：单测 run_ffmpeg 调用次数=1（无逐段编码）

## 4. 转场与片头片尾

- [x] 4.1 xfade 链按 `style_params.transition_style`（fade/slide/wipe/cut，cut 为直接 concat）生成 offset；验证：单测 3 段+fade 产出 2 个 xfade
- [x] 4.2 从 AssetLibrary 拉取 INTRO/OUTRO 拼到首尾；验证：单测有素材时首尾多 2 输入、无素材时跳过
- [x] 4.3 输出加 `-movflags +faststart`；验证：单测参数含 faststart

## 5. 字幕烧录

- [x] 5.1 新增 `_render_subtitle_ass(entries, subtitle_style, fontsdir)` 生成临时 .ass；验证：单测生成文件含 Dialogue 行与样式
- [x] 5.2 字体解析（指定字体缺失回退默认中文字体并 warning）；验证：单测缺字体时回退非空、记录 warning
- [x] 5.3 `subtitles=` 滤镜接入 filtergraph（仅当 zh-CN AUTO SubtitleTrack 存在）；验证：单测有字幕轨时含 subtitles、无轨时不含

## 6. 音频

- [x] 6.1 对白 loudnorm 归一接入音频 graph；验证：单测音频分支含 loudnorm
- [x] 6.2 BGM sidechaincompress 以对白为 sidechain 闪避；验证：单测含 sidechaincompress 且无固定 volume=0.3
- [x] 6.3 BGM `-stream_loop -1` 循环 + atrim 裁剪到视频长度 + 末尾 afade out；验证：单测参数含 stream_loop，无 `-shortest`
- [x] 6.4 移除 `-shortest`（不再截断视频）；验证：单测 BGM 30s/视频 60s 输出仍 60s

## 7. 图像动态化

- [x] 7.1 Ken Burns 按 `kenburns_variety` 轮转方向/速度，替代固定中心缩放；验证：单测不同 Shot 生成不同 zoompan 表达式
- [x] 7.2 图生视频接线：`config.video_model` 非空走 VideoAdapter.image_to_video + 轮询；验证：单测 video_model 设置时走 VIDEO 调用
- [x] 7.3 供应商未实现时降级 Ken Burns 并 warning，合成不失败；验证：单测 NotImplementedError 被捕获、任务仍 SUCCESS

## 8. 封面与存储

- [x] 8.1 cover-crop（increase + crop 居中）替换 letterbox pad；验证：单测 16:9 源输出 1080x1920 无 pad
- [x] 8.2 合成后 ffmpeg 抽帧生成封面并上传 OSS；验证：单测生成 poster 文件并写 Episode.poster_url
- [x] 8.3 编码质量档位（encode_preset/crf、可选 hw_encode）接入输出；验证：单测 crf 与 preset 传入参数

## 9. 成品校验

- [x] 9.1 合成后 `-err_detect` + 时长对比各 Shot 之和（阈值 ±1.5s）；验证：单测时长偏差超阈值抛异常
- [x] 9.2 校验失败标记任务 FAILED，不产出 READY Asset；验证：单测异常路径无 VIDEO Asset 且任务 FAILED

## 10. 验证

- [x] 10.1 新增/更新 test_production.py 视频合成用例覆盖上述分支；验证：`python manage.py test shortplay.test_production`
- [x] 10.2 全量测试通过：`python manage.py test`；验证：0 失败
- [x] 10.3 `openspec validate backend-video-composition-enhancements`；验证：通过
