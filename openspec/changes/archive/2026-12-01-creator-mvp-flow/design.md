# Design: 创作者 MVP 主流程（animatic_v1）

## 1. 目标与边界

把已有生产任务包装成一条可停、可单步跑、可从已有剧本进入的五步路径：

```text
script → cast → storyboard → assets → compose
```

- 只做单集 1–3 分钟竖屏动态分镜（图 + Ken Burns + TTS + 字幕 + 可选 BGM）。
- 不新增生产引擎；复用 `generate_outline` / `generate_episode_script` / `generate_character_ref` / `generate_storyboard` / `generate_image` / `generate_tts` / `generate_subtitle` / `select_bgm` / `compose_video`。
- 不新增模型、状态枚举、任务类型或数据库迁移；`ScriptDraft` 落现有 `Asset.metadata`。
- 多集仍由现有流水线支持；MVP 向导默认单集，通过 `episode` 参数选择。

## 2. 公开 API 契约

### 2.1 读取流程

`GET /api/plays/{id}/flow/?episode={episode_id}`

以下为统一响应信封的 `data` 内容；实际 HTTP 响应为 `{code, msg, data}`（见 `docs/API.md`）。错误响应的 `reason` 与 `blockers` 由渲染器提升到信封顶层，与既有 `play_frozen` 约定一致。

```json
{
  "play": 1,
  "episode": 2,
  "auto_advance": false,
  "steps": [
    {
      "id": "script",
      "status": "ready",
      "stale": false,
      "ready": true,
      "blockers": [],
      "warnings": [],
      "next_action": "generate_script",
      "artifacts": {"script_asset": 12, "scene_count": 3, "character_count": 4, "shot_count": 0},
      "estimate": {
        "llm_calls": 1,
        "image_calls": 0,
        "tts_seconds": 0,
        "cost_min": null,
        "cost_max": null,
        "currency": "CNY",
        "confidence": "none"
      }
    }
  ]
}
```

- `status`：`locked | ready | running | done | failed`，由 `Asset` / `TaskRecord` / 模型投影计算，不落库。
- `stale`：上游已变化（如剧本新版本、分镜重跑），当前步骤结果仍在但不代表最新输入。
- `blockers`：`[{code, message, refs?}]`；`refs` 可带镜头/角色 ID 列表。
- `next_action` 封闭集合：`wait | retry | resolve_blockers | rerun | generate_outline | generate_script | cast_characters | generate_storyboard | generate_assets | compose | none`（与 `creator_flow._next_action` 及 spec 逐字一致）。
- `estimate`：付费步骤尽量给区间；无定价/无模型时 `null`，不伪造 0。

### 2.2 运行步骤

`POST /api/plays/{id}/flow/{step}/run/`

```json
{"episode": 2, "force": false, "confirm_remove": false}
```

- `step ∈ script | cast | storyboard | assets | compose`。
- 语义：**派发当前步骤缺失的子任务**，不是“重跑全部”。已就绪的素材跳过；有在跑任务不重复派发。
- `force`：仅对 `failed`/`stale` 步骤生效。`failed` 时重派该步骤仍缺失的失败子任务；`stale` 时按步骤重新派发受影响子任务，并在任务 `input_summary.force=true` 中让生成任务绕过指纹复用。`done`/`ready` 步骤返回 `noop`，不得重跑。
- `confirm_remove`：仅 `script` 步骤使用；当新生成的剧本会删除已有 Shot/Asset 的 Scene 时，缺少该标志则任务以 `scene_removal_conflict` 失败，旧数据不变。
- 202：

```json
{
  "step": "assets",
  "status": "running",
  "dispatched": [{"task_id": 31, "task_type": "IMAGE_GEN"}],
  "reused": [],
  "blockers": [],
  "warnings": []
}
```

- 已无缺失任务：200 `{"step":"assets","status":"done","noop":true}`。
- 前置条件不满足：400 `reason="flow_blocked"`，带 `blockers`。
- 当前步骤有在跑任务：409 `reason="active_task"`。
- 冻结：403 `reason="play_frozen"`（信封业务码 4003）。
- 只读成员：403；被移除/不可见/他人剧：404；匿名：401。

### 2.3 剧本导入与编辑

`POST /api/plays/{id}/flow/script/import/`

```json
{"episode": 2, "text": "第一场 夜 办公室 ...", "confirm_remove": false}
```

- 同步解析，不调用 LLM；成功 201，返回 `script_asset` / `draft` / `scenes`。
- 空文本、超长（默认 > 100k 字符）400 `reason="invalid_script"`；已导入版本不删除，产生新版本。
- 解析保留原文；场景标题/角色台词按确定性规则切分；无法切分时退化为单场景 + 全文。
- 导入/编辑在**单事务**内完成 Asset、ScriptDraft 与 Scene 同步；任何一步失败不产生半份剧本。事务提交后再触发下游事件（`transaction.on_commit`），避免 worker 读到未提交数据。
- Scene 按 `scene_number` update_or_create；新 draft 中不存在的 Scene，若其下已有 Shot/Asset，默认 409 `reason="scene_removal_conflict"`，只有显式 `confirm_remove=true` 才级联删除 Scene/Shot；关联 Asset 置 `SUPERSEDED` 保留审计，不物理删除。无下游的旧 Scene 可直接删除。响应返回 `removed_scene_numbers`。
- 导入不删除旧 `EPISODE_SCRIPT` 版本；新版本 READY，旧版本 SUPERSEDED。

`GET /api/plays/{id}/flow/script/draft/?episode=2`

`PUT /api/plays/{id}/flow/script/draft/`

```json
{"episode": 2, "expected_version": 1, "confirm_remove": false, "draft": { ...ScriptDraft... }}
```

- 保存成功创建新的 `EPISODE_SCRIPT` Asset 版本；旧版本 SUPERSEDED。
- 版本冲突 409 `version_conflict`；正在跑剧本任务 409 `active_task`。
- 下游 `storyboard/assets/compose` 标记 `stale`，不自动删除既有镜头/素材。

## 3. ScriptDraft 契约

存于 `Asset(EPISODE_SCRIPT).metadata["script_draft"]`；`metadata["text"]` 保留原始/生成全文。

```json
{
  "schema_version": 1,
  "source": "generated",
  "characters": [
    {
      "key": "c1",
      "name": "林晚",
      "role": "PROTAGONIST",
      "description": "被卷入阴谋的记者",
      "appearance_prompt": "28岁女性，短发，风衣，冷色调",
      "gender_hint": "FEMALE"
    }
  ],
  "scenes": [
    {
      "scene_number": 1,
      "location": "办公室",
      "time_of_day": "NIGHT",
      "description": "雨夜，空荡的办公室",
      "mood": "紧张",
      "beats": [
        {"type": "action", "action": "林晚推门进入"},
        {"type": "dialogue", "character_key": "c1", "dialogue": "你以为你还能逃吗"}
      ]
    }
  ]
}
```

约束：

- `characters[].key` 在剧内稳定且非空；`scenes[].beats[].character_key` 引用它。
- `characters[].name` 非空；`role` 只允许 `PROTAGONIST / SUPPORTING / ANTAGONIST`，未知映射 `SUPPORTING`。
- `gender_hint` 只允许 `MALE / FEMALE / UNKNOWN`；仅用于选声线，不写 `Character`。
- `time_of_day` 未知映射 `DAY`；`mood` 可空。
- 每个 `scene` 的 `beats` 至少一条；`action` beat 的 `action` 非空，`dialogue` beat 的 `dialogue` 与 `character_key` 非空。
- 同一 Asset 版本内 `character key` 唯一、`scene_number` 唯一；重复、空数组（scenes）或悬空引用由 validator 拒绝。
- `characters` 允许为空**仅限导入**；导入后由 `cast` 返回 `no_characters` 走手动补齐。创意生成路径要求 `characters` 非空，缺失即任务失败。
- validator 在写 Scene/Asset 之前执行；生成、导入、编辑共用同一 validator。

## 4. 步骤就绪与内部任务

| 步骤 | 完成条件 | 内部任务 | 关键阻塞 |
|---|---|---|---|
| `script` | 当前 READY `EPISODE_SCRIPT` 且 ScriptDraft 合法 | 创意：OUTLINE → EPISODE_SCRIPT（必需）；导入：同步解析 | `no_llm_model`、`no_script`、`invalid_draft` |
| `cast` | ScriptDraft 角色均有 `Character` | 角色 upsert（同步）+ `CHARACTER_REF`（可选） | `no_characters`；`no_voice`（警告） |
| `storyboard` | 每场有 `Shot`；对白 beat 均落镜 | `STORYBOARD`（必需） | `no_shots`、`unassigned_dialogue`（警告）、`missing_dialogue_beats`（警告） |
| `assets` | 每镜有 READY 图；有 READY 字幕轨；启用 TTS 且应配音的镜头有 READY 音频 | `IMAGE_GEN` / `SUBTITLE_GEN`（必需）；`TTS_GEN`（可选，启用且应配音时必需）；`BGM_SELECT`（可选） | `missing_image`、`missing_subtitle`、`no_image_model`；`no_voice`/`no_tts_model`/`unassigned_dialogue`/`tts_failed`（警告） |
| `compose` | 当前集有 READY VIDEO | `VIDEO_COMPOSE`（必需） | `missing_image`、`missing_subtitle`、`active_task`；`missing_audio`（警告） |

步骤状态只由**必需任务**决定：`failed`/`running`/`active_task` 不因可选的 `CHARACTER_REF`、`BGM_SELECT` 或未启用/无对象的 `TTS_GEN` 失败/在跑而阻塞；可选任务的问题进入 `warnings[]`（如 `no_bgm`、`reference_not_supported`、`no_voice`、`no_tts_model`、`unassigned_dialogue`、`tts_failed`）。TTS 启用且已派发时，TTS 仍是该子镜头的必需任务：失败使 `assets` 为 `failed` 以便重试；关闭 TTS 或清空声线后不再计入。

BGM 是可选：素材库无匹配时 `select_bgm` 跳过，`assets` 不因缺 BGM 阻塞；`compose` 可无 BGM 运行并记录警告。

### 4.1 `script` 子动作

`run` 幂等选择下一个缺失子动作：

1. 无 OUTLINE → 派发 `OUTLINE`；完成后步骤为 `ready`，`next_action=generate_script`。
2. 有 OUTLINE、无 EPISODE_SCRIPT → 派发 `EPISODE_SCRIPT`。
3. 有合法 ScriptDraft → `done`。

`generate_episode_script` 的 LLM 输出 SHALL 为：

```json
{
  "characters": [
    {"key": "c1", "name": "林晚", "role": "PROTAGONIST",
     "description": "...", "appearance_prompt": "...", "gender_hint": "FEMALE"}
  ],
  "scenes": [
    {"scene_number": 1, "location": "办公室", "time_of_day": "NIGHT",
     "description": "...", "mood": "紧张",
     "beats": [{"type": "dialogue", "character_key": "c1", "dialogue": "..."}]}
  ]
}
```

- 解析后必须先过 `ScriptDraft` validator，再在单一事务内同步 `Scene` 与创建 `EPISODE_SCRIPT` Asset；缺 characters/beats、重复 scene_number、key 引用非法、空 scenes → 任务 FAILED，不写任何 Scene/Asset，不覆盖旧剧本。
- 新剧本会删除已有 Shot/Asset 的 Scene 时，缺少 `input_summary.confirm_remove=true` → 任务以 `scene_removal_conflict` 失败，旧剧本/Scene/Shot/Asset 不变；确认后删除 Scene/Shot，关联 Asset 置 `SUPERSEDED`（不物理删除）。
- 已有 `play.characters` 时作为角色候选注入 prompt，但以 LLM 输出的 `characters` 为准，`cast` 再 upsert；生成路径 `characters` 为空视为失败。
- 不隐藏跨步骤自动派发；前端可以轮询 `flow` 并在 `next_action` 变化时再次调用 `run`，直到本步骤 `done`。

### 4.2 `cast` 子动作

1. 从 ScriptDraft 同步 upsert `Character`（按 `name.strip()` + 全半角归一；不重复建）。cast 在 `transaction.atomic` + `Play` 行锁内执行，避免并发 cast 建出同名角色。
2. ScriptDraft 无角色时返回 `no_characters`；用户可通过现有 `CharacterViewSet`（剧内写权限）或 flow 的手动角色入口新增/编辑角色，再重新运行 `cast`。
3. 对有对白角色尽力分配声线：优先已有 `VoiceProfile`；否则按 `gender_hint` 从目录中选同性别、`id` 最小且 `voice_id` 非空的一条作为默认；`UNKNOWN` 不自动匹配；仍无 → `no_voice` warning，该角色不派发 TTS。TTS 可选，缺声线不阻塞 `cast`/`assets`/`compose`。默认规则写入文档，不伪造 VoiceProfile。creator flow 派发 TTS 时带 `require_voice=true`，worker 对无声线直接失败（用于保护“已选择声线”的任务）；legacy/自动推进任务不强制，继续使用适配器默认音色。
4. `VoiceProfile` 目录对已认证用户开放只读列表/详情（`GET /api/voice-profiles/`、`GET /api/voice-profiles/{id}/`）；创建/修改仍限平台管理员。前端只展示可直接使用的声线；默认声线由现有目录/种子提供，不自动创建伪造行。
5. 有 `appearance_prompt` 且无 READY 定妆图的角色，派发 `CHARACTER_REF`；无图像模型时告警，不阻塞 cast 完成（图片步骤会阻塞）。
6. 角色定妆图不是 MVP 硬门禁；图像适配器不支持参考图时仍可生成，但 `cast` 步骤记录 `reference_not_supported` 警告；失败后可从 cast 步骤重试（只补新角色/字段变化/上次失败的定妆图）。

### 4.3 `storyboard` 子动作

- 每场派发一个 `STORYBOARD` 任务；任务读取该场 ScriptDraft（`description + beats`）和剧角色表；旧 `EPISODE_SCRIPT` 只有 `text` 时即时构造只读最小 draft，不写回。
- 提示词要求输出 `shot_number, shot_type, visual_prompt, dialogue, dialogue_character,
  action_note, emotion_tag, duration_estimate`；单集约 15–25 镜、单镜 3–6 秒。
  每场提示词按单集 20 镜预算均分（常规场景数下各场目标之和为 20）；只有全集所有场景都已有镜头时才判断 15–25，超出只告警。
- 解析时按 `character_key` 或规范化 `character_name` 解析 `dialogue_character`；解析不到则保持 NULL，并在任务输出 `unassigned_dialogue` 列表。
- 校验每个 dialogue beat 至少出现在一个 `Shot.dialogue`；缺失时任务输出 `missing_dialogue_beats` 告警，不静默丢对白。这两类问题只让任务带告警成功，不阻塞 storyboard 完成；`assets` 步骤再以 `unassigned_dialogue` 阻塞 TTS。

### 4.4 `assets` 子动作

- 先派发所有缺失的 `IMAGE_GEN`；仅当 `tts_enabled=true` 且镜头有对白、绑定了角色、角色 `voice_id` 非空时派发 `TTS_GEN`（同镜头可并行）。未绑定角色/无声线/无 TTS 模型只给 warning，不阻塞。
- 当该集“应配音”镜头都有 READY AUDIO 后，派发 `SUBTITLE_GEN`；关闭 TTS/无应配音镜头时立即派发，字幕使用按对白长度估算的时长，合成时按实际音频重新对齐。
- BGM 在任何时候可派发 `BGM_SELECT`；无素材库匹配则跳过。BGM 失败/在跑不影响 assets 的 `failed`/`running`/`active_task` 判定，只进入 `warnings`。
- `run` 重复调用只补缺失项；不重复派发在跑任务；单镜重做走现有 `redo`/`batch-generate`。`force` 对 stale 步骤重派受影响子任务并在 `input_summary.force=true` 时绕过指纹复用。

### 4.5 `compose` 子动作

- 仅当该集所有镜头有 READY 图、字幕轨 READY 时派发 `VIDEO_COMPOSE`；配音可选，缺失时静音合成并给 `missing_audio` warning。
- 同一集同时只允许一个在跑合成；重复 `run` 返回 409 或 `noop`。
- 缺图片/字幕返回 400 `compose_incomplete` + `missing_image/missing_subtitle` 与镜头清单；缺配音不进入阻塞清单。

## 5. `auto_advance` 与状态推进

### 5.1 取值与兼容

- `auto_advance = Play.gen_params.get("auto_advance")`。
- `creator_flow=true` 的新项目由 `POST /api/plays/` 写入 `false`（除非显式传 `true`）；未带标志的旧客户端保持原行为。
- 历史项目字段缺失视为 `true`，保持现有全自动链路。
- `PATCH /api/plays/{id}/` 可显式切换；切换不重跑、不派发。
- `creator_flow=true` 的创建请求：`total_episodes` 默认 1，并在同事务创建 Episode 1；`GET flow` 不再因新项目无分集返回 `no_episode`。
- `creator_flow=true` 的创建请求：`audit_mode` 未显式指定时写 `NONE`；显式值保存但 `auto_advance=false` 时状态推进 SHALL NOT 调用 `should_pause`/`apply_pause`，即使用显式 `KEY_CHECKPOINTS` 也不产生 `PAUSED_AT_*`。`auto_advance=true` 时才恢复既有 `audit_mode` 语义。
- 既有 `PAUSED_AT_*` 状态在 `auto_advance=false` 的 flow 中不产生；若历史项目已有暂停态，flow 仍可读取，但 `run` 不依赖 `approve` 解锁。
- flow `script` 在 Play 为 DRAFT 且无 OUTLINE 时派发 OUTLINE：用不触发 `post_save` 的条件更新置 `OUTLINING` 后再派发，避免 `_play_post_save` 二次派发；有 OUTLINE 时直接派发 EPISODE_SCRIPT。

### 5.2 dispatcher 拆分

```python
def handle_asset_ready(asset):
    if auto_advance(asset.play):
        dispatch_downstream(asset)   # 现有 _after_*：推进状态、audit_mode 暂停与下游派发
    else:
        advance_state_only(asset)    # 只推进状态；不调用 should_pause/apply_pause，不派发
```

- `auto_advance=false`：只推进状态（含 OUTLINE→SCRIPTING、EPISODE_SCRIPT→STORYBOARDING、素材齐→ASSET_GEN、VIDEO→COMPLETED 与 `video_url`），不派发下游，也不调用 `should_pause`/`apply_pause`；`flow run` 显式派发当前步骤任务。`_after_video_ready` 中“成片基于已失效素材时补派合成”也属于下游派发，必须受同一门控。
- `auto_advance=true`：现有 `_after_*` 行为与 `audit_mode` 检查点不变；不得先做无暂停的状态推进再走 `_after_*`，否则会越过审核检查点。
- 现有测试多使用未写 `auto_advance` 的 Play，按 legacy `true` 保持通过。
- 新流程测试显式写 `auto_advance=false`，断言完成后无下游 TaskRecord，且 `Play.status` 不进入 `PAUSED_AT_*`。

### 5.3 状态投影

不新增 `PlayStatus` / `EpisodeStatus`：

- `OUTLINE READY` → `Play.SCRIPTING`；
- `EPISODE_SCRIPT READY` → `Episode.STORYBOARDING`；
- 素材齐备 → `Episode.ASSET_GEN`（仅状态，不派发字幕/合成）；
- `VIDEO READY` → `Episode.COMPLETED` + `Play` 汇总。

`flow` 的步骤状态是产品权威；`Play.status` 只做摘要，不参与“下一步能不能点”。

### 5.4 stale 判定

- `generate_storyboard` SHALL 为每个 STORYBOARD Asset 落 `AssetDependency(upstream=当前 EPISODE_SCRIPT, relation_type=SCRIPT_TO_STORYBOARD)`，并在 `generation_spec.upstream` 记录剧本 `uuid/fingerprint/content_sha256`；另在 `generation_spec.source_script_version` 记录剧本 `Asset.version`（无指纹时也能按版本判定）。不修改 `normalize_spec` 的既有 upstream 结构，避免改变存量指纹。
- `flow` 的 `stale` 判定以 `generation_spec.upstream` / `source_script_version` / `AssetDependency` 与当前最新 READY 上游对比：任一上游 uuid/指纹/版本变化即 stale；没有依赖记录的历史资产保守视为 `stale=false`，直到用户重跑一次建立依赖。
- 现有 `Asset.save` 在剧本新版本 READY 时会通过依赖边把旧下游资产置 `SUPERSEDED`（`mark_superseded_recursive`），这是既有失效规则，不是删除；`flow` 仍按上游对比计算 `stale`，不得仅以“下游资产非 READY”反推 stale，避免历史无依赖资产被误判。
- IMAGE/AUDIO 已有 `_shot_upstream_assets` 依赖边；COMPOSE 已有 `source_assets`。flow 复用这些现成数据，不另建时间戳推断。
- 剧本编辑/导入的 Scene 同步与 stale 标记在同一事务提交；stale 仅表示“需要重跑”，不删除任何资产。`force=true` 对 stale 步骤重派受影响子任务时在 `input_summary.force=true` 中绕过指纹复用，生成新版本，不覆盖/删除旧 READY 资产。

## 6. 权限、错误码与幂等

### 6.1 权限顺序

所有 flow 写端点按 R4：

1. 认证（匿名 401）；
2. 对象权限：可读但不可写 403；不可见/被移除/他人剧 404；
3. 序列化器校验（episode 归属、draft schema、expected_version）；
4. 业务状态（冻结 403/4003、active_task 409、依赖/模型/声线 400）。

`GET flow` 允许 viewer；`POST run` / `import` / `PUT draft` 要求 `can_write_play`。

### 6.2 错误码

| HTTP | 信封 code | `reason` | 场景 |
|---|---|---|---|
| 400 | 4000 | `no_episode` | 剧无分集或 episode 不属于该剧 |
| 400 | 4000 | `step_unknown` | 未知 step |
| 400 | 4000 | `flow_blocked` | 前置步骤/模型/声线/素材不满足 |
| 400 | 4000 | `invalid_script` | 导入空文本/超长/无法形成 beats |
| 400 | 4000 | `invalid_draft` | 保存剧本时 `expected_version`/`draft` 缺失或类型非法 |
| 409 | 4090 | `active_task` | 当前步骤已有在跑任务 |
| 409 | 4090 | `version_conflict` | `expected_version` 与当前 Asset 版本不一致 |
| 409 | 4090 | `scene_removal_conflict` | 新 draft 删除已有下游的 Scene，未传 `confirm_remove=true` |
| 402 | 4001 | `insufficient_points` | `run` 付费预检余额不足，不创建 TaskRecord |
| 402 | 4029 | `daily_render_exhausted` | `run` 付费预检当日渲染时长超限，不创建 TaskRecord |
| 409 | 4090 | `quota_exceeded` | `run` 付费预检并发槽位已满，不创建 TaskRecord |
| 400 | 4000 | `compose_incomplete` | 合成前素材缺失（同时给 blockers） |
| 403 | 4003 | `play_frozen` | 冻结剧 |
| 404 | 4040 | `not_found` | 剧/分集不可见 |

错误响应体为 `{"detail": "...", "reason": "<reason>", "blockers": [...]?}`；统一渲染器把 `detail` 映射为信封 `msg`，把 `reason`/`blockers` 提升到信封顶层（与既有 `play_frozen` 一致）。成功响应体为 `{code:2000, msg:"ok", data:{...}}`；本节示例均指 `data`。

### 6.3 幂等、失败与 `force`

- `run` 以“当前缺失任务”为准；已有 READY 资产/在跑 TaskRecord 不重复派发。
- 步骤 `failed` 且无在跑任务：`run` SHALL 为每个仍缺失的子任务（按 play/episode/step/task_type/target 唯一）选择**该子任务最新一条 FAILED TaskRecord** 重派，返回 202 与全部 `dispatched[]`；已 READY 或已有在跑任务的子任务跳过；不得只重派一条、也不得永久 `noop`。
- 重派前检查同一原任务是否已有在跑重试（`input_summary.retry_of` + active 状态），有则跳过；重派经 `dispatcher.dispatch_task` 创建新 TaskRecord（保留 `retry_of` 审计链），因此冻结与逐任务计费闸照常生效。不要直接调用 `TaskRecordViewSet.retry-failed` 端点，该端点当前绕过 dispatcher 的计费/冻结闸。
- `force=true` 仅允许在 `failed` 或 `stale` 步骤重派；`failed` 时按上一条重派缺失失败子任务；`stale` 时为受影响子任务创建带 `input_summary.force=true` 的新任务，绕过指纹复用；对 `done`/`ready` 的步骤忽略并返回 200 `noop=true`，避免误触发重复付费。
- 并发双击：同一 `(play, episode, step, task_type, target)` 的派发在 `Play`/`Episode` 行锁内做 active task 查询；重复请求返回 409 或 `noop`。
- 剧本编辑用 `expected_version` 做乐观并发；`Asset.version` 是修订号。
- 合成复用 `dispatch_video_compose_once` 的 Episode 行锁。
- `flow run` 在派发付费任务前做同步预检：聚合本步骤估算后调用 `billing.services.gate.preflight`（与 `start` 同源，但不要复用写死 OUTLINE 的 `_start_billing_preflight`）；预检拒绝返回 402/4001/4029 或 409/4090，不创建任何 TaskRecord。逐任务 billing gate 仍是最终权威。

## 7. 数据与兼容

- 不新增表；`ScriptDraft` 落 `Asset.metadata`。
- 旧 `EPISODE_SCRIPT.metadata` 只有 `text` 时，flow/剧本读取 SHALL 即时构造最小 ScriptDraft（单场景、原文、空角色），不写回；用户保存后才产生结构化版本。
- 旧 `Play.gen_params` 无 `auto_advance` → legacy true。
- 旧 `Shot.dialogue_character` 为空且对白非空：storyboard 重跑时补绑；不批量猜测历史数据。
- 旧客户端继续走现有 `start`/`redo`/`batch-generate` 端点，行为不变。

## 8. 实施顺序

1. `ScriptDraft` schema/validator + 导入解析 + `generate_episode_script` 写 draft。
2. `flow` 读取/就绪投影 + 权限/错误码 + `script`/`cast` 子动作。
3. `generate_storyboard` 读 draft、绑定 `dialogue_character`、对白覆盖校验。
4. `assets`/`compose` 编排 + 估算 + 缺失清单。
5. `auto_advance` 拆分与兼容测试。
6. 纵向切片 smoke（创意 + 导入两条）→ 横向权限/状态/回归。

## 9. 测试策略

- **契约单测**：ScriptDraft validator、导入解析保留原文、Scene 同步、版本/幂等。
- **API 负向**：每步 owner/editor/viewer/removed/other/anonymous；冻结；active_task；version_conflict；scene_removal_conflict。
- **状态矩阵**：`auto_advance` false/true/missing；步骤 locked→ready→running→done/failed；不改现有枚举；`auto_advance=false` 不产生 `PAUSED_AT_*`。
- **失败恢复**：image/TTS/script/compose FAILED 后 `run` 只重派失败任务；`force` 对 done 步骤 noop。
- **stale/voice**：剧本新版本使下游 stale；VoiceProfile 只读目录对 creator 可用、写仍 403。
- **生产写入路径**：测试必须经 `POST /api/plays/`、flow 端点、真实 TaskRecord/Asset 创建，不手工构造“当前形状” fixture。
- **纵向切片**：fake adapters + local worker，两条入口各跑一次 script→cast→storyboard→assets→compose，断言 MP4/字幕/任务链。
- **真实环境**：真实 LLM/图像/TTS + Windows local worker + FFmpeg；在 `docs/harness/verification-ledger.md` 记录 owner/环境/截止日期，未跑不得声称已验证。

## 10. 决策记录

| 决策 | 结论 | 理由 |
|---|---|---|
| D1 是否新增流程模型 | 否，投影计算 | 避免新状态表/枚举与 R5 接线成本；MVP 步骤少 |
| D2 剧本修订 | 用 `Asset.version` | 复用现有版本/SUPERSEDED/依赖边，不新增字段 |
| D3 `auto_advance` 兼容 | 新项目 false，缺失 legacy true | 不破坏现有全自动测试与老项目 |
| D4 步骤内是否隐藏续跑 | 否，`run` 幂等补缺失 | 避免跨步骤隐式派发；前端可轮询/自动再调用 |
| D5 BGM | 可选，缺省告警 | 避免版权/素材库阻塞 MVP 成片 |
| D6 角色抽取 | 从 ScriptDraft 确定性 upsert；无角色时手动补齐 | 不新增 LLM 任务类型；导入解析负责保底角色名 |
| D7 图像参考图 | 不作为 MVP 硬门禁 | 现有适配器能力不一致，P1 再补 |
| D8 审核检查点 | 创作者项目 `audit_mode=NONE`，flow 五步即检查点；`auto_advance=false` 不调用既有暂停 | 避免两套检查点互相死锁；`auto_advance=true` 才恢复旧语义 |
| D9 首集与总集数 | 创作者项目默认 `total_episodes=1` 并创建 Episode 1 | 避免 flow 无分集 400，也避免 1–3 分钟 MVP 生成 10 集大纲 |
| D10 失败恢复 | `run` 重派该步骤仍缺失的失败子任务；`force` 仅 failed/stale | 避免失败后永久 noop，也避免误触发已完成步骤的重复付费 |
| D11 生成/导入/编辑共用 Scene 删除规则 | 缺少 `confirm_remove` 时 `scene_removal_conflict`；确认后删 Scene/Shot，Asset 置 SUPERSEDED | 保持“不静默删除用户内容”，也避免旧场景继续被合成 |
| D12 可选任务不决定步骤状态 | CHARACTER_REF/BGM_SELECT 失败或运行中不使步骤 failed/running/409；只进 warnings | 定妆图和 BGM 不是 MVP 硬门禁，不能阻塞主流程 |
| D13 默认声线 | 同性别、`id` 最小的 VoiceProfile；`gender_hint=UNKNOWN` 不自动匹配 | VoiceProfile 无默认标记，避免随机/不确定选声；UNKNOWN 交给用户手动选择 |
| D14 错误契约 | 沿用 `{code,msg,data}` 信封；`reason`/`blockers` 在顶层，`compose_incomplete` 用 400 | 与既有 `play_frozen`/API 约定一致，避免前端维护第二套错误解析 |
| D15 失败重派粒度 | 按子任务（目标 + 任务类型）重派所有缺失失败任务，而非一条 | 多镜头失败时一次 run 可恢复，避免逐条点击和永久半失败 |
| D16 TTS 可选 | `gen_params.tts_enabled` 缺省 true；关闭时不派 TTS、静音出片；开启时只为有有效声线的对白镜头派 TTS，缺声线/模型只告警 | 原生音频与静音+字幕都是合法成片形态；TTS 不应成为完成流程的前置，但已选择的配音失败仍需可重试 |

## 11. 独立审查记录（fresh-eyes）

- 日期：2026-12-05
- 审查者：spec-reviewer（独立只读子代理，未参与本 change 编写）
- 结论：PASS WITH FIXES → 修复后 PASS；覆盖矩阵覆盖 proposal/design/spec/tasks 四件套。
- Blocking 及处置：
  - B1 计费 preflight 的 `insufficient_points`/`daily_render_exhausted`/`quota_exceeded` 未入 spec/错误码表 → 已在 `specs/creation/creator-flow/spec.md` 步骤运行与幂等补契约与三条 Scenario，design §6.2 补三行。
  - B2 `next_action` 封闭集合 design 与实现漂移 → 已在 spec 步骤就绪投影与 design §2.1 统一为实现集合，并补状态映射 Scenario。
  - B3 tasks §8 P1 六项无对应 Requirement/Scenario → 已迁移至独立 change `2026-12-05-backend-creator-mvp-p1`，本 change 归档范围收敛为 P0。
- Non-blocking：N2 `invalid_draft` 提示性 blocker、N3 `PUT draft` 的 `transaction.on_commit`、N4 VoiceProfile 匿名 401 Scenario 已补；N5 dispatcher 失效成片补派表述维持现状（现有 Scenario 已覆盖）。
