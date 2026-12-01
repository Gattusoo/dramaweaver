# production/timeline-editing Specification

## Purpose
提供多轨剪辑工程（六轨：视频/叠加/对白/音效/音乐/字幕）：既有 FFmpeg 自动合成产物一键导入为工程初始态，作者时间线手动精修（分割/排序/素材版本切换）后经导出前完整性校验，复用既有 FFmpeg 渲染原语重新导出，产物落既有 Asset 体系——「自动剪辑→手动精修」而非重写渲染器。

## Requirements

### Requirement: 多轨剪辑工程模型

系统 SHALL 提供剪辑工程（Composition）：六轨——视频、叠加、对白、音效、音乐、字幕。轨上片段（Clip）SHALL 含入出点、时长、素材引用（引用既有 Asset 任意版本，版本切换 SHALL 复用资产版本链）。片段分割 SHALL 产生父引用链（分割片段可追溯父片段）。字幕轨片段 SHALL 引用既有 SRT 生成产物或手工字幕文本。

#### Scenario: 素材版本切换

- **WHEN** 剪辑片段引用的图片资产切换到历史版本
- **THEN** 片段引用更新为新版本，父引用链保留

#### Scenario: 分割追溯

- **WHEN** 分割某视频片段为两段
- **THEN** 两段均记录父片段引用，追溯链完整

### Requirement: 自动合成导入与手动精修

既有 FFmpeg 自动合成产物 SHALL 可一键导入为剪辑工程初始态（自动上轨），作者在时间线上手动精修后重新渲染导出。渲染导出 SHALL 复用既有 FFmpeg 渲染管线（扩展轨参数），SHALL NOT 重写渲染器；导出产物 SHALL 落既有 Asset/Rendition 体系。

#### Scenario: 自动剪辑导入

- **WHEN** 对某集自动合成结果请求导入剪辑工程
- **THEN** 按六轨生成初始工程，视频/对白/字幕按合成产物上轨

#### Scenario: 手动精修重导出

- **WHEN** 作者调整轨上片段后请求导出成片
- **THEN** FFmpeg 按剪辑工程渲染导出 MP4，产物落资产体系可下载

### Requirement: 剪辑工程校验

导出前系统 SHALL 校验工程完整性：空轨片段引用、入出点越界、引用资产被删除（含软删）SHALL 阻断导出并返回明细。

#### Scenario: 越界阻断

- **WHEN** 片段入出点超出素材实际时长仍请求导出
- **THEN** 阻断导出并返回该片段的错误明细
