# Design

## Overview

新增公开只读接口层，挂 `/api/public/` 前缀。字段契约**以前端既有代码为准**（`src/types/public.ts` + `src/api/public.ts` 已定型，前端 mock `src/mock/public.ts` 按同一契约出数），后端照此实现即可，前端零改动对接。

零新增依赖、零迁移——只读查询现有 `Play` / `Episode` / `Character` 模型，走现有 `CustomJSONRenderer` 信封与 `CustomPagination` 分页。

## 端点契约

### 1. `GET /api/public/plays/` — 已发布短剧列表

查询参数：

| 参数 | 类型 | 说明 |
|---|---|---|
| `genre` | string? | 按题材过滤，空/缺省 = 全部 |
| `search` | string? | 关键词（标题/梗概），缺省不过滤 |
| `ordering` | `-published_at` \| `-play_count` | 默认 `-published_at`；`-play_count` 用于热播榜 |
| `page` / `limit` | number | `CustomPagination`，默认 PAGE_SIZE=20 |

响应 `data`（分页信封，`data` 为数组）：

```jsonc
// PublicPlay
{
  "id": 1,
  "title": "示例短剧",
  "genre": "霸总",
  "synopsis": "……",
  "total_episodes": 10,
  "cover_url": "…",          // 前端可空，空则显示题材首字兜底
  "published_at": "2026-11-01T00:00:00Z",  // 可 null
  "play_count": 0            // 后端暂无播放量来源时返回 0，前端为 0 不显示
}
```

排序：`-play_count` 依赖播放量字段。若暂无真实播放量统计，可先按 `id` 倒序或占位，但热播榜排序要有**确定性**，避免每次刷新顺序抖动。

### 2. `GET /api/public/plays/{id}/` — 短剧公开详情

响应 `data`（`PublicPlayDetail` = `PublicPlay` + 下列）：

```jsonc
{
  // …继承 PublicPlay 全部字段…
  "episodes": [              // 仅已完成的集（status=COMPLETED），按 episode_number 升序
    {
      "id": 11,
      "episode_number": 1,
      "title": "第一集",
      "duration_seconds": 95,
      "video_url": "…",      // 成片地址，前端用于播放
      "cover_url": "…"
    }
  ],
  "characters": [            // 角色，用于观看页介绍
    {
      "id": 5,
      "name": "女主",
      "role": "PROTAGONIST", // CharacterRole 枚举
      "description": "…"
    }
  ]
}
```

访问不存在、或**未发布**（非 PUBLISHED）的 `id` 返回 **404**（而非 403），避免向匿名访客暴露"内容存在但你看不到"。

### 3. `GET /api/public/stats/` — 平台公开统计

响应 `data`：

```jsonc
{
  "plays": 12,                          // 已发布短剧总数
  "episodes": 120,                      // 已发布短剧的已完成集总数
  "total_duration_seconds": 10800,      // 已发布成片累计时长（秒）
  "genres": [                           // 题材分布，供筛选 chips
    { "genre": "霸总", "count": 4 },
    { "genre": "穿越", "count": 3 }
  ]
}
```

## 实现要点

- **权限**：视图 `permission_classes = [AllowAny]`，`authentication_classes = []`（不解析 token，本地过期 token 也不报 401）。
- **数据范围**：所有查询强制 `filter(status='PUBLISHED')`；集只取 `status='COMPLETED'`。
- **序列化器**：单独建 `PublicPlaySerializer` / `PublicEpisodeSerializer` / `PublicCharacterSerializer` / `PublicStatsSerializer`，只暴露上文白名单字段，**不复用**业务序列化器（避免误带 `created_by`、成本、内部状态等）。
- **信封**：走全局 `CustomJSONRenderer`，**不要**在视图里手工包 `{code,msg,data}`（renderer 会包）。分页用 `CustomPagination`。
- **路由**：`application/urls.py` 挂 `path("public/", include(...))`，子路由 `plays/`、`plays/<id>/`、`stats/`。不注册进需鉴权的 router。
- **播放量**：`play_count` 若暂无来源，返回 0（前端隐藏）；后续接入真实计数无需改前端。

## 降级与边界

- 接口不存在 / 5xx 时前端各区块独立降级为空态 + 重试，不白屏。
- `stats` 的 `genres` 为空时前端不显示题材筛选 chips。
- 单部剧无已完成集时 `episodes` 返回 `[]`，前端显示"暂无可播放集"。

## 验收

1. 匿名（无 token）请求 `/api/public/plays/` 返回 200 + 分页信封，只含 PUBLISHED。
2. 匿名访问非 PUBLISHED 剧详情返回 404。
3. 匿名请求 `/api/public/stats/` 返回 200，数值仅统计 PUBLISHED。
4. 前端切 `VITE_USE_MOCK=false` + 起后端，`/explore`、`/watch/:id` 渲染真实数据，前端零改动。
