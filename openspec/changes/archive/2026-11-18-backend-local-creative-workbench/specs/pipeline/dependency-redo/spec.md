# Spec Delta

## MODIFIED Requirements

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
