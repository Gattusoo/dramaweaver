# Tasks

## 1. 公开序列化器

- [x] 1.1 新建 `apps/public_api/serializers.py`：`PublicPlaySerializer` / `PublicEpisodeSerializer` / `PublicCharacterSerializer` / `PublicStatsSerializer` + `PublicPlayDetailSerializer`
- [x] 1.2 字段严格按 design.md 白名单：PublicPlay(id/title/genre/synopsis/total_episodes/cover_url/published_at/play_count)、PublicEpisode(id/episode_number/title/duration_seconds/video_url/cover_url)、PublicCharacter(id/name/role/description)
- [x] 1.3 确认不误带内部字段（`created_by`、成本、内部 status、ai_model 等）

## 2. 公开视图

- [x] 2.1 列表视图 `PublicPlayListView`：`AllowAny` + `authentication_classes=[]`，强制 `filter(status='PUBLISHED')`，支持 `genre`/`search`/`ordering`/分页
- [x] 2.2 详情视图 `PublicPlayDetailView`：返回已完成集（status=COMPLETED，按 episode_number 升序）+ 角色；非 PUBLISHED 或不存在返回 **404**
- [x] 2.3 统计视图 `PublicStatsView`：部数/集数/总时长/题材分布，口径仅统计 PUBLISHED
- [x] 2.4 `ordering=-play_count` 给确定性排序（play_count 无来源时用 `-id` 稳定兜底，避免刷新顺序抖动）

## 3. 路由

- [x] 3.1 `apps/public_api/urls.py` 定义 `plays/`、`plays/<id>/`、`stats/`；`application/urls.py` 挂 `path("public/", include(...))` 于 `api/` 下
- [x] 3.2 确认未注册进需鉴权的 router，且不带全局鉴权依赖

## 4. 信封与分页

- [x] 4.1 视图走全局 `CustomJSONRenderer`，不在视图内手工包 `{code,msg,data}`
- [x] 4.2 列表用 `CustomPagination`（page/limit，默认 20）

## 5. 测试

- [x] 5.1 匿名请求 `/api/public/plays/` → 200 分页信封，仅含 PUBLISHED
- [x] 5.2 匿名访问非 PUBLISHED / 不存在的详情 → 404（非 403）
- [x] 5.3 匿名请求 `/api/public/stats/` → 200，口径仅 PUBLISHED
- [x] 5.4 genre / search / ordering 参数生效
- [x] 5.5 序列化器不泄露白名单外字段（断言 response keys）

## 依赖关系

- 无前置变更依赖
- 无后端迁移（只读查询现有 Play / Episode / Character）
- 前端契约来源：shortplayweb `src/api/public.ts` + `src/types/public.ts`（已定型，后端照此实现前端零改动）
