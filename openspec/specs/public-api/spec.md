# public-api Specification

## Purpose
提供匿名可读的公开数据接口（`/api/public/*`），向前端公开区（作品广场、观看页）输出已发布短剧的列表、详情与平台统计。所有端点只读、只暴露 PUBLISHED 数据、`AllowAny` 且不解析 token，复用统一响应信封与分页，保证未登录访客可浏览且不泄露非公开内容。

## Requirements

### Requirement: 匿名可访问

公开接口 SHALL 允许未认证访问（`AllowAny`），SHALL NOT 解析或要求 Authorization，本地存有过期 token 的访客 SHALL 仍能正常浏览（不返回 401、不触发跳转）。

#### Scenario: 无 token 访问列表

- **WHEN** 匿名客户端请求 `GET /api/public/plays/`
- **THEN** 返回 200 与分页信封，不要求 Authorization

#### Scenario: 过期 token 不报 401

- **WHEN** 请求携带一个已过期的 Authorization
- **THEN** 仍返回 200（公开接口不解析 token），不返回 401

### Requirement: 只暴露已发布内容

所有公开端点 SHALL 只返回 `status=PUBLISHED` 的短剧；详情中的集 SHALL 只返回 `status=COMPLETED` 的分集。非 PUBLISHED 或不存在的短剧详情 SHALL 返回 404。

#### Scenario: 列表只含已发布

- **WHEN** 存在 PUBLISHED 与 DRAFT 两种短剧
- **THEN** `/api/public/plays/` 只返回 PUBLISHED 的短剧

#### Scenario: 未发布详情返回 404

- **WHEN** 匿名访问一个 DRAFT 短剧的 `/api/public/plays/{id}/`
- **THEN** 返回 404，而非 403

#### Scenario: 不存在的详情返回 404

- **WHEN** 匿名访问一个不存在的 `{id}`
- **THEN** 返回 404

### Requirement: 白名单字段

公开序列化器 SHALL 只暴露契约白名单字段（PublicPlay / PublicEpisode / PublicCharacter，见 design.md），SHALL NOT 复用业务序列化器，SHALL NOT 输出 `created_by`、成本、内部状态等非公开字段。

#### Scenario: 列表字段白名单

- **WHEN** 请求 `/api/public/plays/`
- **THEN** 每个元素只含 id/title/genre/synopsis/total_episodes/cover_url/published_at/play_count，不含 created_by 等内部字段

#### Scenario: 详情含集与角色

- **WHEN** 请求一个 PUBLISHED 短剧的详情
- **THEN** 返回 episodes（仅 COMPLETED，按 episode_number 升序）与 characters，字段为白名单子集

### Requirement: 统一信封与分页

公开接口 SHALL 复用全局 `CustomJSONRenderer` 响应信封（成功 `{code:2000,msg,data}`、分页 `{code,msg,page,limit,total,data}`），SHALL 使用 `CustomPagination`（page/limit，默认 20），SHALL NOT 在视图内手工包装信封。

#### Scenario: 列表分页信封

- **WHEN** 请求 `/api/public/plays/?page=1&limit=20`
- **THEN** 响应为 `{code,msg,page,limit,total,data:[...]}` 结构

#### Scenario: 统计信封

- **WHEN** 请求 `/api/public/stats/`
- **THEN** 响应为 `{code:2000,msg,data:{plays,episodes,total_duration_seconds,genres}}`

### Requirement: 列表查询参数

`GET /api/public/plays/` SHALL 支持 `genre`（题材过滤）、`search`（标题/梗概关键词）、`ordering`（`-published_at` 默认 / `-play_count`）、`page`/`limit` 分页。`ordering=-play_count` SHALL 给出确定性排序（播放量无来源时用稳定兜底），SHALL NOT 出现刷新间顺序抖动。

#### Scenario: 题材过滤

- **WHEN** 请求 `?genre=霸总`
- **THEN** 只返回该题材的已发布短剧

#### Scenario: 热播榜排序确定性

- **WHEN** 请求 `?ordering=-play_count` 两次（播放量字段无来源）
- **THEN** 两次返回的顺序一致（确定性兜底）

### Requirement: 平台公开统计

`GET /api/public/stats/` SHALL 返回 `{plays, episodes, total_duration_seconds, genres}`，口径 SHALL 仅统计 PUBLISHED 短剧（episodes 仅统计其 COMPLETED 集）；`genres` SHALL 为 `{genre, count}` 数组，供前端题材筛选。数值 SHALL 为空集合安全（无 PUBLISHED 时返回 0 / 空数组，不报错）。

#### Scenario: 统计口径

- **WHEN** 存在 PUBLISHED 与非 PUBLISHED 短剧
- **THEN** plays / episodes / total_duration_seconds 只累计 PUBLISHED（及其 COMPLETED 集）

#### Scenario: 空数据安全

- **WHEN** 平台无任何 PUBLISHED 短剧
- **THEN** 返回 `{plays:0, episodes:0, total_duration_seconds:0, genres:[]}`，不报错
