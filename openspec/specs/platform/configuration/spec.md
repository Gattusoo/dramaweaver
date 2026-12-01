# platform/configuration Specification

## Purpose
规定后端运行配置的来源与安全默认值（密钥、调试开关、允许的主机），以及新环境初始化基础数据的方式，避免密钥写死在代码里、调试模式误入生产。

## Requirements

### Requirement: 环境配置来源

系统 SHALL 从部署环境读取运行配置：优先读取环境变量，其次读取项目内不纳入版本库的本地配置文件，最后使用开发默认值。仓库 SHALL 提供一份列出全部配置项及说明的配置模板。

当本地配置文件不存在时，系统 SHALL 能直接以仓库内的配置模板启动，SHALL NOT 因模板的模块名或路径与代码引用不一致而启动失败。全新检出（无本地配置文件）SHALL 是可启动状态。

#### Scenario: 环境变量覆盖本地配置

- **WHEN** 本地配置文件设置了数据库地址，同时环境变量也设置了数据库地址
- **THEN** 系统使用环境变量的值

#### Scenario: 新环境按模板配置

- **WHEN** 运维在新机器部署，复制配置模板为本地配置文件并填写
- **THEN** 系统按该文件启动，无需修改代码

#### Scenario: 无本地配置时以模板启动

- **WHEN** 全新检出仓库、不存在本地配置文件
- **THEN** 系统加载仓库内配置模板并正常启动
- **AND** 不出现模块找不到类的启动错误

### Requirement: 密钥与调试开关

系统 SHALL 从配置读取 `SECRET_KEY`、`DEBUG` 与 `ALLOWED_HOSTS`，代码中不得硬编码生产密钥。`DEBUG` 默认关闭。当 `DEBUG` 关闭且未配置 `SECRET_KEY` 时，系统 SHALL 拒绝启动并给出明确提示。

#### Scenario: 生产环境缺少密钥

- **WHEN** 以 `DEBUG=false` 启动且未配置 `SECRET_KEY`
- **THEN** 进程启动失败，错误信息指出缺少 `SECRET_KEY`

#### Scenario: 本地开发

- **WHEN** 开发者在本地配置中设置 `DEBUG=true` 且未配置 `SECRET_KEY`
- **THEN** 系统使用开发用临时密钥启动，并在日志中给出警告

### Requirement: 初始化基础数据

系统 SHALL 提供一个初始化命令，在空数据库上创建超级管理员与系统预置数据（系统配方模板等）。命令 SHALL 可重复执行：已存在的数据按唯一键更新而不重复创建。超级管理员的初始密码 SHALL 来自命令参数或配置，不得写死在代码中。

#### Scenario: 首次初始化

- **WHEN** 在刚迁移完成的空库上执行初始化命令并提供管理员用户名与密码
- **THEN** 创建超级管理员与系统配方模板

#### Scenario: 重复执行

- **WHEN** 再次执行初始化命令
- **THEN** 不产生重复的管理员或模板记录，已有用户的密码不被覆盖

### Requirement: 功能开关真实约束其能力

系统 SHALL 保证每个声明的功能开关与其声称控制的能力一一对应：该能力被触发时 SHALL 检查其自身开关，SHALL NOT 由其它能力的开关代为控制。系统 SHALL NOT 读取未在配置层定义的开关或阈值（否则该能力无法通过部署配置启用或调参）。声明用于约束成本的阈值 SHALL 实际参与判定。开关关闭时，其控制的能力 SHALL 不产生副作用（包括额外的模型调用、写入或费用）。

#### Scenario: 关闭反思开关不产生反思调用

- **WHEN** 规划开关开启、反思开关关闭，某工具连续失败达到反思阈值
- **THEN** 系统不发起反思的模型调用，不写入反思条目

#### Scenario: 未定义的开关可被部署启用

- **WHEN** 某能力受一个开关控制，而该开关未在配置层声明
- **THEN** 运维无法通过环境变量启用它，属于缺陷
- **AND** 修复后该开关在配置层可被读取并生效

#### Scenario: 成本阈值实际生效

- **WHEN** 某能力声明了候选数量上限或复杂度阈值
- **THEN** 实际执行时使用该配置值而非代码字面量

#### Scenario: 竞争模式受开关约束

- **WHEN** 多 Agent 竞争开关关闭，客户端在请求体中要求竞争模式
- **THEN** 系统拒绝该请求或降级为非竞争模式
- **AND** 不执行竞争模式的多次模型调用

### Requirement: 计费与限额配置

系统 SHALL 提供计费与限额配置项族：`REGISTER_GRANT_POINTS`（注册一次性赠金，整数分，默认 1000，0 即关闭）、`SERVICE_FEE_PER_CALL`（自带渠道按次服务费，整数分，默认 0）、`OWNER_ALERT_THRESHOLD_POINTS`（属主大额告警阈值，整数分）、并发限额默认值（渲染 / AI 生成）与每日渲染时长默认值、`ENABLE_BILLING_HOLD`（预扣闸应急旁路，默认开启）、`ENABLE_CROSS_ROUTE_FALLBACK`（平台→我的渠道方向回退，默认关闭）。全部配置项 SHALL 在配置模板（env.example）中列出并附说明，数值调整 SHALL NOT 需要改代码。

#### Scenario: 模板齐全可启动

- **WHEN** 全新检出仓库并以模板配置启动
- **THEN** 计费与限额配置全部有默认值，系统启动无缺失配置错误

#### Scenario: 关闭注册赠金

- **WHEN** `REGISTER_GRANT_POINTS=0`
- **THEN** 新用户注册不产生赠金流水，其余计费行为不变

#### Scenario: 调整服务费无需改码

- **WHEN** 运维把 `SERVICE_FEE_PER_CALL` 从 0 调为 5
- **THEN** 后续自带渠道调用按 5 分落账，无需代码变更或重启以外的部署动作

#### Scenario: 预扣闸应急旁路

- **WHEN** `ENABLE_BILLING_HOLD=false` 时任务派发
- **THEN** 跳过预扣直接派发（限额闸仍生效），产生的 settle 流水 balance_after 链保持可重放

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
