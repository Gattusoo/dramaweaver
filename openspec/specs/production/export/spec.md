# production/export Specification

## Purpose
为创作工具提供明确、可鉴权的成片下载与字幕交付能力，确保导出的是用户选定的有效版本，避免将公开媒体地址、模拟发布状态或过期资产当成正式导出。

## Requirements

### Requirement: 成片鉴权下载

系统 SHALL 提供当前或指定历史 VIDEO Asset 的 MP4 下载端点，并要求对该短剧具有读权限。下载 SHALL 从受控资源解析路径/对象，SHALL NOT 接受客户端传入任意文件路径或任意远程 URL。无有效成片、文件缺失或跨短剧访问 SHALL 返回明确错误，不得泄露服务器路径。

#### Scenario: 下载当前成片

- **WHEN** 有读权限的用户下载某集当前 READY VIDEO Asset
- **THEN** 返回可解码 MP4 文件及安全的文件名，不包装为 JSON 信封

#### Scenario: 跨短剧下载

- **WHEN** 用户请求下载不属于其可访问短剧的成片
- **THEN** 请求被拒绝，不泄露文件位置或内容

### Requirement: 预览与正式导出区分

正式下载 SHALL 使用 VIDEO Asset；PREVIEW SHALL 明确标为草稿，不能静默替代正式 VIDEO。指定历史版本时 SHALL 保留该版本语义，不自动跳转至其他版本。字幕导出 SHALL 继续沿用现有 SRT/VTT 行为并校验相同短剧的访问权限。

#### Scenario: 只有低清预览

- **WHEN** 某集只有 PREVIEW 而无 READY VIDEO
- **THEN** 正式成片下载返回未就绪，用户仍可明确选择下载草稿预览

### Requirement: 导出文件完整性

下载端点 SHALL 在返回文件前验证目标资源存在且属于对应资产；本地文件 SHALL 通过安全路径解析防止目录穿越，远程对象 SHALL 使用受控对象存储客户端而非任意服务器端 URL 拉取。

#### Scenario: 资产记录指向丢失文件

- **WHEN** READY VIDEO 的存储对象已不存在
- **THEN** 返回可理解的导出失败状态，不返回空文件或错误页面作为 MP4
