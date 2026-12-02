# GameTest-AI V2.0 整体架构重建方案

**文档版本：** V1.0  
**项目：** GameTest-AI  
**目标版本：** V2.0  
**当前阶段：** 架构分析与设计  
**实施状态：** 尚未开始代码重建

---

## 一、项目背景与重建目标

### 1.1 项目背景

GameTest-AI 是一款面向游戏测试团队的 AI 辅助测试平台，旨在将 AI 能力融入游戏测试工作流程，帮助测试人员提升需求分析、测试点设计、测试用例生成、质量检查和人工审核等工作的效率。

现有项目以 Streamlit 为主要交互框架，使用 Python 实现业务逻辑，并通过 SQLite 存储业务数据。

随着功能持续增加，现有架构在以下方面逐渐出现局限：

*   前端交互与业务逻辑耦合较深。
*   页面状态和业务状态管理不够清晰。
*   数据访问层与业务服务层存在直接耦合。
*   缺少完善的用户、组织和权限体系。
*   尚未建立完整的多租户数据隔离机制。
*   AI 任务执行、进度管理和异常恢复能力需要进一步完善。
*   缺少面向长期独立部署和 SaaS 服务的统一架构。

因此，V2.0 不以局部优化为目标，而是对前后端、数据层、AI 任务体系和部署架构进行整体重建。

### 1.2 重建目标

V2.0 需要实现以下目标：

1.  从 Streamlit 迁移至独立前后端架构。
2.  建立清晰、可扩展的业务模块体系。
3.  支持邮箱和密码注册、登录及账号管理。
4.  建立组织、成员、角色和权限体系。
5.  从第一天支持多组织数据隔离。
6.  建立统一的 AI Provider 和任务调度体系。
7.  支持 AI 任务异步执行、进度追踪、取消和重试。
8.  支持客户独立部署与统一 SaaS 两种交付模式。
9.  保留现有项目中有价值的业务规则、Prompt 和历史数据。
10.  建立标准化测试、部署、备份和数据迁移机制。

### 1.3 产品交付模式

V2.0 长期同时支持两种部署模式。

| 模式 | 说明 |
| --- | --- |
| 独立部署 | 客户在自己的服务器或私有环境部署，管理自己的数据、数据库和 AI 配置 |
| SaaS | 用户访问统一平台，通过组织和成员体系使用服务 |

两种模式共用核心业务代码、数据模型和 API。

第一阶段优先完成独立部署闭环，但底层数据库必须具备多组织隔离能力，避免未来 SaaS 化时再次进行大规模数据结构改造。

---

## 二、整体技术架构

### 2.1 架构设计原则

采用前后端分离、模块化单体、异步任务处理和统一数据访问的架构。

第一阶段不急于采用微服务，避免过早引入复杂的服务治理、网络通信和部署成本。

核心原则：

*   前端只负责展示、交互和客户端状态。
*   后端负责业务规则、权限校验和数据访问。
*   AI 任务通过独立 Worker 执行。
*   数据库作为业务数据和任务状态的持久化中心。
*   文件使用对象存储，不依赖服务器本地绝对路径。
*   所有业务数据具备组织归属。
*   通过统一 API 契约连接前后端。

### 2.2 技术选型

| 层级 | 技术 | 用途 |
| --- | --- | --- |
| 前端框架 | React | 页面与交互 |
| 构建工具 | Vite | 前端开发与构建 |
| 开发语言 | TypeScript | 类型安全 |
| 路由 | React Router | 页面路由 |
| UI 组件 | Tailwind CSS + shadcn/ui | 统一设计系统 |
| 服务端状态 | TanStack Query | API 数据获取和缓存 |
| 客户端状态 | Zustand | UI 状态管理 |
| 表格 | TanStack Table | 数据表格 |
| 表单 | React Hook Form + Zod | 表单与前端校验 |
| 后端框架 | FastAPI | REST API |
| 数据校验 | Pydantic v2 | 请求与响应校验 |
| ORM | SQLAlchemy 2 | 数据库访问 |
| 数据库 | PostgreSQL | 业务数据持久化 |
| 数据迁移 | Alembic | 数据库版本管理 |
| 缓存与消息 | Redis | 缓存和任务消息 |
| 异步任务 | Celery | AI 任务执行 |
| 实时进度 | SSE | 任务进度推送 |
| 文件存储 | MinIO / S3 | 文件与附件 |
| 部署 | Docker Compose | 服务编排 |
| API 契约 | OpenAPI | 前后端接口规范 |

### 2.3 整体架构图

```
flowchart TB
    U[用户浏览器]
    FE[React + TypeScript 前端]
    API[FastAPI API 服务]
    AUTH[认证与权限模块]
    BIZ[核心业务模块]
    AI[AI Workflow 模块]
    DB[(PostgreSQL)]
    REDIS[(Redis)]
    WORKER[Celery Worker]
    PROVIDER[AI Provider]
    STORAGE[MinIO / S3]
    SSE[SSE 进度推送]

    U --> FE
    FE --> API
    API --> AUTH
    API --> BIZ
    API --> AI
    AUTH --> DB
    BIZ --> DB
    AI --> DB
    AI --> REDIS
    REDIS --> WORKER
    WORKER --> PROVIDER
    WORKER --> DB
    API --> SSE
    WORKER --> SSE
    API --> STORAGE
```

### 2.4 前后端职责边界

**前端负责：**

*   页面渲染。
*   用户交互。
*   路由和导航。
*   表单状态。
*   API 调用。
*   数据缓存。
*   Light / Dark 主题切换。
*   AI 任务进度展示。

**后端负责：**

*   身份认证。
*   组织上下文识别。
*   权限校验。
*   业务逻辑。
*   数据读写。
*   AI 任务创建和调度。
*   文件访问授权。
*   审计日志。
*   数据导入与导出。

---

## 三、用户、组织与权限体系

### 3.1 多租户设计原则

虽然独立部署模式初期可能只有一个组织，但数据库从第一天就需要支持多组织。

核心数据关系：

```
Organization
    |
    |--- Membership --- User
    |
    |--- Projects
    |--- Requirements
    |--- Test Points
    |--- Test Cases
    |--- AI Tasks
    |--- Files
```

一个用户可以加入多个组织，一个组织可以拥有多个成员。

业务数据必须明确属于某个组织。

### 3.2 核心身份表

| 数据表 | 作用 |
| --- | --- |
| users | 用户账号 |
| organizations | 组织信息 |
| memberships | 用户与组织关系 |
| roles | 角色定义 |
| permissions | 权限定义 |
| role\_permissions | 角色权限关联 |
| user\_sessions | 登录会话 |
| email\_verification\_tokens | 邮箱验证令牌 |
| password\_reset\_tokens | 密码重置令牌 |

### 3.3 角色设计

第一版采用固定角色，暂不开发自定义角色编辑器。

| 角色 | 定位 |
| --- | --- |
| Owner | 组织所有者，拥有最高权限 |
| Admin | 组织管理员 |
| Test Lead | 测试负责人 |
| Tester | 普通测试人员 |
| Viewer | 只读成员 |

权限不应直接散落在业务代码中的角色判断里，而应使用统一权限码。

例如：

```
organization.read
organization.update
member.invite
member.remove

project.read
project.create
project.update
project.delete

requirement.read
requirement.create
requirement.update

test_point.read
test_point.generate
test_point.update

test_case.read
test_case.generate
test_case.approve
test_case.export
```

### 3.4 认证流程

第一版采用邮箱 + 密码认证。

需要支持：

1.  邮箱注册。
2.  邮箱验证。
3.  密码登录。
4.  用户退出。
5.  密码重置。
6.  会话管理。
7.  会话撤销。
8.  组织创建。
9.  组织成员邀请。

安全要求：

*   密码采用 Argon2id 等安全哈希算法存储。
*   禁止保存明文密码。
*   浏览器会话优先采用 HttpOnly Cookie。
*   Refresh Token 应进行轮换和撤销管理。
*   登录及敏感操作增加必要的频率限制。
*   邮箱验证和密码重置令牌应有有效期。
*   密钥、密码等敏感信息不得写入普通日志。

---

## 四、数据库架构设计

### 4.1 数据库选型

采用 PostgreSQL 作为 V2.0 主数据库。

主要原因：

*   支持复杂关系和事务。
*   支持完善的索引和约束。
*   适合多组织数据隔离。
*   支持 JSONB 等灵活数据结构。
*   能够满足后续 SaaS 场景的扩展需求。

使用 SQLAlchemy 2 作为 ORM，Alembic 负责数据库结构迁移。

### 4.2 数据领域划分

数据库按照业务职责划分为五个领域。

#### A. 用户与组织领域

```
users
organizations
memberships
roles
permissions
role_permissions
user_sessions
email_verification_tokens
password_reset_tokens
```

负责账号、组织、成员关系和权限管理。

#### B. 核心业务领域

```
projects
requirement_documents
requirement_document_versions
requirement_analysis_jobs
requirement_analyses
requirement_question_resolutions
test_point_batches
test_points
test_point_histories
```

负责项目、需求文档、需求版本、需求分析和测试点管理。

#### C. 测试用例领域

```
test_case_batches
test_case_batch_test_points
test_cases
test_case_versions
test_case_validation_records
test_case_review_records
test_case_manual_reviews
test_case_approvals
```

负责测试用例生成、版本、校验、AI Review 和人工审核。

#### D. AI 平台领域

```
ai_providers
ai_model_configs
ai_prompt_templates
ai_prompt_versions
ai_tasks
ai_task_attempts
ai_task_events
ai_usage_records
audit_logs
```

负责模型配置、Prompt 管理、AI Task 与 Attempt 执行链、Token 统计和操作审计。需求分析 Job 作为独立业务实体位于项目与需求领域，通过 `ai_tasks.requirement_analysis_job_id` 关联一个或多个 AI Task。

#### E. 文件与系统配置领域

```
stored_files
organization_settings
user_preferences
```

负责附件、组织设置和用户偏好。

以上是目标数据模型的规划名称，并不代表所有表都已经存在于当前仓库。正式实施前，需要结合旧数据库完整 Schema 完成字段级 ER 设计。

### 4.3 多租户数据隔离

所有组织级业务表应具有：

```
organization_id
```

同时应考虑：

```
created_by
updated_by
created_at
updated_at
```

对于跨表关联，建议使用组织维度的复合约束。

例如：

```
projects:
  id
  organization_id

test_cases:
  id
  organization_id
  project_id
```

测试用例关联项目时，不仅需要验证 `project_id`，还需要确保两者属于同一个组织。

隔离需要多层防护：

1.  API 层识别当前组织。
2.  服务层验证用户组织成员关系。
3.  Repository 层强制携带组织条件。
4.  数据库约束阻止跨组织关联。
5.  PostgreSQL RLS 可作为额外防护。

RLS 不应替代后端权限校验。

### 4.4 数据版本管理

需求文档、测试点和测试用例均应具备明确的版本追溯关系。

重要原则：

*   历史版本不直接覆盖。
*   测试用例生成批次保留来源快照。
*   AI Review 记录必须绑定具体用例版本。
*   人工审核记录保留审核人、时间和结果。
*   需求版本变化后，可以追踪哪些测试点和用例受影响。

### 4.5 文件存储

文件不应继续依赖数据库或服务器中的绝对路径。

建议使用 MinIO / S3：

数据库保存：

```
stored_files
  id
  organization_id
  original_filename
  object_key
  content_type
  file_size
  uploaded_by
  created_at
```

对象存储负责实际文件内容。

文件下载必须经过后端权限校验，不能仅凭对象 Key 直接访问。

### 4.6 时间与迁移规范

*   数据库时间统一使用 UTC。
*   前端根据用户时区显示。
*   所有数据库结构变更通过 Alembic 管理。
*   不再使用简单的 `CREATE TABLE IF NOT EXISTS` 代替正式迁移。
*   迁移脚本应具备明确版本号。
*   数据迁移需要记录源数据、目标数据、映射关系和执行结果。

---

## 五、AI Workflow 架构

### 5.1 设计目标

将 AI 能力从普通业务服务中独立出来，建立统一的任务管理与执行体系。

AI 功能不能仅依赖用户当前浏览器会话运行。

关闭页面后，任务仍应在服务端继续执行，并能够在用户重新进入页面后恢复进度展示。

### 5.2 AI 模块组成

```
AI Workflow
    |
    |--- Task Manager
    |--- Provider Manager
    |--- Prompt Manager
    |--- Requirement Analysis
    |--- Test Point Generation
    |--- Test Case Generation
    |--- Validation
    |--- AI Review
    |--- Usage Tracking
    |--- Audit Logging
```

### 5.3 AI Provider 统一接口

统一管理不同模型服务：

*   DeepSeek。
*   OpenAI。
*   其他 OpenAI 兼容接口。
*   后续可扩展的模型供应商。

业务服务不应直接依赖某个模型厂商的 SDK。

建议抽象统一调用接口：

```
class AIProvider:
    async def generate(self, request):
        pass

    async def validate_connection(self):
        pass

    async def get_usage(self, response):
        pass
```

模型配置应与业务逻辑解耦，支持组织级配置和后续 SaaS 平台配置。

API Key 等密钥必须加密存储。

### 5.4 异步任务体系

采用：

*   FastAPI：接收任务请求。
*   PostgreSQL：持久化任务状态。
*   Redis：消息队列。
*   Celery：执行任务。
*   SSE：推送任务进度。

任务状态统一定义：

```
pending
queued
running
succeeded
failed
canceled
```

每个任务至少需要具备：

```
task_id
organization_id
task_type
status
created_by
created_at
started_at
finished_at
error_message
```

执行记录应独立保存，以便追踪重试次数、模型调用和异常。

### 5.5 任务可靠性要求

必须考虑：

*   任务幂等。
*   自动重试。
*   手动重试。
*   任务取消。
*   Worker 异常退出。
*   服务重启后的任务恢复。
*   Token 使用统计。
*   任务执行日志。
*   用户与组织权限校验。

任务进度不能只保存在前端状态中。

---

## 六、前端架构与设计规范

### 6.1 前端总体方向

采用 React + TypeScript 构建独立 Web 应用。

UI 风格建议：

**Linear × AI SaaS**

设计方向：

*   专业、现代、克制。
*   低饱和品牌色。
*   清晰的页面层级。
*   适中偏紧凑的信息密度。
*   统一的按钮、表格、表单和弹窗规范。
*   减少无意义的卡片和装饰。
*   优先保证复杂测试数据的可读性。

### 6.2 Light / Dark 双主题

主题支持：

1.  Light。
2.  Dark。
3.  跟随系统。

默认跟随系统，用户可以手动切换。

主题必须使用统一设计 Token 管理，不能只修改页面背景颜色。

需要覆盖：

*   页面背景。
*   内容容器。
*   侧边栏。
*   顶部导航。
*   文字层级。
*   边框。
*   表格。
*   输入框。
*   弹窗。
*   下拉菜单。
*   Tooltip。
*   Hover 和 Active 状态。
*   禁用状态。
*   错误和成功状态。
*   图表及数据可视化。

### 6.3 前端状态管理

服务端状态使用 TanStack Query。

例如：

*   项目列表。
*   需求文档。
*   测试点列表。
*   测试用例。
*   AI 任务状态。

客户端状态使用 Zustand。

例如：

*   侧边栏展开状态。
*   当前主题。
*   页面临时筛选条件。
*   当前选中的组织。
*   临时 UI 状态。

避免将所有数据统一放入全局状态管理。

### 6.4 页面模块规划

```
应用入口
  |
  |--- 登录与注册
  |--- 工作台
  |--- 项目管理
  |--- 需求管理
  |--- 需求分析
  |--- 测试点管理
  |--- 测试用例管理
  |--- AI 任务中心
  |--- AI 模型配置
  |--- Prompt 管理
  |--- 组织与成员
  |--- 个人设置
  |--- 系统设置
```

原有业务页面的功能需要在重建前逐一盘点，不能因为更换技术栈而丢失现有业务能力。

---

## 七、部署架构

### 7.1 独立部署模式

目标是客户可以通过 Docker Compose 在自己的服务器部署完整系统。

主要服务：

```
docker-compose
    |
    |--- web
    |--- api
    |--- worker
    |--- postgres
    |--- redis
    |--- minio
```

独立部署应支持：

*   环境变量配置。
*   数据库初始化。
*   数据库升级。
*   AI Provider 配置。
*   文件存储配置。
*   日志管理。
*   数据备份。
*   数据恢复。
*   服务健康检查。

### 7.2 SaaS 模式

SaaS 模式在独立部署架构基础上增加平台控制能力。

未来可增加：

```
SaaS Control Plane
    |
    |--- 用户与组织管理
    |--- 套餐与订阅
    |--- 使用量统计
    |--- 资源配额
    |--- 平台运营管理
```

业务数据仍由统一的多租户模型管理。

根据客户隔离需求，可逐步支持：

*   多组织共享数据库。
*   独立数据库。
*   独立服务实例。
*   独立对象存储。

第一阶段不实施复杂的计费和 SaaS 运营后台。

---

## 八、旧项目资产迁移

### 8.1 迁移原则

不是简单地把旧项目代码复制到新架构中，而是保留有价值的业务资产，重新设计技术实现。

分为三类：

| 分类 | 处理方式 |
| --- | --- |
| 核心业务资产 | 保留业务规则并重构 |
| 数据资产 | 制定映射并迁移 |
| 旧技术实现 | 不直接迁移，重新实现 |

### 8.2 核心业务资产

重点保留：

*   需求分析逻辑。
*   测试点生成规则。
*   测试用例生成逻辑。
*   Prompt 模板。
*   数据校验逻辑。
*   AI Reviewer 规则。
*   人工审核流程。
*   历史版本追溯规则。
*   导入与导出能力。

### 8.3 旧代码重构重点

已检查的部分旧服务存在直接依赖 SQLite Repository 或直接执行 SQL 的情况。

例如：

*   `core/requirement_analyzer.py`
*   `core/testpoint_generation_service.py`
*   `core/testcase_generation_service.py`
*   `core/testcase_manual_review_service.py`
*   `core/testcase_quality_recheck_service.py`

其中，部分服务可以较容易地保留业务逻辑；另一些服务需要将数据访问、事务控制和业务处理拆分。

目标结构：

```
API Layer
    |
Service Layer
    |
Repository Layer
    |
SQLAlchemy
    |
PostgreSQL
```

业务服务不应直接依赖旧 SQLite 连接方式。

### 8.4 数据迁移范围

需要盘点和迁移：

*   项目。
*   需求文档。
*   需求版本。
*   需求分析结果。
*   测试点。
*   测试点历史。
*   测试用例。
*   测试用例版本。
*   AI Review 记录。
*   人工审核记录。
*   文件与附件。
*   Prompt 和模型配置。

迁移前必须先明确旧表到新表的字段映射、数据清洗规则和异常处理方式。

---

## 九、项目重建实施路线

建议拆分为八个阶段。

### 阶段 0：架构与业务冻结

交付内容：

*   完整业务功能盘点。
*   数据库 ER 图。
*   数据字典。
*   API 契约。
*   旧项目迁移映射。
*   技术架构文档。
*   前端设计规范。

验收条件：

架构、业务模块和数据关系明确，不再边开发边大幅修改基础设计。

### 阶段 1：基础设施搭建

开发内容：

*   Monorepo。
*   React + Vite。
*   FastAPI。
*   PostgreSQL。
*   Redis。
*   MinIO。
*   Docker Compose。
*   CI 流水线。
*   OpenAPI 类型生成。

验收条件：

前后端可以独立启动，数据库和基础服务能够正常连接，Docker Compose 能完成完整环境启动。

### 阶段 2：身份、组织与权限

开发内容：

*   邮箱注册。
*   邮箱验证。
*   密码登录。
*   密码重置。
*   会话管理。
*   组织创建。
*   成员管理。
*   RBAC。
*   多租户隔离。

验收条件：

不同组织之间的数据不可互相读取或修改，权限校验覆盖 API 和业务服务。

### 阶段 3：核心业务后端

开发内容：

*   项目管理。
*   需求文档管理。
*   需求版本管理。
*   需求分析。
*   问题确认。
*   测试点生成和管理。
*   测试用例生成和管理。
*   版本管理。
*   人工审核。
*   导入与导出。

验收条件：

核心业务可以不依赖 Streamlit，通过 API 完成完整操作。

### 阶段 4：AI Workflow

开发内容：

*   Provider 统一管理。
*   模型配置。
*   Prompt 管理。
*   Celery Worker。
*   AI 任务管理。
*   SSE 进度推送。
*   失败重试。
*   任务取消。
*   Token 统计。
*   审计日志。

验收条件：

AI 任务可以异步执行，页面关闭后仍可继续运行，并能恢复查看执行结果。

### 阶段 5：React 前端

开发内容：

*   设计系统。
*   全局布局。
*   导航与路由。
*   Light / Dark 双主题。
*   登录与注册。
*   工作台。
*   所有核心业务页面。
*   AI 任务中心。
*   组织设置。

验收条件：

前端完整接入后端 API，核心业务流程可通过浏览器独立完成。

### 阶段 6：旧数据迁移

开发内容：

*   SQLite 数据导出。
*   字段映射。
*   版本迁移。
*   历史审核记录迁移。
*   文件迁移。
*   数据校验。
*   迁移报告。

验收条件：

迁移后数据数量、关联关系、历史版本和关键业务结果通过核对。

### 阶段 7：部署与质量验收

开发内容：

*   Docker Compose 完整部署。
*   生产环境配置。
*   数据备份与恢复。
*   权限安全测试。
*   跨组织隔离测试。
*   AI Worker 异常恢复测试。
*   前后端集成测试。
*   E2E 测试。
*   部署文档。

验收条件：

可以在全新环境完成部署、初始化、使用、升级和备份恢复。

---

## 十、质量保障与测试体系

V2.0 本身也需要建立完整的质量保障体系。

### 10.1 后端测试

*   Service 单元测试。
*   Repository 测试。
*   API 集成测试。
*   数据库约束测试。
*   认证和权限测试。
*   多租户隔离测试。

### 10.2 前端测试

*   组件测试。
*   页面交互测试。
*   路由测试。
*   表单校验测试。
*   Light / Dark 主题测试。
*   API 异常状态测试。

### 10.3 AI 任务测试

*   正常执行。
*   模型请求失败。
*   超时。
*   重试。
*   取消。
*   Worker 重启。
*   重复任务。
*   Token 统计。
*   组织上下文传递。

### 10.4 重点安全测试

必须重点覆盖：

1.  用户是否可以访问其他组织的数据。
2.  用户是否可以修改其他组织的资源。
3.  文件是否存在跨组织访问漏洞。
4.  AI Worker 是否正确传递组织上下文。
5.  成员被移除后，原会话是否还能继续访问组织资源。
6.  不同角色是否只能执行授权操作。
7.  密码、令牌和 AI Key 是否得到安全保护。

---

## 十一、项目目录规划

建议采用 Monorepo：

```
GameTest-AI/
│
├── apps/
│   ├── web/
│   │   ├── src/
│   │   │   ├── app/
│   │   │   ├── components/
│   │   │   ├── features/
│   │   │   ├── hooks/
│   │   │   ├── layouts/
│   │   │   ├── routes/
│   │   │   ├── services/
│   │   │   ├── stores/
│   │   │   └── styles/
│   │   └── package.json
│   │
│   ├── api/
│   │   ├── app/
│   │   │   ├── api/
│   │   │   ├── core/
│   │   │   ├── models/
│   │   │   ├── schemas/
│   │   │   ├── services/
│   │   │   ├── repositories/
│   │   │   └── modules/
│   │   └── pyproject.toml
│   │
│   └── worker/
│       ├── tasks/
│       └── pyproject.toml
│
├── packages/
│   └── api-client/
│
├── migrations/
│
├── deploy/
│   ├── docker/
│   └── compose/
│
├── scripts/
│
├── tests/
│   ├── unit/
│   ├── integration/
│   ├── e2e/
│   └── security/
│
├── docs/
│
├── .env.example
├── docker-compose.yml
└── README.md
```

---

## 十二、关键架构决策记录

| 编号 | 决策 | 当前结论 |
| --- | --- | --- |
| ADR-001 | 前后端架构 | React + FastAPI |
| ADR-002 | 后端架构模式 | 模块化单体 |
| ADR-003 | 主数据库 | PostgreSQL |
| ADR-004 | ORM | SQLAlchemy 2 |
| ADR-005 | 数据库迁移 | Alembic |
| ADR-006 | 多租户策略 | 从第一天支持组织隔离 |
| ADR-007 | 认证方式 | 邮箱 + 密码 |
| ADR-008 | AI 任务 | Celery + Redis |
| ADR-009 | 实时进度 | SSE |
| ADR-010 | 文件存储 | MinIO / S3 |
| ADR-011 | 前端状态 | TanStack Query + Zustand |
| ADR-012 | 主题系统 | Light / Dark，默认跟随系统 |
| ADR-013 | 部署模式 | 独立部署 + SaaS |
| ADR-014 | 项目组织 | Monorepo |

以上为当前建议采用的技术基线。正式实施前，仍需完成依赖版本锁定、部署环境验证和关键技术风险评估。

---

## 十三、当前待确认事项

在进入实际代码重建之前，还需要进一步完成以下设计工作：

1.  完整数据库 ER 图和字段级数据字典。
2.  现有 16 张业务表与新数据模型的精确映射。
3.  完整业务功能清单及页面迁移清单。
4.  API 模块划分和接口契约。
5.  组织、成员、项目之间的权限边界。
6.  AI 任务类型、任务事件和失败恢复规则。
7.  对象存储和文件访问策略。
8.  邮箱验证服务的部署方式。
9.  SaaS 与独立部署模式的配置边界。
10.  前端设计 Token 和核心组件规范。

---

## 十四、最终目标

GameTest-AI V2.0 不只是一次 UI 或技术栈升级，而是将当前工具升级为一个具有完整身份体系、组织管理、AI 工作流、数据隔离和部署能力的游戏测试 AI 平台。

最终产品应具备：

*   独立的 Web 前端。
*   标准化后端 API。
*   完整的用户和组织体系。
*   可追溯的需求、测试点和测试用例数据。
*   可配置、可监控的 AI 任务系统。
*   可扩展的模型接入能力。
*   完整的 Light / Dark 主题体系。
*   客户独立部署能力。
*   后续 SaaS 化能力。

**重建原则：先确定业务和数据模型，再建设基础设施；先打通完整业务闭环，再扩展平台能力。**

当前阶段只完成架构设计，不直接修改现有仓库代码。正式实施时应建立独立的 V2.0 重建分支，避免影响现有 `master`、`release` 和 UI 改造分支。