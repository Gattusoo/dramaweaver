# production/video-composition 补充规格：按镜头图生视频选择（MVP 3.2 实验 B）

> 来源：`2026-12-07-backend-shortplay-agent-mvp` tasks 3.2；用户 2026-12-09
> 「先 B 后 A」——先用 2-3 个关键镜头验证图生视频相对 Ken Burns 的效果差距。
> D-033 触发：行为性代码修改必须先补 spec delta（本文件）与 design 说明。
> 本文件 MODIFIED 主 spec 的 `图像动态化` 要求：原要求「video_model 非空即
> 每镜尝试 i2v」与本选择器互斥，归档时以本 delta 的完整文本替换，不留矛盾。

## MODIFIED Requirements

### Requirement: 图像动态化

系统 SHALL 对每个 Shot 的静态图片进行动态化处理。默认使用 FFmpeg zoompan
滤镜实现 Ken Burns 效果。Ken Burns 的方向与速度 SHALL 由
AgentConfig.style_params.kenburns_variety 配置（推近 / 拉远 / 横移 / 斜移），
不得所有 Shot 使用同一固定中心缩放。当 AgentConfig.video_model 不为 null 时，
除按 `video_shot_ids` 收窄外，系统 SHALL 通过 AI Gateway 调用
VideoAdapter.image_to_video 进行图生视频（效果更好但成本更高），提交任务、
轮询状态并获取动态视频片段；供应商未实现时 SHALL 降级为 Ken Burns 并记录
警告，合成不得失败。

当 `Play.gen_params.video_shot_ids` 不存在或为 `null` 时，上述图生视频尝试
SHALL 对当前分集每个有画面的 Shot 生效（既有行为）。当该键存在且为整数数组
时，系统 SHALL 仅对当前分集 Shot 中 ID 出现在数组里的镜头尝试图生视频，其余
镜头 SHALL 使用 Ken Burns；数组为空时当前分集全部镜头 SHALL 使用 Ken Burns。
数组中的每个元素 SHALL 为整数（布尔值除外），且 SHALL 属于该剧的 Shot；否则
合成（含预览）SHALL 以明确错误失败，SHALL NOT 发起任何 VIDEO 调用，也
SHALL NOT 创建 VIDEO / PREVIEW 资产或修改 Episode 的成片字段。数组中的重复
ID SHALL 按集合去重；属于该剧其他分集、但不属于当前分集的 ID SHALL 在当次
分集合成时被忽略。

该选择 SHALL 仅决定「哪些镜头尝试图生视频」，SHALL NOT 改变镜头顺序、画面
计划时长、配音/字幕对齐与既有失败降级（单个镜头图生视频失败仍降级 Ken Burns
并记录警告，合成不得失败）。预览合成 SHALL NOT 调用图生视频（既有预览语义）。
`compose_video` / `render_preview` 产出的 VIDEO / PREVIEW 资产元数据
`i2v_shots` SHALL 记录本次合成实际使用图生视频的 Shot ID 列表，按分集镜头
顺序排列；图生视频失败而降级的镜头 SHALL NOT 列入，预览合成恒为空列表。

#### Scenario: Ken Burns 动态化

- **WHEN** AgentConfig.video_model 为 null，`video_shot_ids` 缺省，Shot 1 有静态图片
- **THEN** 使用 FFmpeg zoompan 滤镜生成动态视频片段

#### Scenario: 图生视频

- **WHEN** AgentConfig.video_model 指向可灵 API，`video_shot_ids` 缺省，Shot 1 有静态图片
- **THEN** 调用 VideoAdapter.image_to_video 提交任务，轮询状态，获取动态视频片段

#### Scenario: Ken Burns 按样式变化

- **WHEN** style_params.kenburns_variety 配置为 ["zoom_in", "pan_left"]，`video_shot_ids` 缺省，Shot 1 与 Shot 2 均有静态图片
- **THEN** Shot 1 使用推近、Shot 2 使用横移，方向按配置轮转，非全片同一方向

#### Scenario: 图生视频降级

- **WHEN** AgentConfig.video_model 非空，Shot 1 被选择（或 `video_shot_ids` 缺省）且对应 VideoAdapter.image_to_video 未实现
- **THEN** 该 Shot 降级为 Ken Burns，合成成功，日志记录警告

#### Scenario: 选中 2-3 个关键镜头

- **WHEN** `Play.gen_params.video_shot_ids` 为 `[7, 12]`，本集镜头 7、12、13 均有画面，`AgentConfig.video_model` 非空
- **THEN** 仅镜头 7、12 调用图生视频，镜头 13 使用 Ken Burns
- **AND** VIDEO 资产 `metadata.i2v_shots` 为 `[7, 12]`（按分集镜头顺序）

#### Scenario: 缺省保持全量

- **WHEN** `gen_params` 不含 `video_shot_ids`（或值为 `null`），`AgentConfig.video_model` 非空
- **THEN** 本集每个有画面的 Shot 均尝试图生视频（既有行为不变）
- **AND** `metadata.i2v_shots` 记录实际成功使用图生视频的镜头 ID

#### Scenario: 显式空数组全部 Ken Burns

- **WHEN** `video_shot_ids` 为 `[]`，`AgentConfig.video_model` 非空
- **THEN** 本集所有镜头使用 Ken Burns，不发起任何 VIDEO 调用
- **AND** `metadata.i2v_shots` 为空列表

#### Scenario: 重复 ID 按集合去重

- **WHEN** `video_shot_ids` 为 `[7, 7, 12]`，本集镜头 7、12 均有画面，`AgentConfig.video_model` 非空
- **THEN** 镜头 7、12 各尝试一次图生视频（仅一次），镜头顺序与其他镜头行为不变
- **AND** VIDEO 资产 `metadata.i2v_shots` 为去重后的 `[7, 12]`

#### Scenario: 非法选择 fail-closed

- **WHEN** `video_shot_ids` 不是数组，或元素不是整数（如 `7.0`、`true`、`"7"`），或包含不属于该剧的镜头 ID
- **THEN** 合成（含预览）失败，错误消息明确指出 `video_shot_ids` 非法或列出的未知 ID
- **AND** 不发起任何 VIDEO 调用，不创建 VIDEO / PREVIEW 资产，Episode 的 `video_url` / `poster_url` / `duration_seconds` 不变

#### Scenario: 非法选择在预览同样失败

- **WHEN** 通过 `PREVIEW_RENDER` 合成且 `video_shot_ids` 非法
- **THEN** 预览任务失败，不发起任何 VIDEO 调用
- **AND** 不创建 PREVIEW / VIDEO 资产，Episode 的成片字段不变

#### Scenario: 他集 ID 在本集忽略

- **WHEN** `video_shot_ids` 含本剧其他分集的镜头 ID
- **THEN** 当前分集合成照常进行，仅本集命中的 ID 参与选择
- **AND** 不属于该剧的 ID 仍然报错（见非法选择场景）

#### Scenario: 预览不调用图生视频

- **WHEN** 通过 `PREVIEW_RENDER` 合成、`AgentConfig.video_model` 非空且 `video_shot_ids` 选中了本集镜头
- **THEN** 不发起任何 VIDEO 调用，全部使用 Ken Burns
- **AND** PREVIEW 资产 `metadata.i2v_shots` 为空列表

#### Scenario: 选择器不改变顺序、时长、配音字幕与降级

- **WHEN** 镜头 7 被选中但图生视频调用失败
- **THEN** 镜头 7 降级 Ken Burns，合成成功，日志记录警告
- **AND** 镜头顺序、画面计划时长、配音/字幕对齐与未配置选择器时一致
- **AND** `metadata.i2v_shots` 不含镜头 7
