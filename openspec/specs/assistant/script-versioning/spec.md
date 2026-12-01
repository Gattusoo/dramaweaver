# assistant/script-versioning Specification

## Purpose

让剧本创作支持并行试路：剧本按分支保存版本快照，可从任意版本开出新分支、结构化对比差异，并以三方合并把分支成果合回主线（冲突必须显式解决）；角色设定也按版本留痕并标记受影响资产。

## Requirements

### Requirement: 剧本版本快照与分支

系统 SHALL 为剧本维护带分支的版本快照，内容包含正文与场景字段。版本号 SHALL 在同一分支内自增，不同分支独立编号。从已有版本创建分支时 SHALL 继承父版本内容并记录父版本。

#### Scenario: 创建快照

- **WHEN** 用户 POST /api/scripts/{play_id}/versions/ {episode, branch_name}
- **THEN** 返回 201 与新版本，内容为当前剧本正文与场景字段
- **AND** 同一分支再次创建时版本号加一

#### Scenario: 创建分支

- **WHEN** 用户对某版本 POST .../{id}/branch/ {branch_name}
- **THEN** 新版本 branch_name 为新分支名、version 为 1、parent 指向来源版本
- **AND** 内容与来源版本一致

#### Scenario: 只读成员被拒

- **WHEN** 只读成员尝试创建版本或分支
- **THEN** 返回 403

### Requirement: 版本对比

系统 SHALL 提供结构化版本对比：正文行级增删、场景字段级 from/to 变更，并标明两版本是否完全一致。

#### Scenario: 对比两版本

- **WHEN** GET /api/scripts/{play_id}/versions/{id}/diff/?against={other}
- **THEN** 返回 `text_changes` 与 `scene_changes`
- **AND** 内容相同时 `identical=true`

### Requirement: 三方合并与冲突解决

系统 SHALL 支持 base/ours/theirs 三方合并：仅一方改动采用该方，双方改动相同采用该值，双方改动不同视为冲突。存在未解决冲突时 SHALL 拒绝落库并返回 409；调用方指定 `resolutions` 后可落为新版本。分集剧本的 `scenes` SHALL 先按场景存在性合并：双方一致删除的场景 SHALL 从结果移除；一方删除且另一方相对 base 未改动时删除 SHALL 胜出；一方删除而另一方修改同一场景 SHALL 产生 `scenes.{n}` 冲突，支持以 `ours`（删除）/`theirs`（保留）/对象（替换）解决。双方都存在的场景退回字段级三方合并。系统 SHALL NOT 把已删除场景合并为空字段场景。

#### Scenario: 无冲突合并

- **WHEN** 只有 ours 修改了正文
- **THEN** 合并结果采用 ours 的正文
- **AND** 落库成功（201）

#### Scenario: 冲突需显式解决

- **WHEN** ours 与 theirs 都修改了正文且内容不同
- **THEN** 返回 409 并列出冲突路径
- **AND** 提供 resolutions 后合并成功

#### Scenario: 一方删除场景

- **WHEN** ours 删除了场景 2，theirs 未改动场景 2
- **THEN** 合并结果不包含场景 2
- **AND** 无冲突

#### Scenario: 删除对修改冲突

- **WHEN** ours 删除场景 2 而 theirs 修改了场景 2
- **THEN** 返回冲突，路径为 `scenes.2`
- **AND** 指定 `resolutions={"scenes.2": "ours"}` 后场景 2 被删除且合并无冲突

### Requirement: 角色版本与受影响资产

系统 SHALL 记录角色设定快照、变更字段与受影响资产（定妆照、该角色对白镜头的图片）。角色版本号 SHALL 自增，并 SHALL 支持两版本快照差异查询。

#### Scenario: 记录角色版本

- **WHEN** 用户 POST /api/characters/{id}/versions/
- **THEN** 返回 201 与快照
- **AND** 受影响资产包含该角色的定妆照与对白镜头图片
