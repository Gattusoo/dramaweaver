# Tasks

## 1. 媒体探测基础

- [x] 1.1 新增 `_probe_media(path)`（ffprobe JSON，返回宽高/fps/时长/码率/大小/编码/has_audio），失败抛 ValueError；验证：单测用 lavfi 生成的 1 秒带音轨 mp4 返回正确字段，坏文件抛异常
- [x] 1.2 `_probe_duration` 改为复用 `_probe_media`，行为不变；验证：`test_production` 既有用例全部通过

## 2. 配音驱动的时间轴（D1-D3）

- [x] 2.1 新增配音时长解析 `_voice_duration(path, asset)`（ffprobe → metadata → 0，失败 warning）；验证：单测三种回退路径
- [x] 2.2 新增纯函数 `media.plan_segment_durations(bases, voices, fixed, td, tail)` 按 D1 计算；验证：单测 首段 预估3s/配音5.2s/fade0.5/tail0.3 → 6.0s、中间段同参数 → 6.5s，cut 转场 td=0，片头片尾固定时长
- [x] 2.3 `compose_video` 先收集配音再生成片段，片段时长取计划值；Ken Burns 帧数随之变化；验证：单测 filtergraph 中 `-t` 与 zoompan 帧数等于计划时长
- [x] 2.4 视频类片段按 D2 追加 `tpad+trim`，时长取 ffprobe 探测值；验证：单测图生视频 3s/所需 4.5s 时滤镜含 `tpad=stop_mode=clone` 与 `trim=duration=4.500`
- [x] 2.5 `_align_subtitles` 一一对应路径用实际配音时长；验证：单测条目 end = start + 配音时长；兜底路径用例不变
- [x] 2.6 时间轴不变量测试：随机时长组合下任一配音区间不与下一配音重叠且不跨越下一转场起点；验证：参数化单测通过

## 3. 混音拓扑（D4）

- [x] 3.1 片段规格增加 `has_audio` 与 `role`（intro/body/outro）；验证：单测片头片尾与图生视频片段带正确 role
- [x] 3.2 重写 `_build_filtergraph` 音频部分为 voice / bed / free 三总线 + alimiter；验证：单测 filtergraph 含 sidechaincompress（bed 为主路）、free 不经 sidechaincompress、含 alimiter
- [x] 3.3 BGM 仅覆盖正片区间（adelay=body_start、atrim 至正片时长、末尾淡出）；验证：单测有片头 3s 时 BGM 分支 adelay=3000
- [x] 3.4 无音轨视频片段不产生音频分支，无任何音频时不输出音轨；验证：单测两种情况
- [x] 3.5 真实 ffmpeg 冒烟：lavfi 生成 2 张图 + 2 段正弦配音 + 带音轨片头，跑完整 `compose_video`（存储与网关 mock）；验证：成片可解码、时长≈计划总时长、含音轨；无 ffmpeg 时 skip

## 4. 编码与封面（D5-D6, D8）

- [x] 4.1 新增 `_encoder_args(vcodec, crf, preset)` 按 D5 映射；验证：单测 nvenc 不含 `-crf` 且含 `-cq`、preset medium→p5，qsv 含 `-global_quality`
- [x] 4.2 硬编运行失败回退 libx264 重试一次，取消/超时不回退；验证：单测 mock run_ffmpeg 首次 CalledProcessError → 第二次参数含 libx264 且任务成功；RenderCancelled 不重试
- [x] 4.3 封面时间点按 D6；验证：单测片头 3s、首段 5s 时 `-ss 4.000`
- [x] 4.4 母版合成后写入 `metadata.media`；验证：单测 VIDEO Asset.metadata 含 width/height/size_bytes

## 5. 水印（D7）

- [x] 5.1 解析 `style_params.watermark`（image/text、position、margin、opacity、scale/font_size），非法值回退默认；验证：单测四个角坐标表达式
- [x] 5.2 图片水印：额外输入 + overlay（enable 仅正片区间），在 subtitles 之后；验证：单测 filtergraph 中 overlay 位于 subtitles 之后且含 `between(t,`
- [x] 5.3 文字水印：textfile + drawtext；底部位置避开字幕区；验证：单测含 `textfile=` 与 `alpha=`，bottom 位置 y 含 margin_v 偏移
- [x] 5.4 水印素材下载失败跳过并 warning；验证：单测合成成功且 filtergraph 不含 overlay

## 6. 渠道适配数据与判定（D9）

- [x] 6.1 `Publication.rendition` JSONField、`TaskType.RENDITION`，生成迁移；验证：`python manage.py makemigrations --check` 无待生成迁移、`migrate` 成功
- [x] 6.2 `DistributionChannelSerializer` 校验 format_requirements 键格式；验证：API 测试 resolution="abc" 返回 400
- [x] 6.3 新增 `distribution/rendition.py` 的 `evaluate`：无限制/满足 → not_needed，不满足 → needed，超时长 → failed，缺元数据且有限制 → needed；验证：单测覆盖四种分支
- [x] 6.4 `ensure_rendition` 写状态并派发 RENDITION 任务，processing 中拒绝；验证：单测 send_task 被调用一次、processing 时抛错
- [x] 6.5 接入调用点：Publication 创建、Play 全剧发布、trigger_publish；PublicationSerializer 输出 rendition；验证：API 测试创建后 rendition.status 为 pending/not_needed
- [x] 6.6 `advance_status(→UPLOADING)` 前置校验（空 rendition 先判定）与 sync 接口 400；验证：API 测试 processing 时 uploading 返回 400，not_needed 时成功；既有发布流转测试通过
- [x] 6.7 `POST /api/publications/{id}/rendition/` 重新生成（写权限、processing 拒绝）；验证：API 测试 producer 200、viewer 403、processing 400

## 7. 渠道转码任务（D10）

- [x] 7.1 纯函数 `_rendition_plan(media, req)` 计算目标尺寸、是否异宽高比、码率上限；验证：单测 720x1280 同比缩放、16:9 目标走模糊填充、5MB/300s 判失败
- [x] 7.2 `_rendition_filter(plan)` 生成滤镜（同比 scale / 模糊填充 split+boxblur+overlay / fps）；验证：单测滤镜字符串
- [x] 7.3 两遍 loudnorm（测量解析 + 线性归一），无音轨跳过；验证：单测解析示例 JSON；真实 ffmpeg 测试 -14 目标输出在 ±1 LU
- [x] 7.4 `render_channel_version` 任务：下载→转码→校验→上传→写 rendition(ready/failed)；验证：真实 ffmpeg 测试 lavfi 母版 → 360x640 渠道版本尺寸正确、状态 ready；校验不通过时 failed 且记录 error

## 8. 集成与规范

- [x] 8.1 全量测试通过：`uv run python manage.py test shortplay`；验证：0 失败（145 项通过）
- [x] 8.2 `openspec validate backend-ffmpeg-quality-distribution --strict`；验证：通过
- [x] 8.3 更新记忆中的开发进度条目；验证：MEMORY.md 指向的进度文件包含本 change 状态
