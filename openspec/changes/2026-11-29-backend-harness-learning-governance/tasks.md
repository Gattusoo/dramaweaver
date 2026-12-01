# Tasks

## 1. 模型与迁移

- [ ] 1.1 `SkillCandidate`：name/description/content/source/evidence/status/confidence/hash
- [ ] 1.2 `SkillVersion`：skill_name/version/content/hash/status/candidate/parent
- [ ] 1.3 唯一约束：`(name, content_hash)`；单技能单 ACTIVE
- [ ] 1.4 迁移（现有文件技能导入为 v1 ACTIVE）

## 2. 候选生成

- [ ] 2.1 PostRun 钩子提取候选（反思/反馈/人工）
- [ ] 2.2 去重/相似合并（hash + 名称）
- [ ] 2.3 安全校验：密钥/代码/shell/越权/长度
- [ ] 2.4 默认 DRAFT → PENDING_REVIEW
- [ ] 2.5 学习失败隔离

## 3. 审核

- [ ] 3.1 `GET /api/assistant/skill-candidates/`
- [ ] 3.2 `GET .../{id}`：正文 + 证据 + diff
- [ ] 3.3 `POST .../{id}/approve`：生成版本并激活
- [ ] 3.4 `POST .../{id}/reject`
- [ ] 3.5 `POST .../{id}/archive`
- [ ] 3.6 权限：审核角色/管理员
- [ ] 3.7 自动批准规则：trust/risk/安全校验/非 critical

## 4. 版本与冻结

- [ ] 4.1 `skills.py` 只加载 ACTIVE
- [ ] 4.2 RunSpec 记录 name/version/content_hash
- [ ] 4.3 恢复按 RunSpec 版本加载
- [ ] 4.4 版本缺失 → `RECOVERY_REQUIRED`
- [ ] 4.5 `POST /api/assistant/skills/{name}/rollback`
- [ ] 4.6 旧版本保留与归档

## 5. 安全

- [ ] 5.1 证据只存 id/指标
- [ ] 5.2 正文 8 KB 上限
- [ ] 5.3 禁止密钥/代码/shell/越权声明
- [ ] 5.4 审核审计：谁/何时/哪版/原因

## 6. 测试

- [ ] 6.1 候选默认不生效
- [ ] 6.2 批准生成 ACTIVE 版本
- [ ] 6.3 单技能单 ACTIVE
- [ ] 6.4 回滚生效、旧版保留
- [ ] 6.5 运行中变更不影响已开始 run
- [ ] 6.6 提权/注入被拒
- [ ] 6.7 回归：learning/skills 全绿

## 7. 文档

- [ ] 7.1 `docs/API.md`：候选/版本/回滚端点
- [ ] 7.2 `openspec/specs/assistant/skill-governance/spec.md`
- [ ] 7.3 审核操作手册
