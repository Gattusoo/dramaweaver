# Design: 供应商模型能力分型与生命周期

## 1. 目标与边界

把“一个供应商只能是一种能力”的隐式假设，改成“**连接归 Provider，能力归 Model，路由按能力匹配**”：

```text
Provider = base_url / 凭证 / 超时 / 优先级 / adapter 默认值
Model    = model_name / model_type / capabilities / adapter 覆盖 / 计价
路由     = 请求能力（LLM/IMAGE/TTS/VIDEO/CHAT） ∩ Model 能力
```

不变：计费、任务类型、生产流水线、AgentConfig 的字段名与既有 API 路径。
新增：模型类型/能力校验、显式导入、生命周期保护、per-model adapter。

## 2. 跨领域依据

| 领域 | 模式 | 采用点 |
|---|---|---|
| Home Assistant | 集成（连接）与实体（domain + supported_features）分离 | Provider 与 Model 分离；路由按 model_type，不按 provider_type |
| Matter / Zigbee 桥 | 一个 bridge 暴露多个 endpoint/device type | 一个聚合 provider 可承载多模态模型 |
| Kubernetes | 调度 predicate 严格匹配；无匹配则 Pending 并给出原因 | 删除任意模型回退；链为空返回 `no_model_for_capability` |
| LSP / WebRTC / CUPS | 配置期 capability negotiation | 配方保存时校验模型类型，而非调用时才失败 |
| npm / apt | 可用索引 vs 已安装集合，显式安装 | 发现结果与 AIModel 两层；导入必须显式选择 |
| OpenRouter / LiteLLM | 统一模型目录带 modality/pricing，按能力路由 | model_type + capabilities 作为路由元数据 |
| ML 模型注册表 | task 元数据、alias、deprecation | 类型元数据一等公民；`is_active` 下线而非硬删 |

结论：这不是自创方案，而是把成熟系统已经收敛的“连接/能力分离”模式落到当前数据模型。

## 3. 决策

### D1 路由键 = AIModel.model_type + capabilities

- `provider_type` 保留为默认值、展示字段与历史兼容提示；**SHALL NOT** 再作为候选模型的过滤条件。
- `build_candidate_chain(agent_config, provider_type, ...)` 的语义变为“请求能力”：
  - `LLM`/`CHAT` → `model_type=LLM`
  - `IMAGE` → `IMAGE`；`TTS` → `TTS`；`VIDEO` → `VIDEO`
  - 额外能力（如 `supports_tools`、`supports_vision`）在助手/视觉链上继续过滤。
- 主模型与配方 failover 若类型不匹配：运行时跳过并记录 `model_capability_rejected`；由保存时校验阻止新错误。
- `global_fallback(provider_type)`：
  1. 只遍历 `is_active=True` 的 provider（保持 priority 排序）；
  2. 只选 `model_type=provider_type` 的 active 模型；
  3. 没有匹配模型就跳过该 provider，**不再回退任意模型**。
- 链为空：抛 `AIGatewayError("no_model_for_capability", provider_type=...)`，消息含请求能力与可用模型摘要；不发起任何调用、不产生 CostRecord。

被否决的替代：
- **按 provider_type 严格相等**：聚合供应商无法用，正是当前问题。
- **按名称推断类型**：脆弱且会静默错标；只允许作为低置信度建议。

### D2 多模态 Provider：per-model adapter 覆盖

`AIProvider.adapter_type` 是单一值，聚合端点下 LLM/IMAGE/VIDEO 往往需要不同适配协议。方案：

- `AIModel.adapter_type`（CharField，blank，可空）作为模型级覆盖。
- 解析顺序：`model.adapter_type` → `provider.adapter_type` → 按请求能力默认：
  - LLM → `custom_openai`
  - IMAGE → `dall_e`（或 `custom_openai_image`，由管理员显式配置）
  - TTS → `cosyvoice`
  - VIDEO → `kling`
- `build_adapter(provider, model=None)`；`AIGateway` 的 `adapter_factory` 调用改为传 `model`。
- provider 测试接受 `model_id`，并用该模型的 adapter 覆盖；未指定时只选 `model_type=provider.provider_type` 的模型，避免再命中遗留错误模型。

被否决的替代：
- **同一端点建多个 provider（每种模态一个）**：可作为数据迁移/临时方案，但把耦合藏到运维步骤，且凭证/限流/熔断重复配置；不作为长期架构。
- **provider 级 `adapters` map**：可行但配置面更大；per-model 覆盖更精确，且模型本来就是调用单位。

### D3 发现：类型是建议，不是推断

`fetch_provider_models()` 的 `models[]` 增加：

```json
{
  "model_name": "agnes-image-2.1-flash",
  "display_name": "agnes-image-2.1-flash",
  "suggested_model_type": "IMAGE",
  "model_type_source": "name_heuristic",
  "confidence": "low",
  "capabilities": {},
  "cost_config": {}
}
```

- 来源优先级：
  1. 上游显式元数据（如 OpenRouter `architecture.modality`）→ `upstream_metadata`，`high`；
  2. 保守名称启发式（image/video/tts/embed/vision 等）→ `name_heuristic`，`low`；
  3. 无法判断 → `suggested_model_type=null`，`model_type_source=unknown`，`confidence=none`。
- **SHALL NOT** 静默把 unknown 填成 `provider.provider_type`。
- 名称启发式仅用于 UI 预选，最终类型由导入请求显式确认。

### D4 导入：显式选择，目录与启用两层

新契约：

```json
POST /api/ai-gateway/providers/{id}/models/import/
{
  "models": [
    {"model_name": "agnes-2.5-flash", "model_type": "LLM"},
    {"model_name": "agnes-image-2.1-flash", "model_type": "IMAGE"}
  ]
}
```

- `models` 优先；每项 `model_type` 必须是 `LLM/IMAGE/TTS/VIDEO`。
- 兼容 `model_names: [...]`：按 provider 默认类型导入，响应 `warnings` 含 `legacy_default_type`，并建议前端迁移到 `models`。
- 两者都缺失：`400 selection_required`，**不再默认导入全部**。
- 已存在的 `(provider, model_name)` 跳过；若已有类型与新请求类型不同，返回 `conflicts: [{model_name, existing, requested}]`，不静默改类型。
- `existing` 返回 `{model_name, model_type, is_active}`，供前端按模态分组、标记已导入/已下线。
- 导入幂等；`imported/skipped/failed/conflicts` 计数与数据库实际变化一致（沿用现有 `import 计数与实际一致` 要求）。

### D5 配置期校验

`AgentConfigSerializer` 在现有 `is_model_usable_for_user` 之外增加类型校验：

| 字段 | 期望 model_type |
|---|---|
| `llm_model_id` / `assistant_model_id` | LLM |
| `image_model_id` | IMAGE |
| `tts_model_id` | TTS |
| `video_model_id` | VIDEO |
| `llm_failover` / `assistant_failover` | 每项 LLM |
| `image_failover` / `tts_failover` / `video_failover` | 每项对应类型 |
| `assistant_models.{small,medium,large}` | LLM（已有），medium/large 仍需 supports_tools |

- 错误挂到具体字段：`{field: ["模型 X 是 IMAGE，不能用于 llm_model"]}`，400。
- 读路径保持宽容（历史错误数据仍可 GET），写路径严格；运行期对旧数据跳过并记录事件。
- PATCH 只校验提交的字段；未提交字段保持原值，不因历史错误数据阻塞无关更新。

### D6 生命周期与引用完整性

- 数据约束：`UniqueConstraint(fields=["provider", "model_name"], name="uniq_aimodel_provider_name")`。
  - 迁移前审计重复项；有重复则迁移失败并给出清单，要求先人工合并/下线，不自动改 `model_name`（改名会改变供应商侧调用标识）。
  - 当前开发库无重复（2026-12-03 核查），迁移可直接落地。
- 删除保护检查：
  - `AgentConfig.llm_model/tts_model/image_model/video_model/assistant_model`
  - 四个 `*_failover`、`assistant_failover` 的 JSON id 数组
  - `assistant_models` 三档
  - 发现引用则 `409 model_in_use`，`references: [{config_id, config_name, field}]`；要求先解除引用。
- 批量端点：
  ```json
  POST /api/ai-models/bulk/
  {"ids": [1,2,3], "action": "disable"}
  ```
  - `enable`/`disable` 幂等；`delete` 逐项做引用检查，返回 `deleted / blocked`，任一 blocked 不中断其他项。
  - 权限沿用 `IsAdminOnly`。
- `is_active=false` 是常规下线；被引用模型允许 disable，不允许 delete。

### D7 provider test 的模型选择

- 请求可带 `model_id`；带则使用该模型（校验属于该 provider、is_active）。
- 未带：
  1. 优先 `model_type=provider.provider_type` 的 active 模型，按 id 排序；
  2. 没有则返回明确错误 `no_model_for_provider_type`，不再回退任意模型。
- 响应增加 `model_id` / `model_name` / `model_type`，让用户知道测的是哪个模型。
- 错误仍分类脱敏；但 `model_not_found` 等可安全分类的供应商错误 SHALL 映射为明确文案（不泄露响应体细节）。

### D8 迁移与审计

- 新迁移：新增 `AIModel.adapter_type`（blank，默认空）与唯一约束；无数据改写。
- 审计命令：
  ```bash
  python manage.py audit_model_capabilities [--provider ID] [--json]
  ```
  报告：`model_type` 与 `provider_type` 不一致、重复 `(provider, model_name)`、被引用的模型、`adapter_type` 非法、未知类型的模型。只读，不写库。
- 现有 Agnes 数据处置（操作建议，不在代码中自动执行）：
  - 将真实图像/视频模型 PATCH 为对应 `model_type`，并设置模型级 `adapter_type`（如 `custom_openai_image` / `kling`）；
  - 无法确认能力或已不存在的模型（如 `m`）批量 `disable` 或删除；
  - 重新执行 provider test，确认选中期望模型。
- 不支持自动改类型：名称/元数据不足以可靠判断，错误自动迁移会造成新的静默错误。

### D9 兼容与回滚

- API 兼容：新导入契约对旧 `model_names` 保留；`selection_required` 是行为收紧，需要前端同步。
- 路由兼容：类型不匹配的旧数据被跳过而非报错中断；链为空才失败，错误码可定位。
- 回滚：删除 `adapter_type` 迁移与约束即可回到旧结构；不涉及数据删除。
- 文档：`docs/API.md` 更新发现/导入/test/批量端点；`docs/harness/decision-log.md` 记录“能力优先路由”决策与“按供应商拆分”的拒绝理由。

## 4. 测试矩阵

| 类别 | 用例 |
|---|---|
| 发现 | 混合模态 catalog：建议类型正确/未知保持 null；不静默标 LLM；existing 带类型 |
| 导入 | 显式选择；缺选择 400；legacy model_names 警告；类型冲突报告；幂等；计数准确 |
| 路由 | LLM 链只选 LLM；无匹配返回 `no_model_for_capability`；旧错标数据被跳过并记录事件；不产生 CostRecord |
| 配置 | 四个槽位 + failover + assistant 类型错误 400；PATCH 只校验提交字段；正确类型通过 |
| 生命周期 | 唯一约束；被引用删除 409 带 references；批量 enable/disable/delete；未引用可删 |
| 适配器 | 同一 provider 下 LLM/IMAGE 模型分别走各自 adapter；model 覆盖优先于 provider |
| provider test | model_id 指定；默认只选 provider_type 匹配模型；无匹配明确错误 |
| 迁移 | 空库/既有库迁移；重复数据迁移失败提示；审计命令输出 |

## 5. 实施顺序

1. P0：路由类型匹配 + 无任意回退 + 配方校验（不改 schema，先止住错误调用）。
2. P1：发现建议 + 显式导入 + existing 扩展（API 契约）。
3. P2：唯一约束/迁移 + 删除保护 + 批量端点 + 审计命令。
4. P3：per-model adapter + provider test model_id + 多模态 provider 验证。
5. 文档、全量回归、门禁。
