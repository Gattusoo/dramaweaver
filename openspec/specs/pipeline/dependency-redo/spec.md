# pipeline/dependency-redo Specification

## Purpose
定义 Asset 版本管理、依赖级联失效和重做机制——新版本就绪时更新 current FK、旧版本标 SUPERSEDED、重做时递归失效下游、支持 SHOT/SCENE/EPISODE 三种粒度。

## Requirements

### Requirement: 版本管理

系统 SHALL 在同一位置（play + episode + scene + shot + asset_type）创建新版本 Asset 时，将上一版本 status 标记为 SUPERSEDED，新版本 version 递增。新版本 status 变为 READY 时，系统 SHALL 自动更新对应实体（Shot/Scene/Episode）上的 current_*_asset FK 指向新版本。

#### Scenario: 新版本创建

- **WHEN** Shot 1 的 IMAGE Asset v1 (READY) 不满意，重新生成
- **THEN** 创建 v2 status=GENERATING，v1 status 更新为 SUPERSEDED

#### Scenario: 新版本就绪更新指针

- **WHEN** v2 status 变为 READY
- **THEN** Shot 1 的 current_image_asset FK 自动指向 v2

### Requirement: 级联失效

系统 SHALL 在 Asset 被标记为 SUPERSEDED 时，递归查找通过 AssetDependency 依赖该 Asset 的所有下游 Asset，将其 status 同样标记为 SUPERSEDED。级联是递归的——下游的下游也会失效。

#### Scenario: 重做图片导致视频失效

- **WHEN** Shot 1 的 IMAGE v2 被 SUPERSEDED（v3 生成）
- **THEN** 依赖 v2 的 VIDEO Asset（如果存在且 READY）自动标记为 SUPERSEDED

### Requirement: 重做粒度

系统 SHALL 支持 POST /api/plays/{id}/redo/ 端点，接受 granularity（SHOT / SCENE / EPISODE）和 target_id 参数，并支持 SHOT 粒度按 `asset_types` 选择 IMAGE、AUDIO 或两者进行显式重做；缺省保持 IMAGE+AUDIO 的既有行为。系统 SHALL 提供只读影响预检，列出失效范围、可复用资产和预计任务数。SCENE 粒度重做该 Scene 下所有 Shot 的目标类型 Asset。EPISODE 粒度重做该 Episode 下全部 Asset，从分集剧本重新开始。所有重做 SHALL 保留旧版本历史；自动依赖失效 SHALL 遵循按类型选择性失效，不因同一目标位置而失效无关类型。

#### Scenario: SHOT 粒度重做

- **WHEN** 用户 POST redo granularity=SHOT, target_id=Shot 1
- **THEN** Shot 1 的当前 IMAGE/AUDIO Asset 标 SUPERSEDED，下游 VIDEO 级联失效，重新派发 Shot 1 的 image_gen 和 tts_gen

#### Scenario: 仅重做配音

- **WHEN** 用户 POST redo granularity=SHOT, target_id=Shot 1, asset_types=["AUDIO"]
- **THEN** 仅 AUDIO 及依赖它的 VIDEO 失效并重建，IMAGE 保持 READY，不调用图片模型

#### Scenario: 重做前影响预检

- **WHEN** 用户请求某镜头 AUDIO 重做的影响预检
- **THEN** 返回将重建的 AUDIO/VIDEO 及可复用 IMAGE，未产生资产修改、模型调用或任务派发

#### Scenario: SCENE 粒度重做

- **WHEN** 用户 POST redo granularity=SCENE, target_id=Scene 2
- **THEN** Scene 2 下所有 Shot 的 Asset 按请求类型标 SUPERSEDED，级联失效，重新派发相应素材生成

#### Scenario: EPISODE 粒度重做

- **WHEN** 用户 POST redo granularity=EPISODE, target_id=Episode 3
- **THEN** Episode 3 下所有 Asset 标 SUPERSEDED，Episode status 回退为 SCRIPTING，从分集剧本重新开始
