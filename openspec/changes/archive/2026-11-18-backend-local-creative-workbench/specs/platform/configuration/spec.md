# Spec Delta

## ADDED Requirements

### Requirement: 本地与共享部署配置

系统 SHALL 提供 `DEPLOYMENT_MODE=local|shared`，缺省为 shared 以保持既有部署兼容。local 模式 SHALL 使用 SQLite、受控本地数据目录和持久化本地执行器；shared 模式 SHALL 保持现有数据库、Celery/Redis、认证与对象存储配置。配置模板 SHALL 同时给出两种模式的完整示例，健康检查 SHALL 拒绝不安全或不完整的组合。

#### Scenario: 默认启动保持共享部署

- **WHEN** 既有部署未设置 DEPLOYMENT_MODE
- **THEN** 系统按 shared 模式运行，不切换本地队列、不放宽鉴权

#### Scenario: 本地最小配置

- **WHEN** 用户显式选择 local，设置持久化密钥和本地数据目录而未配置 Redis
- **THEN** 系统可启动本地创作与任务 worker，并仅允许回环访问

#### Scenario: 本地模式错误暴露到网络

- **WHEN** local 模式配置非回环监听地址
- **THEN** 启动检查失败并提示使用 shared 模式及适当认证配置
