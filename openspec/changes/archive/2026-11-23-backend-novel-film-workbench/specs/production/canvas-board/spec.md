# production/canvas-board Specification Delta

## ADDED Requirements

### Requirement: 画布与节点模型

系统 SHALL 支持短剧级多画布：每个画布含节点集合，节点类型 SHALL 覆盖分镜段落（引用既有 Shot/Scene）、角色定妆（引用既有 Character 与其资产）、资产引用（引用既有 Asset 任意版本）、生图流（生成参数与产出版本序列）。节点 SHALL 含画布坐标与父子边；节点间依赖 SHALL 复用既有 AssetDependency 语义，SHALL NOT 另建依赖体系。

#### Scenario: 分镜段落节点

- **WHEN** 在画布上创建引用某场景的分镜段落节点
- **THEN** 节点展示该场景镜头集合，镜头卡片可单独触发生成

#### Scenario: 生图流节点版本序列

- **WHEN** 生图流节点再次生成
- **THEN** 新版本追加进节点版本序列，历史版本可回看（复用资产版本链）

### Requirement: 画布 CRUD 与权限

画布/节点 CRUD 端点 SHALL 遵循既有剧内权限（读成员可看、写成员可改、非成员 404）。节点级生成触发 SHALL 走既有派发闸（计费闸/冻结剧/在跑去重/指纹复用）与既有预览路径，SHALL NOT 绕过。

#### Scenario: 节点触发生成走闸

- **WHEN** 写成员对生图流节点触发生成而剧已冻结
- **THEN** 拒绝并返回冻结业务码，不派发任务

#### Scenario: 生成结果锚定

- **WHEN** 节点触发的生成完成
- **THEN** 产出资产按节点锚定，节点可展示最新产物 URL
