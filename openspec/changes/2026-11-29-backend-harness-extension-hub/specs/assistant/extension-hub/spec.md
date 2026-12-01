## ADDED Requirements

### Requirement: 扩展协议与注册表

系统 SHALL 提供统一 `Extension` 协议与 `ExtensionManifest`，声明 `name / version / kind / permissions / tool_allowlist / budget / trust / manifest_hash`。扩展工具 SHALL 使用命名空间（`mcp:<server>:<tool>`、`skill:<package>:<tool>`）并映射到 `ToolManifest`；映射失败 SHALL 不可见。所有扩展工具调用 SHALL 经过 `PolicyEngine`，SHALL NOT 绕过策略。扩展 SHALL 支持启用、禁用与按 `version + manifest_hash` 回滚。

#### Scenario: 扩展工具映射失败

- **WHEN** 扩展暴露的工具无法映射到工具清单
- **THEN** 该工具不出现在模型工具面

#### Scenario: 扩展不能绕过策略

- **WHEN** 扩展工具被策略判定为 `deny`
- **THEN** 执行器不调用该工具

#### Scenario: 禁用与回滚

- **WHEN** 管理员禁用扩展或回滚到上一版本
- **THEN** 新轮次使用禁用/回滚后的工具面

### Requirement: MCP 与技能包边界

MCP 客户端 SHALL 支持 stdio 与 HTTP 传输，并强制命令/域名 allowlist、环境变量清空后按 allowlist 透传、超时、输出大小上限与 JSON 校验。MCP 服务器不可用 SHALL 降级为工具不可见，SHALL NOT 拖垮主循环。技能包 SHALL 由 `SKILL.md + manifest.json` 组成，加载时冻结 `content_hash` 与 `frozen_at`；技能的 `allowed-tools` 与当前 profile 取交集，SHALL NOT 扩大工具面或预算，SHALL NOT 包含可执行代码。

#### Scenario: MCP 服务器不可用

- **WHEN** MCP 服务器健康检查失败
- **THEN** 其工具不可见，主循环继续

#### Scenario: 环境变量隔离

- **WHEN** 启动 stdio MCP 子进程
- **THEN** 只透传 allowlist 中的环境变量

#### Scenario: 技能不能提权

- **WHEN** 技能声明超出当前 profile 的工具
- **THEN** 只保留交集，越权声明无效

#### Scenario: 运行中改技能文件

- **WHEN** 技能文件在运行中被修改
- **THEN** 当前 run 仍使用冻结快照

### Requirement: 生命周期钩子

系统 SHALL 提供 `PreToolUse / PostToolUse / PreCompact / PostRun` 钩子。钩子 SHALL 只观测与记录，SHALL NOT 改变 `allow / ask / deny` 决策；授权唯一入口 SHALL 是 `PolicyEngine`。钩子 SHALL 有 200ms 超时与异常隔离，失败 SHALL 只记日志，SHALL NOT 影响主循环。

#### Scenario: 钩子异常隔离

- **WHEN** 某个钩子抛异常或超时
- **THEN** 工具调用与轮次继续，记录错误日志

#### Scenario: 钩子不能授权

- **WHEN** 钩子尝试放行一个被策略拒绝的工具
- **THEN** 工具仍被拒绝
