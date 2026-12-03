## MODIFIED Requirements

### Requirement: 事件驱动派发

系统 SHALL 在实体（Play / Episode / Shot / Asset）status 变化时触发对应的事件 handler。Handler SHALL 先推进该实体的状态投影（如 `Play`/`Episode` 状态），再检查该实体的下游依赖是否就绪；仅当 `Play.gen_params.auto_advance` 为 `true` 或字段缺失（历史项目 legacy 行为）时，才通过统一的任务提交接口派发对应下游任务并创建 TaskRecord 记录。`auto_advance=false` 时 Handler SHALL 只推进状态，SHALL NOT 派发下游任务，SHALL NOT 调用 `should_pause`/`apply_pause` 产生 `PAUSED_AT_*` 状态；创作者 flow 的显式 `POST /api/plays/{id}/flow/{step}/run/` SHALL 仍可派发当前步骤任务，不受该门控影响。`auto_advance=true` 时现有 `audit_mode` 检查点语义不变。shared 模式 SHALL 使用现有 Celery 任务和 broker；local 模式 SHALL 使用持久化本地执行器。两种模式 SHALL 复用同一任务业务逻辑，且 SHALL 支持有限重试、超时/取消及恢复语义。重试进行中 SHALL NOT 将 TaskRecord 标记为 FAILED（仅最终失败标记），以避免重试中途的状态闪烁与误判卡死。`auto_advance` 切换 SHALL NOT 自动派发、重跑或取消任何任务。

#### Scenario: Outline 完成派发分集剧本

- **WHEN** Play 的 outline Asset status 变为 READY，`auto_advance` 为 true 或缺失，且 audit_mode 允许继续
- **THEN** Handler 为每个 Episode 提交 episode_script 任务，创建对应 TaskRecord；shared 模式使用 Celery 并行派发

#### Scenario: 关闭自动推进只更新状态

- **WHEN** Play 的 outline Asset 变为 READY 且 `auto_advance=false`
- **THEN** Play 状态推进到 SCRIPTING，但不创建 EPISODE_SCRIPT TaskRecord；后续由 flow run 显式派发

#### Scenario: 关闭自动推进不产生审核暂停

- **WHEN** `auto_advance=false` 且 Play.audit_mode=KEY_CHECKPOINTS，outline Asset 变为 READY
- **THEN** 不进入 PAUSED_AT_OUTLINE，不调用 apply_pause；flow 步骤继续由 run 驱动

#### Scenario: 分镜就绪派发素材生成

- **WHEN** 某 Shot 的 storyboard Asset status 变为 READY，且 `auto_advance` 为 true 或缺失
- **THEN** Handler 为该 Shot 提交 image_gen 和 tts_gen 任务，shared 模式可并行执行，local 模式按本地并发上限执行

#### Scenario: 关闭自动推进不派发素材

- **WHEN** 某 Shot 的 storyboard Asset 变为 READY 且 `auto_advance=false`
- **THEN** 不创建 IMAGE_GEN/TTS_GEN TaskRecord；flow 的 assets 步骤保持 ready，等待显式运行

#### Scenario: 某集素材全部就绪派发视频合成

- **WHEN** 某 Episode 下所有 Shot 的 image 和 audio Asset 均 status=READY，该 Episode 已有 READY 的 zh-CN 字幕轨，且 `auto_advance` 为 true 或缺失
- **THEN** Handler 提交该 Episode 的 video_compose 任务，依赖全部就绪后仅生成一个有效任务

#### Scenario: 关闭自动推进不派发合成

- **WHEN** 某 Episode 素材与字幕轨全部就绪且 `auto_advance=false`
- **THEN** 不派发 SUBTITLE_GEN/VIDEO_COMPOSE；Episode 状态可推进到 ASSET_GEN，compose 等待显式运行

#### Scenario: 关闭自动推进不补派失效成片

- **WHEN** 成片 VIDEO READY 且 `auto_advance=false`，但成片基于已失效/换新的素材
- **THEN** 只更新 Episode COMPLETED 与 `video_url`，不补派 VIDEO_COMPOSE；由 flow compose 显式重跑

#### Scenario: 素材齐备但无字幕轨先派发字幕生成

- **WHEN** 某 Episode 下所有 Shot 的 image 和 audio Asset 均 status=READY，且该 Episode 无 READY 的 zh-CN 字幕轨，`auto_advance` 为 true 或缺失
- **THEN** Handler 派发该 Episode 的 subtitle_gen 任务（不派发 video_compose）

#### Scenario: 字幕轨就绪后派发视频合成

- **WHEN** 某 Episode 的 zh-CN 字幕轨 status=READY，其 image/audio 素材已全部就绪，且 `auto_advance` 为 true 或缺失
- **THEN** Handler 提交该 Episode 的 video_compose 任务

#### Scenario: 历史项目兼容

- **WHEN** Play.gen_params 不含 `auto_advance`，outline Asset 变为 READY
- **THEN** 按 legacy `true` 派发下游，现有全自动链路与测试不回归

#### Scenario: 显式 flow run 不受门控

- **WHEN** `auto_advance=false`，用户调用 `POST /api/plays/{id}/flow/script/run/`
- **THEN** 系统可派发当前步骤的 OUTLINE/EPISODE_SCRIPT 任务，不等待自动事件

#### Scenario: 切换开关不产生任务

- **WHEN** 用户 PATCH `auto_advance` 从 false 到 true 或反向
- **THEN** 不创建 TaskRecord、不重跑、不取消任何任务

#### Scenario: 瞬时故障自动重试

- **WHEN** `generate_episode_script` 命中 LLM 503
- **THEN** 当前执行器按有限重试策略重试，TaskRecord 在重试中不为 FAILED；shared 保持既有 Celery autoretry 行为

#### Scenario: hung 任务被 time_limit 杀掉

- **WHEN** i2v 网关调用或 ffmpeg 编码挂起超过配置上限
- **THEN** 当前执行器终止任务并释放槽位，不重复提交非幂等模型生成
