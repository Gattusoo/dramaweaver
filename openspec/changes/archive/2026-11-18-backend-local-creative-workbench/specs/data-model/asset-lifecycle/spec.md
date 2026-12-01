# Spec Delta

## MODIFIED Requirements

### Requirement: Asset 统一产出物

系统 SHALL 使用统一的 Asset 实体记录所有 AI 产出，包含 asset_type（OUTLINE / EPISODE_SCRIPT / STORYBOARD / CHARACTER_REF / IMAGE / AUDIO / BGM / VIDEO / SUBTITLE）、version（同一位置的第几版）、status（PENDING / GENERATING / READY / FAILED / SUPERSEDED）、artifact_url（存储路径）、thumbnail_url、metadata（JSON：宽高/时长/采样参数）。Asset SHALL 通过 play / episode / scene / shot 四个 FK（均可空）定位到其在生产树中的位置。Asset SHALL 记录生成时的 ai_provider（FK）、ai_model（模型名）、prompt（生成 prompt）、parameters（JSON 生成参数）、cost（费用）以保证可追溯。新增生成资产 SHALL 记录规范化生成规格、输入指纹和稳定资源标识；历史资产无指纹时 SHALL 被视为需要迁移或保守重建，不得被默认当成可安全复用。

#### Scenario: 记录大纲产出

- **WHEN** 大纲生成任务完成，产出一段文本
- **THEN** 系统创建一条 Asset，asset_type=OUTLINE，关联 play 但 episode/scene/shot 为 null，version=1，status=READY，并记录生成规格与输入指纹

#### Scenario: 记录分镜图片产出

- **WHEN** 为 Shot 1 生成了一张场景图片
- **THEN** 系统创建一条 Asset，asset_type=IMAGE，shot FK 指向 Shot 1，version=1，status=READY，记录 ai_provider、ai_model、prompt、cost、有效生成参数和输入指纹

#### Scenario: 历史资产无指纹

- **WHEN** 系统查询本变更前创建的 READY 图片
- **THEN** 该图片仍可读可下载，但在补齐生成规格前不被自动判定为相同输入的缓存命中
