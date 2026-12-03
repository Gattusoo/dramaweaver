## MODIFIED Requirements

### Requirement: AIModel CRUD

系统 SHALL 提供 AIModel 的 CRUD API（/api/ai-models/），仅 admin 角色可操作。创建时关联 AIProvider，提供 model_name、display_name、model_type、adapter_type（可选，空表示继承 provider）、capabilities、cost_config。

- `(provider, model_name)` SHALL 唯一；应用层校验与数据库唯一约束同时生效。
- `model_type` SHALL 属于 `LLM / IMAGE / TTS / VIDEO`；该字段是路由能力键，SHALL NOT 仅作为展示字段。
- `adapter_type` 可空；非空时 SHALL 属于系统支持的适配器集合；解析时优先于 `AIProvider.adapter_type`。
- 删除模型前 SHALL 检查 `AgentConfig` 的 `llm_model` / `tts_model` / `image_model` / `video_model` / `assistant_model`、四个 `*_failover`、`assistant_failover` 与 `assistant_models` 三档中的引用；存在引用 SHALL 返回 409 `model_in_use`，响应带 `references: [{config_id, config_name, field}]`，SHALL NOT 依赖 `SET_NULL` 静默清空配方。
- 提供 `POST /api/ai-models/bulk/`：请求 `{ids, action}`，`action ∈ enable | disable | delete`；`enable` / `disable` 幂等；`delete` 对每一项复用引用检查，返回 `deleted` 与 `blocked` 清单，任一项被阻止不影响其他项。

#### Scenario: 创建模型

- **WHEN** admin 为 DeepSeek provider 创建 AIModel model_name="deepseek-v3"
- **THEN** AIModel 创建成功，关联到 DeepSeek provider

#### Scenario: 模型名在 provider 内唯一

- **WHEN** admin 在同一 provider 下重复创建 model_name="deepseek-v3"
- **THEN** 返回 400 字段级错误，不创建重复行；数据库唯一约束同时兜底

#### Scenario: 删除被配方引用的模型

- **WHEN** admin 删除一个被 AgentConfig.llm_model 或 llm_failover 引用的模型
- **THEN** 返回 409 `model_in_use`，`data.references` 列出配置与字段；模型仍存在，配方引用不变

#### Scenario: 批量下线未使用的错误导入模型

- **WHEN** admin POST `/api/ai-models/bulk/`，`action=disable`，ids 指向若干错误导入的模型
- **THEN** 这些模型 `is_active=false`，配方引用不受影响；再次执行幂等

#### Scenario: 批量删除含被引用项

- **WHEN** admin 批量删除的 ids 中部分模型被配方引用
- **THEN** 未被引用项被删除；被引用项保留并出现在 `blocked` 清单，返回 409 或逐项结果（HTTP 语义一致），不静默清空引用

## ADDED Requirements

### Requirement: 模型发现与导入的类型契约

模型发现接口 SHALL 返回可选的类型建议，但 SHALL NOT 把无法判断的模型静默标为 LLM。`GET /api/ai-gateway/providers/{id}/models/` 的 `models[]` SHALL 包含 `suggested_model_type`（可空）、`model_type_source`（`upstream_metadata` / `name_heuristic` / `unknown`）与 `confidence`（`high` / `low` / `none`）；`existing` SHALL 包含已导入模型的 `{model_name, model_type, is_active}`。

导入接口 SHALL 接受显式选择 `models: [{model_name, model_type}]`；每项 `model_type` SHALL 属于 `LLM / IMAGE / TTS / VIDEO`。未提供 `models` 也未提供兼容字段 `model_names` 时 SHALL 返回 400 `selection_required`，SHALL NOT 默认导入全部模型。仅提供 `model_names` 时，系统 SHALL 按 provider 的默认类型导入，并在响应 `warnings` 中标注 `legacy_default_type`。已存在的 `(provider, model_name)` SHALL 跳过；请求类型与既有类型不同时 SHALL 在 `conflicts` 中报告，SHALL NOT 静默改类型。`imported` / `skipped` / `failed` / `conflicts` 计数 SHALL 与数据库实际变化一致。

#### Scenario: 混合模态发现不误标

- **WHEN** 聚合供应商 `/models` 同时返回文本、图像、视频模型，且上游未提供模态元数据
- **THEN** 文本模型可给出 `suggested_model_type=LLM`（启发式/上游元数据），图像/视频模型给出对应建议；无法判断的模型保持 `suggested_model_type=null`、`confidence=none`，不填 LLM

#### Scenario: 显式选择导入

- **WHEN** 客户端提交 `models=[{model_name:"agnes-2.5-flash",model_type:"LLM"},{model_name:"agnes-image-2.1-flash",model_type:"IMAGE"}]`
- **THEN** 只创建这两条 AIModel，类型分别为 LLM/IMAGE；其他发现结果不落库

#### Scenario: 缺少选择被拒

- **WHEN** 客户端 POST import 既不带 `models` 也不带 `model_names`
- **THEN** 返回 400 `selection_required`，不创建任何 AIModel

#### Scenario: 旧 model_names 兼容

- **WHEN** 客户端只提交 `model_names=["agnes-2.5-flash"]`
- **THEN** 按 provider 默认类型导入，响应 `warnings` 含 `legacy_default_type`

#### Scenario: 类型冲突不静默覆盖

- **WHEN** 已存在 `agnes-image-2.1-flash` 为 IMAGE，客户端再次以 LLM 导入同名模型
- **THEN** 该模型进入 `conflicts`，已有行类型不变

#### Scenario: 已导入模型标记

- **WHEN** 客户端 GET 供应商模型发现
- **THEN** `existing` 返回已导入模型的 `model_name / model_type / is_active`，供前端按模态分组
