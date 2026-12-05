# creation/creator-flow Specification

## Purpose

定义创作者 MVP 五步主流程（script → cast → storyboard → assets → compose）的步骤投影、幂等运行、剧本导入/编辑、auto_advance 与 tts_enabled 门控、计费预检及对象权限契约。

## Requirements

### Requirement: 创作者五步流程

系统 SHALL 提供创作者 MVP 的五步主流程 `script → cast → storyboard → assets → compose`，通过 `GET /api/plays/{id}/flow/` 返回步骤列表、步骤状态、阻塞项、下一步动作、产物摘要与估算。`episode` 查询参数 SHALL 选择分集；缺省使用该剧第一个分集，剧无分集或分集不属于该剧时返回 400 `no_episode`。`creator_flow=true` 的创作者项目创建 SHALL 默认 `total_episodes=1`，并在同一事务创建 Episode 1；不依赖前端 `ensureEpisodes` 补集；未带该标志的旧客户端保持原行为。流程 SHALL 支持 `idea` 与 `import` 两种剧本入口，两者在 `script` 完成后 SHALL 收敛到同一 `ScriptDraft` 契约。流程状态 SHALL 由现有 `Asset`、`TaskRecord` 与模型投影计算，SHALL NOT 新增持久化流程状态表或状态枚举。

#### Scenario: 创意入口

- **WHEN** 新项目只有标题/简介，调用 `GET /api/plays/{id}/flow/`
- **THEN** 返回五步；`script` 为 `ready`，`next_action=generate_outline`；`cast/storyboard/assets/compose` 为 `locked`

#### Scenario: creator_flow 项目已有首集

- **WHEN** 通过 `creator_flow=true` 创建 Play 且未显式给集数
- **THEN** total_episodes=1，Episode 1 已存在，GET flow 直接返回该集，不返回 no_episode

#### Scenario: 旧客户端无分集

- **WHEN** 未带 creator_flow 的 Play 没有 Episode，调用 GET flow
- **THEN** 返回 400 no_episode，旧创建行为不变

#### Scenario: 已有剧本入口

- **WHEN** 用户通过 `POST /api/plays/{id}/flow/script/import/` 提交已有剧本
- **THEN** `script` 步骤产出 `ScriptDraft`，`next_action=edit` 或 `none`；不调用大纲生成

#### Scenario: 默认单集

- **WHEN** Play 有多个 Episode 且请求未传 `episode`
- **THEN** 使用第一个 Episode 返回流程；其他集不改变本集步骤状态

### Requirement: 步骤就绪投影

系统 SHALL 为每个步骤返回 `status ∈ locked / ready / running / done / failed`、`stale`、`ready`、`blockers[]`、`warnings[]`、`artifacts` 与 `estimate`。`status` SHALL 按以下优先级投影：有**必需任务** FAILED 且无在跑任务 → `failed`；有必需任务 PENDING/RUNNING/RETRYING → `running`；完成条件满足 → `done`；前置步骤未完成或缺少必需配置 → `locked`；否则 `ready`。可选任务（`CHARACTER_REF`、`BGM_SELECT`）失败或运行中 SHALL NOT 使步骤变为 `failed`/`running`，也 SHALL NOT 触发 `active_task`；其问题 SHALL 进入 `warnings[]`。`unassigned_dialogue` 在 `storyboard`/`assets` SHALL 作为 warning；无 `dialogue_character` 的镜头不派发 TTS，但不阻塞素材完成。`Play.gen_params["tts_enabled"]` SHALL 控制 TTS 是否启用（缺省 true）；关闭时不派发 TTS、字幕按估算时长生成、合成输出静音视频；开启时只为有可用 VoiceProfile 的对白镜头派发 TTS。上游剧本/分镜/素材产生新版本后，下游已完成步骤 SHALL 标记 `stale=true`，但 SHALL NOT 自动删除既有产物。`stale` SHALL 依据 `generation_spec.upstream` / `source_script_version` / `AssetDependency` 与当前最新 READY 上游的指纹/版本对比得出，不得仅靠时间戳推断；无依赖记录的历史资产保守视为 `stale=false`，直到重跑一次建立依赖。`next_action` SHALL 取以下封闭集合之一：`wait | retry | resolve_blockers | rerun | generate_outline | generate_script | cast_characters | generate_storyboard | generate_assets | compose | none`；`running→wait`、`failed→retry`、`locked→resolve_blockers`、`done` 且 `stale→rerun`、`done` 且不 stale→`none`，`ready` 时按当前步骤返回对应生成动作。`blockers` SHALL 使用稳定 code 与可读 message，至少覆盖 `no_llm_model`、`no_image_model`、`no_credential`、`no_script`、`no_characters`、`invalid_draft`、`no_shots`、`missing_image`、`missing_subtitle`、`active_task`、`frozen`、`upstream_stale`。`warnings` SHALL 至少覆盖 `no_bgm`、`reference_not_supported`、`missing_dialogue_beats`、`shot_count_warning`、`duration_warning`、`no_voice`、`no_tts_model`、`unassigned_dialogue`、`missing_audio`、`tts_failed`。`invalid_draft` 为提示性 blocker，不锁定步骤；用户可通过 `run` 触发重新生成。

#### Scenario: 剧本完成解锁角色

- **WHEN** 当前集存在 READY 的 EPISODE_SCRIPT 且 ScriptDraft 合法
- **THEN** `script` 为 `done`，`cast` 为 `ready`，`storyboard` 仍为 `locked`

#### Scenario: 缺声线不阻塞角色步骤

- **WHEN** ScriptDraft 中有对白角色未分配 VoiceProfile
- **THEN** `cast` 仍可 `done`，`warnings` 含 `no_voice` 与该角色 ID；该角色不派发 TTS，其余角色与图片流程不受影响

#### Scenario: 定妆图失败不阻塞角色步骤

- **WHEN** `CHARACTER_REF` 任务 FAILED，但 ScriptDraft 角色均已落库且对白角色有声线
- **THEN** `cast` 仍为 `done`，`warnings` 含 `reference_not_supported` 或失败摘要；不因定妆图失败阻塞 storyboard

#### Scenario: BGM 失败不阻塞素材步骤

- **WHEN** `BGM_SELECT` 任务失败或素材库无匹配
- **THEN** `assets` 的必需任务状态不受影响，`warnings` 含 `no_bgm`；compose 仍可运行

#### Scenario: 未绑定对白不阻塞素材

- **WHEN** 某镜头有对白但 `dialogue_character` 为空
- **THEN** `storyboard` 与 `assets` 均返回 `unassigned_dialogue` warning；该镜头不派发 TTS，assets 仍可完成

#### Scenario: 缺图阻塞合成

- **WHEN** 某镜头没有 READY IMAGE
- **THEN** `assets` 返回 `missing_image` 与镜头清单；`compose` 为 `locked`，即使其他素材已齐

#### Scenario: 上游编辑使下游过期

- **WHEN** 剧本保存新版本而既有分镜/素材未重跑
- **THEN** `storyboard/assets/compose` 的 `stale=true`，已生成资产仍可查看，不自动删除

#### Scenario: 下一步动作与步骤状态一致

- **WHEN** 步骤分别为 `running` / `failed` / `locked` / `ready` / `done`（`stale=true`）/ `done`（`stale=false`）
- **THEN** `next_action` 分别为 `wait` / `retry` / `resolve_blockers` / 对应生成动作 / `rerun` / `none`，且返回值始终落在封闭集合内

### Requirement: 步骤运行与幂等

系统 SHALL 提供 `POST /api/plays/{id}/flow/{step}/run/`，只派发当前步骤缺失的子任务；已有 READY 产物或在跑任务的子任务 SHALL NOT 重复派发。成功派发 SHALL 返回 202 与 `dispatched[]`；无缺失任务 SHALL 返回 200 `noop=true`；当前步骤已有必需任务在跑 SHALL 返回 409 `active_task`；前置条件不满足 SHALL 返回 400 `flow_blocked` 并携带 blockers；冻结剧 SHALL 返回 403 `play_frozen`（信封业务码 4003）。未知 step SHALL 返回 400 `step_unknown`。步骤状态为 `failed` 且无在跑任务时，`run` SHALL 为每个仍缺失的子任务（按 play/episode/step/task_type/target 唯一）选择该子任务最新一条 FAILED TaskRecord 重派，SHALL NOT 只重派一条、SHALL NOT 永久 `noop`；已 READY 或已有在跑任务的子任务 SHALL 跳过；同一原任务已有在跑重试时 SHALL NOT 再次创建。重派 SHALL 经 dispatcher 创建 TaskRecord（保留 `retry_of` 审计链），冻结与逐任务计费闸照常生效。`force=true` SHALL 仅对 `failed`/`stale` 步骤生效：`failed` 按上述规则重派缺失失败子任务；`stale` 为受影响子任务创建带 `input_summary.force=true` 的新任务以绕过指纹复用；对 `done`/`ready` 步骤 SHALL 返回 200 `noop=true`，不得重跑。`confirm_remove=true` SHALL 仅对 `script` 步骤生效并传递给剧本生成任务。并发重复请求 SHALL NOT 产生重复付费任务。`run` 在派发付费任务前 SHALL 调用 `billing.services.gate.preflight`；预检拒绝 SHALL 返回 `402 insufficient_points`（信封 4001）、`402 daily_render_exhausted`（信封 4029）或 `409 quota_exceeded`（信封 4090），SHALL NOT 创建任何 TaskRecord；逐任务计费闸仍为最终权威。

#### Scenario: 重复点击不重复派发

- **WHEN** `assets` 步骤已为镜头 1 派发 IMAGE_GEN，用户再次点击运行
- **THEN** 返回 409 `active_task` 或 200 `noop=true`，不创建第二个 IMAGE_GEN TaskRecord

#### Scenario: 已完成步骤

- **WHEN** `script` 已有合法 ScriptDraft，用户再次运行 `script`
- **THEN** 返回 200 `noop=true`，不重新调用 LLM

#### Scenario: 失败步骤可恢复

- **WHEN** `assets` 的一张图片任务 FAILED 且无在跑任务，用户运行 `assets`
- **THEN** 返回 202，只重派 FAILED 的图片任务；已 READY 的图片/配音不重跑

#### Scenario: 多个失败子任务一次重派

- **WHEN** 镜头 1 与镜头 3 的 IMAGE_GEN 均 FAILED，其余素材 READY，用户运行 `assets`
- **THEN** 返回 202，`dispatched` 含镜头 1 与 3 的重派任务；已 READY 的镜头不重跑

#### Scenario: force 重跑过期步骤

- **WHEN** `storyboard` 为 `stale=true` 且用户传 `force=true` 运行 `storyboard`
- **THEN** 为受影响场景创建新 STORYBOARD 任务，任务 `input_summary.force=true`；既有镜头/素材不删除

#### Scenario: force 不重跑已完成步骤

- **WHEN** `script` 为 done，用户传 `force=true` 运行 `script`
- **THEN** 返回 200 `noop=true`，不创建任务

#### Scenario: 冻结剧拒绝

- **WHEN** Play.frozen_reason 非空，用户运行任意步骤
- **THEN** 返回 403 `play_frozen`，业务码 4003，不创建 TaskRecord

#### Scenario: 未知步骤

- **WHEN** 请求 `POST /api/plays/{id}/flow/audio/run/`
- **THEN** 返回 400 `step_unknown`，不派发任务

#### Scenario: 预检余额不足

- **WHEN** 用户运行付费步骤，且计费预检因钱包余额不足抛出 `InsufficientPoints`
- **THEN** 返回 402，信封 code 4001，`reason=insufficient_points`，不创建任何 TaskRecord

#### Scenario: 预检每日渲染超限

- **WHEN** 用户运行 `compose`，且当日渲染时长已耗尽
- **THEN** 返回 402，信封 code 4029，`reason=daily_render_exhausted`，不创建任何 TaskRecord

#### Scenario: 预检并发配额满

- **WHEN** 用户运行付费步骤，且并发槽位已满
- **THEN** 返回 409，信封 code 4090，`reason=quota_exceeded`，不创建任何 TaskRecord

### Requirement: 剧本导入与版本化

系统 SHALL 提供 `POST /api/plays/{id}/flow/script/import/` 与 `GET/PUT /api/plays/{id}/flow/script/draft/`。导入 SHALL 同步解析文本并创建 `EPISODE_SCRIPT` Asset 与 `ScriptDraft`，保留原始文本；解析无法切分场景时 SHALL 退化为单场景 + 全文，SHALL NOT 丢弃或重写对白。空文本或超过配置上限 SHALL 返回 400 `invalid_script`。导入/编辑 SHALL 在单一事务内同步 Asset、ScriptDraft 与 `Scene`；任一写入失败 SHALL NOT 留下半份剧本或半套场景；事务提交后 SHALL 再触发下游事件（`transaction.on_commit`）。`PUT` 保存 SHALL 要求 `expected_version` 等于当前 Asset.version，成功创建新版本并将旧版本标记 SUPERSEDED；版本不一致 SHALL 返回 409 `version_conflict`；当前剧本任务在跑 SHALL 返回 409 `active_task`。新 draft 中不存在的 Scene 若已有 Shot/Asset，默认 SHALL 返回 409 `scene_removal_conflict`；只有显式 `confirm_remove=true` 才级联删除并返回 `removed_scene_numbers`。保存后下游步骤 SHALL 标记 stale，SHALL NOT 自动删除镜头或素材（`confirm_remove=true` 的显式删除除外）。

#### Scenario: 导入保留原文

- **WHEN** 用户粘贴含场景标题和角色台词的中文剧本
- **THEN** 创建 EPISODE_SCRIPT Asset，`metadata.text` 保留原文，`metadata.script_draft.scenes[].beats[]` 含对应对白

#### Scenario: 导入事务失败不留半份

- **WHEN** 导入解析成功但 Scene 写入中途失败
- **THEN** 不创建 READY EPISODE_SCRIPT，不留下部分 Scene，旧剧本保持可用

#### Scenario: 解析失败保底

- **WHEN** 文本没有可识别的场景标题或角色行
- **THEN** 仍创建单场景 ScriptDraft，`description` 为空、`text` 保留全文，不返回空剧本

#### Scenario: 删除已有下游的场景需确认

- **WHEN** 新 draft 删除一个已有 Shot/Asset 的 Scene，请求未带 confirm_remove=true
- **THEN** 返回 409 `scene_removal_conflict`，旧剧本、Scene、Shot、Asset 均不变

#### Scenario: 编辑产生新版本

- **WHEN** 当前剧本版本为 1，用户以 `expected_version=1` 保存修改
- **THEN** 创建版本 2，版本 1 SUPERSEDED；`storyboard/assets/compose` 标记 stale

#### Scenario: 版本冲突

- **WHEN** 当前版本已变为 2，用户以 `expected_version=1` 保存
- **THEN** 返回 409 `version_conflict`，不覆盖版本 2

### Requirement: auto_advance 门控

系统 SHALL 读取 `Play.gen_params["auto_advance"]` 控制跨步骤自动派发。`creator_flow=true` 的新建项目 SHALL 在未显式指定时写入 `false`；未带该标志的旧客户端保持原行为；历史项目字段缺失 SHALL 视为 `true`，保持现有全自动链路。`creator_flow=true` 的项目创建时 `audit_mode` 未显式指定 SHALL 写 `NONE`；显式值保存，但 `auto_advance=false` 时状态推进 SHALL NOT 调用 `should_pause`/`apply_pause`，SHALL NOT 产生 `PAUSED_AT_*` 状态。`auto_advance=false` 时，`handle_asset_ready` SHALL 只推进 Play/Episode 状态投影，SHALL NOT 派发下游任务（含成片失效后的补派合成）；显式 `flow run` SHALL 仍可派发当前步骤任务。`auto_advance=true` 时 SHALL 保留现有 `_after_*` 自动派发与 `audit_mode` 暂停行为。切换 `auto_advance` SHALL NOT 自动重跑或派发任何任务。

#### Scenario: 关闭自动推进

- **WHEN** `creator_flow=true` 新项目 `auto_advance=false`，大纲 Asset 变为 READY
- **THEN** Play 状态推进到 SCRIPTING，但不创建 EPISODE_SCRIPT TaskRecord；`flow` 的 `script` 返回 `next_action=generate_script`

#### Scenario: 关闭自动推进不产生审核暂停

- **WHEN** `creator_flow=true` 新项目 `auto_advance=false` 且 `audit_mode` 被显式设为 KEY_CHECKPOINTS，大纲 READY
- **THEN** 不进入 PAUSED_AT_OUTLINE；flow 步骤仍由 `run` 驱动，审批端点不参与解锁

#### Scenario: 打开自动推进

- **WHEN** 项目 `auto_advance=true`，大纲 Asset 变为 READY
- **THEN** 按现有行为自动派发分集剧本任务；audit_mode 检查点照旧生效

#### Scenario: 历史项目兼容

- **WHEN** Play.gen_params 不含 `auto_advance`，大纲变为 READY
- **THEN** 按 legacy `true` 自动派发下游，现有全自动测试不回归

#### Scenario: 切换不重跑

- **WHEN** 用户将 `auto_advance` 从 false 改为 true 或反向
- **THEN** 不创建 TaskRecord，不重跑任何已完成步骤

### Requirement: 付费前就绪检查与估算

系统 SHALL 在派发付费步骤前检查有效 `AgentConfig` 的 LLM/图像模型、属主凭证与素材库；TTS 模型/声线仅在 `tts_enabled=true` 时作为派发门槛，缺失只告警、不锁步骤。缺少必需配置时步骤 SHALL 保持 `locked` 并返回稳定 blocker，SHALL NOT 派发付费任务、SHALL NOT 使用空 `voice_id`、SHALL NOT 伪造默认模型。`assets` 与 `compose` 的 `estimate` SHALL 至少给出图片调用数、TTS 秒数、LLM 调用数与可获得的成本区间；无定价时成本字段 SHALL 为 `null`，不得填 0 冒充免费；`tts_enabled=false` 时 `tts_seconds` SHALL 为 0 且成本不含 TTS。BGM 素材缺失 SHALL 作为警告，不作为阻塞。

#### Scenario: 缺 LLM 模型

- **WHEN** 项目 AgentConfig 没有 LLM 模型，用户运行 `script`
- **THEN** `script` 返回 `locked`/`no_llm_model`，不派发 OUTLINE 或 EPISODE_SCRIPT

#### Scenario: 缺图像模型

- **WHEN** 项目没有图像模型，用户运行 `assets`
- **THEN** `assets` 返回 `locked`/`no_image_model`，不派发 IMAGE_GEN 或 CHARACTER_REF

#### Scenario: 缺声线

- **WHEN** 有对白角色没有可用 VoiceProfile
- **THEN** `cast`/`assets` 的 `warnings` 含 `no_voice`，不派发该角色的 TTS_GEN；步骤不因此 `locked`

#### Scenario: TTS 关闭估算

- **WHEN** `tts_enabled=false`
- **THEN** `assets.estimate.tts_seconds=0`，成本区间只含图片及可获得的其它调用，不宣称 TTS 成本

#### Scenario: 成本未知

- **WHEN** 模型没有成本配置
- **THEN** `estimate.cost_min` 与 `estimate.cost_max` 为 `null`，调用数与 TTS 秒数仍返回

### Requirement: 创作者可用声线与手动角色

系统 SHALL 对已认证用户开放 `VoiceProfile` 只读列表/详情，供 `cast` 选择声线；创建/修改/删除 SHALL 仍限平台管理员。默认声线选择顺序 SHALL 为：角色已有声线 → 同 `gender` 且 `id` 最小的可用 VoiceProfile；`gender_hint=UNKNOWN` SHALL NOT 自动匹配，须由用户手动选择。`cast` 因 `no_characters` 阻塞时，用户 SHALL 能通过现有 `CharacterViewSet`（剧内写权限）或 flow 手动角色入口新增/编辑角色，然后重新运行 `cast`；系统 SHALL NOT 自动创建空角色、SHALL NOT 使用空 `voice_id`。导入脚本未解析出角色 SHALL NOT 被视为不可恢复错误。

#### Scenario: 创作者读取声线目录

- **WHEN** 已认证的剧内 editor 请求 `GET /api/voice-profiles/`
- **THEN** 返回可用声线列表（不含凭证）；可读取详情并用于角色声线选择

#### Scenario: 非管理员写声线被拒

- **WHEN** 非平台管理员创建/修改/删除 VoiceProfile
- **THEN** 返回 403，不修改声线目录

#### Scenario: 匿名读取声线目录被拒

- **WHEN** 未认证用户请求 `GET /api/voice-profiles/` 或详情
- **THEN** 返回 401，不返回声线数据

#### Scenario: 手动补角色后继续

- **WHEN** ScriptDraft 无角色导致 cast 返回 no_characters，用户通过 CharacterViewSet 新增角色并重新运行 cast
- **THEN** cast 完成角色落库；有对白角色分配声线后进入 storyboard；不重复创建同名角色

#### Scenario: 未知性别不自动选声

- **WHEN** 有对白角色 `gender_hint=UNKNOWN` 且未手动指定 VoiceProfile
- **THEN** `cast` 不按任意性别猜测声线，返回 `no_voice` warning 且该角色不派发 TTS；用户可读取声线目录手动选择后重跑

### Requirement: 合成门禁与 BGM 可选

`compose` 步骤 SHALL 仅在该集所有镜头有 READY IMAGE、该集有 READY zh-CN 字幕轨且无在跑合成任务时派发 `VIDEO_COMPOSE`。配音可选：缺失 SHALL 作为 `missing_audio` warning，并在合成时静音处理；缺少图片或字幕 SHALL 返回 400 `compose_incomplete`，并列出 `missing_image/missing_subtitle` 与对应镜头/分集。BGM SHALL 可选：无匹配 BGM 时 SHALL 跳过并记录警告，不阻塞合成。同一集 SHALL 同时只有一个在跑合成任务；重复运行 SHALL 返回 409 或 `noop`。

#### Scenario: 素材齐全合成

- **WHEN** 所有镜头有图、字幕轨 READY（配音可有可无）
- **THEN** 派发一个 VIDEO_COMPOSE，返回 202；重复运行不创建第二个

#### Scenario: 无配音仍合成

- **WHEN** 所有镜头有图、字幕轨 READY，但部分或全部对白镜头没有 READY AUDIO
- **THEN** `compose` 返回 `missing_audio` warning，仍派发 VIDEO_COMPOSE 输出静音视频；不返回 `compose_incomplete`

#### Scenario: 缺图不合成

- **WHEN** 镜头 3 没有 READY IMAGE
- **THEN** 返回 400 `compose_incomplete`，blockers 含 `missing_image` 与 shot 3；不派发 VIDEO_COMPOSE

#### Scenario: 无 BGM 仍合成

- **WHEN** AssetLibrary 没有匹配 BGM，其余素材齐全
- **THEN** `select_bgm` 跳过并记录警告，`compose` 仍可派发

### Requirement: TTS 可选与静音合成

系统 SHALL 读取 `Play.gen_params["tts_enabled"]`（缺省 true）控制 TTS。开启时，系统 SHALL 只为对白非空、已绑定 `dialogue_character` 且该角色 `VoiceProfile.voice_id` 非空的镜头派发 `TTS_GEN`，并带 `input_summary.require_voice=true`；缺声线、未绑定角色或 TTS 模型/凭证不可用 SHALL 只产生 `warnings`（`no_voice`/`unassigned_dialogue`/`no_tts_model`），SHALL NOT 阻塞 `cast`/`assets`/`compose`。关闭时系统 SHALL NOT 创建 TTS_GEN 任务，`assets` 完成条件为图片与字幕；`compose` SHALL 仅要求图片与 zh-CN 字幕轨，缺配音 SHALL 作为 `missing_audio` warning 并输出静音合成。TTS 启用且已派发时，TTS 任务失败 SHALL 使 `assets` 为 `failed` 以便重试；关闭 TTS 或清空声线后，历史失败 TTS SHALL NOT 再计入步骤失败。字幕生成 SHALL 在“应配音”的音频齐全后派发；关闭 TTS/无应配音镜头时 SHALL 立即派发并使用按对白长度估算的时长，合成时按实际音频时长重新对齐。

#### Scenario: 关闭 TTS 静音出片

- **WHEN** `gen_params.tts_enabled=false`，剧内角色仍配置了声线
- **THEN** `assets` 不创建 TTS_GEN 任务，只派发图片与字幕；`compose` 不因缺配音阻塞，输出带字幕的静音视频

#### Scenario: 开启 TTS 只为有声线角色配音

- **WHEN** `tts_enabled=true`，镜头 1 的角色有声线、镜头 2 的角色无声线
- **THEN** 只为镜头 1 派发带 `require_voice=true` 的 TTS_GEN；镜头 2 不派发 TTS，`warnings` 含 `no_voice`

#### Scenario: 缺 TTS 模型只告警

- **WHEN** `tts_enabled=true` 但 AgentConfig 无 TTS 模型或凭证不可用
- **THEN** `assets` 仍派发图片与字幕，`warnings` 含 `no_tts_model`；不创建 TTS_GEN，compose 可静音出片

#### Scenario: TTS 失败可重试或关闭

- **WHEN** 已派发的 TTS_GEN FAILED
- **THEN** `assets` 为 `failed`，`run assets` 重派失败配音；用户也可关闭 `tts_enabled` 后重跑，使 `assets` 完成并静音合成

### Requirement: 流程权限与对象隔离

流程端点 SHALL 按“认证 → 对象权限 → 序列化器校验 → 业务状态”顺序校验。`GET flow` SHALL 允许剧内 reader/viewer；`POST run`、`POST import`、`PUT draft` SHALL 要求 `can_write_play`。只读成员写操作 SHALL 返回 403；被移除成员、其他用户短剧、不可见对象 SHALL 返回 404；匿名 SHALL 返回 401。权限判定 SHALL 早于 `active_task`、冻结、模型/声线与参数校验；只读成员即使步骤正在运行也 SHALL 返回 403。

#### Scenario: 只读成员运行被拒

- **WHEN** viewer 成员调用 `POST /api/plays/{id}/flow/assets/run/`
- **THEN** 返回 403，不创建 TaskRecord

#### Scenario: 被移除成员不可见

- **WHEN** 已被移除的成员调用 `GET /api/plays/{id}/flow/`
- **THEN** 返回 404，不泄露剧是否存在

#### Scenario: 匿名拒绝

- **WHEN** 未认证请求调用 flow 任意端点
- **THEN** 返回 401

#### Scenario: 权限先于状态

- **WHEN** 只读成员在剧本任务运行中调用 `run`
- **THEN** 返回 403，而不是 409 `active_task`
