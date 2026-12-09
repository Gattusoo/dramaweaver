# 短剧 Agent Harness MVP 证据表

> 来源：`2026-12-07-backend-shortplay-agent-mvp`（D-032/D-033）。本文件是 MVP 期间唯一的证据落点：
> 评分、尬点、模型记录、台账销账全部写在这里；MVP 结论三件套（decision-log 方向定论 / 6 变更处置 / 已实现部分处置清单）以本表为判据。
> 处置判据：**成片贡献导向**——某能力对成片效果/共创体验有无直接贡献、MVP 期间是否被用到。

## 1. 模型与配置记录（每次重跑必填）

| 轮次 | 日期 | 题材 | 剧本模型 | 分镜模型 | 图像模型 | TTS | 视频（若用） | 改动点（提示词/参数） | 本轮花费 |
|---|---|---|---|---|---|---|---|---|---|
| R1 | 2026-12-08 | 悬疑反转 | agnes-2.5-flash（provider 3） | agnes-2.5-flash（provider 3） | agnes-image-2.5-flash（provider 11；定妆照 2 + 分镜图 20） | heygen-voice-1-turbo:free（provider 5；VoiceProfile meredith/weston） | — | 首跑基线；后补默认声线启用 TTS | 0（发现模型 cost_config 为空；LLM 2 次 671→1289 tokens；图像 22 次；TTS 6 次） |
| R1-B（视频实验 B） | 2026-12-09 | 悬疑反转（复用 R1 Play 11 素材） | —（复用） | —（复用） | —（复用） | —（复用） | agnes-video-2.5-flash（provider 10 / model 36，`api_protocol=agnes_video`） | 仅重合成：`gen_params.video_shot_ids=[9,13,24]`，`AGNES_VIDEO_POLL_CEILING=900` | 0（CostRecord #73–75）；3 次上游调用约 14.7 min |
| R1-C（视频实验 C：竖图+链式） | 2026-12-09 | 悬疑反转（复用 R1 Play 11 素材） | —（复用） | —（复用） | agnes-image-2.5-flash（model 34，9:16 重生成 20 张，1024x1792） | —（复用） | agnes-video-2.5-flash（model 36） | 20 镜全量 i2v；≥4s 的 9/10/13/20/24 配置首尾帧链式（9→10、10→11、13→14、20→21、24→25） | 0（免费档）；13/20 成功，20–26 镜遇免费日限 429（20 次/日，当日剩余 0，2026-12-10 00:00 +08:00 重置） |
| R2（泛化候选，Play 12） | 2026-12-08 | 都市重生（外卖员重生回2000年） | agnes-2.5-flash（OUTLINE）/ agnes-3.0-flash（EPISODE_SCRIPT，provider 3） | provider 3（模型未记录） | 商汤 provider 12（模型未记录） | provider 5（OpenRouter） | — | 非计划轮次的历史完整真实跑；成片 206.7s；已确认计入 4.2（2026-12-09） | 0（CostRecord 0） |

> 免费模型（2026-12-08 用户提供）：文生图 `agnes-image-2.0-flash` / `agnes-image-2.1-flash` / `agnes-image-2.5-flash`；文生视频 `agnes-video-2.5-flash`。R1 图像使用 `agnes-image-2.5-flash`（免费档）。

## 2. 五维评分表（每轮看完必填）

通过线：总分 ≥18/25 且无单项 ≤2。连续两轮不涨分 → 砍范围出结论。

| 轮次 | 剧本 | 角色一致性 | 画面观感 | 配音 | 节奏 | 总分 | 通过? |
|---|---|---|---|---|---|---|---|
| R1（13/20 竖图版，评分待补） | | | | | | | |
| R2（Play 12 泛化候选，评分待补） | | | | | | | |

> 评审材料（抽帧定位镜号）：`.local-data/review_frames/play11_contact_sheet.jpg`、`play12_contact_sheet.jpg`（每镜一帧，标签含镜号/时间区间；`I2V`=图生视频、`+C`=链式、`KB`=Ken Burns）。R1 当前成片为 13/20 竖图版；20/20 补跑（3.4c）完成后建议以最终版评分。
>
> 客观质检（2026-12-09）：两部成片均 h264 + aac 48kHz 立体声；play11 mean -21.2 dB / max -1.9 dB，play12 mean -19.3 dB / max -3.7 dB，无削波。音频不随 3.4c 补跑变化，可直接用于最终版评分参考。

## 3. 尬点清单（镜号 + 一句话，逐轮追加）

| 轮次 | 镜号 | 尬点描述 | 归因猜测（提示词/参数/约束/模型/代码） |
|---|---|---|---|
| R1（抽帧初筛，待看片确认） | 25 | 关键道具手写笔记为英文（"Attempt #47 to erase memory..."），与中文剧集/中文字幕不一致 | 图像模型文本生成未受语言约束；提示词可加「中文手写/无文字」或改道具特写 |
| R1（抽帧初筛，待看片确认） | 13 | 头顶出现异常光弧伪影（非剧情光源） | 图像生成伪影；提示词/负向约束（光晕/伪影） |
| R1（抽帧初筛，待看片确认） | 14 | 女性面孔与 9/13 等镜差异明显（若为同一角色则属一致性问题） | 角色参考图权重/图像模型跨镜一致性；需确认是否同一角色 |
| R2（抽帧初筛，待看片确认） | 35–39 | 该段对白/烧录字幕为英文（剧本生成语言漂移） | LLM 剧本生成中英混杂；提示词约束全中文对白 |
| R2（抽帧初筛，待看片确认） | 28/31/32/33/34/37/40/41/45 | 主角跨镜面孔差异明显 | 角色一致性（参考图/模型）；泛化跑未调优 |

## 4. 台账销账记录（跑到的项按三态更新 verification-ledger.md，这里留索引）

| 台账项 | MVP 内状态 | 证据（命令/路径/日期） |
|---|---|---|
| 真实 LLM / 图像 / TTS 供应商调用 | LLM/TTS/图像已验证；视频未验证 | LLM：2026-12-08 `agnes-2.5-flash`（provider 3）OUTLINE/EPISODE_SCRIPT/STORYBOARD 成功；图像：2026-12-08 `agnes-image-2.5-flash`（provider 11）定妆照 2 + 分镜图 20，远程 PNG URL 200；TTS：2026-12-07 适配器级 OpenRouter `heygen/heygen-voice-1-turbo:free` → RIFF WAV 81,774B；2026-12-08 管线级 6 个 TTS_GEN SUCCESS（AUDIO 54–59，3.94–8.419s，pcm_s16le，media_validated=true）；付费变体 402（账户无该模型额度） |
| 五步管线真实出片（R1，配音版） | 已验证（无 BGM） | 2026-12-08 play 11：script→cast→storyboard→assets→compose 全部 done；成片 `media/videos/play11_ep1.mp4`，74.7s/1080x1920/h264+aac/30fps/12.89MB，ffprobe 复核 has_audio=true，HTTP 200；字幕 zh-CN READY；BGM 缺失 |
| OpenRouter TTS 实时目录发现 | 已验证 | `GET /api/v1/audio/speech/models` → 200，44 模型；voice 枚举/response_format 契约映射正确 |
| Windows run_local_worker 独立进程、中断与恢复 | 独立进程部分已验证 | 2026-12-08 play 11：OUTLINE task 6 / EPISODE_SCRIPT task 7 由独立 `run_local_worker` 进程领取并执行成功；中断与恢复未验证 |
| BGM 素材库真实文件（mood 匹配、授权元数据） | | |
| 视频生成（Agnes 关键镜头图生视频） | 已验证（适配器整链，3 镜） | 2026-12-09 R1-B：Play 11 镜头 9/13/24 经 `agnes_video` 适配器真实出片（task_A3XA…/task_hENy…/task_M9u…，各约 250–300s，CostRecord 0）；合成 882.8s，asset #120 `i2v_shots=[9,13,24]`；详见 §6 与 verification-ledger |
| 视频生成（智谱 CogVideoX-Flash 图生视频） | 已验证（上游直调 + 适配器整链 1 镜 + 全量 20 镜合成） | 2026-12-09：t2v 31s/1792x1024、i2v Base64 50.5s/1024x1792、`duration=10` 67s、`size=1080x1920` 均 SUCCESS；适配器整链（model 40，gateway→`CogVideoXVideoAdapter`）55.5s，1,504,351B/1024x1792/5.11s/无音轨，CostRecord #115 total 0 / `video_seconds=5`；商汤预签名 URL 作为 `image_url` 上游拉不到（1210），须转 Base64；免费档带「AI生成」水印；全量 20 镜（R1-C2）TaskRecord 94 / asset #142，`i2v_shots=7–26` 20/20，compose 1088.9s，CostRecord #116–135 total 0；详见 §6A/§6 R1-C2 与 verification-ledger |

## 5. 泛化题材单跑记录（优先级最低，可砍但须声明原因）

| 题材 | 轮次 | 五维评分 | 备注 |
|---|---|---|---|
| 都市情感 | | | |
| 其他（待定） | | | |
| 都市重生（外卖员重生回2000年，Play 12） | 历史跑 2026-12-08（R2 候选） | 待评分 | 完整真实跑：206.7s 成片，LLM agnes-2.5/3.0-flash、图像商汤 provider 12、TTS provider 5；用户 2026-12-09 确认计入 4.2「其他」，评分随 2.1 一并补 |

## 6. 视频对比实验记录（条件：key 到位）

| 镜头 | 动态分镜效果 | 视频生成效果 | 成本对比 | 结论 |
|---|---|---|---|---|
| 9（手机短信，最终剪辑 8.7s 长镜） | Ken Burns；镜内 0.5s→3.5s 帧差均值 0.47，>10 像素占比 ~0% | i2v 成功；同区间帧差均值 16.56，>10 像素占比 ~35–45%；构图漂移明显 | 均 0（免费档；i2v 1 次调用） | 动态显著增强；8.7s 长镜构图漂移/裁切风险最高 |
| 13（幻象） | 帧差均值 0.80，>10 像素 ~0% | 帧差均值 18.27，>10 像素 ~35–45% | 均 0（1 次调用） | 动态显著增强，构图可用性优于 9 |
| 24（真相反转） | 帧差均值 0.00，>10 像素 ~0% | 帧差均值 15.09，>10 像素 ~35–45% | 均 0（1 次调用） | 静态感消除最直观，适合作为关键镜选择 |

> 2026-12-09 R1-B：Play 11 选 [9,13,24] 三镜，`i2v_shots=[9,13,24]` 全命中（无静默降级）；成片 74.7s/1080x1920/h264+aac/15,190,139B，与基线同长；三次 i2v 约 14.7 min。初步结论：B（关键镜头选择器）能有效打破「PPT 感」，但当前默认微运动 prompt 下构图漂移/裁切变化明显；全量 A 的收益/耗时待用户看片后决定。

> 2026-12-09 R1-C（全量竖图 + 链式）：9:16 重生成 20 张图（资产 121–140）+ 20 镜全量 i2v + 5 条链式（9→10、10→11、13→14、20→21、24→25）。compose 3081.2s，asset #141，74.7s/1080x1920/h264+aac/20.7MB，`i2v_shots=[7,8,9,10,11,12,13,14,15,16,17,18,19]`（13/20）；20–26 镜因免费档日限 20 次用尽（429，`x-daily-remaining-requests: 0`，2026-12-10 00:00 +08:00 重置）降级 Ken Burns。镜内帧差：i2v 镜 19.37/44.8%（7）、40.56/73.4%（9）、47.74/77.0%（10）、68.4/87.9%（13）；Ken Burns 镜 20/24 为 0.46/0、0/0。链式接缝 9→10 两侧与镜头 10 原图差异 20.03/23.3，接缝一致。结论：竖图 + 链式显著接近连续视频，但免费档日限使当日只能完成 13/20。

> 2026-12-09 R1-C2（CogVideoX-Flash 全量 20 镜，绕开 Agnes 日限的补跑）：`.local-data/run_cogvideox_compose.py` 以 model 40 / provider 13（`cogvideox`）对镜头 7–26 全量 i2v；20 张远端图先下载并转 720x1260 JPEG Base64 data URI，`COGVIDEOX_POLL_CEILING=600`，i2v 片段独立缓存 `.local-data/i2v_cache_cogvideox/`。compose 1088.9s SUCCESS（TaskRecord 94），asset #142，74.7s/1080x1920/h264+aac/30fps/27,470,007B，`i2v_shots` 20/20（`clip_count=20`），CostRecord #116–135 共 20 条 total 0（免费档）。硬限制（真实观测）：①i2v 产物一律 1024x1792/5.108s/37fps，即便 5 次请求 effective `duration=10`（CostRecord #118/#119/#122/#129/#133）亦为 5.108s，推断图生视频时长固定 5s；`_fit_duration_filter` 对 >5.1s 镜头冻结末帧补齐——镜 9（8.72s）尾部约 3.6s 静帧（帧差 0.36/0%）、镜 20（6.52s）尾部约 1.4s 静帧；②无尾帧能力，5 条链式全部退化为普通 i2v，接缝恢复硬切：边界帧差 9→10 43.57/73.5%、10→11 44.02/78.7%、13→14 61.15/86.9%（#141 Agnes 链式同点 16.88/47.2%、5.70/12.5%、5.45/13.4%）；20→21、24→25 两处 #141 本为 Ken Burns，均硬切（44.26/81.3% vs 44.09/74.6%；84.25/87.6% vs 91.26/88.7%）；③免费档成片带右下角「AI生成」水印（3.0s/63.0s 抽帧确认，水印由上游烧录，合成后无法去除）。镜内动态（同窗口 0.4s→3.9s，270x480 灰度帧差）：镜 9 19.65/46.2%（#141 Agnes 40.05/70.2%）、镜 13 30.84/70.2%（Agnes 63.52/84.1%）、镜 24 19.36/37.2%（#141 为 Ken Burns 0/0）、镜 20 33.17/67.7%（#141 Ken Burns 0.61/0%）；全片逐秒运动曲线在 45–74s 段由 #141 的近静止（0–15）提升到 6–45。耗时/成本：20 镜 18.1min（#141 51.4min），0 元，无日限（仅约 3 并发任务上限，串行管线不受影响）。结论：覆盖率与速度显著优于 Agnes 当日受限跑，动态真实可见但幅度约为 Agnes 的 0.5–0.8；长镜冻结与全片水印是主要质量代价，链式连续性丢失。

### 6A. 免费模型能力探针（2026-12-09）

| 探针 | 条件 | 结果 | 结论 |
|---|---|---|---|
| 强运镜 prompt | 镜头 9，4s，同一首帧；prompt 描述手指滑动/屏幕微光/眼神变化 | 264s，720x720 4.46s 444KB；镜内 0.5→3.5s 帧差 14.4/28.2%，同镜 B 默认 prompt 16.56/35.2%；画面只有手机缓慢漂移，无手指动作 | prompt 遵循弱；强 prompt 未增加运动，不能靠提示词把静图变成表演 |
| 首帧→尾帧链式 | 镜头 9 首帧 → 镜头 10 图作 `last_frame`，4s | 185s，720x720 4.46s 697KB；尾帧 vs 镜头 10 原图 3.82/6.1%，vs 镜头 9 62.52/81.0%；约 3.0s 处快速 morph 并出现鬼影 | 链式可行：尾帧命中下一镜构图；但过渡是 morph，不是表演；短镜（<4s）在剪辑时长内到不了尾帧 |
| 9:16 图像 | 模型 34，`aspect_ratio=9:16`，`response_format=url` | 19s，1024x1792，公开 OSS URL；不带 response_format 时返回 b64 字节 | 图像模型支持竖图；R1 方图是生成时 `effective_params` 为空（未吃到 9:16）；URL 为 24h SigV4 预签名（本批 2026-12-10 12:19–12:27 +08:00 过期），过期后补跑须重生成 |
| 9:16 首帧 i2v | 用上一步竖图 URL 作首帧，4s | 202s，720x1260 h264 4.46s 655KB；画面有可见的眼部/头部动作 | 视频输出跟随竖图比例（不再是 720x720）；竖图首帧能产生更自然的表演动作，但新图构图与 R1 原图不同（同一 prompt 重新生成） |
| CogVideoX-Flash t2v（智谱，provider 13） | 纯文生视频，prompt=夜色女子看手机 | 31s，1792x1024 h264 5.11s 37fps 1,495,117B，无音轨；右下角「AI生成」水印 | 免费档可用；默认横屏 5s；带水印 |
| CogVideoX-Flash i2v（Base64） | 镜头 9 竖图缩至 720x1260 JPEG（52,718B → base64 70,292B），`image_url`=纯 Base64 / `data:image/jpeg;base64,...` | 50.5s / 58.7s，均 1024x1792 h264 5.11s 37fps，无音轨；构图与首帧一致，眼部/头部有动作；带「AI生成」水印 | 两种 Base64 形态均可用；输出跟随竖图比例（1024x1792） |
| CogVideoX-Flash i2v（公网预签名 URL） | `image_url`=商汤 OSS 1024x1792 PNG 预签名 URL | 创建 200 后任务 FAIL，`error.code=1210 API 调用参数有误` | 上游拉不到该预签名 URL；本项目远端图须先转 Base64 再传 |
| CogVideoX-Flash 并发限流 | 连续创建第 4 个任务 | 429 `error.code=1302 您的账户已达到速率限制` | 约 3 个并发任务上限；管线串行调用不受影响 |

> 产物：`.local-data/probe_motion_shot9.mp4`、`.local-data/probe_chain_shot9_to_10.mp4`、`.local-data/probe_image_916*.png`、`.local-data/probe_vertical_i2v.mp4`、`.local-data/probe_cogvideox*.mp4`（含适配器整链 `probe_cogvideox_adapter_shot9.mp4`）。

## 7. MVP 期间触到的 harness 能力使用记录（处置判据证据）

> 每用到一次已实现的 harness 能力（提案/审批/计划/记忆/技能/多 agent/事件日志…）记一行；
> 没被用到的在结论段就是「包袱/待证」候选。

| 能力 | 用到? | 对成片有贡献? | 备注 |
|---|---|---|---|
| 提案/审批流 | | | |
| planning（advisory） | | | |
| 记忆（L1-L4） | | | |
| 技能（builtin skills） | | | |
| 多 agent 协作 | | | |
| 事件日志/恢复 | | | |
| 视觉质检 | | | |
| 成本/预算控制 | | | |

## 8. 捷径登记表（「MVP 临时待拆」）

| 位置 | 捷径内容 | 拆除/转正（结论段处理） |
|---|---|---|
| `AIModel#17/18`（heygen）capabilities | `response_format` 标 `required: true` + `default: "pcm"`（上游实际非必填；目的是让参数协商自动补 `pcm`，触发适配器 PCM→WAV 封装——管线派发 TTS 目前不传格式参数） | 正式方案：管线显式传 `response_format`（来自 VoiceProfile/配方）或适配器按契约枚举自动封装；届时还原契约 |
| `AIModel#18` `:free` 变体 | 手填导入（不在 OpenRouter 实时目录清单内） | 若上游目录后续包含 `:free` 变体则改走发现导入 |
| `Play.gen_params.video_shot_ids`（MVP 3.2 B） | 按镜头图生视频选择器；无迁移、无前端，仅合成消费，实际结果记 `metadata.i2v_shots` | 若 3.3 结论保留，转正为 `Shot.video_enabled` 或等价字段（含迁移/序列化/前端）并在 5.5 拆除本捷径；不保留则删除键与相关分支 |
| `.local-data/regenerate_vertical_images.py`（MVP 3.4a） | 绕过 `generate_image` 任务直接调 IMAGE 适配器（`aspect_ratio=9:16` + `response_format=url`），手工创建新 IMAGE 资产并更新当前图；复用前校验 URL，过期/临期（<100min）自动强制重生成（2026-12-09） | 正式方案把 `response_format` 接入生成任务/模型契约（或图像模型默认返回 URL），删除一次性脚本；5.5 处置 |
| `ShotDirecting.reference_frames.last` = 下一镜图（MVP 3.4b） | 用导演台尾帧实现跨镜头链式过渡；数据仅本实验 | 正式方案若保留连续模式，需在管线/配方显式表达「镜头链」并处理 <4s 镜头；否则实验后删除绑定 |
