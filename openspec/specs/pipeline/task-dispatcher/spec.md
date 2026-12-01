# pipeline/task-dispatcher Specification

## Purpose
定义事件驱动的 Task Dispatcher——监听实体状态变化，检查依赖就绪后派发下游 Celery 任务，使用 group/chord 实现并行编排。

## Requirements

### Requirement: 事件驱动派发

系统 SHALL 在实体（Play / Episode / Shot / Asset）status 变化时触发对应的事件 handler。Handler SHALL 检查该实体的下游依赖是否就绪，就绪则通过统一的任务提交接口派发对应任务并创建 TaskRecord 记录。shared 模式 SHALL 使用现有 Celery 任务和 broker；local 模式 SHALL 使用持久化本地执行器。两种模式 SHALL 复用同一任务业务逻辑，且 SHALL 支持有限重试、超时/取消及恢复语义。重试进行中 SHALL NOT 将 TaskRecord 标记为 FAILED（仅最终失败标记），以避免重试中途的状态闪烁与误判卡死。

#### Scenario: Outline 完成派发分集剧本

- **WHEN** Play 的 outline Asset status 变为 READY，且 audit_mode 允许继续
- **THEN** Dispatcher 为每个 Episode 提交 episode_script 任务，创建对应 TaskRecord；shared 模式使用 Celery 并行派发

#### Scenario: 分镜就绪派发素材生成

- **WHEN** 某 Shot 的 storyboard Asset status 变为 READY
- **THEN** Dispatcher 为该 Shot 提交 image_gen 和 tts_gen 任务，shared 模式可并行执行，local 模式按本地并发上限执行

#### Scenario: 某集素材全部就绪派发视频合成

- **WHEN** 某 Episode 下所有 Shot 的 image 和 audio Asset 均 status=READY，且该 Episode 已有 READY 的 zh-CN 字幕轨
- **THEN** Dispatcher 提交该 Episode 的 video_compose 任务，依赖全部就绪后仅生成一个有效任务

#### Scenario: 素材齐备但无字幕轨先派发字幕生成

- **WHEN** 某 Episode 下所有 Shot 的 image 和 audio Asset 均 status=READY，且该 Episode 无 READY 的 zh-CN 字幕轨
- **THEN** Dispatcher 派发该 Episode 的 subtitle_gen 任务（不派发 video_compose）

#### Scenario: 字幕轨就绪后派发视频合成

- **WHEN** 某 Episode 的 zh-CN 字幕轨 status=READY，且其 image/audio 素材已全部就绪
- **THEN** Dispatcher 提交该 Episode 的 video_compose 任务

#### Scenario: 瞬时故障自动重试

- **WHEN** `generate_episode_script` 命中 LLM 503
- **THEN** 当前执行器按有限重试策略重试，TaskRecord 在重试中不为 FAILED；shared 保持既有 Celery autoretry 行为

#### Scenario: hung 任务被 time_limit 杀掉

- **WHEN** i2v 网关调用或 ffmpeg 编码挂起超过配置上限
- **THEN** 当前执行器终止任务并释放槽位，不重复提交非幂等模型生成

### Requirement: TaskRecord 生命周期

系统 SHALL 为每个派发的任务创建 TaskRecord（status=PENDING）。任务开始执行时更新为 RUNNING，成功为 SUCCESS，失败为 FAILED，重试为 RETRYING。TaskRecord SHALL 保留 `celery_task_id` 兼容 shared 模式的 Celery 端关联；local 模式 SHALL 记录稳定的本地执行标识，SHALL NOT 将 Celery 字段伪装为真实 broker 消息 ID。

#### Scenario: 任务状态流转

- **WHEN** image_gen 任务被派发
- **THEN** 创建 TaskRecord status=PENDING，并按当前执行器记录真实传输标识

- **WHEN** 任务开始执行
- **THEN** TaskRecord.status 更新为 RUNNING, started_at 记录

- **WHEN** 任务成功完成
- **THEN** TaskRecord.status 更新为 SUCCESS, completed_at 记录, output_summary 填入

### Requirement: 依赖就绪检查

系统 SHALL 在派发下游任务前检查上游依赖是否就绪。例如派发 image_gen 前检查 storyboard Asset 是否 READY，派发 video_compose 前检查该集所有 image 和 audio Asset 是否 READY。

#### Scenario: 依赖未就绪不派发

- **WHEN** Shot 的 storyboard Asset 仍为 GENERATING
- **THEN** Dispatcher 不派发 image_gen 任务，等待 storyboard READY 后再派发

### Requirement: 消息发送失败可重派

系统 SHALL 在 Celery 消息发送失败（broker 不可用，`send_task` 返回 None）时，将该 TaskRecord 标记为 FAILED 并记录原因；FAILED 记录不得被当作进行中任务而阻塞后续派发，broker 恢复后系统 SHALL 可重新派发。

#### Scenario: 发送失败标记为失败

- **WHEN** broker 不可用，`send_task` 返回 None
- **THEN** 对应 TaskRecord status 变为 FAILED，error_message 记录发送失败原因

#### Scenario: 失败记录不阻塞重派

- **WHEN** 某集存在 FAILED 的消息发送失败记录，broker 已恢复
- **THEN** 后续触发可重新派发该任务，创建新的 PENDING TaskRecord
