# Tasks: 供应商模型能力分型与生命周期

> P0 先止住错误路由（不改 schema）；P1/P2/P3 再补契约、生命周期与多模态适配。
> 完成定义按 CLAUDE.md R3：`quality_gate --runtime` 0 error、`check`、`makemigrations --check`、
> `openspec validate --all --strict`、全量 `manage.py test apps` 至少一次 exit 0。
> 前端模型选择/管理界面在 `shortplayweb` 另立 change，本仓不代写。

## 1. 能力优先路由与配置校验（P0）

- [x] 1.1 `apps/ai_gateway/router.py::global_fallback`：按 `model_type=provider_type` 选模型；删除“任意 active 模型”回退；无匹配跳过该 provider
- [x] 1.2 `build_candidate_chain`：主模型/failover 候选必须满足 `model_type`；不匹配时跳过并记录 `model_capability_rejected` 事件（含 provider/model/requested_type）
- [x] 1.3 链为空抛 `AIGatewayError("no_model_for_capability")`：消息含请求能力与可用模型摘要；不调用适配器、不写 CostRecord
- [x] 1.4 `apps/creation/serializers/agent.py`：`llm_model_id`/`image_model_id`/`tts_model_id`/`video_model_id`/`assistant_model_id` 校验 `model_type`；四个 `*_failover`/`assistant_failover` 每项校验；400 字段级错误
- [x] 1.5 PATCH 只校验提交字段；未提交字段不因历史错误数据阻塞；读路径保持宽容
- [x] 1.6 回归：既有 routing/agent-config/assistant 套件；新增“LLM 链不会选 IMAGE”“无匹配报错”“错误配置 400”
- [x] 1.7 `docs/API.md` 记录 `no_model_for_capability` 与类型校验错误

> P0 实施注记（2026-12-03）：`clone` 前置校验同步补齐槽位/降级链类型；`assistant_models` 档位查询限定 `model_type=LLM`；
> `global_fallback` 不再按 `provider_type` 过滤 provider，聚合 provider 可按模型能力参与路由（provider_type 仅保留默认/展示语义）。

## 2. 模型发现与导入契约（P1）

- [ ] 2.1 `model_catalog.py::_live_openai_models/_live_claude_models`：返回 `suggested_model_type` / `model_type_source` / `confidence`；未知保持 null，不静默填 LLM
- [ ] 2.2 上游显式模态元数据（如 OpenRouter `architecture.modality`）→ `upstream_metadata/high`；保守名称启发式 → `name_heuristic/low`；其余 `unknown/none`
- [ ] 2.3 `fetch_provider_models` 的 `existing` 扩展为 `[{model_name, model_type, is_active}]`，保持向后兼容（旧字段仍可用）
- [ ] 2.4 `views.import_provider_models`：接受 `models: [{model_name, model_type}]`；每项类型校验；缺选择返回 400 `selection_required`
- [ ] 2.5 兼容 `model_names`：按 provider 默认类型导入，响应 `warnings: ["legacy_default_type"]`
- [ ] 2.6 已存在 `(provider, model_name)` 跳过；类型不同返回 `conflicts`，不静默改类型；`imported/skipped/failed/conflicts` 与实际一致
- [ ] 2.7 测试：混合模态 catalog、显式导入、缺选择 400、legacy 警告、类型冲突、幂等、计数
- [ ] 2.8 `docs/API.md` 更新发现/导入响应与错误码

## 3. 生命周期（P2）

- [ ] 3.1 `AIModel` 新增 `adapter_type`（blank，默认空）字段；新迁移；序列化器暴露并校验合法 adapter
- [ ] 3.2 新迁移增加 `UniqueConstraint(provider, model_name)`；迁移前审计重复项，失败时输出清单与处理建议（不改名、不自动合并）
- [ ] 3.3 `AIModelViewSet.destroy` 引用检查：AgentConfig 五个模型 FK、四个 failover、assistant_failover、assistant_models；被引用返回 409 `model_in_use` + `references`
- [ ] 3.4 `POST /api/ai-models/bulk/`：`{ids, action: enable|disable|delete}`；enable/disable 幂等；delete 逐项保护并返回 `deleted/blocked`
- [ ] 3.5 序列化器/模型层同时做 `(provider, model_name)` 应用级唯一校验，数据库约束兜底
- [ ] 3.6 测试：唯一约束、删除被引用 409、批量启停/删除、未引用可删、disable 不影响引用
- [ ] 3.7 `audit_model_capabilities` 管理命令：类型错标、重复名、被引用、非法 adapter；`--provider` / `--json`；只读
- [ ] 3.8 `docs/API.md` 更新删除保护、批量端点、审计命令

## 4. 多模态适配器与 provider 测试（P3）

- [ ] 4.1 `build_adapter(provider, model=None)`：解析顺序 `model.adapter_type` → `provider.adapter_type` → 按请求能力默认
- [ ] 4.2 `AIGateway._try_provider` 传 `model` 给 `adapter_factory`；兼容只接受单参的测试 fake（必要时适配层）
- [ ] 4.3 `provider_test` 接受 `model_id`；未指定时只选 `model_type=provider.provider_type` 的 active 模型；响应回显 `model_id/model_name/model_type`
- [ ] 4.4 `provider_test` 无匹配返回明确 `no_model_for_provider_type`；供应商 `model_not_found` 映射为可读分类，不泄露响应体
- [ ] 4.5 测试：同一 provider 下 LLM/IMAGE 模型分别走各自 adapter；model 覆盖优先；provider test 指定/默认/无匹配
- [ ] 4.6 用混合模态 fake 端点做纵向 smoke：发现 → 显式导入 → 配方引用 → 调用断言 adapter 正确

## 5. 迁移、兼容与文档（P2/P3）

- [ ] 5.1 迁移在 SQLite/local 与 shared 配置下均可应用；`makemigrations --check` 干净
- [ ] 5.2 审计现有开发库：Agnes provider 的图像/视频模型、遗留 `m`、重复名；输出报告供人工处置
- [ ] 5.3 兼容检查：旧 `model_names` 导入仍可用；旧错标数据运行时被跳过；无新增 CostRecord
- [ ] 5.4 `docs/API.md`：能力优先路由、发现/导入、test、批量、删除保护、错误码
- [ ] 5.5 `docs/harness/decision-log.md`：新增“能力优先路由”决策；记录“按供应商拆分模态”被拒绝的理由
- [ ] 5.6 相邻缺口登记：custom provider owner 自助发现/测试/导入（需 `resolve_api_key(request.user, provider)` 与权限扩展）另立 change

## 6. 测试与门禁

- [ ] 6.1 新增 `apps/ai_gateway/tests/test_provider_model_capability.py`：发现/导入/生命周期/provider test
- [x] 6.2 新增 `apps/ai_gateway/tests/test_router_model_type.py`：能力路由/无回退/错误事件
- [x] 6.3 回归：routing、agent-config、provider-management、credentials、assistant 相关套件
- [x] 6.4 `quality_gate.py --change 2026-12-03-backend-provider-model-capability --runtime` 0 error
- [x] 6.5 `openspec validate --all --strict` 通过
- [x] 6.6 全量 `manage.py test apps` 至少一次 exit 0；未跑需写明原因与已跑范围

> 验证记录（2026-12-03）：全量 2098 tests exit 0（`DEPLOYMENT_MODE=shared CREATION_TASK_BACKEND=celery`）。
> 本机 `conf/env.py` 为 local 配置，按设计禁用 `ENABLE_BILLING_HOLD`；shared 配置是既有测试套件的基线环境。
> 另修正 `DeploymentModeSettingsTests` 未隔离本机 `conf.env.CREATION_TASK_BACKEND` 的测试泄漏（测试隔离问题，非 P0 逻辑）。

## 7. 前端契约（shortplayweb，另立 change）

- [ ] 7.1 模型选择按 `suggested_model_type`/`model_type` 分组；未识别类型必须由用户选择，不默认 LLM
- [ ] 7.2 导入只提交显式选择；展示 `legacy_default_type` 警告
- [ ] 7.3 批量启停/删除与 `model_in_use` 影响清单
- [ ] 7.4 provider test 支持选择具体模型并显示测的是哪个模型
- [ ] 7.5 依赖后端契约；后端未完成前只做空态/禁用态

## 依赖与协调

- `2026-12-03-backend-provider-model-metadata`：先完成并补 spec delta；本变更复用其 `capabilities` 映射，不重复 context/free/vision 透传。
- 二者都修改 `model_catalog.py` 的 live 映射；按 metadata → capability 顺序提交。
- `2026-12-01-creator-mvp-flow` 不阻塞；其 `creation_models` 端点继续按 `capabilities.gen_params` 过滤。
