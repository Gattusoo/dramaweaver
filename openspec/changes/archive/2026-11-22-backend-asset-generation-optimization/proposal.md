# Proposal: 资产生成优化（主计划 3.5.3.5 / 3.5.3.6 / 3.5.3.7 / 3.5.3.8）

## Why

主计划 3.5.3 组剩余资产侧四项：3.5.3.5 资产生成预览（低分辨率预览+高分辨率最终版）、3.5.3.6 资产版本对比 API、3.5.3.7 智能批量生成（相同场景/角色的资产批量处理）、3.5.3.8 单元测试。按用户决议（2026-11-22）企业扩展期可本地实施项全部提前，本变更为三组提前实施计划的第 3 组（第 1 组成本优化、第 2 组信任分级已归档）。落地后 3.5.3 组 8 项全部完成，Phase 3 仅余压测与指标类任务（3.2.10/3.2.11/3.4.6/3.4.7，需真实环境）。

## What Changes

### 1. 资产生成预览（3.5.3.5）

- IMAGE 生成预览路径：`POST /api/assets/preview-generate/`——对单镜头生成一张**低分辨率草稿图**（`size` 缩到 512 级、`quality: low`），产出**独立 IMAGE 资产行**（`metadata.preview_of_shot` 指向镜头、`metadata.preview: true` 标记），供用户确认画面方向后再做正式生成。
- **预览行四路隔离（design D1 决策）**：为避免污染，预览资产行**不挂 shot/character/episode FK**（目标记 `metadata.preview_of_shot`）且空 `input_fingerprint`——版本链（`_scope_filter` 不含它）、主图指针（`_update_current_asset_fk` 的 `self.shot` 不成立）、合成取图（按 shot 查询取不到）、下游派发（`handle_asset_ready` 要求 episode 非空）四路全部隔离；既有正式图不被 SUPERSEDED。
- 正式生成入口既有（redo 链路/流水线）；预览满意后走既有 `preview-redo` 预检 + `redo`（带 `preview_version`），或直接提案 `request_generation`。预览草稿图的**成本远低于正式**（低分辨率档位单价由 `AIModel.cost_config.preview_cost` 可选配置，缺省按 `PREVIEW_COST_RATIO`（1/3）比例估算——供应商多数按尺寸分档，512 级约为 1024 级 30-50% 价格）。
- 预算守卫：预览也走 dispatch_gate 计费闸（`IMAGE_GEN` TaskType，`input_summary.preview=True` 标记）；同一镜头已有进行中预览任务时拒绝重复请求（409）。

### 2. 资产版本对比 API（3.5.3.6）

- `GET /api/assets/{id}/compare/?against={other_id}`：同目标位置（play/episode/scene/shot/character/asset_type 六元组）两个版本的结构化对比——`identical`、字段级 diff（artifact_url/prompt/ai_model/parameters/metadata 摘要级/cost——**status 排除**：同位置旧版本被自动 SUPERSEDED，status 必然不同属版本机制噪声，顶层单独给 status_a/b）、`version_a/version_b`、`cost_delta`、时间。跨位置/跨剧拒绝（400/404）。
- 支持对比 VIDEO 历史版本（SUPERSEDED vs READY，对齐 download 端点的历史版本语义）；缺 `against` 参数时**返回同位置版本清单**（versions 列表：version/status/cost/created_at/artifact_url），前端可先列后选。

### 3. 智能批量生成（3.5.3.7）

- `POST /api/plays/{id}/batch-generate/`：同场景（或同角色定妆）的 IMAGE/AUDIO 一次性批量派发——本质上是对既有 `redo_scene`/`dispatch_image_and_tts` 的**批量编排端点**：一次请求收集目标镜头集合，逐镜头走既有派发闸（指纹复用、在跑去重、计费闸逐任务判定），全部通过的派发、任一被闸拒绝的明示跳过原因（`skipped: [{shot_id, reason}]`）。
- 智能性：**指纹复用先判**（同指纹 READY 资产不重复付费）、**在跑去重**（`_material_pending`）、**对白判空**（无对白镜头跳过 TTS）——三条既有守卫在批量层显式聚合呈现，让"批量成本降低"可归因（复用 N 个 + 跳过 M 个 = 省 N+M 次调用）。
- 权限：edit（写权限，派发即付费）；冻结剧拒绝；返回 `{dispatched: [...], reused: [...], skipped: [...]}` 三桶统计。
- 不做跨请求合并（IMAGE/TTS 受理即计费不可合并为单次调用——与 batching.py 只覆盖文本提案的边界一致）。

### 4. 单元测试（3.5.3.8）

- `test_asset_generation_optimization.py`：预览生成（低分辨率参数/独立资产行/不污染主图版本链/重复请求 409/计费闸标记）、版本对比（字段 diff/identical/跨位置 400/版本清单）、批量生成（派发/复用/跳过三桶/权限/冻结剧）三组 + 配置接线。

## Capabilities

### Changed

- `production/asset-generation`（MODIFIED +1：预览生成路径与批量派发编排）
- `production/asset-versions`（新 capability：资产版本对比与版本清单）

## Impact

- 代码：`tasks.py`（`generate_image` 预览档位分支）/ `views/asset.py`（preview-generate + compare 端点）/ `views/play.py`（batch-generate 端点）/ `dispatcher.py`（预览任务派发守卫）/ 新增 `apps/creation/pipeline/batch_generate.py`（批量编排）/ settings（`ENABLE_ASSET_PREVIEW`、`ASSET_PREVIEW_SIZE`、`PREVIEW_COST_RATIO`）
- 兼容性：`ENABLE_ASSET_PREVIEW` 默认 false——关闭时新端点 404，既有生成/合成/下载路径零变化；预览资产行不挂 shot FK，存量版本链/合成/`_supersede_previous_version` 全部不受影响
- 风险：预览成本估算失真（可选 `cost_config.preview_cost` 显式配置 + 1/3 比例兜底，估算口径在 metadata 明示）；批量端点被滥用烧钱（edit 权限 + 逐任务计费闸 + 在跑去重 + 冻结剧拒绝四层守卫，与单镜头 redo 同级）
- 3.5.3.5 验证条款"预览成本<正式的10%"与 3.5.3.7"批量成本降低20%+"的生产统计留真实环境（本地验证：低分辨率参数确实下发、复用/跳过逻辑正确）
