# assistant/realtime-events Specification Delta

## ADDED Requirements

### Requirement: 降级判据查询

系统 SHALL 提供实时通道降级判据端点：返回通道启用状态与推荐连接模式。客户端 SHALL 据此选择连接策略（启用时先尝试长连接、失败回退长轮询）。该端点 SHALL 对所有认证用户可用且不受实时通道开关限制。

#### Scenario: 通道启用

- **WHEN** 实时通道开关开启时查询降级判据
- **THEN** 返回启用状态与长连接模式

#### Scenario: 通道关闭

- **WHEN** 实时通道开关关闭时查询降级判据
- **THEN** 返回关闭状态与长轮询模式
