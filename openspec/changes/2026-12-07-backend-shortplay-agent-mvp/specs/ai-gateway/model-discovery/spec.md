# ai-gateway/model-discovery 补充规格：openai_compat 全能力实时发现

> 来源：2026-12-07 用户反馈「图像生成和视频合成拉不到对应模型」；D-033 触发（MVP 行为性修改补 delta）。

## ADDED Requirements

### Requirement: openai_compat 家族按协议而非供应商类型实时发现

模型发现 SHALL 按协议家族决定实时拉取资格：

- `openai_compat` 家族（含 `api_protocol` 为空/未配置、旧按能力名或厂商别名
  解析为 `openai_compat`）：SHALL NOT 以 `AIProvider.provider_type` 限制，
  **所有** `provider_type`（LLM/IMAGE/TTS/VIDEO）SHALL 尝试
  `GET {base_url}/models`（路径可由 `protocol_config.models_path` 覆盖）；
- `openai_responses` / `anthropic_messages` / `gemini_generate`：这些是 LLM
  线格式，仅 `provider_type=LLM` 时实时拉取；OpenAI Responses 走 OpenAI 兼容
  目录，Anthropic/Gemini 走各自目录端点（端点细节不在本要求内）；
- `custom` 家族的**具体实现键**（如 `kling_async` / `edge_speech` /
  `comfyui_workflow`；字面量 `custom` 是家族分组键，作为旧别名归一为
  `openai_compat`）：SHALL NOT 实时拉取，直接静态清单。

实时拉取失败（网络/鉴权/404/响应形状不可识别）SHALL 回退静态清单，SHALL NOT
抛 500，SHALL NOT 把解析失败当作 live 空列表；目录响应接受
`{data: [...]}`、`{models: [...]}` 或顶层对象数组，非对象条目忽略。类型建议
SHALL 保持三档（`upstream_metadata`/high、`name_heuristic`/low、`unknown`/
none），SHALL NOT 因供应商是 IMAGE/VIDEO 而强制覆盖建议类型。OpenRouter TTS
目录（`/audio/speech/models`）特例 SHALL 优先于通用 `/models` 拉取（TTS
供应商实时目录失败后仍回退通用路径与静态清单）。

#### Scenario: IMAGE 供应商实时拉取

- **WHEN** `provider.api_protocol`（或别名解析）为 `openai_compat`，`provider_type="IMAGE"`，`GET {base_url}/models` 返回含 `agg-image-*`/`agg-video-*` 的目录
- **THEN** `source="live"`，`agg-image-*` 建议 IMAGE（name_heuristic/low），`agg-video-*` 建议 VIDEO
- **AND** 无法识别类型的模型保持 `suggested_model_type=null`（unknown/none）

#### Scenario: VIDEO 供应商拉取失败回退静态

- **WHEN** `provider_type="VIDEO"`（openai_compat），`GET {base_url}/models` 返回 404
- **THEN** `source="static"`，回退静态清单（`openai_videos` 清单可为空），不抛错

#### Scenario: 实时目录响应形状不可识别

- **WHEN** openai_compat 供应商 `GET {base_url}/models` 返回 200，但 `data`/`models` 均非数组
- **THEN** 视为实时拉取失败，`source="static"`，回退静态清单
- **AND** 不返回 live 空列表

#### Scenario: custom 实现不走实时拉取

- **WHEN** `provider.api_protocol="kling_async"`（custom 家族），`provider_type="VIDEO"`
- **THEN** `source="static"`，使用 `kling_async` 静态清单
- **AND** 不发起 `/models` 请求

#### Scenario: OpenRouter TTS 特例优先

- **WHEN** TTS 供应商 base_url 为 openrouter.ai（openai_compat）
- **THEN** 优先拉取 `/audio/speech/models` 目录；失败（含响应形状不可识别）后按 openai_compat 通用路径回退，再失败回退静态清单

#### Scenario: OpenRouter TTS 特例与通用目录均失败

- **WHEN** TTS 供应商（openai_compat，openrouter.ai）`/audio/speech/models` 与 `GET {base_url}/models` 均失败（如 404）
- **THEN** `source="static"`，回退 `openai_audio_speech` 静态清单，不抛错
