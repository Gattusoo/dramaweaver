# Proposal: 创作者 MVP 主流程（animatic_v1）

> 状态：规划中（0 任务）。2026-12-01 按已确认的 MVP 主流程立项：**剧本 → 角色 → 分镜 → 素材 → 合成**。
> 本变更只定义后端契约与实施任务，不改业务代码；前端向导由 `shortplayweb` 仓库按此契约实施。

## Why

当前生产链路是“全自动跑到底”：`outline → episode_script → character_ref → storyboard → image/tts → subtitle → compose` 由 `handle_asset_ready` 的 `_after_*` 自动串联，用户无法在中间停、无法只跑某一步、无法从已有剧本进入。对个人创作者 MVP 来说，这会造成三个直接问题：

1. **入口不够**：只有“创意 → 大纲 → 剧本”，没有“已有剧本直接进入分镜后”的路径。
2. **检查点不存在**：剧本、角色、分镜都需要用户确认，但当前自动派发会直接往下跑。
3. **数据契约断了**：`generate_episode_script` 只把原始文本写进 `Asset.metadata["text"]`，不落角色/场景/对白结构；`generate_storyboard` 不读剧本原文，也不写 `Shot.dialogue_character`，导致 TTS 没有声线、图片没有角色参考、字幕与分镜对不上。

现有能力（模型、任务、资产、合成、计费闸、权限）已经足够，缺的是**产品路径**和**共享数据契约**，不是新的生产引擎。

## What Changes

### 1. 五步主流程 API（`creation/creator-flow`）

新增 `GET /api/plays/{id}/flow/` 与 `POST /api/plays/{id}/flow/{step}/run/`：

| 步骤 | 用户动作 | 后端内部任务 |
|---|---|---|
| `script` | 创意生成大纲/剧本，或粘贴已有剧本 | `generate_outline` / `generate_episode_script` / 导入解析 |
| `cast` | 确认角色、声线、定妆图 | 角色抽取 + `generate_character_ref` |
| `storyboard` | 确认分镜表 | `generate_storyboard` |
| `assets` | 生成图片/配音/字幕/BGM | `generate_image` / `generate_tts` / `generate_subtitle` / `select_bgm` |
| `compose` | 合成并导出 MP4 | `compose_video` |

- 步骤状态由现有 `Asset` / `TaskRecord` / 模型投影计算，**不新增流程状态表或状态枚举**。
- 每一步返回 `status / ready / blockers / next_action / stale / estimate / artifacts`。
- `run` 幂等：只派发当前步骤缺失的任务；重复点击不重复付费；有在跑必需任务返回 409；失败步骤按“每个缺失子任务的最新 FAILED 任务”重派，不允许无限 `noop` 或只恢复一条。`force` 仅对 failed/stale 生效，stale 重派带 `input_summary.force=true` 绕过指纹复用。
- 支持 `?episode={id}`；MVP 默认单集，多集仍走现有流水线但不在本向导暴露。`creator_flow=true` 的创作者项目创建 SHALL 默认 `total_episodes=1` 并在同事务创建 Episode 1，不依赖前端 `ensureEpisodes`；未带该标志的旧客户端保持原行为。

### 2. `ScriptDraft` 共享契约（`production/script-draft`）

剧本正文仍存 `Asset(EPISODE_SCRIPT).metadata["text"]`，新增结构化 `metadata["script_draft"]`：

```json
{
  "schema_version": 1,
  "source": "generated | imported",
  "characters": [
    {"key": "c1", "name": "林晚", "role": "PROTAGONIST",
     "description": "...", "appearance_prompt": "...", "gender_hint": "FEMALE"}
  ],
  "scenes": [
    {"scene_number": 1, "location": "办公室", "time_of_day": "NIGHT",
     "description": "...", "mood": "紧张",
     "beats": [
       {"type": "dialogue", "character_key": "c1", "dialogue": "你以为你还能逃吗"},
       {"type": "action", "action": "林晚后退一步"}
     ]}
  ]
}
```

- 两个入口都收敛到 `ScriptDraft`：创意路径由 `generate_episode_script` 生成；已有剧本由 `script_import` 解析。
- 导入 SHALL 保留原文，不静默重写对白；解析不确定时退化为单场景 + 原文，不丢内容。
- 生成/导入/编辑 SHALL 先过同一 `ScriptDraft` validator，再在单一事务内同步 Scene 与 Asset；多出来的 Scene 若已挂 Shot/资产，默认 409 `scene_removal_conflict`，显式 `confirm_remove=true` 才删除 Scene/Shot，关联 Asset 置 SUPERSEDED（不物理删除）。
- 剧本编辑产生新的 `EPISODE_SCRIPT` Asset 版本，旧版本 SUPERSEDED；下游步骤标记 stale，不自动删除用户内容。
- `EPISODE_SCRIPT → STORYBOARD` SHALL 落 `AssetDependency`，并在 `generation_spec` 记录剧本 uuid/指纹与 `source_script_version`，作为 `stale` 判定依据；不靠时间戳猜测。

### 3. 角色、声线与分镜接线

- `cast` 步骤从 `ScriptDraft.characters` 落 `Character`；按规范化姓名幂等 upsert，不重复建角色。
- 导入剧本未解析出角色时，`cast` 返回 `no_characters`；用户可通过现有 `Character` CRUD 或 flow 的手动角色入口补齐，不静默跳过。
- TTS 可选：`cast` 尽力为有对白角色分配 `VoiceProfile`，但没有声线只告警，不派发该角色 TTS，不阻塞 `cast`/`assets`/`compose`，不静默用空 `voice_id`。默认声线取同性别且 `id` 最小的目录项；`gender_hint=UNKNOWN` 不自动匹配，由用户手动选择。
- `VoiceProfile` 目录 SHALL 对已认证创作者只读开放（列表/详情）；创建/修改仍限平台管理员；默认声线由种子/配置提供，不伪造空声线。
- `generate_storyboard` 读取 `ScriptDraft` 的场景正文、beats、角色表；输出 `Shot.dialogue_character`。
- 每个对白 beat SHALL 至少落进一个 `Shot.dialogue`；对白不静默丢失；未匹配角色进入 `unassigned_dialogue` 列表。
- 提示词约束单集 15–25 镜、单镜 3–6 秒；超出只告警，不硬失败。

### 4. 素材与合成

- `assets` 步骤先并行派发图片；`gen_params.tts_enabled=true`（缺省）时，只为有对白且有有效声线的镜头并行派发 TTS。应配音音频齐全后生成字幕；关闭 TTS/无应配音镜头时立即生成（时长按对白估算，合成时按实际音频重对齐）。BGM 独立选择。
- TTS 是**可选**：关闭 `tts_enabled`、缺声线或缺 TTS 模型时不派发 TTS，只告警；`compose` 可输出带字幕的静音视频。
- BGM 是**可选**：素材库无匹配时跳过并告警，不阻塞合成；有匹配时沿用 `select_bgm`。
- 缺图/缺字幕时 `compose` 阻塞，返回具体镜头清单；缺配音只告警并静音合成；缺图不静默合成。
- 单镜重做复用现有 `POST /api/plays/{id}/redo/`、`batch-generate`、任务重试接口，不重跑整步。

### 5. `auto_advance` 与兼容

- `Play.gen_params["auto_advance"]` 控制“完成一步后是否自动跑下一步”。
- `creator_flow=true` 的新项目写入 `false`；历史项目缺省视为 `true`，现有全自动链路行为不变。
- `creator_flow=true` 的项目创建时 `audit_mode` 未显式指定 SHALL 写 `NONE`；显式值保留，但 `auto_advance=false` 时不得触发既有 `PAUSED_AT_*` 审核暂停。`auto_advance=true` 时恢复现有 `audit_mode` 语义。
- `false` 时 `handle_asset_ready` 只推进状态，不派发下游；显式 `flow run` 才派发。
- `true` 时保留现有自动链；两种模式共用同一任务业务逻辑。
- 步骤 `failed` 时 `run` SHALL 只重派该步骤最新 FAILED 任务（无在跑任务时），不允许永久 `noop`；`force` 仅用于 FAILED/stale，不用于已完成步骤。

### 6. 就绪检查

`flow` 响应必须暴露可操作的阻塞项，而不是让任务失败在 worker 里：

- 阻塞项：`no_episode` / `no_llm_model` / `no_image_model` / `no_credential` / `missing_image` / `missing_subtitle` / `active_task` / `frozen` / `upstream_stale`；
- TTS 相关只进 warnings：`no_tts_model` / `no_voice` / `unassigned_dialogue` / `missing_audio` / `tts_failed`。

没有必需模型/凭证时，步骤保持 `locked`，不派发付费任务；TTS 模型/声线缺失不锁定步骤，只为对应镜头跳过配音；不伪造默认模型或默认声线。

错误沿用 `docs/API.md` 的 `{code, msg, data}` 信封；`reason` 与 `blockers` 提升到信封顶层；`compose_incomplete` 使用 400，`active_task`/`version_conflict`/`scene_removal_conflict` 使用 409，冻结使用 403 + 业务码 4003。

## Capabilities

- **ADDED** `creation/creator-flow`：五步主流程、步骤就绪/运行、错误码、权限、`auto_advance`。
- **ADDED** `production/script-draft`：ScriptDraft 契约、双入口、角色抽取、声线、分镜对白绑定。
- **MODIFIED** `pipeline/task-dispatcher`：`handle_asset_ready` 区分状态推进与下游派发，按 `auto_advance` 门控。

## Impact

- `apps/creation/views/play.py` 或新增 `apps/creation/views/creator_flow.py`：flow 端点；`VoiceProfileViewSet` 对已认证用户开放只读列表/详情。
- `apps/creation/serializers/creator_flow.py`：flow 响应、ScriptDraft、导入/编辑校验。
- `apps/creation/pipeline/creator_flow.py`：步骤就绪、幂等派发、失败重试、估算、stale 投影。
- `apps/creation/pipeline/dispatcher.py`：拆分状态推进与下游派发；`auto_advance` 兼容；`auto_advance=false` 跳过审核暂停。
- `apps/creation/pipeline/checkpoints.py`：与 flow 检查点互斥的兼容逻辑（仅 auto_advance=true 生效）。
- `apps/creation/tasks.py`：`generate_episode_script` 写 ScriptDraft；`generate_storyboard` 读 ScriptDraft、写 `dialogue_character`、落剧本依赖边。
- `docs/API.md`：新增 flow 端点、ScriptDraft、错误码。
- 测试：新增 `apps/creation/tests/test_creator_flow_*`、`test_script_draft_*`、`test_storyboard_dialogue_binding.py`、`test_creator_flow_voice_catalog.py`。
- 前端：`shortplayweb` OpenSpec 单独立项，按本契约实现五步向导；本仓不改前端。

## Non-goals

- 视频 API / 图生视频作为主路径（`video_model` 为空时继续 Ken Burns）。
- 手动多轨时间线、`Composition/Track/Clip` 编辑器。
- 发布、渠道版本、衍生品、多语言字幕。
- Canvas / Director 台、多 Agent、PlanIR、工具市场。
- 多集批量向导与跨集角色一致性增强；MVP 默认单集。
- 自动生成 BGM 或内置未授权音乐；没有可授权素材时 BGM 可跳过。

## Acceptance

1. 新项目（创意）可停在剧本确认；确认后跑角色 → 分镜 → 素材 → 合成，得到可播放 MP4。
2. 已有剧本可跳过创意/大纲，直接进入 ScriptDraft，并复用同一角色/分镜/素材/合成链路。
3. `auto_advance=false` 时任何一步完成后不会自动跑下一步，也不产生 `PAUSED_AT_*`；`true` 时现有自动链与 audit_mode 不回归。
4. 有对白的镜头必须有 `dialogue_character` 和声线；缺图/缺配音/缺字幕时合成被阻塞并列出镜头。
5. 所有新写端点具备 owner / editor / viewer / removed / other / anonymous 负向用例；冻结剧 403。
6. 不新增模型/状态迁移；`ScriptDraft` 只落 `Asset.metadata`；旧项目缺省行为保持。
7. `creator_flow=true` 新项目创建后已有 Episode 1；失败步骤可通过 `run` 恢复；创作者可读声线目录并手动补齐角色。
