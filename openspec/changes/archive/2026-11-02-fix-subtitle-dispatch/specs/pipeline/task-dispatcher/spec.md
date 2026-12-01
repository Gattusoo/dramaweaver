# Spec Delta

## MODIFIED Requirements

### Requirement: 事件驱动派发

系统 SHALL 在实体（Play / Episode / Shot / Asset）status 变化时触发对应的事件 handler。Handler SHALL 检查该实体的下游依赖是否就绪，就绪则派发对应的 Celery 任务，并创建 TaskRecord 记录。

#### Scenario: Outline 完成派发分集剧本

- **WHEN** Play 的 outline Asset status 变为 READY，且 audit_mode 允许继续
- **THEN** Dispatcher 为每个 Episode 派发 episode_script Celery 任务（并行 group），创建对应 TaskRecord

#### Scenario: 分镜就绪派发素材生成

- **WHEN** 某 Shot 的 storyboard Asset status 变为 READY
- **THEN** Dispatcher 为该 Shot 并行派发 image_gen 和 tts_gen 任务

#### Scenario: 某集素材全部就绪派发视频合成

- **WHEN** 某 Episode 下所有 Shot 的 image 和 audio Asset 均 status=READY，且该 Episode 已有 READY 的 zh-CN 字幕轨
- **THEN** Dispatcher 派发该 Episode 的 video_compose 任务（chord 汇总）

#### Scenario: 素材齐备但无字幕轨先派发字幕生成

- **WHEN** 某 Episode 下所有 Shot 的 image 和 audio Asset 均 status=READY，且该 Episode 无 READY 的 zh-CN 字幕轨
- **THEN** Dispatcher 派发该 Episode 的 subtitle_gen 任务（不派发 video_compose）

#### Scenario: 字幕轨就绪后派发视频合成

- **WHEN** 某 Episode 的 zh-CN 字幕轨 status=READY，且其 image/audio 素材已全部就绪
- **THEN** Dispatcher 派发该 Episode 的 video_compose 任务
