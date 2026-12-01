# Spec Delta

## MODIFIED Requirements

### Requirement: AIProvider 供应商实体

系统 SHALL 支持 AIProvider 实体作为**供应商目录**，记录 name（供应商名称）、provider_type（LLM / TTS / IMAGE / VIDEO）、adapter_type（适配器实现标识）、base_url（API 地址）、api_key_encrypted（**平台 Key**，可选——仅平台供应商携带）、visibility（platform / custom）、is_active（是否启用）、priority（降级优先级，数字越小越优先）、rate_limit（JSON：max_rpm / max_concurrent）、timeout_seconds（超时阈值）、retry_count（重试次数）。同一 provider_type 下允许多个 provider 存在，通过 priority 排序形成全局降级链。

平台供应商（visibility=platform）SHALL 仅由平台管理员配置，可携带平台 Key，可经白名单指向内网。自定义供应商（visibility=custom）SHALL 由已认证用户创建，SHALL NOT 携带平台 Key，SHALL 仅接受公网 HTTPS（见 `ai-gateway/provider-management`）。用户自带 Key SHALL 存储于用户凭证表（见 `ai-gateway/credentials`），SHALL NOT 存入本目录。

#### Scenario: 创建 LLM 供应商

- **WHEN** 管理员创建 AIProvider name="DeepSeek"、provider_type=LLM、base_url="https://api.deepseek.com"、priority=1、visibility=platform
- **THEN** AIProvider 记录创建成功，is_active 初始为 true，api_key_encrypted 加密存储平台 Key

#### Scenario: 同类型多供应商降级排序

- **WHEN** 系统存在 3 个 provider_type=LLM 的 AIProvider，priority 分别为 1（DeepSeek）、2（OpenAI）、3（Qwen）
- **THEN** 全局降级链顺序为 DeepSeek → OpenAI → Qwen

#### Scenario: 用户创建自定义供应商

- **WHEN** 普通用户创建 visibility=custom、adapter_type=openai_compatible、base_url 为公网 HTTPS 的供应商
- **THEN** 目录行创建成功，不携带平台 Key，仅创建者本人与平台管理员可见其配置

#### Scenario: 内网服务仅平台管理员可配

- **WHEN** 普通用户尝试创建 base_url 指向内网地址的自定义供应商
- **THEN** 返回 400；内网服务（Ollama 等）只能由平台管理员经 visibility=platform 与白名单配置
