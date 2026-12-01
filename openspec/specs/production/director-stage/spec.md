# production/director-stage Specification

## Purpose
提供 2D 导演台（MVP 不做 3D，平面图 JSON 形状对 3D 升级开放）：布景平面上的机位点（朝向角）、角色摆位、运镜路径（polyline + 指令文本）；镜头绑定机位/运镜后，机位视角与构图参考可作为参考帧参数注入既有 VIDEO 派发（首尾帧/参考图），抽帧构图检查标注落绑定数据，价值锚点是运镜/构图数据可驱动视频生成。

## Requirements

### Requirement: 2D 导演台数据模型

系统 SHALL 提供 2D 导演台（不做 3D，见 design D4）：DirectorScene 含布景平面（尺寸网格）与元素集——机位点（含朝向角）、角色摆位（引用 Character）、运镜路径（polyline + 运镜指令文本）。元素 SHALL 支持按镜头绑定：ShotDirecting 记录镜头↔机位绑定与运镜参数。

#### Scenario: 机位绑定镜头

- **WHEN** 将某机位绑定到某镜头
- **THEN** 该镜头的导演台数据与生图提示词可携带机位视角描述

### Requirement: 抽帧构图检查

系统 SHALL 支持对绑定机位的镜头引用既有预览图/生成图进行抽帧构图检查：检查结果（构图标注/备注）SHALL 落 ShotDirecting，不新建图像体系。

#### Scenario: 构图检查记录

- **WHEN** 导演对镜头预览图标记构图问题
- **THEN** 标注存入该镜头导演台数据并可驱动重生成提示词

### Requirement: 参考帧注入视频生成

导演台机位视角与构图参考 SHALL 可作为视频生成的参考帧参数（首尾帧/参考图）注入既有 VIDEO 派发：注入时 SHALL 走既有视频派发闸与计费闸。

#### Scenario: 首尾帧参考

- **WHEN** 对绑定机位的镜头派发视频生成并启用导演台参考
- **THEN** 派发参数携带导演台参考帧，计费与守卫与普通视频派发一致
