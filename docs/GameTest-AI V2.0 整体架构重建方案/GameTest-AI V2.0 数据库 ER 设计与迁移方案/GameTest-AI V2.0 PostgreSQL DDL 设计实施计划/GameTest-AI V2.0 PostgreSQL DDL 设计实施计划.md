# GameTest-AI V2.0 PostgreSQL DDL 设计实施计划

## 一、目标数据库规范

| 项目 | 规范 |
| --- | --- |
| 数据库 | PostgreSQL 16+ |
| 主键 | UUID |
| 时间类型 | TIMESTAMPTZ |
| 灵活数据 | JSONB |
| 金额 | NUMERIC |
| 字符编码 | UTF-8 |
| 数据库迁移 | Alembic |
| ORM | SQLAlchemy 2 |
| 组织隔离 | organization\_id + 复合外键 + 后端权限校验 |
| 删除策略 | 根据业务选择限制删除、逻辑删除或延迟清理 |

## 二、Migration 拆分

建议按照以下顺序建立迁移文件：

| Migration | 内容 | 预计涉及表 |
| --- | --- | --- |
| 0001 | 基础类型、身份认证、组织权限 | 10 |
| 0002 | 项目与需求管理（含独立 Requirement Analysis Job） | 6 |
| 0003 | AI Provider、模型、任务和执行记录（AI Task 增加 Job 外键） | 6 |
| 0004 | 测试点主体、历史版本、来源、批次任务、审核/确认、Validator、版本状态汇总与主动重新生成来源追溯 | 11 |
| 0005 | 测试用例、版本和审核 | 9 |
| 0006 | 文件存储 | 4 |
| 0007 | Prompt 模板与版本 | 4 |
| 0008 | 审计、用量和系统配置 | 4 |
|  | **合计** | **54** |

注：`ai_usage_records` 只在 AI 任务领域创建一次，不重复建表。迁移映射表属于迁移工具的辅助结构，不计入 53 张产品业务表。

## 三、第一批：身份与组织权限

### 3.1 users

用户账户表。

关键字段：

*   id
*   email
*   email\_normalized
*   password\_hash
*   display\_name
*   avatar\_file\_id
*   status
*   email\_verified\_at
*   last\_login\_at
*   created\_at
*   updated\_at

约束：

*   email\_normalized 唯一。
*   密码只保存安全哈希。
*   用户状态采用明确枚举或 CHECK 约束。

### 3.2 organizations

组织表。

关键字段：

*   id
*   name
*   slug
*   status
*   created\_by
*   created\_at
*   updated\_at

约束：

*   slug 唯一。
*   创建人必须关联真实用户。
*   组织停用不等于删除业务数据。

### 3.3 roles

系统角色目录。

第一版初始化：

*   owner
*   admin
*   test\_lead
*   tester
*   viewer

角色目录由系统维护，不允许普通组织成员随意修改固定角色定义。

### 3.4 permissions

系统权限目录。

示例：

*   project.read
*   project.create
*   project.update
*   requirement.read
*   requirement.update
*   test\_point.generate
*   test\_point.approve
*   test\_case.generate
*   test\_case.edit
*   test\_case.review
*   organization.member.manage
*   organization.settings.manage

### 3.5 memberships

组织成员关系表。

关键字段：

*   id
*   organization\_id
*   user\_id
*   role\_id
*   status
*   joined\_at
*   created\_at
*   updated\_at

约束：

*   UNIQUE (organization\_id, user\_id)
*   organization\_id 和 user\_id 必须关联真实记录。
*   role\_id 关联角色目录。
*   不限制同一个组织有多个 Owner。
*   不允许组织失去最后一个有效 Owner。

### 3.6 role\_permissions

角色权限关系表。

关键字段：

*   role\_id
*   permission\_id
*   created\_at

约束：

*   UNIQUE (role\_id, permission\_id)

### 3.7 user\_sessions

用户会话表。

关键字段：

*   id
*   user\_id
*   token\_hash
*   expires\_at
*   revoked\_at
*   ip\_address
*   user\_agent
*   created\_at
*   last\_used\_at

只保存会话 Token 的哈希，不保存可直接使用的明文 Token。

### 3.8 email\_verification\_tokens

邮箱验证记录。

关键字段：

*   id
*   user\_id
*   token\_hash
*   expires\_at
*   consumed\_at
*   created\_at

### 3.9 password\_reset\_tokens

密码重置记录。

关键字段：

*   id
*   user\_id
*   token\_hash
*   expires\_at
*   consumed\_at
*   created\_at

### 3.10 organization\_invitations

组织成员邀请表。

关键字段：

*   id
*   organization\_id
*   invited\_email
*   role\_id
*   token\_hash
*   invited\_by
*   expires\_at
*   accepted\_at
*   revoked\_at
*   created\_at

约束：

*   邀请必须属于一个组织。
*   邀请角色必须存在。
*   邀请 Token 只保存哈希。
*   过期邀请不能接受。
*   已撤销邀请不能接受。
*   接受邀请时必须验证登录账户邮箱与被邀请邮箱一致。

## 四、第一批数据库验收标准

第一批 Migration 完成后必须通过：

1.  可以创建用户。
2.  可以创建组织。
3.  用户可以创建多个组织。
4.  用户可以加入多个组织。
5.  一个组织可以拥有多个 Owner。
6.  每个组织必须始终保留至少一个有效 Owner。
7.  同一用户不能重复加入同一组织。
8.  不同组织的角色和权限不会相互污染。
9.  登录会话可以独立撤销。
10.  邮箱验证和密码重置 Token 具有有效期和一次性消费约束。
11.  组织邀请可以创建、接受、过期和撤销。
12.  删除或停用用户时不会级联删除历史业务数据。

## 五、后续实施原则

每个 Migration 都需要包含：

*   正向升级。
*   可控的回滚策略。
*   数据库约束。
*   必要索引。
*   自动化测试。
*   对应的数据字典文档。

涉及不可逆数据迁移时，不允许简单删除历史数据来实现 downgrade，应先明确备份与恢复方案。

本阶段只形成 DDL 设计和验收标准，不直接执行数据库初始化或修改旧仓库。