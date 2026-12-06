# 仓库机械清单（自动生成，勿手改）

> 生成时间：2026-12-06 22:40　|　git HEAD：`8104c7e`
> 生成命令：`python scripts/repo_index.py --write`
> 语义索引（职责/接缝/改动配方）见 `docs/engineering/repo-index.md`。

## 顶层目录

`_migrate/`, `application/`, `apps/`, `backup/`, `conf/`, `docs/`, `media/`, `openspec/`, `scripts/`, `templates/`

## apps/ai_gateway

- 生产代码：25 文件 / 7,137 行
- 测试模块：14
- 迁移：6（最新 `0006_aiprovider_protocol_config_and_more.py`）

### (根)

| 文件 | 行数 |
|---|---:|
| `adapters.py` | 1,776 |
| `model_catalog.py` | 964 |
| `probe.py` | 624 |
| `views.py` | 565 |
| `gateway.py` | 442 |
| `serializers.py` | 424 |
| `router.py` | 362 |
| `protocols.py` | 271 |
| `redis_client.py` | 252 |
| `models.py` | 236 |
| `parameters.py` | 222 |
| `smart_cache.py` | 142 |
| `http.py` | 134 |
| `circuit_breaker.py` | 131 |
| `security.py` | 95 |
| `cost_tracker.py` | 91 |
| `rate_limiter.py` | 89 |
| `credentials.py` | 74 |
| `lifecycle.py` | 62 |
| `errors.py` | 8 |
| `apps.py` | 7 |
| `__init__.py` | 5 |

### management/

| 文件 | 行数 |
|---|---:|
| `__init__.py` | 0 |

### management/commands/

| 文件 | 行数 |
|---|---:|
| `audit_model_capabilities.py` | 161 |
| `__init__.py` | 0 |

### 测试模块

`test_adapter_real.py`, `test_ai_gateway.py`, `test_cost_optimization.py`, `test_creation_models.py`, `test_credentials.py`, `test_model_discovery.py`, `test_model_parameters.py`, `test_protocol_adapters.py`, `test_protocol_probe.py`, `test_provider_model_capability.py`, `test_redis_store.py`, `test_review_remediation.py`, `test_router_model_type.py`, `test_url_safety_egress.py`

## apps/billing

- 生产代码：16 文件 / 1,085 行
- 测试模块：5
- 迁移：1（最新 `0001_initial.py`）

### (根)

| 文件 | 行数 |
|---|---:|
| `signals.py` | 31 |
| `apps.py` | 12 |
| `__init__.py` | 0 |

### models/

| 文件 | 行数 |
|---|---:|
| `wallet.py` | 120 |
| `__init__.py` | 3 |

### serializers/

| 文件 | 行数 |
|---|---:|
| `wallet.py` | 67 |
| `__init__.py` | 13 |

### services/

| 文件 | 行数 |
|---|---:|
| `wallet.py` | 309 |
| `quotas.py` | 167 |
| `gate.py` | 136 |
| `alarms.py` | 60 |
| `__init__.py` | 59 |

### tasks/

| 文件 | 行数 |
|---|---:|
| `expire_holds.py` | 14 |
| `__init__.py` | 1 |

### views/

| 文件 | 行数 |
|---|---:|
| `wallet.py` | 90 |
| `__init__.py` | 3 |

### 测试模块

`test_billing_error_contract.py`, `test_display_fallback.py`, `test_grant.py`, `test_quota_gates.py`, `test_wallet.py`

## apps/core

- 生产代码：23 文件 / 1,500 行
- 测试模块：4
- 迁移：0

### (根)

| 文件 | 行数 |
|---|---:|
| `__init__.py` | 5 |

### system/

| 文件 | 行数 |
|---|---:|
| `models.py` | 32 |
| `signals.py` | 31 |
| `permissions.py` | 28 |
| `apps.py` | 10 |
| `__init__.py` | 0 |

### system/management/

| 文件 | 行数 |
|---|---:|
| `__init__.py` | 0 |

### system/management/commands/

| 文件 | 行数 |
|---|---:|
| `init.py` | 90 |
| `__init__.py` | 0 |

### system/views/

| 文件 | 行数 |
|---|---:|
| `auth.py` | 172 |
| `__init__.py` | 0 |

### utils/

| 文件 | 行数 |
|---|---:|
| `media.py` | 603 |
| `encryption.py` | 100 |
| `renderers.py` | 94 |
| `url_safety.py` | 88 |
| `exception.py` | 72 |
| `storage.py` | 55 |
| `pagination.py` | 54 |
| `middleware.py` | 34 |
| `models.py` | 16 |
| `viewset.py` | 9 |
| `serializers.py` | 6 |
| `__init__.py` | 1 |

### 测试模块

`test_config.py`, `test_engineering_invariants.py`, `test_init.py`, `test_request_id.py`

## apps/creation

- 生产代码：106 文件 / 33,188 行
- 测试模块：71
- 迁移：34（最新 `0034_alter_taskrecord_status_assistantapproval.py`）

### (根)

| 文件 | 行数 |
|---|---:|
| `tasks.py` | 2,850 |
| `permissions.py` | 161 |
| `apps.py` | 20 |
| `__init__.py` | 0 |

### assistant/

| 文件 | 行数 |
|---|---:|
| `views.py` | 2,037 |
| `runner.py` | 1,340 |
| `tools.py` | 1,218 |
| `models.py` | 991 |
| `run_journal.py` | 960 |
| `change_sets.py` | 871 |
| `planning.py` | 870 |
| `proposals.py` | 781 |
| `session_tree.py` | 717 |
| `compaction.py` | 573 |
| `multi_agent.py` | 553 |
| `registry.py` | 527 |
| `run_spec.py` | 525 |
| `resilience.py` | 491 |
| `approvals.py` | 418 |
| `learning.py` | 391 |
| `preview.py` | 340 |
| `serializers.py` | 338 |
| `memory_layers.py` | 328 |
| `agent_review.py` | 289 |
| `tool_manifest.py` | 280 |
| `project_memory.py` | 270 |
| `policy.py` | 266 |
| `skills.py` | 255 |
| `cost_estimator.py` | 247 |
| `script_versions.py` | 243 |
| `events.py` | 239 |
| `evaluation.py` | 237 |
| `variants.py` | 216 |
| `proposal_ops.py` | 208 |
| `vision.py` | 205 |
| `consumers.py` | 167 |
| `tool_eval.py` | 155 |
| `trust.py` | 147 |
| `trace.py` | 130 |
| `inspiration.py` | 117 |
| `review.py` | 96 |
| `llm_text.py` | 93 |
| `eval_hooks.py` | 67 |
| `batching.py` | 41 |
| `tasks.py` | 18 |
| `__init__.py` | 1 |

### assistant/builtin/

| 文件 | 行数 |
|---|---:|
| `__init__.py` | 1 |

### assistant/builtin/skills/

| 文件 | 行数 |
|---|---:|
| `__init__.py` | 2 |

### assistant/sandbox/

| 文件 | 行数 |
|---|---:|
| `bootstrap.py` | 70 |
| `__init__.py` | 0 |

### management/

| 文件 | 行数 |
|---|---:|
| `__init__.py` | 0 |

### management/commands/

| 文件 | 行数 |
|---|---:|
| `seed_official_tools.py` | 253 |
| `run_local_worker.py` | 206 |
| `seed_skill_library.py` | 153 |
| `eval_assistant_tools.py` | 80 |
| `__init__.py` | 0 |

### models/

| 文件 | 行数 |
|---|---:|
| `novel.py` | 602 |
| `play.py` | 335 |
| `asset.py` | 225 |
| `operations.py` | 184 |
| `membership.py` | 134 |
| `__init__.py` | 68 |
| `agent.py` | 65 |

### pipeline/

| 文件 | 行数 |
|---|---:|
| `creator_flow.py` | 1,602 |
| `dispatcher.py` | 733 |
| `script_draft.py` | 507 |
| `timeline.py` | 208 |
| `preview_redo.py` | 193 |
| `script_layout.py` | 186 |
| `checkpoints.py` | 182 |
| `novel_adaptation.py` | 178 |
| `state_machine.py` | 172 |
| `redo.py` | 153 |
| `local_backend.py` | 139 |
| `recovery.py` | 139 |
| `gen_params.py` | 125 |
| `health.py` | 125 |
| `batch_generate.py` | 115 |
| `generation.py` | 111 |
| `__init__.py` | 1 |

### serializers/

| 文件 | 行数 |
|---|---:|
| `novel.py` | 507 |
| `agent.py` | 302 |
| `play.py` | 207 |
| `asset.py` | 88 |
| `operations.py` | 33 |
| `__init__.py` | 23 |
| `creator_flow.py` | 21 |

### views/

| 文件 | 行数 |
|---|---:|
| `play.py` | 930 |
| `novel.py` | 480 |
| `agent.py` | 218 |
| `asset.py` | 209 |
| `creator_flow.py` | 135 |
| `operations.py` | 121 |
| `admin_review.py` | 118 |
| `base.py` | 61 |
| `__init__.py` | 37 |
| `health.py` | 18 |

### workspace/

| 文件 | 行数 |
|---|---:|
| `import_service.py` | 262 |
| `manifest.py` | 240 |
| `import_precheck.py` | 165 |
| `export_service.py` | 148 |
| `download.py` | 93 |
| `save_service.py` | 92 |
| `storage.py` | 88 |
| `cleanup.py` | 51 |
| `__init__.py` | 7 |

### 测试模块

`test_agent_config_model_refs.py`, `test_agent_feedback_inspiration.py`, `test_agent_review.py`, `test_api_conventions.py`, `test_approvals.py`, `test_asset_download.py`, `test_asset_generation_optimization.py`, `test_assistant.py`, `test_assistant_harness.py`, `test_assistant_prereqs.py`, `test_assistant_tool_eval.py`, `test_assistant_toolset.py`, `test_auto_advance_gate.py`, `test_billing_wiring.py`, `test_canvas_board.py`, `test_change_sets.py`, `test_code_review_max.py`, `test_compact_permission.py`, `test_compaction.py`, `test_cost_estimator.py`, `test_creator_flow.py`, `test_creator_flow_smoke.py`, `test_derivatives_style.py`, `test_director_stage.py`, `test_e2e_dual_mode.py`, `test_evaluation.py`, `test_ffmpeg_quality.py`, `test_gen_params.py`, `test_generation_spec.py`, `test_harness_contracts.py`, `test_integration_fixes.py`, `test_learning.py`, `test_llm_text.py`, `test_local_worker.py`, `test_media.py`, `test_membership.py`, `test_membership_static.py`, `test_memory_layers.py`, `test_multi_agent.py`, `test_novel_adaptation.py`, `test_novel_workspace.py`, `test_pipeline.py`, `test_pipeline_awareness.py`, `test_planning.py`, `test_policy.py`, `test_preview.py`, `test_preview_redo.py`, `test_production.py`, `test_project_memory.py`, `test_proposal_tree.py`, `test_rbac.py`, `test_realtime_events.py`, `test_recovery_health.py`, `test_rendition.py`, `test_review_backlog.py`, `test_review_fixes.py`, `test_run_journal.py`, `test_run_spec.py`, `test_script_draft.py`, `test_script_layout.py`, `test_session_tree.py`, `test_skills.py`, `test_timeline_editing.py`, `test_tool_marketplace.py`, `test_tool_registry.py`, `test_tool_registry_runner.py`, `test_trust_autonomy.py`, `test_vision.py`, `test_workspace_export.py`, `test_workspace_manifest.py`, `tests.py`

## apps/distribution

- 生产代码：10 文件 / 946 行
- 测试模块：1
- 迁移：1（最新 `0001_initial.py`）

### (根)

| 文件 | 行数 |
|---|---:|
| `analytics.py` | 183 |
| `rendition.py` | 157 |
| `subtitles.py` | 154 |
| `views.py` | 130 |
| `models.py` | 110 |
| `publication.py` | 95 |
| `analytics_views.py` | 65 |
| `serializers.py` | 44 |
| `apps.py` | 7 |
| `__init__.py` | 1 |

### 测试模块

`test_distribution.py`

## apps/public_api

- 生产代码：5 文件 / 292 行
- 测试模块：1
- 迁移：0

### (根)

| 文件 | 行数 |
|---|---:|
| `tests.py` | 117 |
| `views.py` | 92 |
| `serializers.py` | 69 |
| `urls.py` | 10 |
| `__init__.py` | 4 |

### 测试模块

`tests.py`

## OpenSpec

### 主规格（openspec/specs）

| 域 | 能力 |
|---|---|
| `ai-gateway` | `adapters`, `cost-tracking`, `creation-models`, `credentials`, `provider-health`, `provider-management`, `rate-limit`, `routing-failover`, `smart-cache`, `tool-calling`, `vision` |
| `assistant` | `agent-feedback`, `approval`, `change-set`, `cost-optimization`, `cost-prediction`, `eval-hooks`, `evaluation`, `event-journal`, `inspiration`, `layered-memory`, `learning`, `llm-output-parsing`, `memory`, `multi-agent`, `pipeline-awareness`, `planning`, `policy`, `proposal`, `proposal-tree`, `realtime-events`, `review`, `review-feedback`, `run-spec`, `script-versioning`, `session`, `skills`, `tool-manifest`, `tool-registry`, `trace`, `tree-session`, `trust-level` |
| `auth` | `jwt-authentication`, `membership`, `object-permissions`, `rbac-roles` |
| `billing` | `quotas`, `wallet` |
| `creation` | `creator-flow`, `incremental-generation`, `novel-adaptation`, `novel-workspace`, `workspace` |
| `data-model` | `ai-config`, `asset-lifecycle`, `operations`, `play-structure` |
| `distribution` | `cost-analytics`, `format-adaptation`, `publication-workflow`, `subtitle-management` |
| `pipeline` | `checkpoint-integrity`, `dependency-redo`, `review-checkpoints`, `state-machine`, `task-dispatcher` |
| `platform` | `api-conventions`, `configuration`, `local-runtime` |
| `production` | `asset-generation`, `asset-versions`, `asset-vision-review`, `canvas-board`, `director-stage`, `export`, `preview-render`, `promo-derivatives`, `publish-flow`, `script-draft`, `script-generation`, `script-layout`, `timeline-editing`, `video-composition` |
| `public-api` | `.` |

### 变更（active 13 / archived 60）

- `2026-11-11-agent-maturity-upgrade`
- `2026-11-27-backend-phone-sms-auth`
- `2026-11-28-backend-play-editing-ux`
- `2026-11-29-backend-harness-canvas-protocol`
- `2026-11-29-backend-harness-canvas-web-runtime`
- `2026-11-29-backend-harness-extension-hub`
- `2026-11-29-backend-harness-learning-governance`
- `2026-11-29-backend-harness-observability`
- `2026-11-29-backend-harness-plan-ir`
- `2026-12-03-backend-provider-model-capability`
- `2026-12-03-backend-provider-model-metadata`
- `2026-12-05-backend-billing-settlement-wiring`
- `2026-12-05-backend-creator-mvp-p1`

## URL 路由（application/urls.py）

### router.register

`plays`, `episodes`, `scenes`, `shots`, `characters`, `voice-profiles`, `assets`, `asset-dependencies`, `asset-library`, `agent-configs`, `task-records`, `review-logs`, `novels`, `novel-volumes`, `novel-chapters`, `chapter-snapshots`, `story-assets`, `entity-relations`, `canvases`, `canvas-nodes`, `director-scenes`, `director-elements`, `shot-directing`, `compositions`, `tracks`, `clips`, `ai-providers`, `ai-models`, `cost-records`, `user-credentials`, `subtitle-tracks`, `distribution-channels`, `publications`, `assistant/sessions`, `assistant/runs`, `assistant/approvals`, `assistant/proposals`, `assistant/change-sets`, `assistant/memories`, `assistant/skills`, `assistant/evaluation`, `assistant/cost`, `assistant/review`, `assistant/review/feedback`, `inspirations`, `assistant/skill-library`, `assistant/experiments`, `assistant/tools`, `assistant/trust`

### 显式 path

`auth/register/`, `auth/login/`, `auth/refresh/`, `auth/logout/`, `auth/me/`, `auth/users/<int:pk>/platform-admin/`, `ai-models/creation/`, `ai-gateway/status/`, `ai-gateway/adapters/`, `ai-gateway/providers/probe/`, `ai-gateway/providers/<int:pk>/test/`, `ai-gateway/providers/<int:pk>/probe/`, `ai-gateway/providers/<int:pk>/models/`, `ai-gateway/providers/<int:pk>/models/import/`, `analytics/plays/<int:pk>/cost/`, `analytics/cost/by-provider/`, `analytics/cost/by-model/`, `analytics/cost-optimization/report/`, `analytics/production/stats/`, `analytics/publications/summary/`, `api/scripts/<int:play_id>/versions/merge/`, `api/scripts/<int:play_id>/versions/`, `api/scripts/<int:play_id>/versions/<int:pk>/branch/`, `api/scripts/<int:play_id>/versions/<int:pk>/diff/`, `api/characters/<int:character_id>/versions/`, `public/`, `admin/`, `api/`, `api/`, `api/`, `api/`, `api/admin/plays/<int:pk>/review/`, `api/admin/plays/<int:pk>/freeze/`, `api/admin/plays/<int:pk>/unfreeze/`, `api/admin/wallets/`, `api/admin/wallets/<int:user_pk>/adjust/`, `api/wallet/`, `api/assistant/realtime/config/`, `api/`, `api/health/`

## 配置开关（application/settings.py）

| 开关 | 行号 |
|---|---:|
| `ENABLE_BILLING_HOLD` | 252 |
| `ENABLE_CROSS_ROUTE_FALLBACK` | 257 |
| `ENABLE_MEMORY_SYSTEM` | 461 |
| `ENABLE_PLANNING` | 463 |
| `ENABLE_PLANNING_TOT` | 464 |
| `ENABLE_REFLEXION` | 465 |
| `ENABLE_EVALUATION` | 467 |
| `ENABLE_MULTI_AGENT` | 470 |
| `ENABLE_AGENT_COLLABORATION` | 471 |
| `ENABLE_AGENT_COMPETITION` | 472 |
| `ENABLE_LEARNING` | 474 |
| `ENABLE_SKILL_LIBRARY` | 475 |
| `ENABLE_MULTIMODAL` | 477 |
| `ENABLE_VISION_UNDERSTANDING` | 479 |
| `ENABLE_MULTI_PROPOSAL` | 483 |
| `ENABLE_CHANGE_SETS` | 487 |
| `ENABLE_HARNESS_TOOL_PROFILES` | 492 |
| `ENABLE_CONTEXT_COMPACTION` | 497 |
| `ENABLE_BRANCH_SUMMARY` | 500 |
| `ENABLE_SESSION_TREE` | 503 |
| `ENABLE_SKILLS` | 506 |
| `ENABLE_AGENT_REVIEW` | 509 |
| `ENABLE_TOOL_REGISTRY` | 513 |
| `ENABLE_REALTIME_EVENTS` | 533 |
| `ENABLE_LAYERED_MEMORY` | 561 |
| `ENABLE_INSPIRATION_LIBRARY` | 571 |
| `ENABLE_SMART_CACHE` | 581 |
| `ENABLE_SEMANTIC_CACHE` | 585 |
| `ENABLE_BATCH_GENERATION` | 589 |
| `ENABLE_PROGRESSIVE_AUTONOMY` | 592 |
| `ENABLE_ASSET_PREVIEW` | 606 |

## 文档章节索引（按需读取）

> 用法：先在此定位行号，再用 Read 的 `offset`/`limit` 只读该节，不要整读大文件。

### docs/API.md

| 行 | 级别 | 标题 |
|---:|---|---|
| 8 | H2 | 阅读索引（先读这里，不要整读） |
| 32 | H2 | 0. 通用说明 |
| 51 | H2 | 0.1 响应格式与错误码（BREAKING） |
| 55 | H3 | 成功响应 |
| 63 | H3 | 分页响应 |
| 73 | H3 | 错误响应 |
| 93 | H3 | 业务错误码表 |
| 131 | H3 | 不包装的响应 |
| 136 | H3 | 新旧对照与前端迁移要点 |
| 148 | H2 | 0.2 通用说明（旧版备注） |
| 150 | H3 | 枚举取值速查 |
| 169 | H2 | 1. 认证 `/api/auth/` |
| 171 | H3 | POST /api/auth/register/ |
| 181 | H3 | POST /api/auth/login/ |
| 187 | H3 | POST /api/auth/refresh/ |
| 193 | H3 | POST /api/auth/logout/ |
| 199 | H3 | GET /api/auth/me/ |
| 203 | H3 | PUT /api/auth/users/{id}/platform-admin/ |
| 209 | H2 | 2. 短剧 `/api/plays/` |
| 219 | H3 | 创作者五步流程（creator-mvp-flow） |
| 273 | H3 | 剧内成员（邀请接受制） |
| 286 | H3 | POST /api/plays/{id}/approve/ |
| 290 | H3 | POST /api/plays/{id}/reject/ |
| 295 | H3 | POST /api/plays/{id}/preview-redo/ |
| 302 | H3 | POST /api/plays/{id}/redo/ |
| 309 | H3 | POST /api/plays/{id}/batch-generate/ |
| 317 | H3 | POST /api/plays/{id}/save/ |
| 323 | H3 | POST /api/plays/{id}/export/ |
| 329 | H3 | POST /api/plays/import-precheck/ |
| 334 | H3 | POST /api/plays/import-confirm/ |
| 341 | H3 | GET /api/health/ |
| 347 | H3 | POST /api/task-records/{id}/cancel/ |
| 351 | H3 | POST /api/task-records/{id}/retry-failed/ |
| 356 | H3 | POST /api/task-records/{id}/issue-recovery-token/ |
| 361 | H3 | POST /api/task-records/{id}/confirm-recovery/ |
| 366 | H3 | POST /api/plays/{id}/clear-cache/ |
| 371 | H3 | POST /api/plays/{id}/publish/ |
| 377 | H2 | 3. 生产树资源（PlayScoped，按归属隔离） |
| 391 | H2 | 4. 资产 `/api/assets/`、依赖、素材库 |
| 393 | H3 | 资产 `/api/assets/` |
| 399 | H3 | POST /api/assets/preview-generate/ |
| 407 | H3 | GET /api/assets/{id}/compare/ |
| 415 | H3 | GET /api/assets/{id}/download/ |
| 425 | H3 | 资产依赖 `/api/asset-dependencies/` |
| 428 | H3 | 素材库 `/api/asset-library/` |
| 432 | H3 | 声线 `/api/voice-profiles/` |
| 437 | H2 | 5. AI 配置 `/api/` |
| 439 | H3 | 供应商 `/api/ai-providers/`（按 `visibility` 分流） |
| 449 | H3 | 用户凭证 `/api/user-credentials/`（属主私有） |
| 466 | H3 | 模型 `/api/ai-models/`（仅 admin） |
| 494 | H3 | 配方 `/api/agent-configs/`（认证用户；平台管理员可见全量，普通用户仅自己 + 模板） |
| 517 | H2 | 6. 运营记录 |
| 529 | H2 | 7. 字幕 `/api/subtitle-tracks/` |
| 534 | H3 | POST /api/subtitle-tracks/{id}/approve/ |
| 537 | H3 | GET /api/subtitle-tracks/{id}/export/srt |
| 540 | H3 | GET /api/subtitle-tracks/{id}/export/vtt |
| 545 | H2 | 8. 分发 `/api/` |
| 547 | H3 | 发布渠道 `/api/distribution-channels/`（仅 admin） |
| 550 | H3 | 发布记录 `/api/publications/`（PlayScoped） |
| 569 | H2 | 9. AI Gateway `/api/ai-gateway/`（仅 admin） |
| 571 | H3 | GET /api/ai-gateway/status/ |
| 589 | H3 | GET /api/ai-gateway/adapters/ |
| 592 | H3 | 能力优先路由（2026-12-03 P0） |
| 613 | H3 | GET /api/ai-gateway/providers/{id}/models/ |
| 626 | H3 | POST /api/ai-gateway/providers/{id}/models/import/ |
| 638 | H3 | POST /api/ai-gateway/providers/{id}/test/ |
| 647 | H3 | POST /api/ai-gateway/providers/{id}/probe/ |
| 653 | H3 | POST /api/ai-gateway/providers/probe/ |
| 692 | H3 | 只读审计命令 |
| 695 | H3 | AI Gateway 错误与警告标识（通道归类） |
| 719 | H2 | 9.5 创作助手 `/api/assistant/` |
| 723 | H3 | 会话 `/api/assistant/sessions/` |
| 836 | H3 | 执行审批 `/api/assistant/approvals/`（P1-1） |
| 854 | H3 | 工具（默认 32 个；开关相关工具按开启追加） |
| 887 | H3 | 提案 `/api/assistant/proposals/` |
| 908 | H3 | 长期记忆 `/api/assistant/memories/{play_id}/` |
| 913 | H3 | 结构化记忆条目（Phase 3.4，开关 `ENABLE_LAYERED_MEMORY` 默认关闭） |
| 937 | H3 | 原子变更集 `/api/assistant/change-sets/`（开关 `ENABLE_CHANGE_SETS` 默认关闭） |
| 975 | H3 | 灵感库 `/api/inspirations/`（Phase 3.5.1） |
| 992 | H3 | 审查反馈 `/api/assistant/review/feedback/`（Phase 3.5.2，开关 `ENABLE_AGENT_REVIEW` 默认关闭） |
| 1012 | H3 | 工具注册表 `/api/assistant/tools/`（Phase 3.1，开关 `ENABLE_TOOL_REGISTRY` 默认关闭） |
| 1043 | H3 | 工具市场与生态（Phase 3.1 市场侧，复用开关 `ENABLE_TOOL_REGISTRY`） |
| 1095 | H3 | 实时事件通道（Phase 3.2，开关 `ENABLE_REALTIME_EVENTS` 默认关闭） |
| 1156 | H3 | 信任分级与渐进自主（Phase 3.2.5 / 3.2.6，开关 `ENABLE_PROGRESSIVE_AUTONOMY` 默认关闭） |
| 1348 | H3 | 小说工作区（2026-11-23 组 1 novel-workspace） |
| 1381 | H2 | 10. 分析统计 `/api/analytics/`（仅 admin） |
| 1383 | H3 | GET /api/analytics/plays/{id}/cost/ |
| 1386 | H3 | GET /api/analytics/cost/by-provider/?start_date=&end_date= |
| 1389 | H3 | GET /api/analytics/cost/by-model/?start_date=&end_date= |
| 1392 | H3 | GET /api/analytics/cost-optimization/report/?month=YYYY-MM（Phase 3.3 成本优化） |
| 1399 | H3 | GET /api/analytics/production/stats/ |
| 1402 | H3 | GET /api/analytics/publications/summary/ |
| 1407 | H2 | 11. 公开区 `/api/public/`（匿名只读） |
| 1411 | H3 | GET /api/public/plays/?genre=&search=&ordering=&page=&limit= |
| 1417 | H3 | GET /api/public/plays/{id}/ |
| 1423 | H3 | GET /api/public/stats/ |
| 1429 | H2 | 12. Django Admin `/admin/` |
| 1435 | H2 | 13. 端到端生产流程示例 |
| 1449 | H2 | 附：基础设施说明 |

### docs/DEPLOY.md

| 行 | 级别 | 标题 |
|---:|---|---|
| 5 | H2 | 0. 从零开始（新机器 / 新 clone） |
| 19 | H2 | 1. 启动入口 |
| 29 | H3 | Windows 本地模式启动（工作台 Stage C1） |
| 59 | H2 | 2. 配置来源 |
| 67 | H3 | 配置项清单 |
| 88 | H3 | 双模式部署（工作台 Stage A1） |
| 110 | H3 | 项目目录与导入导出（工作台 Stage B1/B2） |
| 127 | H3 | 密钥与调试开关 |
| 132 | H3 | 计费派发闸（shared 部署） |
| 164 | H3 | 工具执行审批（P1-1） |
| 175 | H2 | 3. 初始化基础数据 |
| 188 | H2 | 4. 迁移重置 |

### docs/engineering/rework-retrospective-2026-11.md

| 行 | 级别 | 标题 |
|---:|---|---|
| 9 | H2 | 阅读指引 |
| 27 | H2 | 0. 一页结论 |
| 45 | H2 | 1. 数据口径与限制 |
| 47 | H3 | 1.1 为什么不能只看 git |
| 65 | H3 | 1.2 因此本文的统计方式 |
| 75 | H2 | 2. 全周期时间线与返工波次 |
| 109 | H2 | 3. 缺陷/返工分类 |
| 132 | H2 | 4. 根因分析 |
| 134 | H3 | RC-1 横切契约没有单一事实源 |
| 156 | H3 | RC-2 权限与租户边界靠端点手工复制 |
| 180 | H3 | RC-3 状态机是隐式的，新状态只接一半 |
| 202 | H3 | RC-4 测试验证的是“实现形状”，不是“契约” |
| 223 | H3 | RC-5 修复局部化，没有“同类扫描” |
| 243 | H3 | RC-6 归档/规格流程手工合并，路径与顺序无校验 |
| 263 | H3 | RC-7 跨端与真实环境验收滞后 |
| 283 | H3 | RC-8 提交粒度与历史管理失败 |
| 304 | H3 | RC-9 初始交付横向铺开，没有先打通一条纵向切片 |
| 323 | H3 | RC-10 结构性迁移只验证“能跑”，不验证“测试真的被收集、旧路径真的清零” |
| 348 | H2 | 5. 回滚与重复修改专项 |
| 350 | H3 | 5.1 回滚 |
| 363 | H3 | 5.2 重复修改 |
| 379 | H3 | 5.3 修复引入回归的机制 |
| 390 | H2 | 6. 已经有效的做法（不要推翻） |
| 405 | H2 | 7. 预防体系（本次已落地） |
| 415 | H3 | 7.1 规则层（CLAUDE.md） |
| 430 | H3 | 7.2 自动化层（`scripts/quality_gate.py`） |
| 447 | H3 | 7.3 测试层（`test_engineering_invariants.py`） |
| 456 | H3 | 7.4 Skill 层（`backend-change-quality-gate`） |
| 472 | H3 | 7.5 流程层 |
| 482 | H2 | 8. 30 天落地计划 |
| 494 | H2 | 9. 度量 |
| 511 | H2 | 10. 附录：返工事件索引 |
| 540 | H2 | 11. 复访触发 |

### docs/engineering/harness-engineering-review-2026-12.md

| 行 | 级别 | 标题 |
|---:|---|---|
| 11 | H2 | 0. 一句话结论 |
| 15 | H2 | 1. 范围与定义 |
| 28 | H2 | 2. 外部实践摘要 |
| 30 | H3 | 2.1 OpenAI：Harness Engineering |
| 44 | H3 | 2.2 Anthropic：Effective Harnesses for Long-Running Agents |
| 56 | H3 | 2.3 Anthropic：Context Engineering |
| 69 | H3 | 2.4 Anthropic：Building Effective Agents / Writing Tools for Agents |
| 77 | H3 | 2.5 Claude Code 官方最佳实践 |
| 87 | H3 | 2.6 GitHub Spec Kit：Spec-driven development |
| 94 | H3 | 2.7 12-Factor Agents |
| 100 | H3 | 2.8 AGENTS.md 与 OpenAI Codex harness |
| 107 | H3 | 2.9 Anthropic 多智能体研究系统 |
| 114 | H3 | 2.10 Claude Code memory / skills / subagents 机制补充 |
| 123 | H2 | 3. 对照矩阵：本项目现状 |
| 146 | H3 | 3.1 第二轮补充对照（2026-12-05） |
| 167 | H2 | 4. 建议路线图（按投入产出排序） |
| 171 | H3 | P0：低成本、直接补缺口（建议本周） |
| 192 | H3 | P1：一到两周（2026-12-05 已实施） |
| 200 | H3 | P2：可选 |
| 206 | H3 | 4.1 逐项落地清单 |
| 221 | H2 | 5. 不建议照搬的内容 |
| 235 | H2 | 6. 衡量是否变好 |
| 248 | H2 | 7. 复访触发 |
| 255 | H2 | Sources |

### docs/engineering/spec-review-process.md

| 行 | 级别 | 标题 |
|---:|---|---|
| 8 | H2 | 1. 目的 |
| 16 | H2 | 2. 角色与边界 |
| 27 | H2 | 3. 流程 |
| 36 | H2 | 4. fail-closed 覆盖矩阵 |
| 56 | H2 | 5. 审查输出格式 |
| 74 | H2 | 6. 已实施 change 的追溯原则 |
| 86 | H2 | 7. 维护 |

### docs/engineering/harness-metrics.md

| 行 | 级别 | 标题 |
|---:|---|---|
| 7 | H2 | 1. 记录什么 |
| 18 | H2 | 2. 用法 |
| 35 | H2 | 3. 月度复盘问题 |
| 44 | H2 | 4. 约束 |

### docs/engineering/assistant-tool-eval.md

| 行 | 级别 | 标题 |
|---:|---|---|
| 7 | H2 | 1. 任务集 |
| 18 | H2 | 2. 使用 |
| 31 | H2 | 3. 指标 |
| 41 | H2 | 4. 维护 |

### docs/harness/README.md

| 行 | 级别 | 标题 |
|---:|---|---|
| 11 | H2 | 1. 这份文档解决什么 |
| 23 | H2 | 2. 怎么用 |
| 30 | H2 | 3. 证据等级 |
| 51 | H2 | 4. 分层借鉴原则 |
| 63 | H2 | 5. 当前项目基线 |
| 65 | H3 | 5.1 已有优势（不要重复造） |
| 78 | H3 | 5.2 主要缺口 |
| 92 | H2 | 6. 经验卡片索引 |
| 123 | H2 | 7. 改进路线图 |
| 138 | H2 | 8. 迭代协议 |
| 140 | H3 | 8.1 卡片生命周期 |
| 156 | H3 | 8.2 新增一条经验 |
| 168 | H3 | 8.3 更新规则 |
| 175 | H3 | 8.4 复访节奏 |
| 185 | H2 | 9. 度量 |
| 204 | H2 | 10. 相关文档 |

### docs/harness/decision-log.md

| 行 | 级别 | 标题 |
|---:|---|---|
| 6 | H2 | 决策索引 |
| 42 | H2 | 2026-11-29 建立经验库与首轮决策 |
| 44 | H3 | D-001 采用“提案优先 + 执行审批”双通道 |
| 51 | H3 | D-002 事件日志先于实时流 |
| 58 | H3 | D-003 RunSpec 先 JSON 后表 |
| 65 | H3 | D-004 工具 profile 默认关闭，先影子观测 |
| 72 | H3 | D-005 P3 网页不采用 PTY |
| 79 | H3 | D-006 学习技能默认不自动激活 |
| 86 | H3 | D-007 MCP 先 allowlist，不做市场 |
| 93 | H3 | D-008 不把 coding agent 的运行时拓扑直接搬进短剧 |
| 100 | H3 | D-009 P0-2 并入 P1-2，RunSpec 改存 AssistantRun |
| 107 | H3 | D-010 事件日志、恢复与幂等的边界 |
| 114 | H3 | D-011 单一提问入口，升级 `ask_user` 而不新增第二工具 |
| 121 | H3 | D-012 计划在轮次开始可见，运行中不重建 system prompt |
| 128 | H3 | D-013 步骤绑定只用于 execute 副作用工具 |
| 135 | H3 | D-014 计划工具必须进 manifest 与模式工具面 |
| 142 | H3 | D-015 计划跟踪与自动规划解耦 |
| 149 | H3 | D-016 暂停态统一接入生命周期，计划拒绝继续规划 |
| 156 | H3 | D-017 语义计划、进度投影、revision 历史三层存储 |
| 163 | H3 | D-018 宿主 outcome 终止，暂停工具独占批次 |
| 170 | H3 | D-019 保留 TTS 为创作必需，视频原生音频暂作后续可选能力 |
| 177 | H3 | D-020 TTS 改为可选能力（取代 D-019 的“必需”结论） |
| 184 | H3 | D-021 将 fresh-eyes spec 审查流程固化为仓库文档与门禁 |
| 191 | H3 | D-022 模糊需求先质询后立项（R0） |
| 198 | H3 | D-023 上下文焦虑防护（R8.5）与 lint 验证层补齐 |
| 205 | H3 | D-024 手抄精确数字降为量级，机械核对量级 |
| 212 | H3 | D-025 任务边界：WIP=1 与归档完成度硬门禁 |
| 219 | H3 | D-026 功能清单式边界：不建第二事实源，evidence 腿接进归档流程 |
| 226 | H3 | D-027 防提前宣告完成：终止判定外部化已具备，层 3 证据落盘补全 |
| 233 | H3 | D-028 审查发现升格为机械检查的通道成文 |
| 240 | H3 | D-029 会话交接六子项裁决：三项已具备、三项不采纳 |
| 247 | H3 | D-030 能力优先路由：按模型能力而非供应商类型路由，拒绝按供应商/厂商拆分 |
| 255 | H3 | D-031 协议优先适配器与参数契约：协议是唯一分发维度，参数不逐模型硬编码 |
| 264 | H2 | 拒绝/暂缓清单 |
| 289 | H2 | 已取代决策（防"过时文档比没文档更危险"：被取代的结论保留在原位，但**使用时以本表为准**） |
| 298 | H2 | 卡片状态变更 |
| 308 | H2 | 复访记录 |
| 317 | H2 | 变更日志 |

### docs/harness/experience-cards.md

| 行 | 级别 | 标题 |
|---:|---|---|
| 7 | H2 | 卡片模板 |
| 10 | H2 | HX-NNN 标题 |
| 26 | H2 | HX-001 微内核与扩展边界 |
| 39 | H2 | HX-002 会话树与分支导航 |
| 52 | H2 | HX-003 压缩与渐进披露 |
| 65 | H2 | HX-004 工具面分层与延迟暴露 |
| 78 | H2 | HX-005 工具元数据与能力 profile |
| 91 | H2 | HX-006 RunSpec 冻结运行契约 |
| 104 | H2 | HX-007 策略与审批分离 |
| 117 | H2 | HX-008 审批绑定精确参数 |
| 130 | H2 | HX-009 事件日志作为事实源 |
| 143 | H2 | HX-010 恢复、幂等与 fencing |
| 156 | H2 | HX-011 计划 IR 与执行约束 |
| 169 | H2 | HX-012 子代理上下文隔离 |
| 182 | H2 | HX-013 学习治理与技能版本 |
| 195 | H2 | HX-014 MCP 与扩展生态 |
| 208 | H2 | HX-015 沙箱与信任边界 |
| 221 | H2 | HX-016 可观测、审计与回放 |
| 234 | H2 | HX-017 网页运行时替代 PTY |
| 247 | H2 | HX-018 反模式清单 |
| 268 | H2 | 2026-12-01 定向调研新增（P1-3 阻塞项） |
| 273 | H2 | HX-019 单一提问入口与持久化暂停 |
| 286 | H2 | HX-020 计划可见性：轮次开始注入，运行中不改 prompt |
| 299 | H2 | HX-021 Plan Mode 是协作姿态，不是安全边界 |
| 312 | H2 | HX-022 步骤绑定只用于副作用工具 |
| 325 | H2 | HX-023 计划/进度/revision 三层分离 |
| 338 | H2 | HX-024 暂停工具独占批次 |
| 351 | H2 | HX-025 宿主终止协议，不照搬 control 对象 |
| 364 | H2 | HX-026 计划审批拒绝后继续规划 |

### docs/harness/verification-ledger.md

| 行 | 级别 | 标题 |
|---:|---|---|
| 13 | H2 | 2026-12-01 creator-mvp-flow（创作者五步向导） |
| 25 | H2 | 2026-12-03 provider-model-capability（协议优先适配器 / 参数契约 / 协议探测） |

### docs/evaluation.md

| 行 | 级别 | 标题 |
|---:|---|---|
| 5 | H2 | 指标定义 |
| 15 | H2 | 数据模型 |
| 22 | H2 | API |
| 31 | H2 | 周期报告 |
| 36 | H2 | 安全评估 |
| 40 | H2 | 设计说明 |

### docs/research/harness-architecture-comparison.md

| 行 | 级别 | 标题 |
|---:|---|---|
| 9 | H2 | 1. 执行摘要 |
| 21 | H2 | 2. Pi Agent架构详解 |
| 25 | H3 | 2.1 设计哲学 |
| 35 | H3 | 2.2 Agent Loop |
| 65 | H3 | 2.3 上下文组装 |
| 100 | H3 | 2.4 会话存储 |
| 136 | H3 | 2.5 上下文压缩（Compaction） |
| 187 | H3 | 2.6 扩展系统 |
| 220 | H3 | 2.7 接口模式 |
| 238 | H3 | 2.8 Pi的设计取舍 |
| 252 | H2 | 3. Claude Code架构详解 |
| 256 | H3 | 3.1 设计哲学 |
| 266 | H3 | 3.2 Agent Loop |
| 300 | H3 | 3.3 工具系统 |
| 330 | H3 | 3.4 上下文管理 |
| 380 | H3 | 3.5 Subagent编排 |
| 402 | H3 | 3.6 安全与权限 |
| 417 | H3 | 3.7 Claude Code的设计取舍 |
| 438 | H2 | 4. Codex CLI架构详解 |
| 442 | H3 | 4.1 设计哲学 |
| 452 | H3 | 4.2 Agent Loop |
| 466 | H3 | 4.3 三级自主模式 |
| 491 | H3 | 4.4 工具系统 |
| 506 | H3 | 4.5 沙箱执行 |
| 522 | H3 | 4.6 认证方式 |
| 532 | H3 | 4.7 Codex CLI的设计取舍 |
| 548 | H2 | 5. 架构对比总结 |
| 550 | H3 | 5.1 核心架构对比 |
| 561 | H3 | 5.2 Agent Loop对比 |
| 572 | H3 | 5.3 上下文管理对比 |
| 582 | H3 | 5.4 会话管理对比 |
| 592 | H3 | 5.5 扩展机制对比 |
| 602 | H3 | 5.6 安全性对比 |
| 613 | H2 | 6. 对短剧agent的启示 |
| 615 | H3 | 6.1 从Pi学习 |
| 629 | H3 | 6.2 从Claude Code学习 |
| 643 | H3 | 6.3 从Codex CLI学习 |
| 655 | H3 | 6.4 短剧agent架构建议 |
| 691 | H2 | 7. 关键决策点 |
| 693 | H3 | 7.1 核心大小 |
| 710 | H3 | 7.2 扩展机制 |
| 730 | H3 | 7.3 自主性控制 |
| 750 | H2 | 8. 结论 |
| 752 | H3 | 8.1 三个框架的共同点 |
| 760 | H3 | 8.2 三个框架的不同点 |
| 782 | H3 | 8.3 对短剧agent的最终建议 |
| 801 | H2 | 9. 参考资源 |
| 803 | H3 | Pi Agent |
| 809 | H3 | Claude Code |
| 814 | H3 | Codex CLI |
| 819 | H3 | 相关研究 |

### docs/research/plan-ir-blocker-decisions.md

| 行 | 级别 | 标题 |
|---:|---|---|
| 8 | H2 | 0. 结论摘要 |
| 21 | H2 | 1. 调研证据 |
| 23 | H3 | 1.1 本地经验（已沉淀，直接适用） |
| 36 | H3 | 1.2 开源产品事实 |
| 49 | H3 | 1.3 跨产品结论 |
| 74 | H2 | 2. 八项决策 |
| 76 | H3 | D1（B1）：`ask_user` 单入口 + 持久化输入请求 |
| 109 | H3 | D2（B2）：计划在轮次开始时可见，运行中不改 system prompt |
| 140 | H3 | D3（B3）：Plan Mode 状态机与 step 绑定边界 |
| 181 | H3 | D4（B4）：计划工具的 manifest 与模式工具面 |
| 204 | H3 | D5（B5）：计划跟踪与自动规划解耦 |
| 226 | H3 | D6（B6）：暂停态统一接入 P1-2 生命周期 |
| 262 | H3 | D7（B7）：语义计划、进度投影、revision 历史三层存储 |
| 291 | H3 | D8（B8）：`submit_plan` 用宿主 outcome，不用 Pi control 对象 |
| 322 | H2 | 3. 目标架构 |
| 324 | H3 | 3.1 工具面矩阵 |
| 335 | H3 | 3.2 数据模型 |
| 346 | H3 | 3.3 一次 Plan Mode 的完整时序 |
| 360 | H3 | 3.4 错误码 |
| 374 | H2 | 4. 兼容与开关 |
| 386 | H2 | 5. 测试映射（B1–B8） |
| 399 | H2 | 6. 明确不照搬 |
| 412 | H2 | 7. 风险与待确认 |
| 424 | H2 | 8. 对 P1-3 tasks.md 的具体改动清单 |
| 450 | H2 | 9. 来源 |

### docs/research/plan-ir-execution-survey.md

| 行 | 级别 | 标题 |
|---:|---|---|
| 8 | H2 | 1. 结论摘要 |
| 20 | H2 | 2. 横向对比 |
| 39 | H2 | 3. 产品逐个 |
| 41 | H3 | 3.1 Claude Code / Claude Agent SDK（E2） |
| 50 | H3 | 3.2 OpenAI Codex CLI（E1） |
| 58 | H3 | 3.3 Gemini CLI（E1/E2） |
| 66 | H3 | 3.4 Cline / Roo Code（E2） |
| 72 | H3 | 3.5 Aider（E2） |
| 77 | H3 | 3.6 LangGraph（E1 tutorial / E2 docs） |
| 83 | H3 | 3.7 CrewAI（E2） |
| 89 | H3 | 3.8 AutoGen（E2） |
| 94 | H3 | 3.9 OpenAI Agents SDK（E2） |
| 100 | H3 | 3.10 OpenHands（E2） |
| 108 | H3 | 3.11 Pi（E1） |
| 116 | H3 | 3.12 Hermes（E1） |
| 123 | H3 | 3.13 DeepSeek Harness（DSH，E1/E2） |
| 133 | H3 | 3.14 OpenClaw（既有调研，E1/E2） |
| 138 | H2 | 4. 模式提炼 |
| 140 | H3 | 4.1 两个物件，不要混 |
| 146 | H3 | 4.2 计划可见性 |
| 150 | H3 | 4.3 步骤绑定 |
| 157 | H3 | 4.4 审批层次 |
| 164 | H3 | 4.5 ASK_USER |
| 170 | H3 | 4.6 恢复 |
| 176 | H3 | 4.7 风险与预算 |
| 181 | H3 | 4.8 反模式 |
| 194 | H3 | 4.9 开源对照补充结论 |
| 202 | H2 | 5. 对 P1-3 的建议 |
| 204 | H3 | 5.1 定位：显式 Plan Mode，而非“复杂度自动上锁” |
| 211 | H3 | 5.2 两个物件 |
| 217 | H3 | 5.3 可见性与绑定 |
| 224 | H3 | 5.4 审批 |
| 233 | H3 | 5.5 ASK_USER |
| 240 | H3 | 5.6 恢复 |
| 246 | H3 | 5.7 风险与预算 |
| 253 | H3 | 5.8 修订与审批失效 |
| 259 | H3 | 5.9 规格与拆分 |
| 268 | H2 | 6. 需要拍板的问题（推荐项） |
| 278 | H2 | 7. 来源 |

### docs/research/shortplay-agent-unique-needs.md

| 行 | 级别 | 标题 |
|---:|---|---|
| 8 | H2 | 1. 短剧Agent的独特性分析 |
| 10 | H3 | 1.1 与通用Coding Agent的本质区别 |
| 21 | H3 | 1.2 短剧Agent独有的核心需求 |
| 33 | H2 | 2. 独特需求设计方案 |
| 35 | H3 | 2.1 提案系统（Proposal System） |
| 120 | H2 | 3. 流水线集成设计（Pipeline Integration） |
| 131 | H3 | 3.1 Agent感知的流水线控制 |
| 160 | H3 | 3.2 智能任务调度 |
| 178 | H3 | 3.3 流水线断点恢复 |
| 198 | H2 | 4. 多模态资产生成设计（Multimodal Asset Generation） |
| 209 | H3 | 4.1 资产生成策略优化 |
| 235 | H3 | 4.2 资产版本对比 |
| 268 | H3 | 4.3 资产生成预览 |
| 288 | H2 | 5. 版本控制设计（Version Control） |
| 299 | H3 | 5.1 剧本版本分支 |
| 321 | H3 | 5.2 角色版本管理 |
| 341 | H3 | 5.3 提案历史 |
| 374 | H2 | 6. 成本控制设计（Cost Control） |
| 385 | H3 | 6.1 成本预测 |
| 414 | H3 | 6.2 成本优化建议 |
| 438 | H3 | 6.3 成本告警 |
| 458 | H2 | 7. 创意探索设计（Creative Exploration） |
| 469 | H3 | 7.1 多方案生成 |
| 493 | H3 | 7.2 风格探索 |
| 510 | H3 | 7.3 灵感库 |
| 533 | H2 | 8. 审查机制设计（Review Mechanism） |
| 544 | H3 | 8.1 Agent辅助审查 |
| 573 | H3 | 8.2 协作审查 |
| 598 | H3 | 8.3 审查报告 |
| 634 | H2 | 9. 实施优先级 |
| 636 | H3 | P0（立即实施，1-2个月） |
| 642 | H3 | P1（中期实施，3-6个月） |
| 648 | H3 | P2（长期实施，6-12个月） |
| 656 | H2 | 10. 总结 |

### docs/research/tool-permission-approval-survey.md

| 行 | 级别 | 标题 |
|---:|---|---|
| 10 | H2 | 1. 结论摘要 |
| 47 | H2 | 2. 调研范围与方法 |
| 67 | H2 | 3. 横向对比 |
| 69 | H3 | 3.1 总表 |
| 87 | H3 | 3.2 四层关系 |
| 100 | H2 | 4. 产品逐个 |
| 102 | H3 | 4.1 Claude Code / Claude Agent SDK |
| 119 | H3 | 4.2 OpenAI Codex CLI |
| 144 | H3 | 4.3 Gemini CLI |
| 158 | H3 | 4.4 Cursor |
| 174 | H3 | 4.5 Windsurf / Devin Desktop |
| 186 | H3 | 4.6 Cline |
| 194 | H3 | 4.7 Roo Code |
| 200 | H3 | 4.8 OpenHands |
| 206 | H3 | 4.9 MCP（2026-07-28） |
| 216 | H3 | 4.10 Agent 框架 |
| 226 | H3 | 4.11 GitHub Copilot coding agent（环境级对照） |
| 232 | H3 | 4.12 开源 Agent Harness：Pi / Hermes / OpenClaw / DSH |
| 291 | H2 | 5. 模式提炼 |
| 293 | H3 | 5.1 决策优先级 |
| 311 | H3 | 5.2 审批单位 |
| 322 | H3 | 5.3 审批作用域 |
| 330 | H3 | 5.4 暂停与恢复 |
| 340 | H3 | 5.5 审批疲劳 |
| 352 | H3 | 5.6 反模式 |
| 367 | H2 | 6. 对本项目的映射与建议 |
| 369 | H3 | 6.1 当前事实（代码） |
| 380 | H3 | 6.2 必须先解决的规则冲突 |
| 421 | H3 | 6.3 审批实体与恢复 |
| 432 | H3 | 6.4 `request_generation`：提案确认 vs 执行审批 |
| 453 | H3 | 6.5 P1-1 缩小版范围 |
| 469 | H3 | 6.6 命令审批怎么落 |
| 478 | H3 | 6.7 无 OS 沙箱时的设计：逻辑能力边界 |
| 541 | H2 | 7. 待确认的产品问题 |
| 551 | H2 | 8. 来源 |
