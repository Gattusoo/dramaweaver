# Proposal

## Why

后端所有业务都塞在一个 `shortplay` 应用里（`models.py` 980 行、`tasks.py` 1800 行、`views.py` 600 行），项目包名、密钥和调试开关写死在 `settings.py` 里，接口返回 DRF 原生格式，前端只能靠中文 `detail` 判断错误类型。2026-11-01 定下的权限架构（见 memory `permission-architecture-decisions`）要新增平台人员后台权限、剧内成员、双轨 AI 网关、积分计费、发布账号等多个领域；在现在的单应用结构上叠加，会继续放大耦合。

本变更是改造的第 0 期：按 dvadmin3 的骨架重排目录、引入基类和统一响应格式、重置迁移。**业务行为不变**，后续各期在新骨架上实现新功能。

## What Changes

- **目录重排**：项目包 `shortplaygenerating/` 改名为 `application/`；新增 `conf/env.example.py`（运行时读 `conf/env.py` 或环境变量）；新增 `dvadmin/utils`（基类与横切能力）、`dvadmin/system`（用户与认证）；业务拆为 `apps/creation`、`apps/ai_gateway`、`apps/distribution` 三个应用，删除 `shortplay` 应用。`apps/billing` 在第 3 期需要时再建。
- **基类**：`CoreModel`（抽象，统一 `created_at` / `updated_at`）、`CustomModelViewSet`、`CustomModelSerializer`、统一分页、统一异常处理。
- **BREAKING 统一响应格式**：所有 DRF 接口的响应体改为 `{code, msg, data}`；分页列表改为 `{code, msg, page, limit, total, data}`，分页参数改为 `page` / `limit`。HTTP 状态码保持真实值。业务错误码固定，字段校验错误放在 `data.errors`。500 只返回通用提示和请求 ID。文件下载与 SSE 事件流不包装。
- **配置安全**：`SECRET_KEY`、`DEBUG`、`ALLOWED_HOSTS` 改为从环境配置读取，生产配置下缺少 `SECRET_KEY` 时启动失败；注册接口接入 Django 密码强度校验。
- **BREAKING 迁移重置**：备份 `db.sqlite3` 与 `media/` 后删除旧迁移 0001～0009，各新应用重新生成 `0001_initial`。库中只有测试数据（用户已确认）。新增 `init` 管理命令，灌入超级管理员与系统配方模板等初始数据。
- **不变**：URL 路径、Celery 任务名、权限规则、所有业务逻辑与数据字段。

## Non-goals

- 平台人员后台权限、剧内成员、冻结与审计（第 1 期）
- 供应商目录与用户凭证、Key 加密、双轨路由（第 2 期）
- 积分、限额、队列拆分（第 3 期）
- 渠道账号绑定、共享资源分层（第 4 期）
- 模型字段改名（如 dvadmin3 的 `create_datetime`），以免前端在格式变更之外再改一遍字段

## Capabilities

### New Capabilities

- `platform/api-conventions`：统一响应格式、分页、业务错误码、异常处理与错误信息不外泄
- `platform/configuration`：环境配置加载、密钥与调试开关、初始化命令

### Modified Capabilities

- `auth/jwt-authentication`：注册接口校验密码强度（认证接口的响应结构由 `platform/api-conventions` 统一规定）

## Impact

- **代码**：整个后端。`shortplay/` 下约 40 个模块迁到 `dvadmin/` 与 `apps/` 下；`manage.py`、`celery`、`wsgi`/`asgi` 的入口改为 `application.*`。
- **测试**：现有约 300 项测试随模块迁移更新 import 与 `patch()` 路径；新增响应格式与配置的测试。测试断言的是 `response.data`（渲染前数据），格式包装在渲染层完成，断言基本不变。
- **数据库**：迁移重置，现有开发库作废（已备份）。
- **前端**：**BREAKING**，所有接口的返回结构和分页参数都会变。需要按 `docs/API.md` 新增的"响应格式与错误码"章节一次性适配。前端由另一个会话负责，需要同步。
- **运维**：启动方式改为 `DJANGO_SETTINGS_MODULE=application.settings`，Celery 改为 `celery -A application worker`；部署需提供 `conf/env.py` 或对应环境变量。
- **依赖**：无新增。
