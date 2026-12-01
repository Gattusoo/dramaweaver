# Spec Delta

## Purpose

定义事件驱动的 Task Dispatcher——监听实体状态变化，检查依赖就绪后派发下游 Celery 任务，使用 group/chord 实现并行编排。

## ADDED Requirements

### Requirement: 事件驱动派发

系统 SHALL 在实体（Play / Episode / Shot / Asset）status 变化时触发对应的事件 handler。Handler SHALL 检查该实体的下游依赖是否就绪，就绪则派发对应的 Celery 任务，并创建 TaskRecord 记录。

#### Scenario: Outline 完成派发分集剧本

- **WHEN** Play 的 outline Asset status 变为 READY，且 audit_mode 允许继续
- **THEN** Dispatcher 为每个 Episode 派发 episode_script Celery 任务（并行 group），创建对应 TaskRecord

#### Scenario: 分镜就绪派发素材生成

- **WHEN** 某 Shot 的 storyboard Asset status 变为 READY
- **THEN** Dispatcher 为该 Shot 并行派发 image_gen 和 tts_gen 任务

#### Scenario: 某集素材全部就绪派发视频合成

- **WHEN** 某 Episode 下所有 Shot 的 image 和 audio Asset 均 status=READY
- **THEN** Dispatcher 派发该 Episode 的 video_compose 任务（chord 汇总）

### Requirement: TaskRecord 生命周期

系统 SHALL 为每个派发的 Celery 任务创建 TaskRecord（status=PENDING）。任务开始执行时更新为 RUNNING，成功为 SUCCESS，失败为 FAILED，重试为 RETRYING。TaskRecord SHALL 记录 celery_task_id 用于关联 Celery 端状态。

#### Scenario: 任务状态流转

- **WHEN** image_gen 任务被派发
- **THEN** 创建 TaskRecord status=PENDING, celery_task_id 填入

- **WHEN** 任务开始执行
- **THEN** TaskRecord.status 更新为 RUNNING, started_at 记录

- **WHEN** 任务成功完成
- **THEN** TaskRecord.status 更新为 SUCCESS, completed_at 记录, output_summary 填入

### Requirement: 依赖就绪检查

系统 SHALL 在派发下游任务前检查上游依赖是否就绪。例如派发 image_gen 前检查 storyboard Asset 是否 READY，派发 video_compose 前检查该集所有 image 和 audio Asset 是否 READY。

#### Scenario: 依赖未就绪不派发

- **WHEN** Shot 的 storyboard Asset 仍为 GENERATING
- **THEN** Dispatcher 不派发 image_gen 任务，等待 storyboard READY 后再派发
