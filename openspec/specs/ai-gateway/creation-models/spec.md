# ai-gateway/creation-models Specification

## Purpose

向创作者暴露可安全使用的创作模型目录：只列出声明了创作参数（`capabilities.gen_params`）且处于启用状态的模型，仅返回展示所需字段（不含供应商、单价与内部模型名），并定义 `gen_params` 选项声明结构，供前端渲染模型驱动的创建参数表单。

## Requirements

### Requirement: 创作者可读的创作模型列表

系统 SHALL 提供 `GET /api/ai-models/creation/` 端点，权限为 `IsAuthenticated`（**非 admin-only**），返回带 `capabilities.gen_params` 的生成类模型列表，供创作首页参数行据此渲染模型驱动的可选项。

该端点 SHALL 使用轻量序列化，仅暴露 `id / display_name / model_type / capabilities`（含 `gen_params`），**SHALL NOT** 暴露 `cost_config`、`provider.api_key_encrypted` 或其它管理敏感字段。该端点 SHALL 仅返回 `is_active=true` 且 `capabilities.gen_params` 非空的模型（即声明了创作参数选项的生成类模型）。该端点 SHALL 支持既有 `CustomPagination`（page/limit，PAGE_SIZE=20）。

既有 `AIModelViewSet`（`IsAdminOnly`）SHALL 保持不变——本端点为创作者可读的独立入口，不改动管理员模型管理。

#### Scenario: 创作者读取创作模型列表

- **WHEN** 已认证的 producer 用户 GET `/api/ai-models/creation/`
- **THEN** 返回 200，data 为带 `capabilities.gen_params` 的 active 生成类模型列表
- **AND** 响应不含任何模型的 `cost_config` 字段

#### Scenario: 仅返回声明了 gen_params 的模型

- **WHEN** 系统中有 LLM/TTS 模型（无 gen_params）与 IMAGE/VIDEO 模型（有 gen_params）
- **THEN** 端点只返回带 `capabilities.gen_params` 的 IMAGE/VIDEO 模型
- **AND** LLM/TTS 模型不出现在结果中

#### Scenario: 未认证访问

- **WHEN** 未认证用户 GET `/api/ai-models/creation/`
- **THEN** 返回 401

#### Scenario: 既有管理员端点不受影响

- **WHEN** 管理员 GET `/api/ai-models/`（既有 admin 端点）
- **THEN** 行为与权限不变，仍返回完整 AIModel（含 cost_config）

### Requirement: AIModel 创作参数选项声明（capabilities.gen_params）

系统 SHALL 在 `AIModel.capabilities`（既有 JSONField）中约定 `gen_params` 子结构，承载**该模型支持的创作参数选项**。创作类型 / 画面风格 / 画面比例 / 时长 / 数量的可选项**由选中的模型决定**，而非前端写死的通用列表（即梦范式：选不同模型，可选项不同）。

`capabilities.gen_params` SHALL 具备以下可选键（键缺省时前端回退默认选项，后端不校验、不迁移）：

- `create_types`: string[] — 支持的创作类型（如 文生短剧 / 图生短剧 / 小说转短剧）
- `styles`: string[] — 支持的画面风格（如 电影感 / 写实 / 动漫 / 国风 / 3D）
- `aspects`: string[] — 支持的画面比例（如 9:16 / 16:9 / 1:1 / 4:3）
- `durations`: string[] — 支持的时长档位（如 1-2 分钟 / 3-5 分钟）
- `count`: number — 支持的最大生成数量（前端渲染 1..count）

`AIModel.capabilities` 不含 `gen_params` 时，系统 SHALL NOT 报错；`/ai-models/creation/` SHALL NOT 返回该模型。

#### Scenario: 模型声明创作参数选项

- **WHEN** 某模型的 capabilities.gen_params = {"create_types":["文生短剧","图生短剧"],"styles":["电影感","写实"],"aspects":["16:9","9:16"],"durations":["1-2 分钟"],"count":4}
- **THEN** 该模型出现在 `/api/ai-models/creation/` 结果中，capabilities.gen_params 原样返回
- **AND** 前端选中该模型后，创作类型可选项为「文生短剧/图生短剧」、风格为「电影感/写实」、比例为「16:9/9:16」、数量可选 1-4

#### Scenario: 模型未声明 gen_params

- **WHEN** 某模型的 capabilities 为空 dict 或不含 gen_params
- **THEN** 读取该 AIModel 不报错
- **AND** 该模型不出现在 `/api/ai-models/creation/` 结果中
- **AND** 前端回退到默认选项集合，创作流程不受阻
