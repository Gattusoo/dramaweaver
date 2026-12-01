# Tasks

## 1. 备份与开工前确认

- [x] 1.1 确认没有其他会话在改后端（`shortplay/`、`shortplaygenerating/`），并通知前端会话本变更会改响应格式；在对话中记录确认结果
- [x] 1.2 将后端源码（`shortplay/`、`shortplaygenerating/`、`manage.py`、`docs/`、`openspec/`）打包为 `backup/2026-11-01/src.zip`，复制 `db.sqlite3` 与 `media/` 到同目录；验证 zip 可列出文件且大小非零

## 2. 骨架与配置

- [x] 2.1 新建 `application/`（settings、urls、celery、asgi、wsgi）、`conf/env.example.py`、`dvadmin/{utils,system}`、`apps/{creation,ai_gateway,distribution}` 包结构，`manage.py` 与 celery 入口改为 `application.*`；验证 `manage.py check` 通过（此时仍挂载旧 `shortplay` 应用）
- [x] 2.2 按 design D5 实现配置加载：`SECRET_KEY` / `DEBUG` / `ALLOWED_HOSTS` 及现有各项配置从环境变量 → `conf/env.py` → 默认值读取；生成本机 `conf/env.py` 并加入忽略清单；新增测试覆盖"DEBUG 关闭且无密钥时启动失败"与"环境变量覆盖本地配置"并通过
- [x] 2.3 在 `docs/` 新增部署说明：配置项清单、`DJANGO_SETTINGS_MODULE=application.settings`、`celery -A application worker` 启动方式；验证按文档命令能在本机启动 `runserver` 与 `celery worker`

## 3. 基类与横切能力（dvadmin/utils）

- [x] 3.1 实现 `CoreModel`、`CustomModelViewSet`、`CustomModelSerializer` 薄基类，并把 `media.py`、`storage.py`、`url_safety.py` 移入 `dvadmin/utils`；验证 `manage.py check` 通过且相关测试（media、download safety）通过
- [x] 3.2 实现 request_id 中间件（生成并回写 `X-Request-ID`，日志带上该 ID）；新增测试验证响应头存在且同一请求日志中可见

## 4. 搬迁 system（用户与认证）

- [x] 4.1 将 `CustomUser`、`UserRole`、认证视图、角色类权限（`IsAdminOnly` 等）移入 `dvadmin/system`，`AUTH_USER_MODEL = 'system.CustomUser'`；认证相关测试移入 `dvadmin/system/tests/` 并改写导入与打桩路径；验证这些测试通过
- [x] 4.2 注册接口接入 Django 密码强度校验（`AUTH_PASSWORD_VALIDATORS`）；新增"弱密码 400 且不创建用户"测试并通过；把测试与示例中的弱密码统一改为满足规则的密码

## 5. 搬迁 ai_gateway

- [x] 5.1 将 `AIProvider`、`AIModel`、`CostRecord`（字符串外键指向 creation）及 `ai_gateway/` 现有模块、`gateway_views` 移入 `apps/ai_gateway`；模块顶层不导入 creation；对应测试移入 `apps/ai_gateway/tests/` 并改写路径；验证 `manage.py check` 与这些测试通过

## 6. 搬迁 creation

- [x] 6.1 将短剧树、资产、配方、任务/审核记录、声线、素材库、助手模型移入 `apps/creation/models/`，`views.py` / `serializers.py` 按资源拆为包，短剧三层权限移入 `apps/creation/permissions.py`；`tasks.py`、`pipeline/`、`assistant/` 原样移入（任务 `name=` 保持 `shortplay.tasks.*` 不变）；验证 `manage.py check` 通过
- [x] 6.2 将 creation 相关测试移入 `apps/creation/tests/`，批量改写导入与 `patch()` 路径；验证这些测试全部通过

## 7. 搬迁 distribution 并删除旧应用

- [x] 7.1 将 `SubtitleTrack`、`DistributionChannel`、`Publication` 与 `distribution/` 模块、分析视图移入 `apps/distribution`，测试移入 `apps/distribution/tests/` 并改写路径；验证这些测试通过
- [x] 7.2 从 `INSTALLED_APPS` 移除并删除 `shortplay/` 与 `shortplaygenerating/`；验证在代码中 grep `shortplay.` 只剩 Celery 任务名字符串，`manage.py check` 通过

## 8. 统一响应格式

- [x] 8.1 按 design D3 实现渲染器与异常处理器（成功包装、错误码映射、字段错误进 `data.errors`、500 只返回通用提示与 request_id、支持 `business_code`），注册为 DRF 默认；新增测试覆盖 spec `platform/api-conventions` 中"统一响应结构""业务错误码""服务端异常不外泄"的全部场景并通过
- [x] 8.2 按 design D4 实现分页器（`page` / `limit`、默认 20、上限 200、越界返回空列表）；新增测试覆盖分页三个场景；把现有断言 `count` 改为 `total`；验证相关测试通过
- [x] 8.3 验证字幕导出与助手 SSE 事件流不被包装（新增或复用测试，检查原始响应体）
- [x] 8.4 在 `docs/API.md` 新增"响应格式与错误码"章节：结构说明、错误码表、分页参数、新旧对照与前端迁移要点；把文档中所有示例响应改为新格式；验证文档中的错误码表与实现中的映射表一致

## 9. 迁移重置与初始化

- [x] 9.1 删除 `shortplay/migrations` 残留与根目录 `default_*.sqlite3`，按 system → ai_gateway → creation → distribution 生成各自 `0001_initial`；删除旧 `db.sqlite3` 后 `migrate` 成功
- [x] 9.2 实现 `init` 管理命令与 `fixtures/init_*.json`（超级管理员 + 系统配方模板，按唯一键更新，已存在用户不改密码，密码来自参数或配置）；新增测试覆盖 spec `platform/configuration`"初始化基础数据"的两个场景并通过；在部署说明中补充初始化步骤

## 10. 集成验证

- [x] 10.1 运行全量测试套件，全部通过（记录测试数与耗时）
- [x] 10.2 本机 `runserver` 冒烟：注册、登录、创建短剧、列表分页、一个 403、一个 409、字幕导出，逐一检查响应结构符合 `docs/API.md`
- [x] 10.3 运行 `openspec validate restructure-dvadmin-skeleton --strict` 通过，并更新 memory 中的开发进度记录
