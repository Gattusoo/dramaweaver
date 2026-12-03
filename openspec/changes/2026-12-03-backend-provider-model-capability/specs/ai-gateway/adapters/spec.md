## ADDED Requirements

### Requirement: 协议注册表与解析

系统 SHALL 以**线协议**为适配器注册键，SHALL NOT 以厂商名为注册键。协议注册表 SHALL 至少包含：

- LLM：`openai_chat`（OpenAI Chat Completions 兼容）、`openai_responses`（OpenAI Responses 兼容）、`anthropic_messages`（Anthropic Messages 兼容）、`gemini_generate`（Gemini generateContent 兼容）。
- IMAGE：`openai_images`（OpenAI Images generations 兼容）、`comfyui_workflow`、`bfl_async`。
- TTS：`openai_audio_speech`（OpenAI Audio Speech 兼容）、`azure_speech`、`cosyvoice_http`、`edge_speech`、`minimax_t2a`。
- VIDEO：`openai_videos`（OpenAI Videos 兼容）、`kling_async`、`hailuo_async`。
- 兜底：`custom_openai`（可配置路径的 OpenAI 兼容协议，按请求能力映射到 chat/images/audio/videos/models 路径）。

`build_adapter(provider, model=None)` SHALL 按顺序解析协议：`model.api_protocol` → `provider.api_protocol` → 兼容 `provider.adapter_type` 别名 → 按请求能力默认。旧厂商别名（openai/deepseek/qwen/.../custom_openai、claude、dall_e/seedream/jimeng、openai_tts/volcengine_doubao、kling/hailuo 等）SHALL 只读归一为协议，SHALL NOT 再新增厂商别名。解析出的协议 SHALL 与请求能力族匹配；不匹配 SHALL 抛出 `protocol_capability_mismatch`，SHALL NOT 发起上游请求。

#### Scenario: 同一协议服务多个厂商

- **WHEN** 两个 provider 都配置 `api_protocol="openai_chat"`，base_url 分别指向 DeepSeek 与 Qwen
- **THEN** 两者构造同一个协议适配器实现；不存在 deepseek/qwen 专属适配器类

#### Scenario: 模型级协议优先

- **WHEN** provider.api_protocol="openai_chat"，某模型 api_protocol="openai_audio_speech"
- **THEN** 该模型调用使用 `openai_audio_speech`；其他模型继承 provider 默认

#### Scenario: 旧别名归一

- **WHEN** provider.adapter_type="seedream"、api_protocol 为空，请求 IMAGE
- **THEN** 解析为 `openai_images`，调用行为与现状一致

#### Scenario: 旧 gemini 别名不切原生协议

- **WHEN** provider.adapter_type="gemini"、api_protocol 为空
- **THEN** 解析为 `openai_chat`（既有 OpenAI 兼容端点）；只有显式 `api_protocol="gemini_generate"` 才使用原生 Gemini generateContent

#### Scenario: 协议与请求能力不匹配

- **WHEN** 以 `openai_audio_speech` 协议构造的适配器被用于 LLM 调用
- **THEN** 抛出 `protocol_capability_mismatch`，不发起 HTTP 请求

#### Scenario: 未知协议

- **WHEN** provider/model 配置了注册表外的协议标识
- **THEN** 构造适配器失败并返回明确错误，列出支持的协议；不回退到任意协议

### Requirement: custom_openai 路径覆盖

系统 SHALL 提供 `custom_openai` 协议作为 OpenAI 兼容兜底：当端点不匹配任一标准协议路径、但线格式仍为 OpenAI 兼容时，允许按能力覆盖路径。路径覆盖 SHALL 存于 `AIProvider.protocol_config`（JSON，可空），允许键 `models_path` / `chat_path` / `images_path` / `audio_path` / `videos_path`；值 SHALL 为 `/` 开头的相对路径，不得包含 `://`、`..` 或查询串。未配置的键 SHALL 使用协议默认路径；路径 SHALL 只拼接到已通过 SSRF 校验的 `base_url`，SHALL NOT 覆盖 host/scheme。系统 SHALL NOT 支持任意请求体映射、用户脚本或非 OpenAI 线格式；完全专有协议须新增协议实现。

#### Scenario: 自定义 chat 路径

- **WHEN** provider.api_protocol="custom_openai"、protocol_config={"chat_path":"/custom/chat","models_path":"/custom/models"}
- **THEN** LLM 调用使用 `{base_url}/custom/chat`，模型发现使用 `{base_url}/custom/models`；其余能力使用默认路径

#### Scenario: 自定义视频路径

- **WHEN** provider.api_protocol="custom_openai"、protocol_config={"videos_path":"/custom/videos"}
- **THEN** VIDEO 创建任务使用 `{base_url}/custom/videos`，轮询与内容下载沿用该路径下的任务 id；不覆盖 host/scheme

#### Scenario: 未配置路径回退默认

- **WHEN** provider.api_protocol="custom_openai" 且 protocol_config 为空
- **THEN** 各能力使用协议默认路径（`/chat/completions`、`/images/generations`、`/audio/speech`、`/videos`、`/models`）

#### Scenario: 非法路径被拒

- **WHEN** protocol_config 含 `chat_path="https://evil.example/chat"`、`"../admin"` 或带查询串
- **THEN** 保存/调用前返回 400，不发起上游请求

#### Scenario: 非 OpenAI 线格式不冒充

- **WHEN** 端点要求完全专有的请求/响应格式
- **THEN** `custom_openai` SHALL NOT 被描述为可支持；系统提示需实现新协议（另立 change）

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

系统 SHALL 提供 `gemini_generate` 协议适配器，实现 `LLMAdapter` 的 `generate` 与 `chat`。请求 SHALL 映射为 Gemini API：`POST /v1beta/models/{model}:generateContent`（`base_url` 已含 `/v1beta` 时去重，不重复拼接）；内部消息转 `contents`（role `user`/`model` + `parts`），system 转 `systemInstruction`，`max_tokens`→`generationConfig.maxOutputTokens`、`top_p`→`generationConfig.topP`、`response_format={"type":"json_object"}`→`generationConfig.responseMimeType="application/json"`，工具转 `tools[].functionDeclarations`。API Key SHALL 通过 `x-goog-api-key` 头传递，SHALL NOT 放入 URL 查询串。响应 SHALL 拼接 `candidates[].content.parts[].text`；`functionCall` 转内部 `tool_use`；`finishReason=MAX_TOKENS` 映射 `stop_reason=max_tokens`；`usageMetadata.promptTokenCount/candidatesTokenCount` 映射统一 usage；HTTP 200 且 body 含 `error` 时 SHALL 抛业务错误。

#### Scenario: 单轮生成

- **WHEN** 调用生成剧本大纲，模型 api_protocol="gemini_generate"
- **THEN** 请求为 `/v1beta/models/{model}:generateContent` 格式（`contents` + `systemInstruction` + `generationConfig`），响应文本与 usage 正确映射为 `{text, usage, model}`

#### Scenario: 工具调用

- **WHEN** 创作助手以 `chat` 传入工具并收到 `functionCall` part
- **THEN** 返回内部 `content_blocks` 含 `tool_use`，`stop_reason=tool_use`；工具结果以下一轮 `functionResponse` part 回传

#### Scenario: 规范名映射

- **WHEN** 参数含 `max_tokens=4096`、`top_p=0.9`、`response_format={"type":"json_object"}`
- **THEN** 请求体使用 `generationConfig.maxOutputTokens=4096`、`generationConfig.topP=0.9`、`generationConfig.responseMimeType="application/json"`，不发送原始规范键

#### Scenario: 错误 envelope

- **WHEN** 端点返回 HTTP 200 且 body 为 `{"error": {...}}`
- **THEN** 抛出业务错误，不返回空文本

### Requirement: OpenAI Videos 协议适配

系统 SHALL 提供 `openai_videos` 协议适配器，实现 VIDEO 生成。创建 SHALL 使用 `POST /videos`，请求映射为 `model`、`prompt`、`seconds`（规范名 `duration`，取值 4/8/12）、`size`（规范名 `aspect_ratio` 按模型声明映射为 `WxH`）、`input_reference`（规范名 `last_frame_image` / 参考图）。适配器 SHALL 轮询 `GET /videos/{id}` 至 `completed` / `failed`，成功时 `GET /videos/{id}/content` 下载视频字节；SHALL 设置轮询间隔与总超时，超时/失败按异步任务失败处理，SHALL NOT 在创建请求中同步等待生成完成。上游不声明 `seconds`/`size` 约束时 SHALL NOT 猜测合法值。

#### Scenario: 创建并轮询

- **WHEN** VIDEO 模型 api_protocol="openai_videos"，调用参数 duration=8、aspect_ratio="9:16"
- **THEN** 创建请求为 `POST /videos`，body 含 `seconds=8` 与契约映射的 `size`；随后轮询任务并在完成后下载内容

#### Scenario: 失败任务

- **WHEN** 轮询返回 `status=failed` 或超时
- **THEN** 适配器抛出可重试的生成错误，不返回空字节，不写成功资产

#### Scenario: 未声明参数不猜

- **WHEN** 模型契约未声明 `seconds` / `size`
- **THEN** 适配器不发送未声明的 `seconds` / `size`；使用上游/模型默认

### Requirement: 运行时参数协商

系统 SHALL 在 Gateway 调用协议适配器前，按所选模型的 `capabilities.parameters` 协商有效参数。`parameters` 缺席或 `strict=false` 时 SHALL 原样传递，调用行为与现状一致。`strict=true` 时：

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