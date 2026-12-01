# production/asset-versions Specification

## Purpose
定义资产生成侧优化：低分辨率预览生成（预览行四路隔离不进版本链/主图指针/合成取图/下游派发）、同位置版本对比（field_diffs 排除 status 恒噪声字段 + 费用差额）、智能批量生成（逐镜头逐类型走既有守卫链，三桶结果分列明示跳过原因）。

## Requirements

### Requirement: 资产版本对比

系统 SHALL 提供同目标位置两个资产版本的结构化对比：对比双方 SHALL 属同一短剧且目标位置六元组（短剧、分集、场景、镜头、角色、类型）一致，不一致 SHALL 拒绝。对比输出 SHALL 标明两版本号、是否完全一致、字段级差异（含费用差额与创建时间）；元数据 SHALL 按摘要级比较不展开深层结构。不带对比目标时系统 SHALL 返回该位置全部版本的清单（版本号、状态、费用、创建时间、可下载性）供先列后选。对比 SHALL 要求剧内读权限，历史版本（已废弃）SHALL 可参与对比与出现在版本清单中。

#### Scenario: 字段级对比

- **WHEN** 对同镜头图片 v1 与 v2 请求对比，两者 prompt 与费用不同
- **THEN** 返回两版本号、prompt 与 cost 的字段差异与费用差额，identical=false

#### Scenario: 完全一致

- **WHEN** 对比两个内容完全一致的版本
- **THEN** 返回 identical=true 且无字段差异

#### Scenario: 跨位置拒绝

- **WHEN** 对比两个目标位置不一致的资产
- **THEN** 返回 400

#### Scenario: 版本清单

- **WHEN** 请求版本对比但不带对比目标
- **THEN** 返回该位置全部版本（含已废弃历史版本）的清单

#### Scenario: 只读成员可对比

- **WHEN** 只读成员请求版本对比
- **THEN** 返回对比结果（读权限即可）
