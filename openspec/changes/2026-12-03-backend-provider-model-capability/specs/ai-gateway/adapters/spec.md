## ADDED Requirements

### Requirement: 协议注册表与解析

系统 SHALL 以**协议家族**为适配器注册键，SHALL NOT 以厂商名或模型能力为注册键；协议与
`model_type` SHALL 正交。协议注册表 SHALL 至少包含五类家族：

- `openai_compat`：OpenAI 兼容家族，服务 LLM / IMAGE / TTS / VIDEO 四类能力，按请求能力
  分派到 chat / images / audio / videos 端点；路径覆盖经 `AIProvider.protocol_config`
  提供（吸收原 `custom_openai` 兜底）。
- `openai_responses`（Responses 兼容）、`anthropic_messages`（Messages 兼容）、
  `gemini_generate`（generateContent 兼容）：LLM 线格式家族。
- `custom`：厂商专有实现家族（单能力），按实现登记：`comfyui_workflow`、`bfl_async`
  （IMAGE）；`azure_speech`、`cosyvoice_http`、`edge_speech`、`minimax_t2a`（TTS）；
  `kling_async`、`hailuo_async`（VIDEO）。

旧按能力拆分的协议名（`openai_chat` / `openai_images` / `openai_audio_speech` /
`openai_videos` / `custom_openai`）SHALL 仅作为写入别名归一为 `openai_compat`。
`custom` 是家族分组键，SHALL NOT 作为可写 `api_protocol` 值：写入 SHALL 返回
`unknown_protocol` 并提示选择具体实现；存量读侧仍按旧别名归一。

`build_adapter(provider, model=None)` SHALL 按顺序解析协议：`model.api_protocol` → `provider.api_protocol` → 兼容 `provider.adapter_type` 别名 → 按请求能力默认。旧厂商别名（openai/deepseek/qwen/.../custom_openai、claude、dall_e/seedream/jimeng、openai_tts/volcengine_doubao、kling/hailuo 等）SHALL 作为兼容写入别名可读可写并归一为五类协议（读侧回显归一值），SHALL NOT 再新增厂商别名。解析出的协议 SHALL 支持请求能力（注册表 `types` 含该 `model_type`）；不匹配 SHALL 抛出 `protocol_capability_mismatch`，SHALL NOT 发起上游请求。协议路径 SHALL 通过共用的 `join_api_url(base, protocol, path)` 归一（Anthropic 去重末尾 `/v1`、Gemini 去重 `/v1beta`、OpenAI 系按既有约定不自动补）；适配器、发现与探测 SHALL NOT 各自拼接。任何将 `model_name` 拼入 URL path 的协议（至少 `gemini_generate`）SHALL 在请求前通过共用 `validate_model_name_for_path` 校验：匹配 `^[A-Za-z0-9._-]+$`、长度 ≤128、不等于 `.`/`..`；不合法 SHALL 抛 `invalid_model_name`，SHALL NOT 发起请求。实施时 SHALL 扫描 `kling_async`/`hailuo_async` 等既有路径插值协议并接入同一校验。

#### Scenario: base_url 版本段去重

- **WHEN** provider.api_protocol="anthropic_messages" 且 base_url="https://api.anthropic.com/v1"，或 gemini_generate 的 base_url 以 `/v1beta` 结尾
- **THEN** 调用路径分别为 `/v1/messages` 与 `/v1beta/models`，不出现 `/v1/v1/` 或 `/v1beta/v1beta/`，与探测使用的归一一致

#### Scenario: 同一协议服务多个厂商

- **WHEN** 两个 provider 都配置 `api_protocol="openai_compat"`，base_url 分别指向 DeepSeek 与 Qwen
- **THEN** 两者构造同一个协议适配器实现；不存在 deepseek/qwen 专属适配器类

#### Scenario: 模型级协议优先

- **WHEN** provider.api_protocol="openai_compat"，某 LLM 模型 api_protocol="openai_responses"
- **THEN** 该模型调用使用 `openai_responses`；其他模型继承 provider 默认 `openai_compat`

#### Scenario: 旧别名归一

- **WHEN** provider.adapter_type="seedream"、api_protocol 为空，请求 IMAGE
- **THEN** 解析为 `openai_compat`，IMAGE 请求分派到 images 端点，行为与现状一致

#### Scenario: 旧 gemini 别名不切原生协议

- **WHEN** provider.adapter_type="gemini"、api_protocol 为空
- **THEN** 解析为 `openai_compat`（既有 OpenAI 兼容端点）；只有显式 `api_protocol="gemini_generate"` 才使用原生 Gemini generateContent

#### Scenario: 无协议配置按能力默认

- **WHEN** provider 的 api_protocol 与 adapter_type 均为空，请求 LLM / IMAGE / TTS / VIDEO
- **THEN** 四种能力均解析为 `openai_compat`，分别调用 chat / images / audio / videos 默认端点；不回退 `cosyvoice_http` / `kling_async` 等具体实现

#### Scenario: 协议与请求能力不匹配

- **WHEN** 以 `anthropic_messages`（仅 LLM）构造的适配器被用于 TTS 调用
- **THEN** 抛出 `AIGatewayError`，消息以 `protocol_capability_mismatch:` 为前缀（走任务失败链），不发起 HTTP 请求、不产生 CostRecord

#### Scenario: 未知协议

- **WHEN** provider/model 配置了注册表外的协议标识
- **THEN** 构造适配器失败并返回明确错误，列出支持的协议；不回退到任意协议

#### Scenario: 协议家族分组键不可写

- **WHEN** POST/PATCH provider 或 model 携带 `api_protocol="custom"`（或兼容字段 `adapter_type="custom"`）
- **THEN** 返回 400，`detail` 前缀 `unknown_protocol`，提示从 `custom` 家族的具体实现中选择；不落库，不静默归一为 `openai_compat`

#### Scenario: 路径模型名注入被拒

- **WHEN** `gemini_generate` 模型的 `model_name` 为 `"../admin"`、含 `?`/`%`/`\`/空白，或为 `.`/`..`
- **THEN** 适配器抛 `AIGatewayError`（消息以 `invalid_model_name:` 为前缀，走任务失败链），不发起 HTTP 请求；导入/保存该模型时返回 400（detail 前缀 `invalid_model_name:`），不落库

### Requirement: openai_compat 路径覆盖

系统 SHALL 允许 `openai_compat` 家族按能力覆盖端点路径（吸收原 `custom_openai` 兜底）：当端点不匹配任一标准路径、但线格式仍为 OpenAI 兼容时，可按能力覆盖。路径覆盖 SHALL 存于 `AIProvider.protocol_config`（JSON，可空），允许键 `models_path` / `chat_path` / `images_path` / `audio_path` / `videos_path`；值 SHALL 为 `/` 开头的相对路径，不得包含 `://`、字面或百分号编码的 `..`、`?`、`#`、`\`（校验前先 `unquote` 并归一化）；拼接后 path SHALL 仍以配置路径开头。未配置的键 SHALL 使用 `openai_compat` 默认路径；路径 SHALL 只拼接到已通过 SSRF 校验的 `base_url`，SHALL NOT 覆盖 host/scheme。`protocol_config` SHALL 仅在生效协议为 `openai_compat` 时非空；切换生效协议时若未显式提交 `"protocol_config": {}` 清空存量，SHALL 返回 400 且不保存。旧 `custom_openai` 别名解析为 `openai_compat`，存量路径覆盖继续生效。系统 SHALL NOT 支持任意请求体映射、用户脚本或非 OpenAI 线格式；完全专有协议须在 `custom` 家族新增实现。

#### Scenario: 自定义 chat 路径

- **WHEN** provider.api_protocol="openai_compat"（或存量别名 `custom_openai`）、protocol_config={"chat_path":"/custom/chat","models_path":"/custom/models"}
- **THEN** LLM 调用使用 `{base_url}/custom/chat`，模型发现使用 `{base_url}/custom/models`；其余能力使用默认路径

#### Scenario: 自定义视频路径

- **WHEN** provider.api_protocol="openai_compat"、protocol_config={"videos_path":"/custom/videos"}
- **THEN** VIDEO 创建任务使用 `{base_url}/custom/videos`，轮询与内容下载沿用该路径下的任务 id；不覆盖 host/scheme

#### Scenario: 未配置路径回退默认

- **WHEN** provider.api_protocol="openai_compat" 且 protocol_config 为空
- **THEN** 各能力使用协议默认路径（`/chat/completions`、`/images/generations`、`/audio/speech`、`/videos`、`/models`）

#### Scenario: 切换协议未清空路径覆盖

- **WHEN** 已有 `openai_compat` 供应商带 `protocol_config={"chat_path": "/v2/chat"}`，PATCH `api_protocol="anthropic_messages"` 且不提交 `protocol_config`
- **THEN** 返回 400，错误指向 `protocol_config`；数据库中的协议与路径配置均不变

#### Scenario: 非法路径被拒

- **WHEN** protocol_config 含 `chat_path="https://evil.example/chat"`、`"../admin"` 或带查询串
- **THEN** 保存/调用前返回 400，不发起上游请求

#### Scenario: 非 OpenAI 线格式不冒充

- **WHEN** 端点要求完全专有的请求/响应格式
- **THEN** `openai_compat` SHALL NOT 被描述为可支持；系统提示需在 `custom` 家族实现新协议（另立 change）

### Requirement: OpenAI Responses 协议适配

系统 SHALL 提供 `openai_responses` 协议适配器，实现 `LLMAdapter` 的 `generate` 与 `chat`。请求 SHALL 映射为 Responses API：`input`（由内部 content-block 消息转换）、`instructions`（system）、`max_output_tokens`（规范名 `max_tokens`）、`text.format`（规范名 `response_format`）、`tools`、`temperature`、`top_p`。响应解析 SHALL：优先取 `output_text`；否则拼接 `output[].content[].type=output_text` 的 `text`；`function_call` 项 SHALL 转为内部 `tool_use` block；`usage.input_tokens` / `usage.output_tokens` SHALL 映射为统一 usage；`status=incomplete` 且 `incomplete_details.reason=max_output_tokens` SHALL 映射为 `stop_reason=max_tokens`。HTTP 200 且 body 含 `error` 时 SHALL 抛业务错误。

#### Scenario: 单轮生成

- **WHEN** 调用生成剧本大纲，模型 api_protocol="openai_responses"
- **THEN** 请求体为 `/responses` 格式（`input` + `instructions` + `max_output_tokens`），响应文本与 token usage 正确映射为 `{text, usage, model}`

#### Scenario: 工具调用

- **WHEN** 创作助手以 `chat` 传入工具并收到 `function_call` 输出项
- **THEN** 返回内部 `content_blocks` 含 `tool_use`，`stop_reason=tool_use`；后续 `function_call_output` 能正确回传

#### Scenario: 规范名映射

- **WHEN** 参数含 `max_tokens=4096`、`response_format={"type":"json_object"}`
- **THEN** 请求体使用 `max_output_tokens=4096` 与 `text.format`，不发送 `max_tokens`/`response_format` 原始键

#### Scenario: 错误 envelope

- **WHEN** 端点返回 HTTP 200 且 body 为 `{"error": {...}}`
- **THEN** 抛出业务错误，不返回空文本

### Requirement: Gemini generateContent 协议适配

系统 SHALL 提供 `gemini_generate` 协议适配器，实现 `LLMAdapter` 的 `generate` 与 `chat`。请求 SHALL 映射为 Gemini API：`POST /v1beta/models/{model}:generateContent`（`base_url` 已含 `/v1beta` 时去重，不重复拼接；`{model}` 先经共用 `validate_model_name_for_path` 校验，不合法抛 `invalid_model_name` 且不发起请求）；内部消息转 `contents`（role `user`/`model` + `parts`），system 转 `systemInstruction`，`max_tokens`→`generationConfig.maxOutputTokens`、`top_p`→`generationConfig.topP`、`response_format={"type":"json_object"}`→`generationConfig.responseMimeType="application/json"`，工具转 `tools[].functionDeclarations`。`functionDeclarations[].parameters` SHALL 按 Gemini OpenAPI Schema 子集清洗：剥离 `$schema`、`$ref`、`additionalProperties`、`anyOf`、`oneOf` 等不支持关键字；无法表达时 SHALL 记录警告并降级，SHALL NOT 原样透传。API Key SHALL 通过 `x-goog-api-key` 头传递，SHALL NOT 放入 URL 查询串。响应 SHALL 拼接 `candidates[].content.parts[].text`；`functionCall` 转内部 `tool_use`；`finishReason=MAX_TOKENS` 映射 `stop_reason=max_tokens`；`usageMetadata.promptTokenCount/candidatesTokenCount` 映射统一 usage；HTTP 200 且 body 含 `error` 时 SHALL 抛业务错误。

#### Scenario: 单轮生成

- **WHEN** 调用生成剧本大纲，模型 api_protocol="gemini_generate"
- **THEN** 请求为 `/v1beta/models/{model}:generateContent` 格式（`contents` + `systemInstruction` + `generationConfig`），响应文本与 usage 正确映射为 `{text, usage, model}`

#### Scenario: 工具调用

- **WHEN** 创作助手以 `chat` 传入工具并收到 `functionCall` part
- **THEN** 返回内部 `content_blocks` 含 `tool_use`，`stop_reason=tool_use`；工具结果以下一轮 `functionResponse` part 回传

#### Scenario: 工具 schema 清洗

- **WHEN** 工具 `input_schema` 含 `additionalProperties` / `$schema` / `$ref` 等 Gemini 不支持的关键字
- **THEN** 发往 Gemini 的 `functionDeclarations[].parameters` 不含这些关键字，其余结构保留；无法表达时记录警告并降级，不原样透传

#### Scenario: 规范名映射

- **WHEN** 参数含 `max_tokens=4096`、`top_p=0.9`、`response_format={"type":"json_object"}`
- **THEN** 请求体使用 `generationConfig.maxOutputTokens=4096`、`generationConfig.topP=0.9`、`generationConfig.responseMimeType="application/json"`，不发送原始规范键

#### Scenario: 错误 envelope

- **WHEN** 端点返回 HTTP 200 且 body 为 `{"error": {...}}`
- **THEN** 抛出业务错误，不返回空文本

### Requirement: OpenAI 兼容 Videos 能力适配

系统 SHALL 在 `openai_compat` 家族提供 VIDEO 能力适配（旧 `openai_videos` 为写入别名，归一为 `openai_compat`）。创建 SHALL 使用 `POST /videos` 的 **multipart/form-data** 请求，字段映射为 `model`、`prompt`、`seconds`（规范名 `duration`，仅在契约声明且属上游合法集合 4/8/12 时发送）、`size`（规范名 `aspect_ratio`：契约直接声明 `fields.size` 时用其枚举值；否则仅按映射表 `9:16→720x1280`、`16:9→1280x720`、`4:7→1024x1792`、`7:4→1792x1024` 转为 `WxH`；无映射不下发并记 `param_unsupported`）、`input_reference`（规范名 `last_frame_image` / 参考图，SHALL 先经 SSRF 校验的安全下载/读取转为 multipart 文件，SHALL NOT 直接传 URL）。适配器 SHALL 轮询 `GET /videos/{id}` 至 `completed` / `failed`，成功时 `GET /videos/{id}/content` 下载视频字节（重定向逐跳校验）；SHALL 设置轮询间隔与总超时，超时/失败按异步任务失败处理，SHALL NOT 在创建请求中同步等待生成完成。上游不声明 `seconds`/`size` 约束时 SHALL NOT 猜测合法值；`seconds` 越界 SHALL 按协商记 `param_invalid`，未声明 SHALL 记 `param_unsupported` 且不下发。

#### Scenario: 创建并轮询

- **WHEN** VIDEO 模型 api_protocol="openai_compat"（或存量别名 `openai_videos`），调用参数 duration=8、aspect_ratio="9:16"
- **THEN** 创建请求为 multipart/form-data 的 `POST /videos`，字段含 `seconds=8` 与 `size=720x1280`；随后轮询任务并在完成后下载内容

#### Scenario: 参考图作为文件上传

- **WHEN** 调用参数 last_frame_image 指向 http(s) 图片或本地素材
- **THEN** 适配器经 SSRF 校验下载/读取后，以 multipart 文件字段 `input_reference` 上传；不把 URL 字符串直接放进该字段

#### Scenario: duration 不在合法集合

- **WHEN** 模型契约声明 `duration` 为 4/8/12，调用方传 duration=6
- **THEN** 按协商记 `param_invalid` 并使用契约默认值；不向供应商发送 6

#### Scenario: aspect_ratio 无映射

- **WHEN** 契约声明 `aspect_ratio="1:1"`，且未直接声明 `fields.size`
- **THEN** 创建请求不含 `size`，协商警告含 `param_unsupported`；不猜测尺寸

#### Scenario: 失败任务

- **WHEN** 轮询返回 `status=failed` 或超时
- **THEN** 适配器抛出可重试的生成错误，不返回空字节，不写成功资产

#### Scenario: 未声明参数不猜

- **WHEN** 模型契约未声明 `seconds` / `size`
- **THEN** 适配器不发送未声明的 `seconds` / `size`；使用上游/模型默认

### Requirement: 运行时参数协商

系统 SHALL 在 Gateway 调用协议适配器前，按所选模型的 `capabilities.parameters` 协商有效参数。`parameters` 缺席或 `strict=false` 时 SHALL 原样传递，调用行为与现状一致。`schema_version=1` 的契约中 `strict` SHALL 为必填布尔；缺失或非布尔时写入端点 SHALL 返回 400，不提供隐式默认。`strict=true` 时：

- SHALL 只下发 `fields` 声明的可协商参数；未声明的可协商参数 SHALL 被丢弃并记录结构化警告 `param_unsupported`。
- enum 值不匹配 SHALL 使用 `default`（无默认取首个值）并记录 `param_invalid`；数值越界同理；`required` 缺席 SHALL 使用默认值并记录 `param_defaulted`。
- 内部键（`prompt / system_prompt / messages / system / tools / text / voice_id / reference_images / image_url / last_frame_image / duration_seconds / model`）SHALL NOT 被裁剪；`tools` 的存在性由 `supports_tools` 与路由链控制，SHALL NOT 由协商层静默裁剪。
- TTS `voice_id` 不在声明枚举内或为空时 SHALL 使用默认/首声线并记录 `voice_substituted`。
- 协商结果 SHALL 以 `_negotiation` 返回（`effective_params` / `warnings` / `strict`），供任务层落 metadata；警告 SHALL 结构化（code/param/requested/effective/model），SHALL NOT 只写日志。

#### Scenario: 未声明参数被裁剪

- **WHEN** 某 TTS 模型契约只声明 `voice_id` 与 `response_format`，调用方传入 `speed=1.2`
- **THEN** 适配器请求体不含 `speed`，结果 `_negotiation.warnings` 含 `param_unsupported`（param=speed）

#### Scenario: 声线替换

- **WHEN** 调用方 voice_id="alloy"，契约声线枚举不含 alloy
- **THEN** 使用契约默认/首声线；`warnings` 含 `voice_substituted`，记录 requested 与 effective

#### Scenario: 无契约保持旧行为

- **WHEN** 模型没有 `capabilities.parameters`
- **THEN** 参数原样传给适配器，TTS 仍按既有默认发送 `response_format=mp3`、`speed=1`；请求体与改造前一致

#### Scenario: tools 不被裁剪

- **WHEN** 契约字段未列出 `tools`，但助手调用传入工具
- **THEN** 协商层不移除 tools；是否可用由 `supports_tools` 与路由链决定

### Requirement: TTS 参数契约与音频容器归一

TTS 适配器在协商模式（`_negotiation.strict=true`）下 SHALL 只发送实际存在的声明参数，SHALL NOT 再补 `speed=1` / `response_format=mp3` 等适配器默认值。协商后的 `response_format=pcm` 时，适配器 SHALL 将裸 PCM 封装为 WAV：默认 24kHz、单声道、16-bit little-endian；可由 `capabilities.parameters.pcm={"sample_rate","channels","sample_width"}` 覆盖。响应已以 `RIFF` 开头时 SHALL NOT 二次封装。封装后的字节 SHALL 可被既有 ffprobe 媒体校验识别。

#### Scenario: HeyGen PCM 输出

- **WHEN** 模型契约 `response_format.values=["pcm"]`，调用合成
- **THEN** 请求体 `response_format=pcm`、`voice` 为契约内声线、无 `speed`；响应裸 PCM 被封装为 WAV，`_media` 校验通过

#### Scenario: 已是容器不二次封装

- **WHEN** 上游在 `response_format=pcm` 下返回以 `RIFF` 开头的数据
- **THEN** 适配器原样返回，不重复添加 WAV 头

#### Scenario: 非协商模式不变

- **WHEN** 模型无参数契约，使用 OpenAI 兼容 TTS
- **THEN** 请求体仍包含 `response_format=mp3`、`speed=1`，返回 MP3 字节，行为与改造前一致