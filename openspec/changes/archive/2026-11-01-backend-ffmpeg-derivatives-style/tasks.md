# Tasks

## 1. 数据模型

- [x] 1.1 `AssetType` 新增 PREVIEW / TRAILER / SFX，`TaskType` 新增 PREVIEW_RENDER / DERIVATIVES，`RelationType` 新增 VIDEO_TO_DERIVATIVE，`Shot.sound_effects` JSONField(default=list)，生成迁移；验证：`makemigrations --check` 无待生成迁移、迁移成功
- [x] 1.2 dispatcher TASK_NAME_MAP 增加两个任务映射；确认 `handle_asset_ready` 不处理 PREVIEW/TRAILER；验证：单测 PREVIEW Asset READY 后剧集状态不变、未派发任务

## 2. 画布参数化（D1）

- [x] 2.1 新增 `_canvas(style, preview)`，`_kenburns_zoompan` / cover-crop / `_fit_duration_filter` / `_make_segment` / `_video_input_segment` / `_library_segment` 接收 canvas；验证：既有 filtergraph 与真实 ffmpeg 测试全部通过
- [x] 2.2 水印尺寸、边距、字号按 canvas 比例缩放；验证：单测预览画布下图片水印 scale 宽度为全尺寸的 1/3

## 3. 配音去静音（D2）

- [x] 3.1 `_trim_voice(tmp, path)`：silenceremove 双向去静音输出 wav，失败/过短回退原文件并警告；`voice_trim_silence=false` 关闭；验证：单测 mock run_ffmpeg 失败时返回原路径
- [x] 3.2 compose 使用去静音后的配音计算时长与混音；验证：真实 ffmpeg 测试 0.6s 静音 + 1.5s 正弦 + 0.8s 静音 → 探测时长 1.4-1.7s

## 4. 音效总线（D3）

- [x] 4.1 纯函数 `media.normalize_sound_effects(raw)`；验证：单测非法条目丢弃、volume 钳制 0-2、offset 负值归 0
- [x] 4.2 解析音效素材（library_id → AssetLibrary SFX / url）并下载，失败跳过警告；验证：单测缺失 library_id 时跳过且合成成功
- [x] 4.3 `_build_filtergraph` 增加 sfx 总线：adelay = starts + offset，atrim 至镜头可见区间末尾，不经 sidechaincompress，进 alimiter；验证：单测 filtergraph 含 `adelay=4500` 且 sfx 标签不出现在 sidechaincompress 输入中
- [x] 4.4 真实 ffmpeg 冒烟：带音效的 compose 成片含音轨可解码；验证：测试通过

## 5. 调色（D4）

- [x] 5.1 纯函数 `media.parse_color_grade` 与 `media.color_grade_filter(spec, lut_path, label_in, label_out)`；验证：单测 intensity=1 无 split、0.5 含 blend 表达式、越界钳制、未配置返回 None
- [x] 5.2 仅正片片段追加调色链；LUT 下载失败跳过 LUT 保留其余；验证：单测片头片段滤镜无 eq/lut3d，LUT 失败时含 eq 不含 lut3d
- [x] 5.3 真实 ffmpeg 冒烟：lavfi 生成 identity .cube LUT，intensity=0.5 + vignette + grain 合成成功；验证：测试通过

## 6. 字幕样式（D5）

- [x] 6.1 `media.render_ass(entries, style, font_family, play_w, play_h)` 迁移现有逻辑，新增 outline_color / shadow / bold / box / box_color；验证：单测 Style 行字段；默认配置输出与迁移前一致
- [x] 6.2 逐字高亮 `\k`：厘秒平均分配、余数补末字、换行不计时；验证：单测"你好吗" 1.5s → `{\k50}你{\k50}好{\k50}吗`
- [x] 6.3 花括号转全角；验证：单测"{内心}"输出不含半角花括号

## 7. 时间轴元数据与关键帧（D6）

- [x] 7.1 纯函数 `media.build_timeline(segments_meta, starts, durations, td, total)`；验证：单测片头 + 2 正片的 start/end
- [x] 7.2 compose 写入 `metadata.timeline`，编码追加 `-force_key_frames`（gop_seconds）；验证：单测命令含 `expr:gte(t,n_forced*2)`；真实 ffmpeg 测试 ffprobe 关键帧时间含 0 与 2

## 8. 预览渲染（D11）

- [x] 8.1 `compose_video` 主体抽为 `_compose(record, preview)`；新增 `render_preview` 任务产出 PREVIEW（ultrafast/crf30/libx264、不写 Episode）；验证：真实 ffmpeg 测试预览分辨率为 1/3、Episode.video_url 不变、剧集状态不变
- [x] 8.2 `POST /api/episodes/{id}/preview/`：写权限、进行中拒绝；验证：API 测试 producer 202、viewer 403、重复 400

## 9. 衍生品（D7-D10）

- [x] 9.1 纯函数 `media.score_clip` / `media.select_trailer_clips`；验证：单测强情绪优先、钩子开头、其余按时间、正片过短取全部、单段不超过 max_clip
- [x] 9.2 纯函数 `media.pick_poster_candidates(timeline, k)`（含无 timeline 均匀取帧）与 GIF / HLS 参数构造；验证：单测
- [x] 9.3 `generate_derivatives` 任务骨架：母版 READY 校验、各 kind 独立执行、结果记录、metadata 行锁合并写入（QuerySet.update）；验证：单测单项失败其余成功、全部失败 FAILED、母版 SUPERSEDED 时不写入、写入不触发 `_after_video_ready`
- [x] 9.4 预告片渲染 + TRAILER Asset + 依赖边；验证：真实 ffmpeg 测试 lavfi 母版 + timeline → 预告片可解码、时长≈所选片段之和；母版 SUPERSEDED 级联预告片
- [x] 9.5 GIF 与封面候选；验证：真实 ffmpeg 测试 GIF 宽 ≤320、候选数与 Shot 对应
- [x] 9.6 HLS 切片与上传；验证：真实 ffmpeg 测试 m3u8 为 VOD、分片数 ≥2、上传文件均在同一子目录
- [x] 9.7 `POST /api/episodes/{id}/derivatives/` 与 `POST /api/episodes/{id}/poster/`；验证：API 测试 producer 202、viewer 403、进行中 400、非候选封面 400、选定后 poster_url 更新

## 10. 入库校验（D12）

- [x] 10.1 `_validate_media_bytes(data, kind)`；验证：单测真实 mp3/png 通过，`b"AUDIO"` 抛错
- [x] 10.2 `generate_tts` 字节校验 + 探测时长覆盖自报时长；`_save_image_result` 字节校验；验证：单测自报 5s 实际 2s → metadata 2s；坏字节任务 FAILED 且无 READY Asset

## 11. 集成与规范

- [x] 11.1 全量测试通过：`uv run python manage.py test shortplay`；验证：0 失败（183 项通过）
- [x] 11.2 `openspec validate backend-ffmpeg-derivatives-style --strict`；验证：通过
- [x] 11.3 更新记忆中的开发进度条目；验证：进度文件包含本 change 状态
