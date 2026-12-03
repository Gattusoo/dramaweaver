# Tasks

> P0 = MVP 必须完成；P1 = 不阻塞 MVP，后续独立变更。所有任务完成后按 CLAUDE.md R3 跑门禁。
>
> 实施状态（2026-12-02）：P0 代码与测试已完成，70/76（余 8.x P1；前端五步向导已迁至 `shortplayweb` 仓库 `frontend-creator-mvp-flow-consumption`（现 63/71，UI 已实现未提交））；
> 新增/修改测试文件 `apps/creation/tests/test_creator_flow.py`、`test_script_draft.py`、
> `test_auto_advance_gate.py`、`test_creator_flow_smoke.py`；TTS 可选化（D-020）追加于第 9 节，
> legacy 守卫回归覆盖 `test_generation_spec.py`、`test_asset_generation_optimization.py`、
> `test_preview_redo.py`、`test_cost_estimator.py`、`test_preview.py`。
> 静态门禁（quality_gate `--runtime` 0 error、Django check、makemigrations check、
> openspec validate `--strict`）通过；全量 `manage.py test apps` **2083 用例 OK exit 0**
> （2026-12-02 含 TTS 可选化最终代码，1561s，日志 `/tmp/shortplay-full-test-tts-optional-final.log`）。
> 真实环境项见 `docs/harness/verification-ledger.md`（均未验证/模拟验证）。

## 1. 契约与 API 骨架（P0）

- [x] 1.1 新增 `apps/creation/pipeline/creator_flow.py`：五步常量、步骤投影、必需/可选任务映射、blocker/warning code、estimate 数据结构
- [x] 1.2 新增 `apps/creation/serializers/creator_flow.py`：flow 响应（含 warnings）、ScriptDraft、导入/编辑请求/响应序列化器（含 `confirm_remove`）；`PlaySerializer` 增加 write-only `creator_flow`（默认 false）
- [x] 1.3 `GET /api/plays/{id}/flow/`：支持 `episode` 参数；返回五步 `status/stale/ready/blockers/warnings/next_action/artifacts/estimate`；状态只由必需任务决定；无分集 400 `no_episode`
- [x] 1.4 `POST /api/plays/{id}/flow/{step}/run/`：幂等派发缺失子任务；failed 按子任务重派全部缺失 FAILED；stale+force 带 `input_summary.force=true`；script 透传 `confirm_remove`；202/200/400/403/404/409 契约
- [x] 1.5 `POST /api/plays/{id}/flow/script/import/` 与 `GET/PUT /api/plays/{id}/flow/script/draft/`：支持 `confirm_remove`，事务提交后触发下游
- [x] 1.6 权限 helper：GET 读权限；run/import/PUT 要求 `can_write_play`；匿名 401、只读 403、移除/他人 404、冻结 403/4003
- [x] 1.7 错误响应沿用 `{code,msg,data}`：`reason`/`blockers` 在信封顶层；`compose_incomplete` 400，`active_task/version_conflict/scene_removal_conflict` 409；登记 `no_episode/step_unknown/flow_blocked/invalid_script`
- [x] 1.8 确认本变更不新增模型/字段/状态/任务类型；`python manage.py makemigrations --check --dry-run` 无新迁移
- [x] 1.9 `docs/API.md` 增加 flow 端点、ScriptDraft、错误码与权限说明
- [x] 1.10 首集接线：`creator_flow=true` 创建请求默认 `total_episodes=1`，同事务创建 Episode 1；GET flow 不依赖前端 `ensureEpisodes`；旧客户端无分集仍 400
- [x] 1.11 run 失败恢复：步骤 `failed` 且无在跑任务时为每个缺失子任务重派最新 FAILED；已有在跑重试跳过；经 dispatcher 创建 TaskRecord 以走冻结/计费闸；`force` 仅 failed/stale，stale 带 `input_summary.force=true`，done/ready noop；补“多子任务失败一次恢复”“重复重派不重复”“force 对 done noop”用例

## 2. ScriptDraft 生成与导入（P0）

- [x] 2.1 `ScriptDraft` validator：schema_version、source、characters keys/name、scenes、beats 非空、唯一性、引用完整性；role/time_of_day/gender_hint 归一；生成路径要求非空 characters，导入路径允许空
- [x] 2.2 `generate_episode_script` 写入 `Asset.metadata["script_draft"]`：prompt 要求 `{characters[], scenes[{..., beats[]}]}`；校验在写 Scene/Asset 之前；Scene 同步与 Asset 创建单事务；空 scenes/缺 characters/beats/重复 scene_number/悬空 key 保持失败且不覆盖旧数据；删已有下游 Scene 需 `input_summary.confirm_remove=true`，否则 `scene_removal_conflict`
- [x] 2.3 `script_import` 确定性解析：场景标题/地点/时段、`角色：台词`、动作行；保留原文；无法解析退化为单场景 + 全文；Asset+Scene 单事务；提交后 `transaction.on_commit` 触发下游
- [x] 2.4 生成/导入/编辑共用 Scene 同步：按 scene_number update_or_create；新 draft 删除已有 Shot/Asset 的 Scene 默认 409 `scene_removal_conflict`，`confirm_remove=true` 才删 Scene/Shot 并将关联 Asset 置 SUPERSEDED；返回 `removed_scene_numbers`
- [x] 2.5 导入时从 `角色：台词` 行抽取角色名，生成 `characters[]`；无角色时允许空数组，cast 返回 `no_characters` 并走手动补齐路径
- [x] 2.6 剧本编辑：`Asset.version` 作为修订号；旧版本 SUPERSEDED；`expected_version` 冲突 409
- [x] 2.7 剧本编辑后将 `storyboard/assets/compose` 投影为 stale，不删除镜头/素材/成片
- [x] 2.8 `generate_storyboard` 落 `AssetDependency(EPISODE_SCRIPT→STORYBOARD)` 与 `generation_spec.upstream`（剧本 uuid/fingerprint/content_sha256）+ `generation_spec.source_script_version`；stale 判定只用依赖/指纹/版本，不用时间戳；承认既有依赖级联 SUPERSEDED 不等于删除
- [x] 2.9 测试：标准剧本、无格式文本、空文本、超长文本、对白逐字保留、版本冲突、旧资产最小 draft、事务回滚、场景删除确认（Scene/Shot 删除、Asset SUPERSEDED）、on_commit
- [x] 2.10 测试：创意路径生成 ScriptDraft、schema 缺字段失败、空结果不覆盖、重复 scene_number 被拒、角色 key 引用非法被拒、生成删场景需 confirm_remove、分镜记录剧本依赖与 source_script_version

## 3. 角色、声线与分镜（P0）

- [x] 3.1 `cast` 角色 upsert：按规范化姓名幂等，更新 role/description/appearance_prompt；同一 Play 不重复建角色；单事务 + Play 行锁防并发同名
- [x] 3.2 角色 role/gender_hint 映射：未知 role→SUPPORTING，未知 gender→UNKNOWN；gender 不写入 Character
- [x] 3.3 声线分配：已有声线→同性别且 id 最小的目录声线→从只读目录手动选择；`UNKNOWN` 不自动匹配；无声线返回 `no_voice`，不派发 TTS
- [x] 3.4 默认声线种子/配置：提供可用 VoiceProfile（供应商+voice_id）并文档化“同性别 id 最小”默认规则；禁止伪造空 voice_id
- [x] 3.5 `cast` 手动补齐：`no_characters` 时允许通过 CharacterViewSet/flow 入口新增/编辑角色，重新 cast 不重复建；导入无角色不是不可恢复错误
- [x] 3.6 `VoiceProfileViewSet` 对已认证用户开放只读 list/retrieve，写操作仍限平台管理员；补 non-admin 读 200/写 403 用例
- [x] 3.7 `cast` 派发 CHARACTER_REF：只对有 appearance_prompt 且无 READY 定妆图的角色派发；已有 READY 跳过；需修改/包装现有 `dispatch_character_ref`，不能仍为所有角色派发
- [x] 3.8 `generate_storyboard` 读取场景 ScriptDraft（description + beats + characters），提示词含场景正文/角色/对白；旧资产只有 text 时即时构造最小 draft，不写回
- [x] 3.9 分镜提示词约束单集约 15–25 镜、单镜 3–6 秒；超限只告警
- [x] 3.10 解析 `dialogue_character`：按 character_key/规范化姓名绑定；未匹配保持 NULL 并输出 `unassigned_dialogue` 警告
- [x] 3.11 对白覆盖校验：每个 dialogue beat 至少落一个 Shot.dialogue；缺失输出 `missing_dialogue_beats` 警告，不静默丢；assets 对未绑定对白镜头阻塞 TTS
- [x] 3.12 测试：cast 幂等/并发锁、角色名归一、无角色→手动补齐、无声线阻塞、UNKNOWN 不猜声线、对白绑定、未匹配告警、对白不丢、镜头/时长告警、定妆图过滤、可选任务失败不阻塞 cast

## 4. 素材与合成编排（P0）

- [x] 4.1 `assets` 步骤：派发所有缺失 IMAGE_GEN/TTS_GEN；已有 READY/在跑任务跳过；同镜可并行；有对白无 dialogue_character 的镜头返回 `unassigned_dialogue`，不派 TTS
- [x] 4.2 字幕编排：该集所有有对白镜头有 READY AUDIO 后才派发 SUBTITLE_GEN；避免 TTS 未完成先算字幕时长
- [x] 4.3 BGM：派发 BGM_SELECT；素材库无匹配/任务失败时跳过告警，不阻塞 assets/compose，也不使 assets 变 failed
- [x] 4.4 单镜重做接线：复用现有 `redo` / `batch-generate` / `retry-failed`，不新增整步重跑；flow 的失败重派经 dispatcher 而非直接调 retry-failed
- [x] 4.5 `compose` 步骤：检查全镜 IMAGE、有对白镜 AUDIO、zh-CN 字幕轨；缺失返回 400 `compose_incomplete` + 清单
- [x] 4.6 `compose` 幂等：复用 `dispatch_video_compose_once` 行锁；同集只允许一个在跑合成
- [x] 4.7 计费闸：flow run 派发付费步骤前调用 `billing.services.gate.preflight`（不要复用写死 OUTLINE 的 `_start_billing_preflight`）；预检拒绝 402/4001/4029 或 409/4090，不创建 TaskRecord；逐任务 billing gate 仍为最终权威；失败重派也经 dispatcher 走闸
- [x] 4.8 成本估算：assets/compose 返回 image_calls/tts_seconds/llm_calls/cost_min/cost_max/currency/confidence；无定价为 null
- [x] 4.9 测试：缺图/缺音频/缺字幕分别阻塞、无 BGM 仍合成、BGM 失败不阻塞、重复运行不重复派发、单镜重做只重跑该镜

## 5. auto_advance 与状态兼容（P0）

- [x] 5.1 `PlaySerializer`/创建逻辑：`creator_flow=true` 时默认写 `gen_params["auto_advance"]=false`、`total_episodes=1`、未显式指定时 `audit_mode=NONE`，并同事务创建 Episode 1；显式值尊重；PATCH 可切换；旧客户端保持原行为
- [x] 5.2 拆分 `handle_asset_ready`：`advance_state_only(asset)` + `dispatch_downstream(asset)`；按 `auto_advance` 门控；`_after_video_ready` 的失效成片补派也归入 `dispatch_downstream`
- [x] 5.3 `auto_advance` 缺失视为 legacy true；新项目 false；切换不派发、不重跑、不取消；flow script 在 DRAFT 派发 OUTLINE 时避免 post_save 二次派发
- [x] 5.4 状态投影：OUTLINE→SCRIPTING、EPISODE_SCRIPT→STORYBOARDING、素材齐→ASSET_GEN、VIDEO→COMPLETED；不新增状态
- [x] 5.5 `auto_advance=false` 时跳过 `should_pause`/`apply_pause`，不产生 `PAUSED_AT_*`（即使显式 audit_mode）；`true` 时保留 audit_mode 检查点
- [x] 5.6 测试：false 时大纲完成不派剧本、分镜完成不派素材、素材齐不派字幕/合成、失效成片不补派、无 PAUSED_AT_*；true 时原链保持
- [x] 5.7 回归：现有全自动 dispatcher/state-machine/checkpoint 测试全部通过（legacy 缺省 true）；API 创建测试如需自动链显式写 true（2026-12-02 全量 `manage.py test apps` 2070 用例 OK exit 0）

## 6. 就绪检查与本地启动（P0）

- [x] 6.1 检查有效 AgentConfig 的 LLM/IMAGE/TTS 模型；缺失返回 `no_llm_model/no_image_model/no_tts_model`
- [x] 6.2 检查属主凭证（平台或用户自带）；缺失返回 `no_credential`，不回显 Key
- [x] 6.3 检查声线/角色/分镜/素材完整性；blockers 带稳定 reason + 可读 message + refs；可选任务问题进 warnings
- [x] 6.4 本地首次运行文档：模型/供应商/凭证/声线（含默认声线规则）/BGM 配置步骤；flow 页面能显示缺失项
- [x] 6.5 测试：无模型不派发、无凭证不派发、无声线不派 TTS、UNKNOWN 不自动选声、无 BGM 仅告警

## 7. 纵向切片与验收（P0）

- [x] 7.1 纵向 smoke（创意）：真实写入路径创建 Play/Episode → flow script → cast → storyboard → assets → compose；fake adapters + local worker；断言 MP4/字幕/任务链（`apps/creation/tests/test_creator_flow_smoke.py`）
- [x] 7.2 纵向 smoke（导入）：粘贴已有剧本 → ScriptDraft → cast → storyboard → assets → compose；断言跳过 OUTLINE（`apps/creation/tests/test_creator_flow_smoke.py`）
- [x] 7.3 权限矩阵：五步 run + import + draft PUT 的 owner/editor/viewer/removed/other/anonymous；冻结剧 403；权限先于 active_task；VoiceProfile 读 200/写 403
- [x] 7.4 编辑/过期：剧本保存新版本 → 下游 stale；重跑分镜后旧图/配音/字幕按现有规则失效；不误删未变化素材；stale 依据依赖/指纹/source_script_version 而非时间戳；force 重跑过期步骤生成新版本
- [x] 7.5 全量门禁：`python scripts/quality_gate.py --change 2026-12-01-creator-mvp-flow --runtime`、`python manage.py check`、`makemigrations --check --dry-run`、`openspec validate --all --strict`、`python manage.py test apps`（静态四项 0 error；2026-12-02 全量 apps 2070 用例 OK exit 0，日志 `%TEMP%/shortplay-full-test-creator-fix-final.log`；该轮后仅合入 cast 告警过滤与其定向回归，116 个 creator-flow 相关用例已复跑 OK）
- [x] 7.6 真实环境验证台账：真实 LLM/图像/TTS、Windows `run_local_worker`、FFmpeg、真实凭证；记录 owner/环境/截止日期；未跑标记“未验证”（`docs/harness/verification-ledger.md`，本变更相关项均为“未验证/模拟验证”）

> 原 7.7 前端契约已迁移至 `shortplayweb` 仓库 `frontend-creator-mvp-flow-consumption`（2026-12-02）；本仓不再保留前端任务。

- [x] 7.8 `docs/API.md` / `docs/DEPLOY.md` 更新 flow 端点、统一错误信封、本地启动、已知限制
- [x] 7.9 失败/恢复验收：script/image/TTS/compose 各制造一次 FAILED，多个子任务失败时 `run` 一次重派全部缺失失败任务；重复 run 不重复；`force` 不重跑 done 步骤（`FlowRecoveryTests` + smoke 的 compose broker 失败重派）
- [x] 7.10 审核/状态验收：`auto_advance=false` 全流程不产生 PAUSED_AT_*（含显式 audit_mode）；`auto_advance=true` 保留 audit_mode 暂停与 approve 恢复（`test_auto_advance_gate.py`；approve 恢复沿用既有 checkpoint 回归）

## 8. P1（不阻塞 MVP）

- [ ] 8.1 图像适配器参考图能力：SD/ComfyUI 或供应商原生参考图；`supports_reference` 与能力探测
- [ ] 8.2 风格预设：一套 `animatic_v1` 风格（色调/字幕/转场/Ken Burns 变体）端到端接线
- [ ] 8.3 BGM 授权元数据：license/source/attribution 字段与素材库校验；无授权不进入默认库
- [ ] 8.4 多角色同镜参考图：同镜多个角色时的参考图选择与冲突提示
- [ ] 8.5 分镜质量调优：按真实样本调整 15–25 镜/3–6 秒约束与提示词模板
- [ ] 8.6 多集向导：跨集角色一致性、批量步骤状态与失败隔离（独立 change）

## 9. TTS 可选化（2026-12-02 追加，P0）

- [x] 9.1 `gen_params.tts_enabled`（缺省 true）接入：flow payload 暴露 `tts_enabled`；关闭时不创建 TTS_GEN；非法/字符串值按 auto_advance 同规则归一（`dispatcher.tts_enabled`，flow/legacy/worker 共用）
- [x] 9.2 降级：`no_voice` / `no_tts_model` / `unassigned_dialogue` 不再阻塞 cast/assets；`missing_audio` 不再阻塞 compose，改入 warnings
- [x] 9.3 派发：TTS 只覆盖“对白非空 + 绑定角色 + voice_id 非空 + 开关开 + 模型/凭证可用”的镜头，保留 `require_voice=true`；legacy 派发（dispatch_image_and_tts/batch_generate/redo/proposals）与 `generate_tts` 均受开关约束
- [x] 9.4 字幕与合成：关闭 TTS/无应配音镜头时立即派发字幕（估算时长）；compose 只要求图片 + zh-CN 字幕，静音合成并给 `missing_audio` warning；`_compose`/`build_auto_subtitles` 不消费历史 AUDIO
- [x] 9.5 恢复：已派发 TTS 失败使 assets failed 并可重试；关闭 TTS 或清空声线后历史失败不再计入；估算在 TTS 关闭时 `tts_seconds=0`，assistant 成本/任务预估同步排除 TTS
- [x] 9.6 测试：开关开/关、缺声线、缺 TTS 模型、无配音合成、TTS 失败重试/关闭后恢复、`tts_enabled` API 端到端回读（`test_creator_flow.py`、`test_creator_flow_smoke.py`，legacy 守卫见 `test_generation_spec.py`/`test_asset_generation_optimization.py`/`test_preview_redo.py`/`test_cost_estimator.py`/`test_preview.py`）
- [x] 9.7 文档：`docs/API.md`（gen_params.tts_enabled、warnings）与 `docs/DEPLOY.md`（TTS 可选说明）
