# data-model/operations Specification

## Purpose
定义运营追踪体系——TaskRecord（Celery 任务记录）、ReviewLog（人工审核记录）、CostRecord（费用明细与用量快照）、SubtitleTrack（多语言字幕）、DistributionChannel（发布渠道配置）、Publication（发布记录），支撑任务可追溯、审核可记录、成本可统计、字幕可翻译、发布可分发。

## Requirements

### Requirement: TaskRecord 任务记录

系统 SHALL 为每个 Celery 异步任务创建 TaskRecord 记录，包含 play / episode / scene / shot / asset FK（定位任务在生产树中的位置）、task_type（OUTLINE / EPISODE_SCRIPT / STORYBOARD / CHARACTER_REF / IMAGE_GEN / TTS_GEN / BGM_SELECT / VIDEO_COMPOSE / PUBLISH）、celery_task_id（Celery 返回的 task id）、status（PENDING / RUNNING / SUCCESS / FAILED / RETRYING / CANCELLED）、ai_provider FK（实际使用的供应商）、ai_model（实际使用的模型名）、input_summary / output_summary（JSON 快照）、error_message、retry_count、cost、started_at / completed_at。

#### Scenario: 记录大纲生成任务

- **WHEN** 系统派发大纲生成任务到 Celery
- **THEN** 创建 TaskRecord，task_type=OUTLINE，status=PENDING，关联 play 但 episode/scene/shot 为 null，celery_task_id 填入 Celery 返回值

#### Scenario: 任务完成后更新

- **WHEN** 大纲生成任务成功完成
- **THEN** TaskRecord.status 更新为 SUCCESS，output_summary 填入产出摘要，ai_provider 和 ai_model 记录实际使用的供应商和模型，completed_at 记录完成时间

#### Scenario: 记录失败与重试

- **WHEN** 图片生成任务第 2 次失败，触发重试
- **THEN** TaskRecord.status 更新为 RETRYING，retry_count=2，error_message 记录失败原因

### Requirement: ReviewLog 审核记录

系统 SHALL 在人工审核检查点创建 ReviewLog 记录，包含 play FK、review_point（OUTLINE / EPISODE_SCRIPT / CHARACTER_REF / ASSETS / COMPLETED）、episode FK（审核哪一集，大纲级审核时为 null）、reviewer FK（审核人）、decision（APPROVED / REJECTED / MODIFIED）、comment（审核意见）、modifications（JSON：用户修改内容的 diff）、created_at。

#### Scenario: 审核通过大纲

- **WHEN** 用户在关键节点审核模式下审核大纲，选择 APPROVED
- **THEN** 创建 ReviewLog，review_point=OUTLINE，decision=APPROVED，流水线继续进入分集剧本生成

#### Scenario: 审核拒绝并修改

- **WHEN** 用户审核 Episode 3 的剧本，选择 MODIFIED 并修改了部分对白
- **THEN** 创建 ReviewLog，review_point=EPISODE_SCRIPT，episode FK 指向 Episode 3，decision=MODIFIED，modifications 记录修改的 diff，该集剧本 Asset 更新为修改后版本

### Requirement: CostRecord 费用明细

系统 SHALL 为每次 AI API 调用创建 CostRecord 记录，包含 play FK、task_record FK（关联触发的任务）、provider FK、model（模型名）、provider_type（LLM / TTS / IMAGE / VIDEO）、usage（JSON：input_tokens / output_tokens / image_count / audio_seconds / video_seconds）、unit_cost（单价快照）、total_cost（本次总费用）、currency（CNY / USD）。CostRecord SHALL 支持按 play 聚合查询总费用和按 provider / model 分组统计。

#### Scenario: 记录 LLM 调用费用

- **WHEN** DeepSeek-V3 调用完成，消耗 input_tokens=3500、output_tokens=1200
- **THEN** 创建 CostRecord，usage={"input_tokens": 3500, "output_tokens": 1200}，unit_cost 取自 AIModel.cost_config，total_cost = 3500/1000 * 0.001 + 1200/1000 * 0.002 = 0.0059 CNY

#### Scenario: 按 Play 聚合费用

- **WHEN** 查询 Play A 的总费用
- **THEN** 系统聚合该 Play 下所有 CostRecord 的 total_cost，返回总和及按 provider / model 分组的明细

### Requirement: SubtitleTrack 字幕与翻译

系统 SHALL 支持 SubtitleTrack 实体，关联 Episode，包含 language（语言代码如 zh-CN / en-US / vi-VN）、source_type（AUTO：从 TTS 对白自动生成 / MANUAL：人工编写 / TRANSLATION：LLM 翻译）、status（PENDING / GENERATING / REVIEW / READY / SUPERSEDED）、asset FK（实际 .srt / .vtt 文件）、subtitle_data（JSON 内联字幕内容，便于前端预览编辑：[{start, end, text}]）、review_count。翻译类型 SubtitleTrack SHALL 依赖对应语言的已审核 SubtitleTrack 作为翻译源。

#### Scenario: 自动生成中文字幕

- **WHEN** Episode 1 的所有 TTS 对白 Asset 就绪
- **THEN** 系统创建 SubtitleTrack language=zh-CN、source_type=AUTO、status=PENDING，从对白文本生成字幕

#### Scenario: 翻译英文字幕

- **WHEN** 中文字幕 SubtitleTrack status=READY，用户请求翻译英文
- **THEN** 系统创建 SubtitleTrack language=en-US、source_type=TRANSLATION、status=PENDING，以中文字幕为翻译源，通过 LLM 翻译

#### Scenario: 字幕审核编辑

- **WHEN** 用户编辑 SubtitleTrack 的 subtitle_data 中的某条字幕文本
- **THEN** SubtitleTrack.status 更新为 REVIEW，review_count 递增，subtitle_data 保存修改

### Requirement: DistributionChannel 发布渠道

系统 SHALL 支持 DistributionChannel 实体，记录发布平台配置，包含 name（抖音 / 快手 / 视频号 / B站 / YouTube）、platform（平台标识 douyin / kuaishou / wechat / bilibili / youtube）、api_config（JSON：app_id / app_secret / callback_url）、format_requirements（JSON：aspect_ratio / max_duration / max_title_length / supported_tags）、is_active。

#### Scenario: 配置抖音发布渠道

- **WHEN** 管理员创建 DistributionChannel name="抖音"、platform=douyin、format_requirements={"aspect_ratio": "9:16", "max_duration": 300}
- **THEN** DistributionChannel 记录创建成功，is_active 初始为 true

### Requirement: Publication 发布记录

系统 SHALL 支持 Publication 实体，记录单集发布到特定渠道的记录，包含 episode FK、channel FK、status（PENDING / UPLOADING / REVIEWING / PUBLISHED / REJECTED / FAILED）、video_asset FK（发布的视频版本）、subtitle_track FK（附带的字幕）、title（平台标题）、description、tags（JSON 数组）、cover_url、platform_video_id（平台返回的视频 ID）、platform_url（播放链接）、reject_reason（平台审核拒绝原因）、published_at。

#### Scenario: 发布单集到抖音

- **WHEN** 用户将 Episode 1 的成品视频发布到抖音渠道
- **THEN** 创建 Publication，status=PENDING，video_asset 指向该集 READY 状态的 VIDEO Asset，channel 指向抖音 DistributionChannel

#### Scenario: 平台审核中

- **WHEN** 抖音平台接收视频后返回审核中状态
- **THEN** Publication.status 更新为 REVIEWING

#### Scenario: 发布成功

- **WHEN** 抖音平台审核通过并上线
- **THEN** Publication.status 更新为 PUBLISHED，platform_video_id 和 platform_url 填入平台返回值，published_at 记录发布时间

#### Scenario: 发布被拒

- **WHEN** 抖音平台审核拒绝
- **THEN** Publication.status 更新为 REJECTED，reject_reason 填入拒绝原因
