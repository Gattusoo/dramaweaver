# Proposal: 短剧编辑体验配套契约

> ❄️ **冻结（2026-12-07）**：MVP 期间不实施；待 `2026-12-07-backend-shortplay-agent-mvp` 结论落地后恢复评估。见 D-032。

> 由前端「取消独立编辑页，详情页内设置抽屉」改造立项。遵循「后端改动落后端 openspec，由后端实现」：本变更只写规划，不改后端业务代码。前端已在 `shortplayweb` 按本约定对接（字段未支持时降级为「仅修改简介」）。

## Why

前端将短剧编辑从独立页面 `/plays/:id/edit` 并入详情页的设置抽屉，按「作品信息 / 生产规则」分组编辑。用户期望：

1. 修改简介后能**显式选择**是否重新生成大纲（而不是保存后无反应或被静默重跑）。
2. 减少总集数时**承诺会移除末尾分集**，而不是前端只加不减、界面与数据不一致。
3. 保存只提交变更字段，不产生副作用（当前 PATCH 简介不会重新生成大纲——这是正确的默认，但缺少显式重生的入口）。

## What Changes

### 1. `PATCH /api/plays/{id}/` 支持 `regenerate_outline`

- 新增可选布尔字段 `regenerate_outline`（默认 `false`）。
- 仅当请求同时修改了 `synopsis` 且 `regenerate_outline=true` 时生效：
  - 保存新简介后，将短剧状态机转换到大纲生成阶段并派发 `generate_outline` 任务（复用现有 `dispatch_outline`）。
  - 已审核的大纲资产按现有版本规则标记为 SUPERSEDED，不物理删除。
- 短剧仍在 DRAFT 时：忽略该字段（启动入口已覆盖）。
- 短剧正在生成中（有在途 OUTLINE 任务）：返回 409，前端提示稍后重试。
- 权限：与现有 update 一致（can_manage_play）。

### 2. `PATCH /api/plays/{id}/` 减少 `total_episodes` 时同步收缩分集

- 当新的 `total_episodes < 现有值`：在同一事务内删除 episode_number 大于新值的分集及其下游场景/镜头/资产（复用现有级联删除）。
- 若有在途任务引用将被删除的分集：返回 409 并列出冲突集数，前端提示先停止相关任务。
- 增加 `total_episodes` 仍由前端 `ensureEpisodes` 补建（保持现状）。

### 3. 不变更的部分

- 标题、类型修改始终为纯元信息更新，不影响任何已生成内容。
- 配方、审核模式、重做粒度、一致性方案修改只影响后续执行，不重置已有资产（前端文案已按此编写）。

## Non-goals

- 不为「重新生成大纲」引入新的端点；复用 PATCH + 显式标志位。
- 不在保存时自动重跑任何下游阶段（剧本/分镜/成片），这些仍走控制台重做。
- 不处理分集内容的局部继承（如保留已审核单集）——后续如需可在 redo 流程细化。

### 4. 模型高级参数 schema（`capabilities.gen_params.advanced`）

前端创作页需要为每个模型展示其特有的高级参数（如运镜、CFG Scale、采样步数、随机种子等）。不同模型支持的参数不同，因此由模型自述 schema 驱动 UI。

**Schema 契约**：`GET /api/ai-models/creation/` 返回的每个模型 `capabilities.gen_params.advanced` 为可选数组：

```json
{
  "gen_params": {
    "create_types": ["文生短剧"],
    "styles": ["写实", "电影感"],
    "aspects": ["9:16", "16:9"],
    "durations": ["1-2 分钟"],
    "count": 1,
    "advanced": [
      {
        "key": "camera",
        "label": "运镜",
        "type": "enum",
        "options": ["无", "推进", "拉远", "摇镜", "环绕"],
        "default": "无"
      },
      {
        "key": "cfg_scale",
        "label": "CFG Scale",
        "type": "range",
        "min": 0,
        "max": 1,
        "step": 0.1,
        "default": 0.5
      }
    ]
  }
}
```

**字段定义**（`GenParamSpec`）：

| 字段 | 类型 | 必填 | 说明 |
|------|------|------|------|
| key | string | 是 | 参数标识符，提交时作为 `gen_params` 的键 |
| label | string | 是 | 展示名称（中文） |
| type | "enum" \| "range" | 是 | 控件类型 |
| options | string[] | enum 时必填 | 可选项列表 |
| min | number | range 时必填 | 最小值 |
| max | number | range 时必填 | 最大值 |
| step | number | range 时可选 | 步长，缺省 1 |
| default | string \| number | 是 | 默认值 |

**提交方式**：高级参数值与高频参数（create_type / style / aspect_ratio / duration / count）平铺合并在 `Play.gen_params` JSON 中。后端不感知 advanced schema 的存在——它只是一个 pass-through JSON 字段。

## Non-goals

- 不为「重新生成大纲」引入新的端点；复用 PATCH + 显式标志位。
- 不在保存时自动重跑任何下游阶段（剧本/分镜/成片），这些仍走控制台重做。
- 不处理分集内容的局部继承（如保留已审核单集）——后续如需可在 redo 流程细化。
- 后端不校验 advanced 参数值（前端按 schema 渲染并约束输入，后端 pass-through 即可）。

## Capabilities

- MODIFIED `data-model/play-structure` 的「Play 创建与配置」：PATCH 增加 `regenerate_outline` 标志与集数收缩语义。
- MODIFIED `data-model/play-structure` 的「Play 创建与配置」：`gen_params` 支持高级参数动态键，模型 schema 驱动。

## Impact

- `apps/creation/serializers/play.py`：`regenerate_outline` 为 write_only 布尔，非模型字段。
- `apps/creation/views/play.py`：`perform_update` 实现大纲重生与分集收缩，含事务与 409 冲突。
- `docs/API.md`：补充两个行为说明与错误码。
- 前端 `PlaySettingsDrawer` 已按本契约传参；后端未上线时 `regenerate_outline` 被忽略（降级为仅修改简介），集数减少场景的 409 由前端 toast 呈现。
