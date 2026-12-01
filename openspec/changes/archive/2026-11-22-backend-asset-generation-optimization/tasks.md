# Tasks

> 主计划 3.5.3 组资产侧四项（3.5.3.5 预览生成 / 3.5.3.6 版本对比 / 3.5.3.7 批量生成 / 3.5.3.8 测试）。三组提前实施第 3 组：前两组成本优化、信任分级已归档。

## 1. 配置与守卫

- [x] 1.1 settings + env.example：`ENABLE_ASSET_PREVIEW`（默认 false）/ `ASSET_PREVIEW_SIZE`（默认 "512x512"）/ `PREVIEW_COST_RATIO`（默认 0.333）；预览任务在跑守卫 `_preview_pending(shot)`（input_summary JSON path 过滤 preview 标记）；验证：AssetPreviewConfigTests（默认值 + 模板含键）+ dvadmin test_config 全绿。

## 2. 预览生成（3.5.3.5）

- [x] 2.1 worker 分支：`generate_image` 读 `input_summary.preview` → size/quality 覆盖低档、跳过指纹复用、产出行不挂 shot/character FK（`metadata.preview_of_shot` 记 id）、`metadata.preview: true`、空 `input_fingerprint`；验证：PreviewGenerationTests 5 组全绿——低分辨率参数断言、预览行隔离（shot/episode/character 全 None、空指纹、metadata 标记）、既有正式图不被 SUPERSEDED/主图指针不动/合成查询取不到预览行（design D1 四路隔离全断言）、ASSET_PREVIEW_SIZE 覆盖生效、非预览任务走既有路径零变化。
- [x] 2.2 端点 `POST /api/assets/preview-generate/ {shot_id}`：edit 权限、409 重复守卫、冻结剧拒绝、`ENABLE_ASSET_PREVIEW` 关闭 404；验证：PreviewEndpointTests 5 组全绿（派发+409 去重 / 开关关闭 404 / 只读 403 / 他剧镜头 404 不泄露存在性 / 冻结剧 4003）。

## 3. 版本对比（3.5.3.6）

- [x] 3.1 `GET /api/assets/{id}/compare/?against=`：六元组同位置判定、字段级 diff（artifact_url/prompt/ai_model/parameters/metadata 摘要级/cost——status 排除：同位置旧版本被自动 SUPERSEDED 属版本机制固有噪声，顶层单独给 status_a/b）、cost_delta、identical；无 against 返回版本清单（含 SUPERSEDED）；跨剧/跨位置 400；验证：AssetCompareTests 6 组全绿（字段 diff + 费用差额 / identical / 跨位置 400 / 跨剧 400 / 版本清单含历史版本 / 只读成员可对比）。

## 4. 批量生成（3.5.3.7）

- [x] 4.1 `pipeline/batch_generate.py`：scope=scene|episode 收集镜头，逐镜头逐类型走既有守卫（already_ready→reused 桶 / in_progress / no_dialogue / 计费闸→skipped 桶带 task_record_id+error），三桶聚合 `{dispatched, reused, skipped, summary}`；不做跨请求合并、不做批量 redo（v1 排除，design D5 明示）；验证：三桶聚合/各守卫路径/asset_types 过滤/episode 范围全断言。
- [x] 4.2 端点 `POST /api/plays/{id}/batch-generate/`：edit 权限、冻结剧拒绝；验证：BatchGenerateTests 9 组全绿（三桶 / 在跑去重 / 类型过滤 / 未知 scope 400 / 跨剧 400 / 只读 403 / 冻结 4003 / 计费闸逐任务——占满 ai 槽位后全归 skipped(billing_gate) / episode 范围）。

## 5. 测试、文档与验收（3.5.3.8）

- [x] 5.1 `test_asset_generation_optimization.py`：预览 5+5 组 + 对比 6 组 + 批量 9 组 + 配置 2 组 = 27 用例（design D8）；验证：全绿（`manage.py test` 27/27 OK）。
- [x] 5.2 docs/API.md：preview-generate 端点（低分辨率语义/预览行隔离四要点/409/开关/正式入口不变）、compare 端点（六元组/diff 字段白名单与 status 排除缘由/版本清单/历史版本）、batch-generate 端点（三桶语义/守卫原因枚举/不做合并与批量 redo 边界/权限）；前端消费清单新增"资产生成优化"4 条（预览按钮/对比面板先列后选/批量三桶展示/开关探测）。
- [x] 5.3 回归：pipeline+preview_redo+gen_params+asset_download 79 / billing_wiring+media 44 / local_worker+recovery+e2e / assistant_toolset+cost_estimator+preview 81 / production+rendition+ffmpeg 47 / proposal_tree+multi_agent+trust 114 / dvadmin test_config 5 分批全绿；全量套件通过（1664 基线 + 27 新用例）。
- [x] 5.4 验收：`openspec validate --strict` 通过；`validate --all` 全绿；Django check + makemigrations --check 干净（无新迁移——纯编排层与既有表消费）；主计划 3.5.3.5-3.5.3.8 勾选与状态表更新（Phase 3 仅余压测/指标项）。
