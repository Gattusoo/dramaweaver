# Design

## 媒体跨剧引用防护

问题根源：短剧私有产物保存时文件名不带剧标识，读取层 `_media_path` 只做边界检查，无法区分文件属于哪部短剧，导致跨剧引用（含跨剧 redo 连带失效）。

方案：**保存命名带剧前缀 + 读取按剧归属强校验**。

### 保存层

所有短剧私有生成产物的文件名/tag 加 `play{pk}_` 前缀：

| 产物 | 旧命名 | 新命名 |
| --- | --- | --- |
| 角色参考图 | `char_{pk}.png` | `play{pk}_char_{pk}.png` |
| 镜头图 | `shot_{pk}.png` | `play{pk}_shot_{pk}.png` |
| 镜头配音 | `shot_{pk}.mp3` | `play{pk}_shot_{pk}.mp3` |
| 成片/衍生品 tag | `ep{n}_v{pk}` | `play{pk}_ep{n}_v{pk}`（HLS 分片目录随 tag） |

### 读取层

`_media_path(url, play_pk=None)`：

1. 原有边界检查（MEDIA_URL 前缀 + MEDIA_ROOT 包含）保持不变
2. 新增：`re.search(r"play(\d+)", url)` 命中且 `play_pk` 给定且不匹配 → `ValueError("媒体文件不属于当前短剧")`
3. 无前缀 URL（历史数据 / 共享素材库）或 `play_pk=None` → 跳过剧归属校验，向后兼容

`_download(url, path, play_pk=None)` 透传给本地分支的 `_media_path`。

### 调用点分类

- **剧内私有产物（传 play_pk）**：镜头图 `image_asset.play_id`、镜头配音 `play.pk`、成片母版/转码/衍生品 `video.play_id`、图生视频返回 URL `shot.scene.episode.play_id`
- **共享/全局资源（不传 play_pk，无剧前缀不校验）**：BGM、水印、LUT、片头片尾、音效（素材库 / style 配置）

### 兼容性

已存在的无前缀历史数据不受影响（跳过校验）；新保存产物全部带前缀，归属校验随文件生成自动生效。
