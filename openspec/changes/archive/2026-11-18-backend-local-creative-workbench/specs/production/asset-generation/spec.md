# Spec Delta

## MODIFIED Requirements

### Requirement: 图像生成（IP-Adapter 参考图）

系统 SHALL 实现 generate_image 任务，读取 Shot.visual_prompt 和 Shot 对应对白角色的 Character.reference_image，通过 AI Gateway 调用 ImageAdapter.generate（prompt=visual_prompt, ref_images=[reference_image]）。产出写入 IMAGE Asset（Shot 级）。有效画面参数 SHALL 按“任务显式参数 > Play.gen_params > AgentConfig.style_params > 系统默认”的优先级解析：Play.gen_params.aspect_ratio 覆盖配方 aspect_ratio，Play.gen_params.style 映射到配方已支持的风格/调色配置。系统 SHALL 在任务记录和 Asset 生成规格中记录最终有效参数；缺省时保持既有行为。尚未支持的 create_type/duration/count SHALL 明示为保留字段，不得静默宣称已影响生成。当适配器返回图像字节并由系统存储时，系统 SHALL 在入库前校验字节可解码为图像并将宽高写入 Asset 元数据；不可解码时任务 SHALL 失败，SHALL NOT 产出 READY 的 IMAGE Asset。

#### Scenario: 带角色参考图生成场景图

- **WHEN** Shot 1 的 storyboard READY，角色"霸总"的定妆照已生成
- **THEN** generate_image 调用 ImageAdapter，prompt="霸总在办公室近景", ref_images=[霸总定妆照 URL]，产出 IMAGE Asset

#### Scenario: 短剧画面比例覆盖配方

- **WHEN** Play.gen_params.aspect_ratio="16:9"，配方 style_params.aspect_ratio="9:16"
- **THEN** 图片请求和最终视频画布使用 16:9，Asset 记录该有效比例，其他未覆盖配置不变

#### Scenario: 短剧风格进入有效生成参数

- **WHEN** Play.gen_params.style 对应配方已支持的风格配置
- **THEN** 图像/视频生成使用该风格参数并记录实际映射，不只保存展示字段

#### Scenario: 保留参数尚未支持

- **WHEN** 请求携带 create_type/duration/count，但对应能力未实现
- **THEN** 响应或任务元数据标明其未参与生成，不静默返回虚假的应用成功

#### Scenario: 图像字节不可解码

- **WHEN** ImageAdapter 只返回图像字节且内容无法解码
- **THEN** 生成任务标记为 FAILED，不产出 READY 的 IMAGE Asset
