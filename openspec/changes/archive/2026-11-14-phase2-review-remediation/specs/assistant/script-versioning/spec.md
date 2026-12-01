# Spec Delta

## MODIFIED Requirements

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
