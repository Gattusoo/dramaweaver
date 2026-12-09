# ai-gateway/adapters 补充规格：五类协议家族（D-034）

> 来源：用户 2026-12-07 指令 + D-034；D-033 触发（MVP 期间行为性代码修改补 spec delta）。
> 本文件为 MVP change 的补充 delta；`2026-12-03-backend-provider-model-capability`
> 的协议契约 delta 解冻后按本要求修订。归档前置：该 change 不得先于其
> adapters/provider-management delta 修订而归档，否则主 spec 会出现按能力
> 旧协议名与本 delta 并存的矛盾；冲突时以 D-034 与本 delta 为准。

## ADDED Requirements

### Requirement: 五类协议家族与能力正交

系统 SHALL 以 API 家族作为协议维度，协议与模型能力 `model_type` SHALL 正交：
`openai_compat`（OpenAI 兼容）/ `openai_responses` / `anthropic_messages` /
`gemini_generate` / `custom`（厂商专有实现）。`openai_compat` SHALL 服务
LLM / IMAGE / TTS / VIDEO 四类能力，按请求能力分派到 chat / images / audio /
videos 端点；路径覆盖 SHALL 仅通过 `AIProvider.protocol_config` 提供给
`openai_compat` 家族。旧按能力拆分的协议名（`openai_chat` / `openai_images` /
`openai_audio_speech` / `openai_videos` / `custom_openai`）SHALL 仅作为写入
别名归一为 `openai_compat`，provider/model 序列化器与模型发现
`existing_models` 读侧 SHALL 回显归一值（不迁移 DB）；探测端点
`probes[].protocol` 是线格式诊断标签，不在此列（其推荐值仍 SHALL 为五族）。
`custom` SHALL 仅作为家族分组键，SHALL NOT 作为可写 `api_protocol` 值：
写入 SHALL 返回 `unknown_protocol` 并提示选择具体实现；存量读侧仍按旧别名
归一。系统 SHALL NOT 要求同一供应商的混合模态模型逐模型指定协议。协议解析
与适配器分派 SHALL 按「协议家族 × `model_type`」进行；协议不支持请求能力时
SHALL 抛出 `protocol_capability_mismatch` 且 SHALL NOT 发起上游请求。其余
家族 SHALL 声明各自支持的能力集合（`openai_responses` / `anthropic_messages` /
`gemini_generate` 为 LLM；`custom` 按实现单能力）。

#### Scenario: 一个 OpenAI 兼容供应商承载多模态模型

- **WHEN** `provider.api_protocol="openai_compat"`，模型分别标记 LLM / IMAGE / TTS / VIDEO
- **THEN** 四类请求分别分派到 chat/completions、images/generations、audio/speech、videos 适配器
- **AND** 模型无需各自配置 `api_protocol`

#### Scenario: 旧协议名兼容

- **WHEN** 存量模型 `api_protocol="openai_audio_speech"`
- **THEN** 读侧回显归一为 `openai_compat`，TTS 请求正常分派到 audio/speech 适配器
- **AND** 系统不强制迁移或改写数据库存量值

#### Scenario: 协议能力不匹配

- **WHEN** 以 `anthropic_messages`（仅 LLM）构造 TTS 请求
- **THEN** 抛出 `protocol_capability_mismatch`
- **AND** 不发起上游请求

#### Scenario: 家族分组键不可写

- **WHEN** POST/PATCH `api_protocol="custom"`（或通过兼容字段 `adapter_type="custom"`）
- **THEN** 返回 `400`，`detail` 前缀 `unknown_protocol`
- **AND** 提示从 `families[].protocols[].protocol` 选择具体实现，不静默落成 `openai_compat`

#### Scenario: 存量旧协议值读侧归一

- **WHEN** 数据库中直接存在 `AIModel.api_protocol="openai_images"` 或 `AIProvider.api_protocol="openai_chat"`
- **THEN** provider/model 详情与模型发现 `existing_models` 均回显 `openai_compat`
- **AND** 不要求数据迁移

#### Scenario: custom 实现单能力

- **WHEN** 读取 `PROTOCOLS` 中 `family="custom"` 的实现（如 `edge_speech`）
- **THEN** 每个实现只声明一种 `model_type` 能力
- **AND** 用其构造其他能力请求时抛 `protocol_capability_mismatch`

#### Scenario: 协议探测推荐值五族化

- **WHEN** 对 OpenAI 兼容供应商执行协议探测
- **THEN** `recommendation` / `recommendation_limited` 返回 `openai_compat`
- **AND** `probes[].protocol` 可保留 `openai_chat` 等线格式诊断标签

### Requirement: 协议元数据端点返回五类家族

`GET /api/ai-gateway/adapters/` SHALL 返回 `families`：五类协议家族，每项含
`family`、`label`、支持的能力集合 `types` 与实现列表 `protocols`。响应 SHALL
保留旧 `protocols` 能力分组视图以兼容前端，协议值 SHALL 归一为五类实现键。
厂商名 SHALL NOT 再作为可选项。

#### Scenario: 管理端读取协议家族

- **WHEN** 管理员请求 `GET /api/ai-gateway/adapters/`
- **THEN** 响应含 5 个 `families`；`openai_compat` 的 `types` 为 LLM/IMAGE/TTS/VIDEO，`custom` 的 `types` 为 IMAGE/TTS/VIDEO
- **AND** 每个 `family` 含非空 `label` 与 `protocols[]`；全部实现的 `protocol` 键与注册表一致
- **AND** `protocols` 分组仍可读，且不再出现 `openai_chat` 等按能力协议名或厂商名

### Requirement: Agnes JSON 视频实现（custom 家族）

`custom` 家族 SHALL 注册单能力实现 `agnes_video`：注册表条目
`family="custom"`、`types=("VIDEO",)`，适配器分派到 `AgnesVideoAdapter`；
provider/model 写侧 SHALL 接受 `api_protocol="agnes_video"`
（`provider_type` / `model_type` 必须为 `VIDEO`，其他能力写入 SHALL 返回
`400` 且不落库）；
`GET /api/ai-gateway/adapters/` 的 `custom` 实现列表 SHALL 包含它。该键是
custom 实现，不是旧 `adapter_type` 厂商别名（后者仍不可作为协议选项）。
运行时以其他能力请求 SHALL 抛 `protocol_capability_mismatch` 且 SHALL NOT
发起上游请求。`agnes_video` 推荐仅作为模型级覆盖使用；provider 级配置
SHALL 接受（`provider_type=VIDEO`），但按 custom 家族走静态清单（无内置
目录条目），不作为推荐用法。

创建 SHALL 使用 JSON `POST {base_url}/videos`（`Content-Type:
application/json`）。请求体 SHALL 含 `model`（模型标识）、`prompt`、`mode`：
图生视频 SHALL 使用 `mode="keyframe"` 且 `first_frame` 为绝对 `http(s)`
图片 URL；`parameters.last_frame_image` 非空时 SHALL 映射为 `last_frame`；
无首帧时 SHALL 使用 `mode="text"`。`prompt` 为空/缺失时 SHALL 发送固定的
非空默认微运动文案（上游拒绝空 prompt）。`parameters.duration` 为数值时
SHALL 取整并裁剪到上游允许的 4–12 秒后以字符串 `seconds` 发送；发生裁剪
（含 0/负数）SHALL 记录 `param_invalid` 警告（`effective` 为裁剪值）。
`duration` 缺失或非数值时 SHALL NOT 发送 `seconds`（上游默认 5 秒）；非数值
SHALL 记录 `param_invalid` 警告。`image_url` 不是绝对
`http(s)` 时 SHALL 在发起上游前报参数错误，不静默发送本地路径。实现
SHALL NOT 发送 multipart、`input_reference`、`image_url`、`image_urls`、
`first_frame_image`、`size`、`quality`（上游拒绝这些字段）。

轮询 SHALL 使用创建响应的 `id`（缺失时回退 `task_id`）作为任务标识，
`GET {base_url}/videos/{id}`；任务标识 SHALL 为非空且不含路径分隔符的
字符串，否则 SHALL 抛错而不拼接 URL。状态 SHALL 映射到共享枚举：
`queued`→`pending`、`in_progress`→`processing`、`completed`→`completed`、
`failed`→`failed`（`canceled`/`cancelled`/`expired` SHALL 视为 `failed`），
未知状态 SHALL 按处理中继续轮询。失败 SHALL 抛错且 SHALL NOT 请求
`/content`。完成 SHALL 通过 `GET {base_url}/videos/{id}/content` 读取 mp4
字节；结果 SHALL 含 `video_bytes`、`duration_seconds`、`task_id` 与空
`url`。`duration_seconds` SHALL 取创建响应 `seconds`（缺失时取轮询响应
同名字段）解析为数值，缺失/非法时为 0。`metadata.url` SHALL 仅作诊断，
SHALL NOT 用作下载地址（避免绕过 SSRF 校验）。`wait=False` 时 SHALL 只提交
并立即返回 `pending=true` + `task_id`，不轮询。上游非 2xx（含创建 429）或
轮询超时 SHALL 抛错；适配器 SHALL NOT 自行重试或重新提交（VIDEO 非幂等），
失败路径 SHALL NOT 请求 `/content`。

#### Scenario: 图生视频 JSON 创建与取回

- **WHEN** 以 `api_protocol="agnes_video"` 的 VIDEO 模型提交 `image_url`、非空 `prompt`、`duration=4`
- **THEN** 上游收到 `POST /videos` 的 `application/json` 请求体，含 `model`、`prompt`、`mode="keyframe"`、`first_frame=<image_url>`、`seconds="4"`
- **AND** 请求体不含 multipart、`input_reference`、`image_url`、`image_urls`、`first_frame_image`、`size`、`quality`
- **AND** 轮询 SHALL 请求 `GET /videos/{id}`（id 取创建响应 `id`），依次接受 `queued`、`in_progress`，到 `completed` 后请求 `GET /videos/{id}/content` 并返回 `video_bytes`、`duration_seconds=4`、`task_id` 与空 `url`

#### Scenario: 纯文生视频

- **WHEN** 以 `agnes_video` 提交空 `image_url`
- **THEN** 请求体 `mode="text"` 且不含 `first_frame` / `last_frame`

#### Scenario: 带尾帧图生视频

- **WHEN** 提交 `image_url` 与 `parameters.last_frame_image`
- **THEN** 请求体含 `mode="keyframe"`、`first_frame=<image_url>`、`last_frame=<last_frame_image>`
- **AND** 若模型参数契约为 strict，调用方须在 capabilities 中声明 `last_frame_image`，否则由既有协商机制裁剪

#### Scenario: 空 prompt 与时长裁剪

- **WHEN** 提交空 `prompt`，`duration=3` 或 `duration=20`
- **THEN** 请求体 `prompt` 为非空默认文案，`seconds` 分别为 `"4"` / `"12"`
- **AND** 结果 `_param_warnings` 含 `param_invalid` / `duration`，`effective` 为裁剪值

#### Scenario: queued 与 failed

- **WHEN** 轮询先返回 `status="queued"`，随后返回 `status="failed"`（含错误信息）
- **THEN** `queued` 不触发完成或失败；`failed` 抛错且未请求 `/content`

#### Scenario: 参数与任务标识边界

- **WHEN** 提交相对路径 `image_url`，或创建响应仅含 `task_id` / `id` 含路径分隔符
- **THEN** 相对路径 SHALL 在发起上游前抛参数错误且不发送 POST
- **AND** 仅 `task_id` 时以其作为轮询 id；`id` 为空或含 `/` 时抛错且不发起轮询
- **AND** `duration` 缺失/非数值时不发送 `seconds`，非数值记 `param_invalid`

#### Scenario: 失败、超时与未知状态

- **WHEN** 创建返回 429 等非 2xx，或轮询返回 `canceled` / `expired` / 未知状态 / 超时
- **THEN** 创建非 2xx 抛错且不轮询、不重试；`canceled` / `expired` 视为失败且不请求 `/content`；未知状态继续轮询；超时抛错且不请求 `/content`
- **AND** `completed` 响应缺 `seconds` 时 `duration_seconds=0`；`metadata.url` 存在时仍只请求 `/content`

#### Scenario: wait=False 仅提交

- **WHEN** 以 `wait=False` 调用
- **THEN** 返回 `pending=true` 与 `task_id`
- **AND** 不发起轮询或 `/content` 请求

#### Scenario: 能力错配与写侧

- **WHEN** 以 `agnes_video` 构造 LLM 请求；以 `VIDEO` 写入 provider/model；或以 `model_type=LLM/IMAGE/TTS` 写入 `api_protocol="agnes_video"`
- **THEN** 运行期抛 `protocol_capability_mismatch` 且不发起上游请求；VIDEO 写侧返回 `200`；非 VIDEO 写侧返回 `400` 且不落库
- **AND** `GET /api/ai-gateway/adapters/` 的 `custom` 实现列表包含 `agnes_video`

### Requirement: CogVideoX 视频实现（custom 家族）

`custom` 家族 SHALL 注册单能力实现 `cogvideox`：注册表条目 `family="custom"`、
`types=("VIDEO",)`，适配器分派到 `CogVideoXVideoAdapter`；provider/model 写侧
SHALL 接受 `api_protocol="cogvideox"`（`provider_type` / `model_type` 必须为
`VIDEO`，其他能力写入 SHALL 返回 `400` 且不落库）；
`GET /api/ai-gateway/adapters/` 的 `custom` 实现列表 SHALL 包含它。运行时以
其他能力请求 SHALL 抛 `protocol_capability_mismatch` 且 SHALL NOT 发起上游请求。

创建 SHALL 使用 JSON `POST {base_url}/videos/generations`（`Content-Type:
application/json`；`base_url` 为 API 根，如 `https://open.bigmodel.cn/api/paas/v4`）。
请求体 SHALL 含 `model`（模型标识）与 `prompt`；`prompt` 为空/缺失时 SHALL
发送固定的非空默认微运动文案。`image_url` 为绝对 `http(s)` 图片 URL、
`data:image/...;base64,` 数据或纯 Base64 图片数据时 SHALL 原样透传为
`image_url`（纯 Base64 以长度 >100 字符为下限，避免与本地路径混淆；
data URI 不受此限）；空时 SHALL 省略（纯文生视频）；相对路径/本地路径 SHALL
在发起上游前报参数错误且 SHALL NOT 发送 POST。`parameters.duration` 为数值时 SHALL
映射到上游支持的 5/10 秒（≤5→5、>5→10）后以整数 `duration` 发送；
发生映射（含 0/负数）SHALL 记录 `param_invalid` 警告（`effective` 为映射值）；
`duration` 缺失或非数值时 SHALL NOT 发送 `duration`，非数值 SHALL 记录
`param_invalid` 警告。`parameters.last_frame_image` 非空时 SHALL NOT 发送尾帧
（上游不支持），并 SHALL 记录 `param_unsupported` 警告。`parameters.aspect_ratio`
为 `9:16` / `16:9` / `1:1` 时 SHALL 分别映射为 `size="1080x1920"` /
`"1920x1080"` / `"1024x1024"`；缺失或未知比例 SHALL NOT 发送 `size`（上游按
输入图/默认）。实现 SHALL NOT 发送 `fps` / `quality` / `with_audio`（MVP 不
引入未验证参数，使用上游默认）。

轮询 SHALL 使用创建响应的 `id`（缺失时回退 `request_id`）作为任务标识，
`GET {base_url}/async-result/{id}`；任务标识 SHALL 为非空、仅含 URL 安全字符
（字母/数字/点/下划线/连字符）且不是 `.` / `..` 的字符串，否则 SHALL 抛错而
不拼接 URL。状态
SHALL 大小写不敏感映射到共享枚举：`PROCESSING`→`processing`、
`SUCCESS`→`completed`、`FAIL`→`failed`，未知状态 SHALL 按处理中继续轮询。
失败 SHALL 抛错（含 `error.code` 与 `error.message`）且 SHALL NOT 下载结果。
完成 SHALL 从 `video_result[0].url` 下载 mp4 字节，下载请求 SHALL NOT 携带
上游 `Authorization` 头（避免把平台 Key 发给第三方签名存储域）；下载失败
SHALL 抛错且错误消息 SHALL NOT 包含签名 URL（临时凭证不入日志）。结果 SHALL
含 `video_bytes`、`duration_seconds`、`task_id` 与空 `url`；`duration_seconds`
SHALL 取本次发送的有效 `duration`（未发送时为 0）。`video_result` 缺失、
非列表/对象或 `url` 为空时 SHALL 抛错。`wait=False` 时 SHALL 只提交并立即
返回 `pending=true` + `task_id`，不轮询、不下载。上游非 2xx（含创建 429）
或轮询超时 SHALL 抛错；适配器 SHALL NOT 自行重试或重新提交（VIDEO 非幂等），
失败路径 SHALL NOT 下载结果。

#### Scenario: 图生视频创建、轮询与下载

- **WHEN** 以 `api_protocol="cogvideox"` 的 VIDEO 模型提交 `image_url`、非空 `prompt`、`duration=4`、`aspect_ratio="9:16"`
- **THEN** 上游收到 `POST {base_url}/videos/generations` 的 JSON 请求体，含 `model`、`prompt`、`image_url=<image_url>`、`duration=5`、`size="1080x1920"`，不含 `fps` / `quality` / `with_audio` / 尾帧字段
- **AND** 轮询 SHALL 请求 `GET {base_url}/async-result/{id}`，`PROCESSING` 后到 `SUCCESS` 时从 `video_result[0].url` 下载 mp4 字节并返回 `video_bytes`、`duration_seconds=5`、`task_id` 与空 `url`
- **AND** 下载请求不带 `Authorization` 头

#### Scenario: Base64 图片与纯文生视频

- **WHEN** 提交 `data:image/jpeg;base64,...` 或纯 Base64 图片数据
- **THEN** 请求体 `image_url` 与提交值一致
- **AND** 提交空 `image_url` 时请求体不含 `image_url`

#### Scenario: 时长与尺寸映射

- **WHEN** 提交 `duration=5` / `duration=8.7` / `duration="abc"`，或 `aspect_ratio` 缺失 / `"16:9"`
- **THEN** 请求体 `duration` 分别为 `5` / `10`（记 `param_invalid`）/ 不发送（记 `param_invalid`）
- **AND** `aspect_ratio` 缺失时不发送 `size`；`"16:9"` 时 `size="1920x1080"`

#### Scenario: 尾帧不支持

- **WHEN** 提交 `parameters.last_frame_image`
- **THEN** 请求体不含尾帧字段
- **AND** 结果 `_param_warnings` 含 `param_unsupported` / `last_frame_image`

#### Scenario: 失败、超时与限流

- **WHEN** 轮询返回 `FAIL`（含 `error.code` / `error.message`）、轮询超时，或创建返回 429
- **THEN** `FAIL` 抛错且信息含错误码、不下载结果；超时抛错且不下载；创建非 2xx 抛错且不轮询、不重试

#### Scenario: 下载失败脱敏

- **WHEN** 结果签名 URL 下载返回非 2xx
- **THEN** 抛错且错误消息包含 HTTP 状态码
- **AND** 错误消息不含签名 URL（临时凭证不入日志）

#### Scenario: wait=False 与任务标识边界

- **WHEN** 以 `wait=False` 调用，或创建响应仅含 `request_id` / `id` 含路径分隔符
- **THEN** `wait=False` 返回 `pending=true` + `task_id` 且不轮询；仅 `request_id` 时以其作为轮询 id；`id` 含 `/` 时抛错且不发起轮询

#### Scenario: 图片输入边界

- **WHEN** 提交相对路径/本地路径作为 `image_url`
- **THEN** SHALL 在发起上游前抛参数错误且不发送 POST

#### Scenario: 空 prompt 默认文案

- **WHEN** 提交空字符串/空白 `prompt`（或缺失）
- **THEN** 请求体 `prompt` 为非空的固定默认微运动文案

#### Scenario: CogVideoX 写侧与能力错配

- **WHEN** 以 `VIDEO` 写入 provider/model 的 `api_protocol="cogvideox"`，或以 `model_type` / `provider_type` 为 LLM/IMAGE/TTS 写入
- **THEN** VIDEO 写侧返回 `200`/`201` 并落库；非 VIDEO 写侧返回 `400` 且不落库
- **AND** `GET /api/ai-gateway/adapters/` 的 `custom` 实现列表包含 `cogvideox`
- **AND** 运行期以其他能力请求抛 `protocol_capability_mismatch` 且不发起上游请求

### Requirement: 路径覆盖的状态不变量

`AIProvider.protocol_config` SHALL 仅在生效协议为 `openai_compat` 时非空。
生效协议 SHALL 按 `api_protocol`（请求提交值或存量值）→ 旧 `adapter_type`
别名解析；切换协议时若未显式清空存量 `protocol_config`，SHALL 返回 `400`
且不保存；显式提交 `"protocol_config": {}` 后切换 SHALL 允许。存量
`api_protocol` 为空但 `adapter_type`（如 `openai` / `custom_openai`）解析为
`openai_compat` 的供应商 SHALL 允许写入路径覆盖。

#### Scenario: 切换协议未清空路径覆盖

- **WHEN** 已有 `openai_compat` 供应商带 `protocol_config={"chat_path": "/v2/chat"}`，PATCH `api_protocol="anthropic_messages"` 且不提交 `protocol_config`
- **THEN** 返回 `400`，错误指向 `protocol_config`
- **AND** 数据库中的协议与路径配置均不变

#### Scenario: 存量别名供应商写路径覆盖

- **WHEN** 供应商 `api_protocol=null`、`adapter_type="openai"`，PATCH 非空 `protocol_config`
- **THEN** 保存成功（运行期解析为 `openai_compat`）
