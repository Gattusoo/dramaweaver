# Proposal: 工具市场与生态扩展（Phase 3.1 市场侧收尾）

## Why

`2026-11-20-backend-tool-registry-sandbox` 已交付 ToolRegistry/动态加载/自定义工具/沙箱/chain_tools（3.1.1/3.1.2/3.1.5/3.1.6/3.1.8），但市场侧 7 项全部延后：市场列表与安装、完整审核流、评分评论、官方工具预填充、文档自动生成、外部集成。用户已拍板（2026-11-21）：全部 7 项一次实施；安装采用复制式语义；预填充为纯函数类官方工具；外部集成采用父进程代理出口模式（沙箱保持零网络）。

按跨域核查结论（ComfyUI 无沙箱市场=供应链事故反例），市场机制必须建立在既有沙箱底线上；沙箱 L2 资源硬化（Windows Job Object）与 L3 深化另立项，本变更不重复设计。

## What Changes

- **市场列表（3.1.3）**：`GET /api/assistant/tools/marketplace/` —— verified OFFICIAL 工具目录（含评分聚合/安装计数/分类过滤/关键词搜索），开关关闭时返回空目录；**复用 `ENABLE_TOOL_REGISTRY`，不新增开关**。
- **复制式安装（3.1.4）**：`POST /api/assistant/tools/marketplace/{id}/install/` —— 在本地注册表创建一条指向市场源的 CUSTOM 副本（复制 handler/schema/description，`installed_from` FK 指向源条目），可独立启停/更新/卸载；源条目后续变更不影响已安装副本（本地单机无远端市场服务，市场源即本地 verified OFFICIAL 条目）。
- **完整审核流（3.1.7）**：`ToolReviewLog` 模型（target/actor/action SUBMIT|VERIFY|REJECT|REVOKE/note）+ 管理端点：verify 带 note 落审计、**reject/revoke**（驳回未上架条目 / 下架已 verified 条目——revoke 清 is_verified 且 invalidate 缓存）、审核队列列表（待审=非 verified 的全部条目，管理员可见）。拒绝原样返回给作者（`GET /{id}/` 回显最新驳回原因）。
- **评分评论（3.1.10，补 3.1.1 rating）**：`ToolRating` 模型（tool FK/user FK/rating 1-5/comment 200 字/唯一约束 (tool,user)——重复评分 upsert 覆盖）；`POST /api/assistant/tools/{id}/rate/` + 市场列表回显聚合（avg_rating/rating_count）；仅可评已激活可见的工具，作者不能评自己的工具。
- **外部集成（3.1.9，父进程代理出口）**：官方网络工具实现为**内置工具**（非注册表条目，父进程执行）：v1 交付 `web_fetch`（HTTP GET 文本，走 `safe_request` 同型 SSRF 校验 + 域名白名单 `WEB_FETCH_ALLOWED_HOSTS` + 响应大小/超时上限），注册表沙箱保持零网络不变。Web 搜索/GitHub/Notion 专用 API 适配器留企业期（`web_fetch` 是它们的地基）。
- **预填充（3.1.11）**：管理命令 `seed_official_tools`（幂等，参照 `seed_skill_library` 形状）：10 个纯函数官方工具（关键词提取/文本统计/格式转换/正则提取/JSON 校验/文本对比/字符计数/列表去重排序/日期计算/随机抽样——全部走既有沙箱，零新增能力面），默认停用，管理员 verify 后进市场。
- **文档自动生成（3.1.12）**：`GET /api/assistant/tools/{id}/docs/` —— 从 tool_name/description/category/input_schema 生成 Markdown 使用文档（确定性模板渲染，零 LLM 调用），含参数表/类型/必填/示例 args；市场列表附 `has_docs`。docs/API.md 增补市场/安装/评分/审核端点契约。

## 覆盖与延后（Phase 3.1 子项映射）

本变更实施：3.1.3 / 3.1.4 / 3.1.7 / 3.1.9（web_fetch 地基；专用适配器延后）/ 3.1.10 / 3.1.11 / 3.1.12，并补 3.1.1 的 rating 聚合。

延后至企业扩展期：3.1.9 的 Web 搜索/GitHub/Notion 专用适配器（需对应平台凭证与真实生态验证）、沙箱网络出口（L3 父进程代理模式的深化——社区工具联网能力）、跨用户安装市场源同步。主计划 `agent-maturity-upgrade/tasks.md` 的 Phase 3 任务按既有双轨决议以规划表为准，不因此逐项勾选。

## Capabilities

### Modified Capabilities

- `assistant/tool-registry`（+6）：市场列表与复制式安装、审核流与审计、评分评论、文档自动生成、官方网络工具 web_fetch（父进程 SSRF 校验出口）。

## Impact

- **代码**：`apps/creation/assistant/{models.py（ToolReviewLog/ToolRating + ToolRegistry.installed_from）, registry.py（安装服务/评分服务/文档渲染）, views.py（marketplace/install/rate/docs/审核端点）, serializers.py, tools.py（web_fetch 内置工具）}`、迁移（0020：两新模型 + installed_from FK）、`apps/creation/management/commands/seed_official_tools.py`（新）、settings 阈值（`WEB_FETCH_TIMEOUT_S`/`WEB_FETCH_MAX_BYTES`/`WEB_FETCH_ALLOWED_HOSTS`/`MARKETPLACE_RATE_RPM`）、`application/urls.py`（同 ViewSet 扩展动作，无新路由）。
- **API**：市场列表/安装/评分/文档 4 端点 + 审核队列/reject/revoke 2 端点 + verify 扩展 note。
- **依赖**：不新增（httpx 已有；文档渲染零依赖）。
- **安全**：web_fetch 出站三重校验（check_url/check_peer/重定向逐跳）复用 `dvadmin/utils/url_safety` + `apps/ai_gateway/http.py` 同型实现；域名白名单为空时工具禁用（fail-closed）；评分与评论内容长度上限；审核动作全部落审计日志。
- **前端边界**：市场/安装/评分 UI 归 `shortplayweb/openspec`，本仓库仅登记 API 契约（docs/API.md）。
