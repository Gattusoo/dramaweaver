# 真实环境验证台账

> 规则（CLAUDE.md R10）：Redis / Celery / Edge TTS / 真实模型 / worker kill / Windows 本地模式等，
> 凡只经 fakeredis / mock / fake adapter 验证的，必须在此登记为“未验证”或“模拟验证”，
> 记录 owner、环境、截止日期。交付回复只使用三态：**已验证 / 未验证 / 模拟验证**。

> **2026-12-07 更新**：`2026-12-07-backend-shortplay-agent-mvp`（D-032）显式认领下表中它实际跑到的项——真实 LLM/图像/TTS 调用、local worker 独立进程、BGM 素材（均在 12-15 截止组）。跑不到的协议项（OpenAI Responses/Videos、Gemini、协议探测真实上游、OpenRouter TTS 目录、PCM→WAV ffprobe）维持原状到期；视频生成项（OpenAI Videos）因 MVP 视频实验改用可灵/海螺（key 待补充），本表不重复登记，结论落地时一并定去留。

状态说明：

- **已验证**：在真实环境执行，附命令/日志路径/日期/结果。
- **模拟验证**：在测试中以 fake adapter、mock、`call_command` 等方式验证链路，不代表真实供应商/进程/媒体可用。
- **未验证**：尚未执行。

## 2026-12-01 creator-mvp-flow（创作者五步向导）

| 验证项 | 状态 | 证据 | 环境 | owner | 截止日期 |
|---|---|---|---|---|---|
| API→local worker→素材→字幕→合成全链（fake adapters） | 模拟验证 | `apps/creation/tests/test_creator_flow_smoke.py`（创意/导入两条纵向 smoke，2026-12-02 随 116 个 creator-flow 相关用例复跑通过）；`test_creator_flow.py`、`test_auto_advance_gate.py` | 本机 SQLite + `CREATION_TASK_BACKEND=local`，`call_command("run_local_worker")` | 仓库属主 | — |
| 五步管线真实出片（R1，真实 LLM/图像/TTS，无 BGM） | 已验证（配音版；BGM 缺失） | 2026-12-08 play 11：script→cast→storyboard→assets→compose 全部 done；成片 `media/videos/play11_ep1.mp4`，74.7s/1080x1920/h264+aac/30fps/12.89MB，ffprobe 复核 `has_audio=true`、`acodec=aac`，HTTP 200；字幕 zh-CN READY；BGM 缺失 | Windows 10 + local 模式 + 真实供应商 | 仓库属主 | — |
| TTS 可选路径（`tts_enabled=false` 静音合成；缺声线/缺 TTS 模型跳过） | 模拟验证 | `test_creator_flow.py`/`test_creator_flow_smoke.py`（静音合成不消费历史 AUDIO 且合成后不 stale、只配音有声线镜头、缺 TTS 模型继续、失败重试后关闭恢复）+ legacy 守卫回归 `test_generation_spec.py`/`test_asset_generation_optimization.py`/`test_preview_redo.py`/`test_cost_estimator.py`/`test_preview.py`/`test_assistant_toolset.py`；全量 `manage.py test apps` 2083 OK exit 0（2026-12-02）；协议/限流修复后全量 2251 OK exit 0（2026-12-07）；fake gateway | 本机 SQLite + fake adapters | 仓库属主 | — |
| 真实 LLM / 图像 / TTS 供应商调用（含凭证、用量与计费） | 已验证（LLM/图像/TTS；视频另列） | LLM：2026-12-08 play 11 OUTLINE（task 6）/ EPISODE_SCRIPT（task 7）/ STORYBOARD 经 provider 3 `agnes-2.5-flash` 真实调用成功，CostRecord total_cost=0（发现模型无 cost_config）；图像：2026-12-08 CHARACTER_REF（task 8/9）2 张 + IMAGE_GEN 20 张经 provider 11 `agnes-image-2.5-flash` 生成（远程 PNG URL 200，约 1.5MB），CostRecord IMAGE 22 条 total=0；TTS：2026-12-07 适配器级 OpenRouter heygen-voice-1-turbo:free 真实合成（RIFF WAV），2026-12-08 管线级 6 个 TTS_GEN SUCCESS（AUDIO 54–59，pcm_s16le，3.94–8.419s，media_validated=true），CostRecord TTS 6 条 total=0 | shared/local 真实供应商凭证 | 仓库属主 | 2026-12-15 |
| 真实视频生成（Agnes `/v1/videos` JSON 图生视频） | 已验证（上游直调 + 适配器整链 3 镜） | 2026-12-08/09 model 36 `agnes-video-2.5-flash`：JSON `mode=keyframe`+`first_frame` 创建成功（raw task_ZM1blym1MsFYiZcHAqWslCWtqINKKT99），轮询 `queued`→`in_progress`→`completed` 约 128s，`GET /content` 949,316B mp4（720x720 h264 24fps 5.18s）；同模型 `text` 任务 1280x720 5.18s；`seconds` 范围 [4,12]。适配器路径 2026-12-09 整链 3 次成功（Play 11 3.2c 镜头 9/13/24：task_A3XA375aBfSoTxGwPEgpyJ5ugq5w0tth / task_hENyj0y8ufjAiy0Ekg5THEHpBELFt8ud / task_M9uPvL3qJRDvU8JLkKUw7aNA0fm3W1o1，各轮询约 250–300s，CostRecord 0），compose 882.8s，`i2v_shots=[9,13,24]`，成片 74.7s/1080x1920；单镜留存探测 720x720 4.48s/844,448B（task_YaAF…，默认 300s 上限超时后恢复轮询取回） | Windows 10 + local 模式 + 真实供应商 | 仓库属主 | — |
| 视频模型能力边界探针（prompt 遵循/首尾帧链式/9:16 竖图） | 已验证 | 2026-12-09 真实调用：①强运镜 prompt（镜头 9，4s）264s/720x720，镜内帧差 14.4/28.2%，同镜默认 prompt 16.56/35.2%，画面无手指动作 → prompt 遵循弱；②首帧→尾帧链式（镜头 9→10，4s）185s/720x720 697KB，尾帧 vs 镜头 10 原图 3.82/6.1%、vs 镜头 9 62.52/81.0%，末段快速 morph + 鬼影 → 链式可行；③图像模型 34 `aspect_ratio=9:16` + `response_format=url` → 1024x1792 公开 OSS URL（不带 response_format 回 b64；URL 为 24h SigV4 预签名，本批 2026-12-10 12:19–12:27 +08:00 过期，补跑前须预检或重生成）；④该竖图首帧 i2v 202s/720x1260 655KB，眼部/头部动作可见 → 视频输出跟随首帧比例。⑤免费档视频日限 20 次：2026-12-09 用尽后 429（`x-daily-remaining-requests: 0`，reset 2026-12-10 00:00 +08:00），全量 20 镜当次仅 13 成功，其余降级 Ken Burns；产物见 evidence §6A/§6 与 `.local-data/probe_*`、`.local-data/vertical_chain_compose_evidence.json` | Windows 10 + local 模式 + 真实供应商 | 仓库属主 | — |
| 真实视频生成（智谱 CogVideoX-Flash `/videos/generations` JSON + `/async-result`） | 已验证（上游直调 + 适配器整链 1 镜 + 全量 20 镜合成） | 2026-12-09 model 40 `cogvideox-flash`（provider 13，`api_protocol=cogvideox`）：t2v 默认 31s/1792x1024；i2v Base64（720x1260 JPEG）50.5s/1024x1792/5.11s/无音轨；`duration=10` 67s；`size=1080x1920` SUCCESS；商汤 OSS 预签名 URL 作 `image_url` 上游拉不到（任务 FAIL `1210`），纯 Base64 与 data URI 均成功；并发第 4 个任务 429（`1302`）；适配器整链（gateway→`CogVideoXVideoAdapter`）55.5s，1,504,351B，CostRecord #115 total 0 / `video_seconds=5`；免费档带「AI生成」水印。全量 20 镜（R1-C2）：`.local-data/run_cogvideox_compose.py` 经 model 40 对 Play 11 镜 7–26 全量 i2v，compose 1088.9s SUCCESS（TaskRecord 94），asset #142，74.7s/1080x1920/h264+aac/30fps/27,470,007B，`i2v_shots` 20/20，CostRecord #116–135 共 20 条 total 0；i2v 产物恒 1024x1792/5.11s（5 次 effective duration=10 请求仍 5.11s），>5.1s 镜头末帧冻结补齐；无尾帧能力，5 条链式退化普通 i2v；成片带右下角「AI生成」水印（3.0s/63.0s 抽帧确认）。产物 `.local-data/probe_cogvideox*.mp4`、`.local-data/play11_ep1_vertical13_20261209.mp4`（旧 13 镜对照） | Windows 10 + local 模式 + 真实供应商 | 仓库属主 | — |
| Windows `run_local_worker` 独立进程（非测试内 call_command）、worker 中断与恢复 | 部分已验证（独立进程）；中断与恢复未验证 | 2026-12-08 play 11：OUTLINE task 6 / EPISODE_SCRIPT task 7 / 6 个 TTS_GEN / VIDEO_COMPOSE task 42 由独立 `run_local_worker` 进程领取并执行成功；未跑杀进程/租约恢复场景 | Windows 10 + local 模式 | 仓库属主 | 2026-12-15 |
| FFmpeg/ffprobe 真实编码、字幕烧录、配音裁剪、成片时长校验 | 已验证（基础合成 + 真实供应商媒体） | `apps/creation/tests/test_ffmpeg_quality.py::ComposeSmokeTests` 4 tests OK（2026-12-02，真实 ffmpeg/ffprobe；合成素材为生成 fixtures，非真实供应商媒体；creator flow smoke 仍用 fake ffmpeg）；2026-12-08 配音版 task 42：20 张真实分镜图 + 6 段真实 TTS + 字幕轨合成 74.7s h264+aac，ffprobe 复核通过 | 本机 FFmpeg | 仓库属主 | — |
| BGM 素材库真实文件（mood 匹配、授权元数据） | 未验证 | 测试仅断言无 BGM 时告警；未导入真实 BGM | 本机素材库 | 仓库属主 | 2026-12-15 |
| 前端五步向导契约（步骤条、flow 轮询、错误 reason/blockers、手动补角色/选声线） | 未验证 | 前端已在 `shortplayweb` 立项 `frontend-creator-mvp-flow-consumption`（现 63/71：原 63/63 基于旧 TTS 契约，2026-12-02 追加第 12 节 8 项 TTS 可选化消费待实施；UI 已实现未提交）；本仓未写前端代码；待前端实现后真实联调 | shortplayweb | 仓库属主 | 2026-12-15 |

## 2026-12-03 provider-model-capability（协议优先适配器 / 参数契约 / 协议探测）

| 验证项 | 状态 | 证据 | 环境 | owner | 截止日期 |
|---|---|---|---|---|---|
| 真实上游 OpenAI Responses 协议（`/responses` 生成/工具调用） | 未验证 | 仅 fake `httpx.MockTransport`（`test_protocol_adapters.py`）；真实 OpenAI/兼容端点未调用 | shared 真实供应商凭证 | 仓库属主 | 2026-12-20 |
| 真实上游 OpenAI Videos（multipart 创建、轮询、`/content` 下载） | 未验证 | 仅 fake multipart/poll（`test_protocol_adapters.py`）；真实 OpenAI Videos 兼容端点未调用 | shared 真实供应商凭证 | 仓库属主 | 2026-12-20 |
| 真实上游 Gemini generateContent（含工具 schema 清洗后调用） | 未验证 | 仅 fake 端点（`test_protocol_adapters.py`）；真实 Gemini API 未调用 | shared 真实供应商凭证 | 仓库属主 | 2026-12-20 |
| 协议探测真实上游（OpenAI/Anthropic/Gemini：无效 key 400 形态、OpenRouter 402、目录分页） | 未验证 | 仅 fake 端点（`test_protocol_probe.py` 28 tests）；未对真实上游探测 | shared + 真实 key（OpenAI/Anthropic/Gemini/OpenRouter） | 仓库属主 | 2026-12-20 |
| OpenRouter TTS `/audio/speech/models` 实时发现（voice→voice_id、response_format） | 已验证 | 2026-12-07 真实调用：`GET https://openrouter.ai/api/v1/audio/speech/models` → 200，44 个 TTS 模型，`heygen/heygen-voice-1-turbo` voice 枚举 24 值、`response_format=pcm` 映射正确；导入 + 真实合成（`:free` 变体，输出 RIFF WAV 81,774 字节） | local + 真实 OpenRouter 凭证（provider #5） | 仓库属主 | — |
| PCM→WAV 封装经真实 ffprobe 校验 | 已验证 | 2026-12-07 ffprobe 9.0.2：`openai_compat` → OpenRouter `heygen-voice-1-turbo:free` 真实合成，输出 `RIFF`，`format=wav`、`pcm_s16le`、24000 Hz、mono、16 bit、6.729s、323,036 字节；适配器自估 duration=3.75s（低于实际，计费用量重估另案） | 本机 ffprobe + 真实 OpenRouter 凭证（provider #5） | 仓库属主 | — |
| 并发限流租约原子性（Redis WATCH/MULTI） | 模拟验证 | 2026-12-07 `test_redis_store.py`：fakeredis 20 线程 × `max_concurrent=3` → 恰好 3 成功；MemoryStore 进程内锁同契约；未对真实 Redis 多进程并发验证 | fakeredis + 本机线程 | 仓库属主 | 2026-12-20 |
