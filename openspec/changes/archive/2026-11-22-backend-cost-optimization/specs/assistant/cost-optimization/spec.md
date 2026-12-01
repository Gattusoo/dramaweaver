# assistant/cost-optimization Specification Delta

## ADDED Requirements

### Requirement: 批量提案生成

系统 SHALL 支持将多个镜头描述合并为单次生成请求的批量提案路径，批量结果 SHALL 拆分为逐镜头提案并带批量元数据。该能力 SHALL 受独立开关控制，关闭时批量参数按普通单条处理。

#### Scenario: 批量合并

- **WHEN** 用户开启批量参数提交多条镜头描述
- **THEN** 生成请求合并进行，各镜头仍得到独立提案

#### Scenario: 开关关闭

- **WHEN** 批量开关关闭时提交批量参数
- **THEN** 按普通单条路径处理

### Requirement: 成本优化报告

系统 SHALL 提供月度成本优化报告接口：缓存命中统计、模型档位分布与批量节省估算。报告数据 SHALL 全部来自既有记录表。

#### Scenario: 月度报告

- **WHEN** 平台管理员查询某月成本优化报告
- **THEN** 返回该月缓存命中率、模型分布与批量节省估算

#### Scenario: 无数据月份

- **WHEN** 查询月份无任何调用
- **THEN** 返回零计数报告而非错误

### Requirement: 成本对比实验

系统 SHALL 支持成本对比实验：对两组配置的调用费用均值进行对比并给出结论。实验实体复用既有策略实验机制。

#### Scenario: 对比结论

- **WHEN** 两组均有多条费用记录时生成对比报告
- **THEN** 报告给出两组的均值与差值结论

#### Scenario: 样本不足

- **WHEN** 任一组无费用记录
- **THEN** 报告明示样本不足不给出结论
