# Spec Delta

## MODIFIED Requirements

### Requirement: 事件驱动派发

系统 SHALL 在实体（Play / Episode / Shot / Asset）status 变化时触发对应的事件 handler。Handler SHALL 检查该实体的下游依赖是否就绪，就绪则派发对应的 Celery 任务，并创建 TaskRecord 记录。流水线 `@shared_task` SHALL 声明 `autoretry_for`（覆盖网关错误、超时等瞬时故障）、`max_retries`（有限次）、`soft_time_limit`/`time_limit`（兜底杀 hung 任务）。`send_task` SHALL 透传重试与超时选项。重试进行中 SHALL NOT 将 TaskRecord 标记为 FAILED（仅最终失败标记），以避免重试中途的状态闪烁与误判卡死。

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

#### Scenario: 瞬时故障自动重试

- **WHEN** `generate_episode_script` 命中 LLM 503
- **THEN** task 按 `autoretry_for`/`max_retries` 自动重试，TaskRecord 在重试中不为 FAILED

#### Scenario: hung 任务被 time_limit 杀掉

- **WHEN** i2v 网关调用或 ffmpeg 编码挂起
- **THEN** Celery `time_limit` 兜底终止，释放 worker 槽位
