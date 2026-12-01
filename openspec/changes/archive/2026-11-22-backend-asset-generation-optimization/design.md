# Design: 资产生成优化

## D1 预览资产行的隔离（关键决策）

预览草稿图最危险的不是贵，是**污染**：挂上 shot FK 后 `Asset.save` 的
`_bump_version`/`_supersede_previous_version`/`_update_current_asset_fk`
三个钩子都会被触发——预览图会把正式图 SUPERSEDED、把自己置为
`current_image_asset`、合成时被当成主图取用。四条污染路径全部要堵。

**决策：预览资产行不挂 `shot`/`character` FK**，目标位置记在
`metadata.preview_of_shot`（shot pk）。效果：

- `_scope_filter()` 不含预览行 → 版本链干净（`_bump_version` 查不到它，
  `_supersede_previous_version` 不会比较它）；
- `_update_current_asset_fk` 的 `if self.shot` 不成立 → 主图指针不动；
- `_compose` 按 `shot=...` 查询取图 → 取不到预览行，合成零影响；
- `impacted_assets`/`handle_asset_ready` 按 shot/episode 聚合 → 预览行
  不进任何影响面与下游派发（`handle_asset_ready` 中 IMAGE 分支要求
  `asset.episode` 非空，预览行 episode 也置空，双保险）。

代价：预览行在资产列表里要按 `metadata.preview_of_shot` 关联展示
（前端消费清单登记），不能靠 shot FK 导航。可接受——预览行是一次性
草稿，不是生产资产。

## D2 预览生成路径与参数

- 端点：`POST /api/assets/preview-generate/ {shot_id}`（edit 权限；不做成
  detail action 因为生成的是新资产行而非操作既有资产）。
- 派发：复用 `dispatch_task(TaskType.IMAGE_GEN, ...)`——计费闸/在跑去重/
  冻结剧拒绝/生成快照全部免费继承；`input_summary={"preview": True,
  "shot": shot.pk}` 标记。
- worker 侧 `generate_image` 读 `input_summary.preview`：`size` 覆盖为
  `ASSET_PREVIEW_SIZE`（缺省 "512x512"，9:16 时 "512x896"）、
  `quality: "low"`（OpenAI 兼容适配器已透传 quality）；**跳过指纹复用**
  （预览本来就是要新看一版）；产出资产行：
  `play=play, asset_type=IMAGE, status=READY, shot=None, character=None,
  metadata={"preview": True, "preview_of_shot": shot.pk, "gen_params": ...},
  artifact_url=..., input_fingerprint=""`（空指纹＝历史资产语义，绝不
  会被 `_reusable_asset` 复用为正式图）。
- 正式链路完全不变：预览满意后用户走既有 redo（跳过看新方向的场景）或
  直接提案确认；预览行不阻塞任何正式生成。
- 重复请求守卫：`TaskRecord` 查同 shot 的 preview 标记任务在跑（PENDING/
  RUNNING/RETRYING）→ 409。用 `input_summary__shot=shot.pk` 过滤
  `input_summary__preview=True`（JSON path 查询 SQLite 支持）。

## D3 预览成本口径

- `AIModel.cost_config.preview_cost` 可选显式配置（有则用）；
- 缺省按 `PREVIEW_COST_RATIO`（默认 1/3）× 图片单价估算，CostRecord
  由 gateway 按实际供应商回执入账（预览不特殊——它就是一次真实的
  低分辨率图片调用）；
- 估算口径写进 `metadata.cost_basis`，报告侧可区分。

## D4 版本对比

- `GET /api/assets/{id}/compare/?against={other}`：
  - 同位置判定：`(play_id, episode_id, scene_id, shot_id, character_id,
    asset_type)` 六元组相等（episode/scene/shot/character 按 pk 比，None
    与 None 相等）；
  - 输出：`{identical, version_a, version_b, cost_delta,
    field_diffs: [{field, old, new, change}], created_at_a/b}`；
  - diff 字段白名单：status/artifact_url/prompt/ai_model/parameters/
    metadata（摘要级：整个 dict 比较，不等则标 modified 不展开深层——
    资产 metadata 可能含媒体探针大 JSON，展开会爆响应体）；
  - 无 `against`：返回 `versions` 清单（同位置全部版本：id/version/
    status/cost/created_at/artifact_url 有无），前端先列后选；
  - 权限：剧内读（PlayScoped get_object 已保证）；跨剧 `against` 校验
    同 play 否则 400（不泄露他剧存在性）。

## D5 批量生成编排

- 端点：`POST /api/plays/{id}/batch-generate/ {scope: "scene"|"episode",
  target_id, asset_types?: [IMAGE|AUDIO]}`（edit 权限）。
- 编排逻辑（新模块 `pipeline/batch_generate.py`）：
  1. 收集镜头：scope=scene → 该场景全部镜头；scope=episode → 该分集
     全部镜头（按场景序/镜头序）；
  2. 逐镜头逐类型走既有守卫链：
     - `has_ready`（已有 READY 跳过——与 dispatch_image_and_tts 一致）→
       `skipped(reason=already_ready)`；
     - 指纹复用（无 input_summary.redo 标记时）→ 这里**不派发**也不复用
       计数：批量默认不带 redo 语义，READY 已在上一条跳过；指纹复用仅
       在 redo 场景有意义，批量端点 v1 不含 redo（避免一次批量把整集
       旧图全作废）——`reused` 桶语义改为"已就绪无需生成"；
     - `_material_pending`（在跑去重）→ `skipped(reason=in_progress)`；
     - 无对白（TTS）→ `skipped(reason=no_dialogue)`；
     - 通过 → `dispatch_task`（计费闸内部逐任务判定，拒绝的记
       `skipped(reason=billing_gate)`）；
  3. 返回三桶：`{dispatched: [{shot_id, asset_type, task_record_id}],
     reused: [{shot_id, asset_type}], skipped: [{shot_id, asset_type,
     reason}], summary: {dispatched, reused, skipped}}`。
- **不做**：跨请求合并调用（IMAGE/TTS 受理即计费，合并语义只在文本
  提案层成立——batching.py 边界一致）；不做批量 redo（v1 明确排除，
  前端可逐镜头 redo）。
- 计费闸拒绝的记录在 TaskRecord 本身（FAILED + error_message），端点
  聚合呈现不吞错。

## D6 开关与配置

- `ENABLE_ASSET_PREVIEW` 默认 false：关闭时 preview-generate 端点 404，
  worker 的 preview 分支不进（`input_summary.preview` 不会出现）；
- `ASSET_PREVIEW_SIZE` 默认 "512x512"（9:16 自动换 "512x896"）；
- `PREVIEW_COST_RATIO` 默认 0.333；
- 批量端点不受独立开关控制（纯既有派发守卫的编排层，无新语义），
  但受 edit 权限 + 冻结剧拒绝；
- 全部进 settings + env.example。

## D7 权限与安全

- preview-generate / batch-generate：edit（`can_write_play`），只读成员 403；
- compare：view（PlayScoped）；
- 所有新端点不绕过 dispatch_gate 计费闸、不绕过冻结剧拒绝、
  不接受任意外部 URL（无 SSRF 面——预览走既有 gateway）。

## D8 测试策略

- `test_asset_generation_optimization.py`（AssistantFixtureMixin + pipeline 既有 fixture）：
  - 预览生成 8 组：派发参数（size/quality 低档）/ 预览行隔离（不挂 shot、
    不动主图指针、不进版本链）/ 重复请求 409 / 计费闸标记 / 开关关闭 404 /
    worker 产出行字段 / 正式图不受影响 / 只读成员 403；
  - 版本对比 6 组：字段 diff / identical / 跨位置 400 / 跨剧 400 / 版本
    清单 / SUPERSEDED 历史版本可对比；
  - 批量生成 7 组：三桶聚合 / already_ready / in_progress / no_dialogue /
    计费闸逐任务 / 冻结剧拒绝 / 只读成员 403；
  - 配置接线 1 组：默认值 + env.example 含键。
