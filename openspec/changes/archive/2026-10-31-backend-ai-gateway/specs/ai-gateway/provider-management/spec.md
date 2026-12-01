# Spec Delta

## Purpose

定义 AI 供应商、模型和智能体配方的管理 API——CRUD 操作和配方克隆。

## ADDED Requirements

### Requirement: AIProvider CRUD

系统 SHALL 提供 AIProvider 的 CRUD API（/api/ai-providers/），仅 admin 角色可操作。创建时需提供 name、provider_type、base_url、api_key（加密存储）、priority、rate_limit、timeout_seconds、retry_count。

#### Scenario: 创建供应商

- **WHEN** admin POST /api/ai-providers/ 创建 DeepSeek provider
- **THEN** AIProvider 创建成功，api_key 加密存储

### Requirement: AIModel CRUD

系统 SHALL 提供 AIModel 的 CRUD API（/api/ai-models/），仅 admin 角色可操作。创建时关联 AIProvider，提供 model_name、display_name、model_type、capabilities、cost_config。

#### Scenario: 创建模型

- **WHEN** admin 为 DeepSeek provider 创建 AIModel model_name="deepseek-v3"
- **THEN** AIModel 创建成功，关联到 DeepSeek provider

### Requirement: AgentConfig CRUD 与克隆

系统 SHALL 提供 AgentConfig 的 CRUD API（/api/agent-configs/），producer 及以上角色可操作。提供 POST /api/agent-configs/{id}/clone/ 端点克隆配方，创建 is_template=false 的新配方，复制全部配置字段。

#### Scenario: 克隆系统模板

- **WHEN** producer POST /api/agent-configs/{id}/clone/ 克隆一个 is_template=true 的模板
- **THEN** 新 AgentConfig 创建成功，is_template=false，created_by 为当前用户，全部配置字段复制
