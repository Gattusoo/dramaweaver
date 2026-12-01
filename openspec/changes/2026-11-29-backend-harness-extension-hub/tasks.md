# Tasks

## 1. 扩展协议

- [ ] 1.1 新增 `extensions.py`：`Extension` Protocol、`ExtensionManifest`、`Hook`
- [ ] 1.2 `manifest_hash` 与命名空间规则
- [ ] 1.3 `ExtensionRegistry`：加载/启用/禁用/健康检查
- [ ] 1.4 工具 → `ToolManifest` 映射，失败 fail-closed
- [ ] 1.5 单测：未知扩展工具不可见

## 2. MCP

- [ ] 2.1 `mcp.py`：stdio 传输（命令白名单、`python -I`）
- [ ] 2.2 HTTP 传输（域名 allowlist、超时）
- [ ] 2.3 环境变量清空 + allowlist 透传
- [ ] 2.4 工具 schema 校验、输出大小上限、非 JSON 拒绝
- [ ] 2.5 工具命名 `mcp:<server>:<tool>` 与清单登记
- [ ] 2.6 服务器不可用降级 + 健康事件
- [ ] 2.7 假 MCP 服务器单测：正常/超时/恶意输出/未授权

## 3. SkillPackage

- [ ] 3.1 `skill_package.py`：`SKILL.md` + `manifest.json` 解析
- [ ] 3.2 `content_hash` 与 `frozen_at`
- [ ] 3.3 `load_skill` 读冻结快照
- [ ] 3.4 `allowed-tools` 与 profile 取交集
- [ ] 3.5 拒绝可执行代码/越权字段
- [ ] 3.6 单测：运行中改文件不生效；提权被拒

## 4. Hooks

- [ ] 4.1 `PreToolUse / PostToolUse / PreCompact / PostRun` 注册
- [ ] 4.2 200ms 超时 + 异常隔离
- [ ] 4.3 钩子只观测，返回值不能改决策
- [ ] 4.4 钩子记录进 journal
- [ ] 4.5 单测：异常/超时不影响主循环

## 5. 配置与预算

- [ ] 5.1 `HARNESS_EXTENSIONS` 配置解析（JSON/文件）
- [ ] 5.2 每扩展独立预算与自动禁用
- [ ] 5.3 manifest 变更需显式 reload
- [ ] 5.4 回滚到上一版本

## 6. 接线

- [ ] 6.1 `registry.py` 接入 `ExtensionRegistry`
- [ ] 6.2 `runner.py` 工具调用前走策略、前后走钩子
- [ ] 6.3 trace span 增加扩展字段
- [ ] 6.4 扩展工具结果统一错误格式

## 7. 测试

- [ ] 7.1 MCP 工具不能绕过策略
- [ ] 7.2 技能不能扩大工具面/预算
- [ ] 7.3 扩展禁用/回滚
- [ ] 7.4 审计字段完整
- [ ] 7.5 回归：assistant/registry/skills 全绿

## 8. 文档

- [ ] 8.1 扩展开发指南与配置示例
- [ ] 8.2 安全边界说明（子进程/MCP/env/输出）
- [ ] 8.3 `openspec/specs/assistant/extension-hub/spec.md`
