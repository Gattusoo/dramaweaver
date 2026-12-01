# Proposal

## Why

前端已上线公开区（作品广场 `/explore`、观看页 `/watch/:playId`），走独立客户端 `src/api/public.ts`（baseURL `/api/public`，不带 Authorization、401 不跳转）。2026-11-11 前端砍掉公开营销首页后，**未登录访客的根路径 `/` 直接落到 `/explore`**，公开区成为站点的落地入口。

但后端至今**没有 `/api/public/*` 任何端点**（已在 `application/urls.py`、`apps/*/urls.py` 核实）。真实模式下（前端 `VITE_USE_MOCK=false`）：

- 作品广场 `/explore` 空态或加载失败
- 观看页 `/watch/:playId` 无法取数
- 未登录访客落地即看到空站

前端已做优雅降级（空态文案 + 重试，不白屏），但接口缺失期间公开区等于不可用。前端契约已定型（`src/types/public.ts` + `src/mock/public.ts` 按同一契约出数），后端照此实现即可零改动对接。

## What Changes

新增 3 个匿名只读端点，挂在前缀 `/api/public/` 下：

- `GET /api/public/plays/` — 已发布短剧列表（题材/搜索/排序/分页）
- `GET /api/public/plays/{id}/` — 单部短剧公开详情（已完成集 + 角色）
- `GET /api/public/stats/` — 平台公开统计（部数/集数/总时长/题材分布）

配套：
- 新建公开序列化器（只暴露白名单字段，不复用业务序列化器，避免误带 `created_by`/成本/内部状态）
- 公开视图 `AllowAny` + `authentication_classes=[]`，强制只读 PUBLISHED 数据
- 走现有 `CustomJSONRenderer` 信封与 `CustomPagination` 分页

## Non-goals

- 不做写操作，公开区纯只读。
- 不引入缓存层 / CDN（V1 直查数据库，后续可加）。
- 不改动现有鉴权业务接口与其权限配置。
- 不实现真实播放量统计（`play_count` 暂返回 0，前端为 0 时不显示；排序用确定性兜底）。

## Capabilities

### New Capabilities

- `public/api`: 匿名可读的公开数据接口——已发布短剧列表/详情、平台统计；只读 PUBLISHED、`AllowAny`、复用统一信封与分页

### Modified Capabilities

- 无（不改动现有业务接口语义）

## Impact

- **代码**: 新增公开视图 + 序列化器（建议 `apps/distribution/` 下或独立 `apps/public_api/`，取决于复用 creation 模型查询的便利度）；`application/urls.py` 挂 `public/` 前缀
- **数据**: 无迁移（只读查询现有 Play / Episode / Character）
- **测试**: 新增公开端点用例（匿名可读、只返回 PUBLISHED、非 PUBLISHED 详情 404、信封与分页正确）
- **风险**: 低——纯新增只读端点，不触碰既有写路径与权限；主要风险是误暴露非公开字段，由独立白名单序列化器规避
