# data-model/asset-lifecycle Specification

## Purpose
定义 AI 产出物的统一生命周期管理——Asset 统一产出物模型（多类型、多状态、版本追踪），AssetDependency 依赖追踪（树形级联失效），AssetLibrary 公共素材库，以及 superseded 旧版本保留策略和 current_asset 快速查询机制，支撑可暂停、可回退、可重做的生产流水线。

## Requirements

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

### Requirement: 版本追踪与旧版本保留

系统 SHALL 在同一位置（同一 play + episode + scene + shot + asset_type 组合）产生新版本 Asset 时，将该位置上一版本的 status 标记为 SUPERSEDED 而非删除。新版本 version 递增。SUPERSEDED 的 Asset 数据保留，可供历史回溯和回退。

#### Scenario: 重做生成新版本

- **WHEN** Shot 1 的图片（IMG-v1, status=READY）不满意，重新生成
- **THEN** 系统创建 IMG-v2，version=2，status=READY；IMG-v1 的 status 更新为 SUPERSEDED；IMG-v1 的 artifact_url 和其他数据不删除

#### Scenario: 查询历史版本

- **WHEN** 查询 Shot 1 的所有图片 Asset
- **THEN** 返回 v1（SUPERSEDED）和 v2（READY）两条记录，按 version 降序排列

### Requirement: 当前生效版本快速查询

系统 SHALL 在 Shot、Scene、Episode 实体上提供 current_image_asset / current_audio_asset 等 current_* FK 字段（视产出物类型），指向该位置当前生效的 Asset。当新版本 Asset 的 status 变为 READY 时，系统 SHALL 自动更新对应位置的 current_* FK 指向新版本。查询某位置的当前产出时 SHALL 直接读取 current_* FK，不需计算 MAX(version)。

#### Scenario: 新版本就绪后更新指针

- **WHEN** Shot 1 的 IMG-v2 status 变为 READY
- **THEN** Shot 1 的 current_image_asset FK 自动指向 IMG-v2
- **AND** 查询 Shot 1 当前图片直接读取 current_image_asset 得到 IMG-v2

### Requirement: 依赖追踪

系统 SHALL 通过 AssetDependency 中间表记录 Asset 之间的依赖关系，包含 upstream FK、downstream FK、relation_type（SCRIPT_TO_STORYBOARD / STORYBOARD_TO_IMAGE / DIALOGUE_TO_AUDIO / IMAGE_TO_VIDEO / CHARACTER_REF_TO_IMAGE 等）。系统 SHALL 支持通过 depends_on 关系查询任意 Asset 的所有下游依赖（级联查询）。

#### Scenario: 记录依赖关系

- **WHEN** 基于 Shot 1 的分镜产出（STORYBOARD Asset）生成了图片（IMAGE Asset）
- **THEN** 系统在 AssetDependency 中记录 upstream=STORYBOARD Asset, downstream=IMAGE Asset, relation_type=STORYBOARD_TO_IMAGE

#### Scenario: 级联查询下游

- **WHEN** 查询 Shot 1 的 STORYBOARD Asset 的所有下游
- **THEN** 系统递归返回 IMAGE Asset（依赖 STORYBOARD）、VIDEO Asset（依赖 IMAGE）等所有传递依赖的 Asset

### Requirement: 重做级联失效

系统 SHALL 在 Asset 被标记为 SUPERSEDED 时，自动查找通过 AssetDependency 依赖该 Asset 的所有下游 Asset，将它们的 status 同样标记为 SUPERSEDED。级联是递归的——下游的下游也会失效。失效的 Asset 如需恢复，需重新触发生成。

#### Scenario: 重做图片导致视频失效

- **WHEN** Shot 1 的 IMG-v2 被标记为 SUPERSEDED（因为生成了 IMG-v3）
- **THEN** 依赖 IMG-v2 的 VIDEO Asset（如果存在且 status=READY）自动标记为 SUPERSEDED
- **AND** 该 VIDEO 需要在 IMG-v3 就绪后重新合成

#### Scenario: 级联深度递归

- **WHEN** STORYBOARD Asset 被 SUPERSEDED
- **THEN** 依赖它的 IMAGE Asset 被 SUPERSEDED，进而依赖 IMAGE 的 VIDEO Asset 也被 SUPERSEDED

### Requirement: AssetLibrary 公共素材库

系统 SHALL 支持 AssetLibrary 实体，存储跨 Play 共享的公共资源（BGM / TRANSITION / INTRO / OUTRO / BG_IMAGE）。AssetLibrary 包含 name、asset_type、file_url、thumbnail_url、metadata（JSON：duration / bpm / mood / tags）、is_public（全局可用或特定用户）、owner（FK User，null=系统预置）。AssetLibrary 不绑定特定 Play。

#### Scenario: 使用公共 BGM

- **WHEN** AgentConfig 配置 BGM 来源为 AssetLibrary，生成 Episode 1 时选择 mood="trending_drama" 的 BGM
- **THEN** 系统从 AssetLibrary 查询 asset_type=BGM 且 metadata.mood 匹配的记录，返回 file_url

### Requirement: Asset 归属隔离

系统 SHALL 确保每个 Asset 的 play FK 在创建时设定且不可变更。Asset 的 episode FK 必须属于同一 Play，scene FK 必须属于同一 Episode，shot FK 必须属于同一 Scene。系统 SHALL 在保存时校验层级一致性。

#### Scenario: 层级一致性校验

- **WHEN** 创建 Asset 时指定 play=Play-A 但 episode FK 指向属于 Play-B 的 Episode
- **THEN** 系统拒绝保存并返回层级一致性错误
