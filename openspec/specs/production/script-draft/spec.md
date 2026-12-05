# production/script-draft Specification

## Purpose

定义 `EPISODE_SCRIPT` Asset 内 `ScriptDraft` 的结构化契约，以及创意生成、已有剧本导入与编辑三条路径共用的校验、版本化、角色抽取、声线分配与分镜对白绑定规则。

## Requirements

### Requirement: ScriptDraft 数据契约

系统 SHALL 在 `EPISODE_SCRIPT` Asset 的 `metadata["script_draft"]` 中保存结构化剧本，并在 `metadata["text"]` 保留原始/生成全文。`ScriptDraft` SHALL 包含 `schema_version`、`source`、`characters[]` 与 `scenes[]`；`characters[]` 每项 SHALL 含稳定 `key`、非空 `name`、`role`、`description`、`appearance_prompt`、`gender_hint`；`scenes[]` 每项 SHALL 含 `scene_number`、`location`、`time_of_day`、`description`、`mood`、`beats[]`；每个场景的 `beats` SHALL 至少一条；`beats[]` 每项 SHALL 为 `action` 或 `dialogue`，`action` beat SHALL 含非空 `action`，`dialogue` beat SHALL 含非空 `dialogue` 与 `character_key`。`role` 未知值 SHALL 归一为 `SUPPORTING`，`time_of_day` 未知值 SHALL 归一为 `DAY`，`gender_hint` 未知值 SHALL 归一为 `UNKNOWN`。同一 Asset 版本内 `character.key` 与 `scene_number` SHALL 唯一；空 scenes、重复 key/scene_number、悬空 `character_key`、空 beats SHALL 被 validator 拒绝。`characters` 允许为空仅限导入路径（由 `cast` 返回 `no_characters` 走手动补齐）；创意生成路径 SHALL 要求非空。validator SHALL 在写 Scene/Asset 之前执行。系统 SHALL NOT 为 ScriptDraft 新增数据库表或字段。

#### Scenario: 合法 ScriptDraft

- **WHEN** 生成或导入产出含 2 个角色、3 个场景、每场至少 1 个 beat 的 ScriptDraft
- **THEN** Asset.metadata.script_draft 通过校验，`metadata.text` 保留全文

#### Scenario: 非法引用

- **WHEN** dialogue beat 的 `character_key` 不在 characters 中
- **THEN** 保存/生成失败，返回字段级错误，不落 READY Asset

#### Scenario: 旧资产兼容

- **WHEN** 读取只有 `metadata.text` 的历史 EPISODE_SCRIPT
- **THEN** 系统构造只读的最小 ScriptDraft（单场景、原文、空角色），不写回历史资产

### Requirement: 创意路径生成 ScriptDraft

`generate_episode_script` SHALL 在生成分集剧本时同时写入 `ScriptDraft`。LLM prompt SHALL 要求输出 `{characters[], scenes[{..., beats[]}]}`；`characters` 至少含 `key/name/role/description/appearance_prompt/gender_hint`，`scenes` 至少含 `scene_number/location/time_of_day/description/mood/beats`。角色来源 SHALL 优先使用 Play 已有 Character 与大纲中的角色；场景 SHALL 对应 `Scene` 记录；每个场景的 `beats` SHALL 保留对白与角色归属。生成结果 SHALL 在写任何 Scene/Asset 之前通过 `ScriptDraft` validator；空场景、空 characters（生成路径）、缺 beats、重复 scene_number、character_key 悬空 SHALL 使任务 FAILED，SHALL NOT 覆盖既有剧本/场景。通过校验后，Scene 同步与 `EPISODE_SCRIPT` Asset 创建 SHALL 在单一事务内完成。新剧本会删除已有 Shot/Asset 的 Scene 时，缺少任务 `input_summary.confirm_remove=true` SHALL 以 `scene_removal_conflict` 失败并保留旧数据；确认后删除 Scene/Shot，关联 Asset 置 `SUPERSEDED`，不物理删除。生成任务 SHALL 在输出中返回 `script_asset_id` 与 `character_keys`，供 `cast` 步骤读取。

#### Scenario: 生成剧本写契约

- **WHEN** 大纲就绪，用户运行 `script` 的 `generate_script` 子动作
- **THEN** 创建 READY EPISODE_SCRIPT Asset，metadata 同时含 text 与 script_draft，Scene 记录与 draft.scenes 对应

#### Scenario: 返回 schema 缺字段

- **WHEN** LLM 返回 scenes 但没有 characters 或 beats
- **THEN** 任务 FAILED，不创建 READY Asset，不覆盖旧剧本

#### Scenario: 空结果不覆盖

- **WHEN** LLM 返回空 scenes
- **THEN** 任务 FAILED，既有 EPISODE_SCRIPT 与 Scene 保持原样

#### Scenario: 生成结果重名场景

- **WHEN** LLM 返回两个相同 `scene_number`
- **THEN** validator 拒绝，任务 FAILED，不写任何 Scene/Asset

#### Scenario: 生成删场景需确认

- **WHEN** 新剧本比旧剧本少一个已有 Shot/Asset 的 Scene，任务未带 `confirm_remove=true`
- **THEN** 任务以 `scene_removal_conflict` FAILED，旧剧本/Scene/Shot/Asset 不变

#### Scenario: 对白保留

- **WHEN** 大纲/剧本含角色对白
- **THEN** 每个对白至少出现在一个 scene.beats[].dialogue，且 character_key 指向 characters

### Requirement: 已有剧本导入

`script_import` SHALL 以确定性规则解析用户文本，SHALL NOT 调用 LLM 重写或润色。解析 SHALL 识别常见场景标题、地点/时段、`角色：台词` 行与动作行；识别失败时 SHALL 退化为单场景 + 全文，SHALL NOT 产出空 scenes 或空 beats。导入 SHALL 保留原文逐字内容（允许去除首尾空白），对白文本 SHALL NOT 被模型改写。导入 SHALL 在单一事务内创建/更新对应 `Scene` 记录并写入 `ScriptDraft.source="imported"`；Scene 按 `scene_number` update_or_create；新 draft 不存在的 Scene 若已有 Shot/Asset，默认 409 `scene_removal_conflict`，只有请求显式 `confirm_remove=true` 才级联删除 Scene/Shot，关联 Asset SHALL 置 `SUPERSEDED`（保留审计，不物理删除）。任一写入失败 SHALL NOT 留下半份 Asset/Scene。事务提交后 SHALL 再触发下游事件（`transaction.on_commit`），避免 worker 读到未提交数据。

#### Scenario: 标准格式导入

- **WHEN** 文本含“第一场 夜 办公室”与“林晚：你以为你还能逃吗”
- **THEN** 生成 scene 1、location=办公室、time_of_day=NIGHT，beats 含林晚对白

#### Scenario: 导入事务失败不留半份

- **WHEN** 解析成功但 Scene 写入中途失败
- **THEN** 不创建 READY EPISODE_SCRIPT，不留下部分 Scene，旧剧本保持可用

#### Scenario: 删除有下游的场景需确认

- **WHEN** 新 draft 删除一个已有 Shot/Asset 的 Scene，未带 confirm_remove=true
- **THEN** 返回 409 `scene_removal_conflict`，旧数据不变

#### Scenario: 无格式文本导入

- **WHEN** 文本是没有任何场景标题的纯叙述
- **THEN** 生成单场景 ScriptDraft，beats 至少含一个 action，text 保留全文

#### Scenario: 空文本拒绝

- **WHEN** 导入空字符串或仅空白
- **THEN** 返回 400 `invalid_script`，不创建 Asset/Scene

#### Scenario: 不重写对白

- **WHEN** 原文对白含口语、错别字或方言
- **THEN** ScriptDraft 与文本保留原文，不做语法修正或同义替换

### Requirement: 角色抽取与落库

`cast` 步骤 SHALL 从 ScriptDraft.characters 按规范化姓名（trim + 大小写/全半角归一）幂等 upsert `Character`；同一 Play 内同一规范化姓名 SHALL 只对应一个 Character。cast SHALL 在单一事务与 Play 行锁内执行，避免并发运行创建同名角色。`role` SHALL 映射到 `PROTAGONIST/SUPPORTING/ANTAGONIST`，未知值映射 `SUPPORTING`；`appearance_prompt` SHALL 写入 Character；`gender_hint` SHALL NOT 写入 Character（Character 无该字段）。ScriptDraft 无角色时 `cast` SHALL 返回 `no_characters`，不得静默创建空角色或继续 TTS；用户 SHALL 能通过现有 `CharacterViewSet`（剧内写权限）或 flow 手动角色入口新增/编辑角色后重新运行 `cast`。角色定妆图任务 SHALL 只为有 `appearance_prompt` 且无 READY 定妆图的角色派发；已有 READY 定妆图的角色 SHALL 跳过；定妆图任务失败 SHALL NOT 使 cast 步骤失败。

#### Scenario: 幂等落库

- **WHEN** 同一 ScriptDraft 连续运行两次 `cast`
- **THEN** Character 行数不增加，名称/角色/外貌描述更新为最新值

#### Scenario: 角色名归一

- **WHEN** ScriptDraft 含“林晚”和“ 林晚 ”，或全角/半角差异
- **THEN** 只创建一个 Character，对白绑定到该角色

#### Scenario: 无角色阻塞后手动补齐

- **WHEN** ScriptDraft.characters 为空，用户通过 CharacterViewSet 新增角色并重新运行 cast
- **THEN** 首次返回 `no_characters` 不派发 TTS/图片；补齐后 cast 完成并继续 storyboard

#### Scenario: 定妆图幂等

- **WHEN** 角色已有 READY CHARACTER_REF
- **THEN** 再次运行 `cast` 不重复派发 CHARACTER_REF

#### Scenario: 无外貌描述不派定妆

- **WHEN** 角色 appearance_prompt 为空
- **THEN** 不派发 CHARACTER_REF，不阻塞 cast；图片步骤按无参考图继续

### Requirement: 声线分配

TTS 可选：`cast` SHALL 尽力为有对白的角色分配可用 `VoiceProfile`，但缺少声线 SHALL NOT 阻塞 `cast`/`assets`/`compose`。分配顺序 SHALL 为：角色已有声线 → 按 `gender_hint` 取同性别且 `id` 最小的可用 VoiceProfile → 用户从只读声线目录手动选择。`gender_hint=UNKNOWN` SHALL NOT 自动匹配，须手动选择。仍无可用声线时 SHALL 返回 `no_voice` warning，该角色 SHALL NOT 派发 TTS；SHALL NOT 以空 `voice_id` 调用 TTS 适配器。`gen_params.tts_enabled=false` 时 SHALL NOT 派发任何 TTS。`VoiceProfile` 列表/详情 SHALL 对已认证用户只读开放；创建/修改/删除 SHALL 仍限平台管理员。系统 SHALL NOT 自动创建伪造的 VoiceProfile 行；默认声线 SHALL 来自已配置的供应商/声线种子，选择规则须写入文档。

#### Scenario: 按性别选默认声线

- **WHEN** 角色 gender_hint=FEMALE 且没有声线，存在可用女声默认声线
- **THEN** 分配该 VoiceProfile，Character.voice_profile 更新

#### Scenario: 未知性别不猜声线

- **WHEN** 角色 gender_hint=UNKNOWN 且没有声线
- **THEN** 不自动分配；cast 返回 `no_voice` warning 且该角色不派发 TTS，用户手动选择后可重跑

#### Scenario: 创作者读取声线目录

- **WHEN** 剧内 editor 请求 `GET /api/voice-profiles/`
- **THEN** 返回可用声线列表/详情，不含凭证；可用于手动选择

#### Scenario: 非管理员写声线被拒

- **WHEN** 非平台管理员创建/修改/删除 VoiceProfile
- **THEN** 返回 403，不修改声线目录

#### Scenario: 无声线不阻塞

- **WHEN** 角色有对白且没有任何可用声线
- **THEN** `cast` 返回 `no_voice` warning 与角色 ID；TTS 不派发，cast/assets 仍可完成

#### Scenario: 不使用空 voice_id

- **WHEN** 角色 voice_profile 为空
- **THEN** generate_tts 不被派发，不得以 voice_id="" 调用供应商

### Requirement: 分镜读取 ScriptDraft 并绑定角色

`generate_storyboard` SHALL 读取所属场景的 ScriptDraft（`description`、`beats`、角色表）；旧 `EPISODE_SCRIPT` 只有 `metadata.text` 时 SHALL 即时构造只读最小 draft（单场景、全文、空角色），不写回。提示词 SHALL 包含场景正文、角色名/定位与对白，SHALL 要求输出 `shot_number、shot_type、visual_prompt、dialogue、dialogue_character、action_note、emotion_tag、duration_estimate`。解析 SHALL 按 `character_key` 或规范化 `character_name` 设置 `Shot.dialogue_character`；无法匹配时保持 NULL 并返回 `unassigned_dialogue`，SHALL NOT 随机绑定角色。每个 dialogue beat SHALL 至少落进一个 `Shot.dialogue`；缺失时任务 SHALL 返回 `missing_dialogue_beats` 告警，SHALL NOT 静默丢弃。`unassigned_dialogue` 与 `missing_dialogue_beats` SHALL 作为任务告警而非失败，storyboard 步骤可完成；后续 `assets` 步骤 SHALL 对无 `dialogue_character` 的有对白镜头返回 `unassigned_dialogue` warning 且不派发 TTS，但 SHALL NOT 因此阻塞素材完成。提示词 SHALL 约束单集约 15–25 镜、单镜 3–6 秒；超出 SHALL 作为警告，不硬失败。

#### Scenario: 对白绑定角色

- **WHEN** ScriptDraft beat 为 `{"type":"dialogue","character_key":"c1","dialogue":"..."}`
- **THEN** 生成 Shot.dialogue 等于该文本，Shot.dialogue_character 指向 c1 对应的 Character

#### Scenario: 未匹配角色告警

- **WHEN** LLM 输出 dialogue 但 `dialogue_character` 无法匹配
- **THEN** Shot.dialogue_character 为 NULL，任务输出 `unassigned_dialogue` 含镜头号；不猜测角色

#### Scenario: 对白不丢

- **WHEN** ScriptDraft 有 3 条 dialogue beat
- **THEN** 生成镜头中至少出现这 3 条对白文本；缺失时任务输出 `missing_dialogue_beats`

#### Scenario: 镜头数与时长告警

- **WHEN** 分镜生成 30 镜或某镜 8 秒
- **THEN** 任务成功并返回 `shot_count_warning`/`duration_warning`，不因超限丢弃镜头

### Requirement: 剧本版本与下游过期

剧本保存 SHALL 创建新的 `EPISODE_SCRIPT` Asset 版本，旧版本 SHALL 标记 SUPERSEDED。剧本保存/导入/生成 SHALL 在同一事务内同步 `Scene`；新 draft 中不存在的 Scene 若已有 Shot/Asset，默认 409 `scene_removal_conflict`，只有 `confirm_remove=true` 才级联删除 Scene/Shot，关联 Asset 置 SUPERSEDED。`generate_storyboard` SHALL 为 STORYBOARD Asset 落 `AssetDependency(upstream=当前 EPISODE_SCRIPT, relation_type=SCRIPT_TO_STORYBOARD)` 并在 `generation_spec.upstream` 记录剧本 uuid/fingerprint/content_sha256；另在 `generation_spec.source_script_version` 记录剧本 `Asset.version`，不修改 `normalize_spec` 的既有 upstream 结构。`flow` 的 `stale` 判定 SHALL 使用这些依赖/指纹/版本与当前最新 READY 上游对比；保存后 `storyboard`、`assets`、`compose` SHALL 标记 `stale=true`；系统 SHALL NOT 自动删除既有 Shot、Image、Audio、Subtitle 或 Video（`confirm_remove=true` 的显式删除除外）。现有 `Asset.save` 的依赖级联可能把旧下游资产置 SUPERSEDED，这属于既有失效规则，不是删除，也不得替代 `stale` 判定。用户重跑 `storyboard` 后 SHALL 复用现有 `generate_storyboard` 的失效逻辑（画面/对白变化时作废旧图/配音/字幕），未变化的内容 SHALL 保持。`expected_version` 不一致 SHALL 返回 409，不覆盖新版本。

#### Scenario: 保存新版本

- **WHEN** 当前剧本版本 1，用户保存合法修改
- **THEN** 创建版本 2，版本 1 SUPERSEDED；下游步骤 stale，镜头/素材仍在

#### Scenario: 分镜记录剧本依赖

- **WHEN** 重跑某场分镜
- **THEN** 新 STORYBOARD Asset 的 generation_spec.upstream 含当前 EPISODE_SCRIPT 指纹/版本，AssetDependency 边存在

#### Scenario: 重跑分镜失效旧素材

- **WHEN** 新剧本对白变化后重跑分镜
- **THEN** 对白变化的镜头旧 AUDIO 作废，字幕轨 SUPERSEDED；未变化镜头素材保留

#### Scenario: 冲突不覆盖

- **WHEN** 用户以过期 expected_version 保存
- **THEN** 返回 409 `version_conflict`，当前版本与下游资产不变
