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

> 免费模型（2026-12-08 用户提供）：文生图 `agnes-image-2.0-flash` / `agnes-image-2.1-flash` / `agnes-image-2.5-flash`；文生视频 `agnes-video-2.5-flash`。R1 图像使用 `agnes-image-2.5-flash`（免费档）。

## 2. 五维评分表（每轮看完必填）

通过线：总分 ≥18/25 且无单项 ≤2。连续两轮不涨分 → 砍范围出结论。

| 轮次 | 剧本 | 角色一致性 | 画面观感 | 配音 | 节奏 | 总分 | 通过? |
|---|---|---|---|---|---|---|---|
| R1 | | | | | | | |

## 3. 尬点清单（镜号 + 一句话，逐轮追加）

| 轮次 | 镜号 | 尬点描述 | 归因猜测（提示词/参数/约束/模型/代码） |
|---|---|---|---|
| R1 | | | |

## 4. 台账销账记录（跑到的项按三态更新 verification-ledger.md，这里留索引）

| 台账项 | MVP 内状态 | 证据（命令/路径/日期） |
|---|---|---|
| 真实 LLM / 图像 / TTS 供应商调用 | LLM/TTS/图像已验证；视频未验证 | LLM：2026-12-08 `agnes-2.5-flash`（provider 3）OUTLINE/EPISODE_SCRIPT/STORYBOARD 成功；图像：2026-12-08 `agnes-image-2.5-flash`（provider 11）定妆照 2 + 分镜图 20，远程 PNG URL 200；TTS：2026-12-07 适配器级 OpenRouter `heygen/heygen-voice-1-turbo:free` → RIFF WAV 81,774B；2026-12-08 管线级 6 个 TTS_GEN SUCCESS（AUDIO 54–59，3.94–8.419s，pcm_s16le，media_validated=true）；付费变体 402（账户无该模型额度） |
| 五步管线真实出片（R1，配音版） | 已验证（无 BGM） | 2026-12-08 play 11：script→cast→storyboard→assets→compose 全部 done；成片 `media/videos/play11_ep1.mp4`，74.7s/1080x1920/h264+aac/30fps/12.89MB，ffprobe 复核 has_audio=true，HTTP 200；字幕 zh-CN READY；BGM 缺失 |
| OpenRouter TTS 实时目录发现 | 已验证 | `GET /api/v1/audio/speech/models` → 200，44 模型；voice 枚举/response_format 契约映射正确 |
| Windows run_local_worker 独立进程、中断与恢复 | 独立进程部分已验证 | 2026-12-08 play 11：OUTLINE task 6 / EPISODE_SCRIPT task 7 由独立 `run_local_worker` 进程领取并执行成功；中断与恢复未验证 |
| BGM 素材库真实文件（mood 匹配、授权元数据） | | |
| 视频生成（Agnes 关键镜头图生视频） | 已验证（适配器整链，3 镜） | 2026-12-09 R1-B：Play 11 镜头 9/13/24 经 `agnes_video` 适配器真实出片（task_A3XA…/task_hENy…/task_M9u…，各约 250–300s，CostRecord 0）；合成 882.8s，asset #120 `i2v_shots=[9,13,24]`；详见 §6 与 verification-ledger |

## 5. 泛化题材单跑记录（优先级最低，可砍但须声明原因）

| 题材 | 轮次 | 五维评分 | 备注 |
|---|---|---|---|
| 都市情感 | | | |
| 其他（待定） | | | |

## 6. 视频对比实验记录（条件：key 到位）

| 镜头 | 动态分镜效果 | 视频生成效果 | 成本对比 | 结论 |
|---|---|---|---|---|
| 9（手机短信，最终剪辑 8.7s 长镜） | Ken Burns；镜内 0.5s→3.5s 帧差均值 0.47，>10 像素占比 ~0% | i2v 成功；同区间帧差均值 16.56，>10 像素占比 ~35–45%；构图漂移明显 | 均 0（免费档；i2v 1 次调用） | 动态显著增强；8.7s 长镜构图漂移/裁切风险最高 |
| 13（幻象） | 帧差均值 0.80，>10 像素 ~0% | 帧差均值 18.27，>10 像素 ~35–45% | 均 0（1 次调用） | 动态显著增强，构图可用性优于 9 |
| 24（真相反转） | 帧差均值 0.00，>10 像素 ~0% | 帧差均值 15.09，>10 像素 ~35–45% | 均 0（1 次调用） | 静态感消除最直观，适合作为关键镜选择 |

> 2026-12-09 R1-B：Play 11 选 [9,13,24] 三镜，`i2v_shots=[9,13,24]` 全命中（无静默降级）；成片 74.7s/1080x1920/h264+aac/15,190,139B，与基线同长；三次 i2v 约 14.7 min。初步结论：B（关键镜头选择器）能有效打破「PPT 感」，但当前默认微运动 prompt 下构图漂移/裁切变化明显；全量 A 的收益/耗时待用户看片后决定。

> 2026-12-09 R1-C（全量竖图 + 链式）：9:16 重生成 20 张图（资产 121–140）+ 20 镜全量 i2v + 5 条链式（9→10、10→11、13→14、20→21、24→25）。compose 3081.2s，asset #141，74.7s/1080x1920/h264+aac/20.7MB，`i2v_shots=[7,8,9,10,11,12,13,14,15,16,17,18,19]`（13/20）；20–26 镜因免费档日限 20 次用尽（429，`x-daily-remaining-requests: 0`，2026-12-10 00:00 +08:00 重置）降级 Ken Burns。镜内帧差：i2v 镜 19.37/44.8%（7）、40.56/73.4%（9）、47.74/77.0%（10）、68.4/87.9%（13）；Ken Burns 镜 20/24 为 0.46/0、0/0。链式接缝 9→10 两侧与镜头 10 原图差异 20.03/23.3，接缝一致。结论：竖图 + 链式显著接近连续视频，但免费档日限使当日只能完成 13/20。

### 6A. 免费模型能力探针（2026-12-09）

| 探针 | 条件 | 结果 | 结论 |
|---|---|---|---|
| 强运镜 prompt | 镜头 9，4s，同一首帧；prompt 描述手指滑动/屏幕微光/眼神变化 | 264s，720x720 4.46s 444KB；镜内 0.5→3.5s 帧差 14.4/28.2%，同镜 B 默认 prompt 16.56/35.2%；画面只有手机缓慢漂移，无手指动作 | prompt 遵循弱；强 prompt 未增加运动，不能靠提示词把静图变成表演 |
| 首帧→尾帧链式 | 镜头 9 首帧 → 镜头 10 图作 `last_frame`，4s | 185s，720x720 4.46s 697KB；尾帧 vs 镜头 10 原图 3.82/6.1%，vs 镜头 9 62.52/81.0%；约 3.0s 处快速 morph 并出现鬼影 | 链式可行：尾帧命中下一镜构图；但过渡是 morph，不是表演；短镜（<4s）在剪辑时长内到不了尾帧 |
| 9:16 图像 | 模型 34，`aspect_ratio=9:16`，`response_format=url` | 19s，1024x1792，公开 OSS URL；不带 response_format 时返回 b64 字节 | 图像模型支持竖图；R1 方图是生成时 `effective_params` 为空（未吃到 9:16）；URL 为 24h SigV4 预签名（本批 2026-12-10 12:19–12:27 +08:00 过期），过期后补跑须重生成 |
| 9:16 首帧 i2v | 用上一步竖图 URL 作首帧，4s | 202s，720x1260 h264 4.46s 655KB；画面有可见的眼部/头部动作 | 视频输出跟随竖图比例（不再是 720x720）；竖图首帧能产生更自然的表演动作，但新图构图与 R1 原图不同（同一 prompt 重新生成） |

> 产物：`.local-data/probe_motion_shot9.mp4`、`.local-data/probe_chain_shot9_to_10.mp4`、`.local-data/probe_image_916*.png`、`.local-data/probe_vertical_i2v.mp4`。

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
