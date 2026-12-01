# Spec Delta

## Purpose

定义 4 类 AI 适配器的统一接口，屏蔽各家供应商 API 差异。每类适配器定义统一的输入输出格式，各家 provider 实现各自适配器完成 API 转换。

## ADDED Requirements

### Requirement: LLM 适配器接口

系统 SHALL 提供 LLMAdapter 统一接口，包含 generate(prompt, system_prompt, parameters) -> {text, usage, model} 和 stream_generate(...) -> Iterator[{text, usage}]。usage 包含 input_tokens 和 output_tokens。各 LLM provider（OpenAI / DeepSeek / Qwen / Claude）SHALL 实现此接口，将各自的 API 格式转换为统一输入输出。

#### Scenario: 调用 LLM 生成剧本大纲

- **WHEN** Gateway 调用 LLMAdapter.generate(prompt="生成10集霸总短剧大纲", system_prompt="你是编剧...", parameters={"temperature": 0.7})
- **THEN** 适配器调用底层 provider API，返回 {text: "第一集...", usage: {input_tokens: 500, output_tokens: 2000}, model: "deepseek-v3"}

#### Scenario: DeepSeek 兼容 OpenAI 格式

- **WHEN** DeepSeekLLMAdapter 接收请求
- **THEN** 由于 DeepSeek API 兼容 OpenAI 格式，适配器直接转发请求，仅替换 base_url 和 model_name

### Requirement: Image 适配器接口

系统 SHALL 提供 ImageAdapter 统一接口，包含 generate(prompt, reference_images, parameters) -> {image_bytes, url, usage} 和 supports_reference() -> bool。reference_images 为参考图列表（用于 IP-Adapter 角色一致性）。各图像 provider（DALL-E / SD / Flux / 即梦）SHALL 实现此接口。

#### Scenario: 调用带参考图的图像生成

- **WHEN** Gateway 调用 ImageAdapter.generate(prompt="霸总在办公室近景", reference_images=[角色定妆照URL], parameters={"aspect_ratio": "9:16"})
- **THEN** 适配器将 prompt 和 reference_images 传给底层模型，返回 {image_bytes: ..., usage: {image_count: 1}}

#### Scenario: 查询是否支持参考图

- **WHEN** 系统查询 SDImageAdapter.supports_reference()
- **THEN** 返回 True（SD 通过 IP-Adapter 支持参考图）

### Requirement: TTS 适配器接口

系统 SHALL 提供 TTSAdapter 统一接口，包含 synthesize(text, voice_id, parameters) -> {audio_bytes, duration_seconds, usage} 和 list_voices() -> [{voice_id, name, gender, preview_url}]。

#### Scenario: 调用 TTS 合成对白

- **WHEN** Gateway 调用 TTSAdapter.synthesize(text="你以为你还能逃吗", voice_id="cosy_male_01", parameters={"speed": 1.0})
- **THEN** 适配器返回 {audio_bytes: ..., duration_seconds: 2.1, usage: {audio_seconds: 2.1}}

### Requirement: Video 适配器接口

系统 SHALL 提供 VideoAdapter 统一接口，包含 image_to_video(image_url, parameters) -> {task_id}、check_status(task_id) -> {status, progress}、retrieve_result(task_id) -> {video_bytes, url, duration_seconds}。由于云端视频生成是异步的，适配器 SHALL 支持提交任务后轮询状态再获取结果。

#### Scenario: 提交图生视频任务

- **WHEN** Gateway 调用 VideoAdapter.image_to_video(image_url="https://...", parameters={"duration": 3})
- **THEN** 适配器提交任务到云端，返回 {task_id: "kl-xxx"}

#### Scenario: 轮询视频任务状态

- **WHEN** Gateway 调用 VideoAdapter.check_status(task_id="kl-xxx")
- **THEN** 返回 {status: "processing", progress: 45}

#### Scenario: 获取视频结果

- **WHEN** 任务状态为 completed，Gateway 调用 VideoAdapter.retrieve_result(task_id="kl-xxx")
- **THEN** 返回 {video_bytes: ..., url: "https://...", duration_seconds: 3.0}
