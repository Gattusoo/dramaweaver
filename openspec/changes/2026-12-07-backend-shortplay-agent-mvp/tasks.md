# Tasks: 短剧 Agent Harness MVP

> 轻量立项（D-033 R1 豁免）：本文件即实验计划书。行为性代码修改产生时按 R1 补 spec delta。
> 勾选规则：只勾真实完成项；「未跑原因」必须写明（R8.5）。

## 0. 准备（跑通段前置）

- [x] 0.1 录入供应商凭证：智谱/DeepSeek/通义/OpenRouter 中实际可用的（视频 key 后续另补）；记录到凭证库，不写代码
  - 2026-12-08：实际可用并经真实调用验证：provider 3 `api.agnes-ai.cn`（LLM）、provider 5 OpenRouter（TTS）、provider 10/11 `agnes-ai.cn`（VIDEO/IMAGE）；provider 1 `apihub.agnes-ai.com` DNS 解析失败，未参与本跑
- [x] 0.2 定首跑模型分配：**不指定具体模型，能用即可、允许混合**；唯一纪律=每阶段记录实际用了哪个模型（归因单位=阶段），登记在证据模板
  - 2026-12-08：R1 分配与逐阶段实际模型见证据表 §1（剧本/分镜 agnes-2.5-flash、图像 agnes-image-2.5-flash、TTS heygen-voice-1-turbo:free）
- [ ] 0.3 BGM 素材库导入真实文件（台账销账项）：至少 3 首不同 mood，授权元数据登记
  - 未完成：手头无已授权 BGM 文件，未伪造导入；台账维持未验证（2026-12-15 截止）
- [x] 0.4 建证据模板：`docs/research/shortplay-agent-mvp-evidence.md`（评分表/尬点清单/模型记录表）
  - 2026-12-08：模板已建并随 R1 回填模型记录与台账销账索引

## 0A. 协议家族收敛（D-034，用户 2026-12-07 指令：五类协议）

- [x] 0A.1 协议注册表收敛五类：`openai_compat` / `openai_responses` / `anthropic_messages` / `gemini_generate` / `custom`；旧按能力协议名（openai_chat/openai_images/openai_audio_speech/openai_videos/custom_openai）降为写入别名
- [x] 0A.2 适配器按「协议家族 × model_type」分派；`openai_compat` 一个协议服务四类能力（chat/images/audio/videos 端点），路径覆盖沿用 `protocol_config`
- [x] 0A.3 写/读侧归一：serializer/import/discovery `existing_models`/probe 推荐值输出五族标识；旧数据读侧别名兼容（不强制迁移）；探测 `probes[].protocol` 保留线格式诊断标签（docs/API.md 已注明）
- [x] 0A.4 `/api/ai-gateway/adapters/` 返回 `families` 五族视图 + 旧 `protocols` 能力分组兼容视图
- [x] 0A.5 测试：`apps.ai_gateway.tests` 338 tests OK；真实 TTS 多次回归（OpenRouter heygen :free；文案/声线不同字节数不同，见 verification-ledger 35/36 行）；ffprobe 9.0.2 复核最新一次 wav/pcm_s16le/24000Hz/mono/16bit（2026-12-07）
- [x] 0A.6 前端 `shortplayweb` 协议下拉迁移到 `families`（跨仓）
  - 2026-12-07 已向本机 `shortplayweb` 会话发送契约变更通知；前端回复已在 `frontend-provider-model-management` 内适配并隔离验证（API 27/27、UI 5/5、discovery 15/15、mock 59/59、smoke 18/18、gate 45/45），不另立 spec；其 commit/归档待前端用户批准。本仓未修改前端代码。
- [x] 0A.7 spec delta + fresh-eyes 审查记录（D-033 触发；三轮审查 PASS，见 design.md `## 独立审查记录（fresh-eyes）`）
  - 跨 change 前置（不计本仓任务）：`2026-12-03-backend-provider-model-capability` 解冻/归档前须先修订其 adapters/provider-management delta（旧按能力协议名），冲突以 D-034 与本 change delta 为准。

## 0B. 既有并发限流 flaky 修复（2026-12-07 验证发现，R8）

- [x] 0B.1 `RateLimiter.try_acquire` 并发槽位改为 `store.acquire_slot`：清理/计数/写入原子；Redis 用 WATCH/MULTI 重试，MemoryStore 用进程内锁，异常降级内存同语义
- [x] 0B.2 并发上限契约测试移入双实现 mixin：20 线程 × max_concurrent=3 → 恰好 3 成功；acquire/release 混合压力无异常；Redis 异常显式降级测试（`test_redis_store.py` 24 tests OK）

## 0C. openai_compat 全能力实时发现（用户 2026-12-07 反馈：图像/视频拉不到模型）

- [x] 0C.1 发现资格改为按协议家族：`openai_compat`（含空协议/别名解析）所有 provider_type 尝试 `GET /models`；responses/anthropic/gemini 沿用 LLM 判定；custom 家族只走静态清单；失败一律回退静态（不抛 500）
- [x] 0C.2 spec delta：`specs/ai-gateway/model-discovery/spec.md`（6 个 Scenario）
- [x] 0C.3 测试：IMAGE 供应商 live + 三档建议、VIDEO 供应商 404 回退、custom 实现不拉取、OpenRouter TTS 特例优先/形状不可识别/两目录均失败回退、models_path 覆盖、未配置 TTS 特例（`test_model_discovery.py` 58 tests OK；ai_gateway 全套 350 tests OK）
- [x] 0C.4 fresh-eyes 审查记录回填 design.md（首轮 BLOCK、修复后第二轮 PASS；与 0A/0B 一并终审）
- [x] 0C.5 数据修正：provider 10 base_url 补 `/v1`（9 已被用户重建为 11）；实测 10/11 均 `source=live` 12 模型，IMAGE/VIDEO 建议正确（agnes-image→IMAGE、agnes-video→VIDEO，name_heuristic/low）；provider 5 TTS 特例回归 44 模型不受影响

## 1. 跑通段（目标：真实模型全链路出片，允许粗粝）

- [x] 1.1 local 模式启动 worker 独立进程（非测试内 call_command），跑通五步管线第一步（剧本）真实调用
  - 2026-12-08：play 11 / episode 9（`creator_flow=true`）；AgentConfig 11（LLM=23 `agnes-2.5-flash`@provider 3，IMAGE=34 `agnes-image-2.5-flash`@provider 11）；OUTLINE task 6 SUCCESS（162→230 tokens）、EPISODE_SCRIPT task 7 SUCCESS（509→1059 tokens）；`OUTLINE` / `EPISODE_SCRIPT` v1 均 READY；由独立 `run_local_worker` 进程领取执行；CostRecord 2 条（model=`agnes-2.5-flash`，total_cost=0，发现模型无 cost_config）
- [x] 1.2 定妆照/分镜图真实生成（CogView），验证图像适配器返回格式
  - 2026-12-08：provider 11 `agnes-image-2.5-flash`（免费档）；CHARACTER_REF 2 张（task 8/9）、IMAGE 20 张（assets 的 IMAGE_GEN 全部 SUCCESS）；适配器返回远程 PNG URL（200，约 1.5MB），`storage_key` 空、`media_validated=false`（URL-only 适配器）；定妆照 URL 1.2MB/0.95MB
- [x] 1.3 TTS 真实生成（默认 edge_speech 免费，也可混用其他可用 TTS），验证音频产出
  - 观察（2026-12-07 ffprobe）：OpenRouter 真实合成适配器自估 duration=3.75s，ffprobe 实测 6.729s；计费用量落地时须按实际时长/上游返回重估，不能直接用文本估算
  - 2026-12-08 补跑：用户选择「用默认声线启用」（取代先前「声线/配方先不配」）；VoiceProfile 3（meredith/FEMALE）、4（weston/MALE），角色 4/5 关联；AgentConfig 11 `tts_model_id=18`（OpenRouter `heygen/heygen-voice-1-turbo:free`）。6 个 TTS_GEN task SUCCESS，AUDIO asset 54–59 READY（pcm_s16le，3.94–8.419s，media_validated=true）；CostRecord TTS 6 条 total=0
- [x] 1.4 合成段跑通（ffmpeg 真实编码已有验证基础，此步验证端到端）
  - 2026-12-08 无音轨版：task 33 VIDEO_COMPOSE SUCCESS；20 个镜头、58.5s、1080x1920、h264/30fps、10.49MB；ffprobe 复核 duration=58.5/size=10493487/bit_rate=1435006；字幕轨 zh-CN READY
  - 2026-12-08 配音版：task 42 VIDEO_COMPOSE SUCCESS；74.7s、1080x1920、h264+aac/30fps、12.89MB；`source_assets` 含 AUDIO 54–59；ffprobe 复核 `has_audio=true`、`acodec=aac`。合成前修复 local 存储路径分裂（`_media_path` 回退 `LOCAL_DATA_DIR` 受控根，+3 回归测试）与 CDN 断连瞬时重试（`_download` 对 `httpx.TransportError` 3 次短退避，+2 回归测试）；task 42 运行中实际触发 2 次瞬时重试（断连 + 读超时）后成功
- [x] 1.5 首集成片产出；台账认领项（真实 LLM/图像/TTS、worker 独立进程、BGM）按三态更新
  - 2026-12-08：`media/videos/play11_ep1.mp4`（配音版，74.7s，HTTP 200 可下载）；Play/Episode 均 COMPLETED；台账已更新（LLM/图像/TTS 管线/独立 worker 已验证；BGM 未验证）
  - 2026-12-08 全量门禁：`DEPLOYMENT_MODE=shared python manage.py test apps` → Ran 2268 tests in 1794.484s，OK，exit 0（含 `_media_path` 3 个与 `_download` 2 个新增回归）
  - 2026-12-08 抽帧目检：10s/40s/70s 三帧画面正常、分镜与剧本一致、中文字幕烧录正确

## 2. 调优段（目标：主题材通过线 18/25 无单项 ≤2）

- [ ] 2.1 首集看片评分：五维各 1-5 + 尬点清单（镜号+一句话）记入证据模板
  - 2026-12-09 评审材料已备：`.local-data/review_frames/play11_contact_sheet.jpg`（20 镜抽帧 + 镜号/I2V/链式标签）；证据表 §3 已列抽帧初筛候选，评分待用户看片（Q28 你评我调）
- [ ] 2.2 逐轮调优：按尬点定位改提示词/参数 → 重跑 → 评分对比；每轮记录改动点与模型
- [ ] 2.3 连续两轮评分不涨 → 触发「砍范围出结论」，不无限调优
- [ ] 2.4 通过线达成或触发砍范围后，进入结论段

## 3. 视频对比实验（条件：视频 key 到位；未到位则降级）

- [x] 3.1 视频 key 补充（任意可用视频模型）
  - 2026-12-08：用户提供免费档 `agnes-video-2.5-flash`（provider 10，模型发现 `source=live` 12 个，含 agnes-video→VIDEO）；真实调用验证：上游 `/v1/videos` 只收 JSON，`mode=keyframe`+`first_frame` 图生视频成功（128s，720x720 5.18s mp4，`/content` 949KB）；`seconds` 范围 [4,12]，`size` 仅 720P，`quality` 为响应字段；适配器需新增 `agnes_video` 实现（multipart 被拒）。当前管线 i2v 按镜头全量触发，无「只挑 2-3 镜」的选择器
- [x] 3.1a `agnes_video` 适配器实现（spec/design 0D）：`PROTOCOLS`/`PROTOCOL_ADAPTERS` 注册、JSON 白名单创建、状态映射、`/content` 取字节、`seconds` 裁剪、空 prompt 默认、`wait=False`
  - 测试：`test_protocol_adapters.py::AgnesVideoAdapterTests`（`test_submit_json_keyframe_whitelist` / `test_text_mode_without_image` / `test_last_frame_mapping` / `test_empty_prompt_default_and_duration_clamp` / `test_duration_missing_or_non_numeric` / `test_invalid_image_url_rejected_before_upstream` / `test_task_id_fallback_and_unsafe_id` / `test_poll_queued_in_progress_completed_downloads_bytes` / `test_poll_failed_stops_before_content` / `test_poll_cancelled_expired_unknown` / `test_missing_invalid_seconds_zero` / `test_seconds_poll_fallback` / `test_metadata_url_not_fetched` / `test_create_http_error_no_retry` / `test_create_429_no_retry` / `test_poll_429_no_resubmit` / `test_poll_timeout` / `test_wait_false_submit_only`）；写侧 `ProviderProtocolWriteTests` / `ModelProtocolWriteTests` + `SupportedAdaptersEndpointTests`
  - 2026-12-09：`DEPLOYMENT_MODE=shared manage.py test apps.ai_gateway` 382 tests OK；ruff 改动文件通过；model 36 已设 `api_protocol=agnes_video`
- [x] 3.1b 真实单镜头调用（适配器路径）：model 36 `api_protocol=agnes_video`，AIGateway VIDEO 单镜头出片并记录时长/分辨率/延迟
  - 2026-12-09：适配器路径 3 次整链成功（3.2c 合成内的镜头 9/13/24：`task_A3XA375aBfSoTxGwPEgpyJ5ugq5w0tth` / `task_hENyj0y8ufjAiy0Ekg5THEHpBELFt8ud` / `task_M9uPvL3qJRDvU8JLkKUw7aNA0fm3W1o1`），各轮询约 250–300s，compose 总计 882.8s；上游产物 720x720 h264 24fps（跟随首帧方形），单镜独立留存探测 `.local-data/i2v_adapter_poll_shot7.mp4` 844,448B/4.48s（原始同模型 `.local-data/i2v_raw_seconds4.mp4` 890,970B/4.48s），合成阶段裁成 1080x1920；CostRecord #73–75 合计 0 CNY。早前默认 300s 轮询上限超时属上限问题，`AGNES_VIDEO_POLL_CEILING=900` 下完成
- [x] 3.1c `cogvideox` 适配器实现（spec/design 0F）：`PROTOCOLS`/`PROTOCOL_ADAPTERS` 注册、JSON 白名单创建、Base64 图片输入、`duration` 5/10 映射、`size` 比例映射、`/async-result` 轮询、签名 URL 下载（不带 Authorization）、失败/超时/限流/wait=False
  - 测试：`test_protocol_adapters.py::CogVideoXVideoAdapterTests`（创建/轮询/下载契约、纯文生视频、Base64 raw+data URI、空 prompt 默认、last_frame 不支持、duration/size 映射、FAIL 不下载、超时、未知/小写状态、429 不重试、wait=False、非法图片、任务 id 边界、结果缺 url）；写侧 `ProviderProtocolWriteTests` / `ModelProtocolWriteTests` 的 cogvideox 200/400 用例；注册/分派 `test_cogvideox_protocol_dispatches_custom_video_adapter`
  - 2026-12-09 真实验证：provider 13 改 `api_protocol=cogvideox`、`base_url=https://open.bigmodel.cn/api/paas/v4`；model 40 `cogvideox-flash`；上游直调 t2v 31s/1792x1024、Base64 i2v 50.5s/1024x1792、`duration=10` 67s、`size=1080x1920` SUCCESS；适配器整链 55.5s，1,504,351B，CostRecord #115 total 0；预签名 URL 上游拉不到（1210），须 Base64；免费档带「AI生成」水印
- [x] 3.2 主题材挑 2-3 个关键镜头（如反转瞬间）用视频生成替换动态分镜（用户 2026-12-09：先 B 后 A）
  - [x] 3.2a 按镜头选择器（实验 B）spec delta + design 0E + fresh-eyes（D-033）
    - 2026-12-09：delta 改为 MODIFIED 完整替换主 spec「图像动态化」（归档不留矛盾）；fresh-eyes 首轮 BLOCK（B1 归档矛盾、B2 重复去重无 Scenario、B3 无资产/预览失败无锚点、B4 音效/BGM/转场无证据）→ 修订后第二轮 PASS；记录见 design.md `### 0E 按镜头选择（2026-12-09）`
  - [x] 3.2b 实现 `Play.gen_params.video_shot_ids` 选择 + `metadata.i2v_shots` 回显 + 测试（不迁移表结构）
    - 测试锚点：`test_video_shot_selection.py::VideoShotSelectionTests`（缺省/null/空/子集/他集/重复/类型与归属）；`ComposeSelectionTests`（仅命中镜调用、预览零调用、`i2v_shots` 顺序与降级/无 video_model 为空、非法选择合成/预览均失败且无资产/Episode 字段不变、缺省 vs 子集的 timeline/时长/配音字幕一致）
    - 2026-12-09：`_video_shot_selection` + `_make_segment` 命中门 + `_compose` 元数据接线完成；新增 21 tests OK；相关 6 套件 139 tests OK；`DEPLOYMENT_MODE=shared manage.py test apps.creation` 全量 1827 tests OK exit 0（1372s）；`manage.py check` / `makemigrations --check --dry-run` / `openspec validate --strict` 通过
  - [x] 3.2c Play 11 选 2-3 镜真实合成对比（worker 设 `AGNES_VIDEO_POLL_CEILING`；核对 `i2v_shots` 防静默降级）
    - 2026-12-09：Play 11 选集 [9,13,24]（手机短信/幻象/真相反转）；直接调用 `compose_video`（同 worker 任务体）并设 `AGNES_VIDEO_POLL_CEILING=900`；TaskRecord SUCCESS，882.8s；新成片 asset #120，74.7s/1080x1920/h264+aac/15,190,139B；`i2v_shots=[9,13,24]`；三次 i2v 全成功（CostRecord #73–75，0 CNY）；基线备份 `.local-data/play11_ep1_baseline_20261208.mp4`
    - 对比：同时间点抽帧（10.86/27.49/64.06s）画面构图/景别明显不同；镜内 0.5s→3.5s 帧差均值 new 16.56/18.27/15.09 vs baseline 0.47/0.80/0.00，>10 像素占比 new 35–45% vs baseline ~0%；i2v 动态显著更强，但默认微运动 prompt 下构图漂移/裁切变化明显，长镜头（9 号 8.7s）需关注
    - 运行后已还原 AgentConfig 12 `video_model=None` 与 Play 11 `gen_params`（仅保留 `auto_advance=false`），避免影响其他剧
  - 前置记录：`agnes_video` 适配器 spec/design 0D 已复审 PASS（2026-12-09）；全量 20 镜 vs 2-3 镜的取舍见 3.3 结论
- [ ] 3.3 对比结论记录（效果差距/成本差距）；若 key 未到位，台账登记「未验证-待 key」
  - 初步（2026-12-09，B 实验 3 镜）：效果差距见 3.2c（动态显著增强、构图漂移）；成本 0（免费档），3 次调用约 14.7 min；用户 2026-12-09 已选全量 20 镜（A，见 3.4），最终取舍随 3.4d 与 5.x 记录
  - 2026-12-09 免费模型能力探针（证据见 evidence §6A）：强运镜 prompt 未增加运动（强 14.4/28.2% vs 默认 16.56/35.2%，无手指动作）；首尾帧链式可行（尾帧 vs 下一镜原图 3.82/6.1%，vs 本镜 62.52/81.0%，但为快速 morph + 鬼影）；图像模型 9:16 可出 1024x1792 竖图（需 `response_format=url`，否则回 b64）；9:16 首帧 i2v 输出 720x1260（跟随竖图）且眼部/头部动作更自然，但新图构图与 R1 不同。全量 A 预计 1.5–2h；短镜（<4s，本集多数）在剪辑时长内到不了链式尾帧，只能普通 i2v
  - 2026-12-09 CogVideoX-Flash 全量 20/20（evidence §6 R1-C2）：18.1min、0 元、无日限；动态可见但幅度约为 Agnes 的 0.5–0.8，长镜末帧冻结（镜 9/20）与全片「AI生成」水印为主要代价，5 条链式失效。取舍待用户看片后拍板（20/20 覆盖+水印/冻结 vs 13/20 覆盖+无水印/链式）
- [ ] 3.4 竖图全量链式实验（用户 2026-12-09 选择「全量竖图 A + 链式」）
  - [x] 3.4a 按 9:16 重生成 20 张分镜图（公开 URL）并创建新 IMAGE 资产（一次性脚本；登记捷径）
    - 2026-12-09：脚本 `.local-data/regenerate_vertical_images.py` 完成 20/20；model 34 + `aspect_ratio=9:16` + `response_format=url`；新资产 121–140（v2，1024x1792，READY，当前图指针已更新）；旧图/旧视频 #120 转 SUPERSEDED，6 条 AUDIO 仍 READY；预览 `.local-data/vertical_img/contact_sheet.jpg`
  - [x] 3.4b 对 ≥4s 镜头配置首尾帧链式（`ShotDirecting.reference_frames.last` = 下一镜新图；CAMERA_MOVE 过渡提示）
    - 2026-12-09：5 条链式 9→10、10→11、13→14、20→21、24→25（26 为末镜不链）；`DirectorScene`「MVP 竖图链式实验」+ `CAMERA_MOVE`「链式过渡」；ShotDirecting 备份 `.local-data/shot_directing_backup.json`（原为空）；链式映射 `.local-data/vertical_chain_map.json`
  - [x] 3.4c 全量 20 镜 i2v 合成；核对 `metadata.i2v_shots` 是否 20 镜全命中，失败镜记录并补跑
    - 2026-12-09 部分：compose 3081.2s SUCCESS，asset #141，74.7s/1080x1920/h264+aac/20.7MB；`i2v_shots=[7..19]`（13/20）；20–26 镜提交 429（免费档日限 20 次用尽，`x-daily-remaining-requests: 0`，reset 2026-12-10 00:00 +08:00；`retry-after: 1448`）降级 Ken Burns。未达 20/20，待额度重置后补跑
    - 2026-12-09 补跑加固：`.local-data/run_vertical_chain_compose_cached.py` 增加 URL 预检（20 图 + 5 尾帧，Range GET + 预签名剩余 ≥90min；`PREFLIGHT_ONLY=1` 已跑通 25/25 OK）与 i2v 片段缓存；`.local-data/regenerate_vertical_images.py` 复用前校验 URL，过期/临期自动强制重生成。**图片 URL 为 24h SigV4 预签名，本批 2026-12-10 12:19:44–12:27:35 +08:00 过期**；过期后须先重生成图片 + 刷新链式尾帧再补跑。成片 #141 已备份 `.local-data/play11_ep1_vertical13_20261209.mp4`（20,710,877B），重合成会覆盖 `media/videos/play11_ep1.mp4`
    - 补跑命令（脚本内已设轮询 900s、URL 预检、免费档 reset 闸）：`.venv/Scripts/python.exe manage.py shell -c "exec(open('.local-data/run_vertical_chain_compose_cached.py', encoding='utf-8').read())"`；`PREFLIGHT_ONLY=1` 前缀仅预检。配额闸在当前时刻返回 exit 2、不建 TaskRecord
    - 2026-12-09 CogVideoX-Flash 接入（design 0F，model 40 / provider 13 `cogvideox`）：可绕开 Agnes 免费档日限立即补跑；限制：无尾帧能力（5 条链式退化普通 i2v）、远端竖图须转 Base64 传入、免费档成片带右下角「AI生成」水印。跑片脚本 `.local-data/run_cogvideox_compose.py`（URL 预检 + Base64 data URI + 独立缓存 `.local-data/i2v_cache_cogvideox/` + `COGVIDEOX_POLL_CEILING=600` + 配置/成片备份还原）
    - 2026-12-09 完成（R1-C2，CogVideoX）：compose 1088.9s SUCCESS（TaskRecord 94），asset #142，74.7s/1080x1920/h264+aac/30fps/27,470,007B；`i2v_shots=7–26` 20/20、`clip_count=20`；20 次真实调用 CostRecord #116–135 total 0；20 个 i2v 片段全部 1024x1792/5.108s（5 次 effective duration=10 亦为 5.108s，>5.1s 镜头末帧冻结补齐：镜 9 尾部 ~3.6s、镜 20 ~1.4s）；全片免费档「AI生成」水印。证据见 evidence §6 R1-C2
  - [x] 3.4d 对比 B/基线：动态、构图、接缝、耗时、成本；更新 evidence §6 与台账
    - 初步（2026-12-09）：i2v 镜内帧差 19–68（Ken Burns 0–0.46）；9→10 接缝两侧与原图差异 20.03/23.3，接缝一致；竖图原生 720x1260 源，成片裁切明显小于 B 的方形源；细节待 20/20 后补全
    - 完成（2026-12-09，R1-C2 CogVideoX vs #141 Agnes 13 镜）：动态——同窗口镜 9 19.65/46.2% vs 40.05/70.2%、镜 13 30.84/70.2% vs 63.52/84.1%（Agnes 更强约 1.3–2 倍），镜 24 19.36/37.2% vs 0/0、镜 20 33.17/67.7% vs 0.61/0%（原 Ken Burns 镜显著改善）；全片 45–74s 段运动由近 0 提升到 6–45。接缝——CogVideoX 无尾帧，5 条链式全退化，9→10/10→11/13→14 边界帧差 43.57/44.02/61.15（#141 链式 16.88/5.70/5.45），恢复硬切。耗时/成本——1088.9s vs 3081.2s（约 2.8 倍快），均 0 元；CogVideoX 无日限（约 3 并发上限）。构图——镜头 24 抽帧为紧凑面部特写、构图可用；长镜冻结与水印为主要质量代价（评估见 evidence §6）。台账已更新（verification-ledger CogVideoX 行）
  - 取舍结论待 3.3：需用户看片后在「20/20 覆盖 + 水印/冻结」与「13/20 覆盖 + 无水印/链式」间拍板

## 4. 泛化跑（优先级最低，时间不够可砍）

- [ ] 4.1 都市情感单集单跑（1-2 次，不调优），评分记录
  - 2026-12-09 用户确认 Play 12 计入 4.2（都市重生）；本项都市情感仍待另跑或按 4.3 砍除声明
- [ ] 4.2 第二个泛化题材单跑（题材待定），评分记录
  - 2026-12-09 题材已定：都市重生《外卖员意外重生回2000年》（Play 12，历史跑 2026-12-08，206.7s，provider 3/12/5，CostRecord 0）；评分随 2.1 一并补
- [ ] 4.3 若被砍：结论中声明砍除原因与时间归因

## 5. 结论段（硬截止 12-28 前）

- [ ] 5.1 decision-log D-035+：方向定论（harness 形态、管线/对话分工、模型选型结论）
- [ ] 5.2 6 个冻结变更逐个处置：keep/重写/废弃，写明判据（成片贡献导向）
- [ ] 5.3 已实现部分处置清单：assistant 审批流/提案系统/计费闸等逐项判「必要资产/包袱/待证」
- [ ] 5.4 creator-mvp-p1 调优 backlog 按证据排优先级（分镜调优/参考图大概率入选）
- [ ] 5.5 捷径清单清理：所有登记「MVP 临时待拆」的项拆除或转正

## 附录：共识问答记录（2026-12-07 grilling 十轮）

Q1 与已立项 6 harness 变更关系 → 重新评估方向
Q2 MVP 首要目的 → 端到端效果验证
Q3 验收人 → 自己
Q4 重评触发点 → 没见过真东西
Q5 成功标准 → 一条能看完的单集
Q6 交互形态 → 对话式共创
Q7 资源 → 有 key 有预算
Q8 重评底线 → 可推倒重写
Q9 落地方式 → 现有骨架开路
Q10 企业能力 → 可绕不翻案
Q11 时间盒 → 2-3 周
Q12 规划去留 → 冻结待重审
Q13 立项方式 → 轻量
Q14 预算量级 → 千元级（调整后）
Q15 测试纪律 → 关键路径即可
Q16 验收片命题 → 熟悉题材单集 → 调整后多题材
Q17 结论落地 → 三件套
Q18 临时捷径 → 允许但登记
Q19 P1-3a → 不进 MVP
Q20 处置判据 → 成片贡献导向
Q21 台账 → 显式认领
Q22 共创界面 → API/脚本先行
Q23 成片形态 → 动态分镜为主（+视频关键镜头对比）
Q24 creator-mvp-p1 → 冻结为调优 backlog
Q25 billing 接线 bug → 不进 MVP（shared 前置）
Q26 验收结构 → 跑通+调优两段
Q27 手上 key → 智谱/DeepSeek/通义/OpenRouter（视频 key 待补）
Q28 调优所有权 → 你评我调
Q29 共创结构 → 分层：管线为骨对话为面
Q30 验收题材 → 悬疑反转（主）+都市情感+其他（泛化）
Q31 台账余下项 → 保持原样
Q32 模型选型 → 不指定具体模型，能用即可、混合使用；阶段级归因（记录实际用哪个）
Q33 视频实验 → 关键镜头对比（2-3 镜）
Q34 多题材结构 → 主调优+泛化单跑
Q35 时间盒重对 → 日期锁死 12-21/12-28，范围弹性
Q36 通过线 → 18/25 无单项 ≤2
Q37 R1 边界 → MVP 豁免（D-033）
