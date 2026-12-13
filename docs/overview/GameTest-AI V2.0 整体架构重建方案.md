# GameTest-AI V2.0 整体架构重建方案

**文档版本：** V1.2  
**项目：** GameTest-AI  
**目标版本：** V2.0  
**基线分支：** `release/v2.0.0`  
**架构方案分支：** `refactor/v2.0.0-architecture`  
**文档状态：** 已确认的基础方案  
**实施状态：** PR-01～PR-04 已完成；PR-05 AI Platform / Async Tasks 实施中

---

## 变更记录

| 版本 | 变更说明 |
| --- | --- |
| V1.0 | 初始整体架构重建方案 |
| V1.1 | 明确采用全新 PostgreSQL 数据库；不迁移旧数据库内容；删除 SQLite 历史数据迁移阶段；补充业务规则复用、核心业务流程约束、任务可靠性和重建验收标准；明确通过独立分支开展重建 |
| V1.2 | 明确 V2.0 当前版本不建设人工审核或 AI Reviewer 体系；移除审核实体、状态、页面、API、权限及流程；保留必要的结构、格式和业务规则校验 |

## 一、项目背景与重建目标

### 1.1 项目定位

GameTest-AI 是面向游戏测试团队的 AI 辅助测试平台，将 AI 能力融入需求分析、测试点设计、测试用例生成和质量校验等工作流程，帮助测试人员提升测试设计效率和质量。

V2.0 的目标不是对现有 Streamlit 项目进行局部修补，而是在梳理现有业务能力的基础上，重新设计前端、后端、数据模型、AI 任务体系和部署方式，形成边界清晰、可测试、可维护、可独立部署并具备 SaaS 扩展能力的平台。

### 1.2 当前架构面临的问题

现有工程以 Streamlit 为主要交互框架，使用 Python 实现业务逻辑，并以 SQLite 存储业务数据。随着功能增加，主要需要解决以下架构问题：

- 页面交互、页面状态与业务逻辑耦合。
- API 边界不明确，前后端无法独立演进。
- 数据访问逻辑与业务服务存在耦合。
- 用户、组织、成员和权限体系不完整。
- 多组织数据隔离缺少统一机制。
- AI 任务执行、状态管理、进度恢复和异常处理需要统一设计。
- 文件、模型配置、Prompt、审计记录等平台能力需要形成统一规范。
- 当前部署方式不利于长期独立部署和 SaaS 扩展。

以上问题将在现有源码盘点阶段逐项核实。架构方案定义目标状态，不预设所有问题都已在每个模块中出现。

### 1.3 V2.0 建设目标

1. 建立 React + TypeScript 独立 Web 前端。
2. 建立 FastAPI 后端和清晰的 API 契约。
3. 采用模块化单体，保持业务模块边界，避免过早微服务化。
4. 直接使用全新的 PostgreSQL 数据库。
5. 建立用户、组织、成员、角色和权限体系。
6. 从第一版开始设计组织级数据隔离。
7. 建立统一 AI Provider、Prompt 和异步任务体系。
8. 支持 AI 任务状态追踪、进度推送、重试、取消和异常恢复。
9. 保留并重新实现现有项目中有价值的业务规则和产品能力。
10. 建立可重复的部署、初始化、升级、备份和恢复流程。
11. 为未来 SaaS 化保留架构空间，但不在第一阶段过度建设计费和平台运营功能。

### 1.4 明确的数据库与数据处理决策

**V2.0 使用全新 PostgreSQL 数据库，不迁移现有 SQLite 数据库中的任何历史业务记录。**

本次重建明确不包含：

- SQLite 到 PostgreSQL 的历史数据迁移。
- 旧数据库记录的导出、清洗、转换和导入。
- 旧表与新表之间的历史记录映射。
- 历史项目、需求、分析结果、测试点、测试用例、审核记录和任务记录的迁移。
- 为读取旧 SQLite 数据而保留的兼容层、双写逻辑或过渡数据库。
- 以历史记录数量一致作为 V2.0 验收条件。

V2.0 仍然需要重新设计业务数据模型。**不迁移历史数据不等于不做数据建模**：新系统必须为新创建的数据建立完整、规范、可追溯的数据结构。

现有业务规则、功能行为、Prompt、算法思路和必要的静态配置属于产品与技术资产，应通过分析后决定保留、改造或重写。它们不是历史数据库记录迁移。

对于数据库以外的历史文件、图片或附件，不纳入数据库迁移范围；如盘点发现存在仍需复用的文件资产，应单独列出并由项目决策确定是否作为静态资产重新整理或上传，不能将其误认为历史数据库迁移的一部分。

### 1.5 产品交付模式

| 模式 | 目标 |
| --- | --- |
| 独立部署 | 客户在自己的服务器或私有环境部署，管理自己的数据库、文件和 AI 配置 |
| SaaS | 用户访问统一平台，通过组织和成员体系使用服务 |

两种模式共用核心业务代码、领域模型和 API。第一阶段优先完成独立部署闭环，但从第一天起采用组织级数据归属模型，避免未来 SaaS 化时重做核心数据结构。

---

## 二、整体技术架构

### 2.1 架构原则

采用前后端分离、模块化单体、统一数据访问和异步任务处理的架构。

- 前端负责展示、交互、路由和客户端状态，不承载权威业务规则。
- 后端负责身份认证、权限判断、业务规则、事务和数据访问。
- 业务模块通过明确的 Service / Domain 接口协作，不直接依赖其他模块的 Repository 实现。
- AI 长耗时任务由 Worker 执行，不依赖浏览器页面保持打开。
- PostgreSQL 是业务数据和任务状态的持久化事实来源。
- PostgreSQL 是任务、Attempt、Outbox 和 TaskEvent 的持久化事实来源。PR-05 首期使用 PostgreSQL Outbox + LISTEN/NOTIFY + Polling；Redis 可作为未来缓存或外部消息设施评估，但不是当前 Worker 运行依赖。
- 文件内容存放在对象存储，数据库只保存文件元数据和对象定位信息。
- 通过 OpenAPI 契约连接前后端，并生成或校验客户端类型。
- 先以模块化单体交付，只有在真实规模和团队边界需要时再评估服务拆分。

### 2.2 技术选型基线

| 层级 | 技术 | 主要职责 |
| --- | --- | --- |
| 前端框架 | React | 页面与交互 |
| 构建工具 | Vite | 前端开发与构建 |
| 语言 | TypeScript | 类型约束 |
| 路由 | React Router | 页面路由 |
| UI | Tailwind CSS + shadcn/ui | 组件与设计系统 |
| 服务端状态 | TanStack Query | API 请求、缓存和失效 |
| 客户端状态 | Zustand | 少量跨页面 UI 状态 |
| 表格 | TanStack Table | 复杂数据表格 |
| 表单 | React Hook Form + Zod | 表单状态和客户端校验 |
| API | FastAPI | HTTP API 与 SSE |
| 后端校验 | Pydantic v2 | 请求与响应模型 |
| ORM | SQLAlchemy 2 | 数据访问 |
| 数据库 | PostgreSQL | 业务数据持久化 |
| Schema 版本 | Alembic | 数据库结构版本管理 |
| 异步任务投递与唤醒（PR-05 首期） | PostgreSQL Outbox + LISTEN/NOTIFY + Polling | Outbox 持久化投递、LISTEN/NOTIFY 低延迟唤醒、数据库轮询可靠回退；首期不依赖 Redis/Celery |
| 异步执行 | 独立 Worker 进程（PR-05 首期） | 执行 AITask；PostgreSQL SKIP LOCKED + Attempt lease/heartbeat；Provider 网络调用在事务外 |
| 实时进度 | SSE | 服务端向客户端推送任务事件 |
| 文件存储 | MinIO / S3 | 上传文件和附件 |
| 部署 | Docker Compose | 独立部署与本地环境 |
| API 契约 | OpenAPI | 接口文档与客户端类型 |

以上是技术基线。正式开发前需锁定具体依赖版本，并验证兼容性、安全更新和部署方式。

### 2.3 逻辑架构

PR-05 首期异步任务链路以 PostgreSQL 为可靠事实来源。API 在单个事务中创建业务 Analysis、AITask、初始 TaskEvent、OutboxEvent 和 IdempotencyRecord；Dispatcher 轮询 Outbox 并 claim lease，提交事务后通过 PostgreSQL NOTIFY 发出轻量唤醒；Worker 同时监听通知并轮询数据库，领取任务后在事务外调用 Provider，最终以事务写入业务结果、Attempt 终态和 TaskEvent。SSE 由 FastAPI API 进程读取已持久化 TaskEvent 并推送给浏览器。

```mermaid
flowchart TB
    B[Browser / React] -->|REST create task| API[FastAPI API]
    API -->|single transaction| PG[(PostgreSQL)]
    PG --- T[RequirementAnalysis / AITask / Attempt / TaskEvent / Outbox / Idempotency]
    D[Outbox Dispatcher] -->|poll + SKIP LOCKED + lease| PG
    D -->|pg_notify: wake-up hint| PG
    PG -->|LISTEN notification| W[Worker Runtime]
    W -->|fallback polling + SKIP LOCKED| PG
    W -->|Provider call outside DB transaction| P[AI Provider Adapter]
    P -->|result| W
    W -->|result + task state + Attempt + TaskEvent transaction| PG
    API -->|read persisted TaskEvent| PG
    API -->|SSE replay / Last-Event-ID| B
```

边界说明：

- PostgreSQL Outbox 是可靠待投递记录；NOTIFY 只作唤醒提示，不承载权威任务数据，不保证持久化或重放。
- Worker 的 LISTEN 连接断开后自动重连；通知遗漏由数据库轮询补偿。Dispatcher 自身仍轮询 Outbox，不能由 Worker listener 代替。
- AITask 是执行状态事实来源，Attempt 是每次执行记录，TaskEvent 是追加式事件轨迹；Outbox 仅表达投递生命周期。
- Worker 领取任务与 Dispatcher 领取 Outbox 均使用 `FOR UPDATE SKIP LOCKED`；lease/heartbeat 支持进程中断后的恢复。Provider 网络调用不持有数据库长事务。
- SSE 由 API 从持久化 TaskEvent 提供，支持 Last-Event-ID 续传；SSE 断开不取消后台任务。通知机制与 SSE 连接相互独立。
- Redis/Celery、外部 Broker、Prometheus 指标端点不属于当前 PR-05 首期已交付运行时；如未来采用，须经 ADR 决策。

### 2.4 后端分层

建议采用以下分层：

1. **API Layer**：路由、请求解析、认证上下文、响应格式。
2. **Application / Service Layer**：用例编排、权限校验、事务边界。
3. **Domain Layer**：核心业务规则、实体状态变化和领域约束。
4. **Repository Layer**：抽象数据读写。
5. **Infrastructure Layer**：SQLAlchemy、PostgreSQL Outbox / LISTEN/NOTIFY、独立 Worker、对象存储、模型供应商等具体实现；Redis / Celery 属于未来可评估选项，不是 PR-05 首期前置依赖。

不要求每个简单模块都机械地创建全部层级，但业务规则不能散落在 API 路由、页面组件或 ORM 模型事件中。

---

## 三、用户、组织与权限体系

### 3.1 多租户基本模型

一个用户可以加入多个组织，一个组织可以拥有多个成员。用户在具体组织中的角色通过 Membership 确定。

```text
User
  └── Membership ── Organization
                         ├── Projects
                         ├── Requirements
                         ├── Test Points
                         ├── Test Cases
                         ├── AI Tasks
                         └── Files
```

组织级业务资源必须具有明确的 organization_id。组织上下文不能仅由前端传入的 ID 决定，后端必须验证当前用户是否属于该组织以及是否拥有相应权限。

### 3.2 身份与权限数据

目标模型至少覆盖：

| 数据实体 | 职责 |
| --- | --- |
| User | 用户账号与认证标识 |
| Organization | 组织信息 |
| Membership | 用户与组织的成员关系 |
| Role | 角色定义 |
| Permission | 权限码定义 |
| RolePermission | 角色与权限关联 |
| UserSession | 登录会话与撤销状态 |
| EmailVerificationToken | 邮箱验证 |
| PasswordResetToken | 密码重置 |

最终表名、字段、唯一约束和索引以数据库设计阶段的 ER 图和数据字典为准。

### 3.3 初始角色

第一阶段采用固定角色，不优先建设自定义角色编辑器。

| 角色 | 定位 |
| --- | --- |
| Owner | 组织所有者 |
| Admin | 组织管理员 |
| Test Lead | 测试负责人 |
| Tester | 测试人员 |
| Viewer | 只读成员 |

权限应使用统一权限码，例如：

- organization.read / organization.update
- member.invite / member.remove
- project.read / project.create / project.update / project.delete
- requirement.read / requirement.create / requirement.update
- test_point.read / test_point.generate / test_point.update
- test_case.read / test_case.generate / test_case.update / test_case.export
- ai_provider.read / ai_provider.manage
- prompt.read / prompt.manage

权限码必须结合具体业务操作进一步梳理。不要在业务代码中大量散落诸如 role == "admin" 的硬编码判断。

### 3.4 认证与安全

第一阶段采用邮箱 + 密码认证，至少支持：

- 注册、邮箱验证、登录和退出。
- 密码重置。
- 会话查询和撤销。
- 组织创建。
- 组织成员邀请、移除和角色变更。

安全基线：

- 密码使用 Argon2id 等适当的密码哈希算法保存。
- 不保存明文密码。
- 浏览器认证优先使用安全配置的 HttpOnly Cookie，并处理 CSRF 风险。
- 会话和刷新凭据应支持过期、轮换和撤销。
- 登录、验证邮件和密码重置接口应有频率限制。
- 密钥、密码、Token 和 AI API Key 不得写入普通日志。
- 敏感配置通过环境变量或专用密钥管理方式提供，不提交到仓库。

---

## 四、数据架构与 PostgreSQL 规范

### 4.1 全新数据库策略

V2.0 使用全新的 PostgreSQL 实例或全新的数据库 Schema，按应用启动和部署流程初始化。

数据库初始化流程：

1. 启动 PostgreSQL。
2. 应用执行 Alembic 初始迁移。
3. 执行必要的系统基础数据 Seed。
4. 创建首个管理员账号或引导式初始化组织。
5. 管理员登录后创建组织和成员。
6. 应用开始创建新的业务数据。

Seed 仅用于系统必需的固定数据，例如初始角色、权限码和系统默认配置。不得将旧 SQLite 数据导入 Seed。

### 4.2 数据领域划分

建议将数据模型划分为以下领域。表名为设计阶段候选名称，须在 ER 设计时进一步确认。

#### A. Identity / Organization

- users
- organizations
- memberships
- roles
- permissions
- role_permissions
- user_sessions
- email_verification_tokens
- password_reset_tokens

#### B. Project / Requirement

- projects
- requirement_documents
- requirement_document_versions
- requirement_analyses
- requirement_analysis_questions
- requirement_question_resolutions

需求分析任务的执行记录属于 AI Task 体系；需求分析结果和待确认问题属于需求领域。两者通过明确的业务关联连接，避免将任务运行状态与业务结果混为一张表。

#### C. Testing

- test_point_batches
- test_points
- test_point_versions 或 test_point_history
- test_case_batches
- test_case_batch_items / test_case_test_points
- test_cases
- test_case_versions
- test_case_validation_records

具体实体应根据现有功能盘点结果和目标业务流程决定，不应仅为复刻旧表而创建新表。

#### D. AI Platform

- ai_provider_catalog（Provider 类型目录）
- ai_provider_configs（组织级 Provider 连接与 SecretStore 凭据引用）
- ai_model_configs
- prompt_templates
- prompt_versions
- ai_tasks
- ai_task_attempts
- ai_task_events
- ai_usage_records

AI 领域负责模型配置、Prompt 版本、任务生命周期、执行尝试、事件和用量统计。业务领域保存需求分析、测试点和测试用例等业务结果。

#### E. File / System

- stored_files
- organization_settings
- user_preferences
- audit_logs

文件实体保存组织归属、文件名、对象 Key、大小、类型、上传人和创建时间；文件内容由 MinIO / S3 保存。

### 4.3 数据库设计规范

- 主键优先采用 UUID，具体生成策略统一。
- 时间统一按 UTC 存储，前端按用户时区展示。
- 重要业务表包含 created_at、updated_at；必要时记录 created_by、updated_by。
- 使用外键、唯一约束、检查约束和索引表达数据完整性。
- 组织级关联应防止跨组织引用，必要时使用包含 organization_id 的复合唯一键和外键。
- 对需要追溯的业务对象采用版本表或历史记录，不以无审计的覆盖更新代替版本管理。
- JSONB 仅用于确实需要灵活结构的字段，不把所有业务字段塞进 JSON。
- 数据访问统一经 Repository 或明确的数据访问接口。
- 事务边界由 Application / Service 层控制。
- 所有结构变更通过 Alembic Migration 管理。
- 生产环境禁止依赖启动时自动 create_all 建表。
- Migration 应可审查、可测试，并在发布前验证升级路径。

### 4.4 多租户隔离

组织隔离采用多层防护：

1. 认证层识别当前用户。
2. 组织上下文层确认用户对当前组织的成员关系。
3. 权限层检查当前操作权限。
4. Service 层验证资源归属和业务关系。
5. Repository 层对组织级查询强制应用 organization_id 条件。
6. 数据库约束阻止跨组织关联。
7. PostgreSQL RLS 可作为额外防护，是否启用在安全设计阶段评估。

RLS 不能替代 API 和 Service 层的身份及权限校验。所有涉及组织 ID 的请求都不能盲目信任客户端参数。

### 4.5 版本与审计

需求文档、需求分析结果、测试点和测试用例应具备适当的版本或历史追踪能力。

关键原则：

- 需求文档内容变更后能够识别版本。
- 分析结果记录其来源需求版本和所用 Prompt / 模型配置版本。
- 测试点生成批次记录来源分析和生成上下文。
- 测试用例能够追踪来源测试点和生成批次。
- 质量校验结果应关联明确的测试用例版本，保证校验结论与被校验内容一致。
- 重要管理操作记录审计事件。

不要求所有普通字段变更都复制整行历史；应按业务追溯需要定义版本策略。

### 4.6 文件存储

文件内容存储在 MinIO / S3，PostgreSQL 保存文件元数据。文件下载或预览必须经过权限检查，可使用短时有效的预签名 URL。

文件记录至少需要考虑：

- id
- organization_id
- original_filename
- object_key
- content_type
- file_size
- uploaded_by
- created_at

对象 Key 不应直接暴露为可绕过权限的公开访问地址。

---

## 五、核心业务领域与流程约束

### 5.1 目标业务主链路

```mermaid
flowchart TD
    A[项目管理] --> B[需求文档管理]
    B --> C[需求分析]
    C --> D{是否存在待确认问题}
    D -->|是| E[问题确认与记录]
    E --> F{是否仍有待确认问题}
    F -->|是| E
    F -->|否| G[测试点生成]
    D -->|否| G
    G --> H[测试点管理与必要校验]
    H --> I[测试用例生成]
    I --> J[结构与业务规则校验]
    J --> K[测试用例管理与导出]
```

业务模块应围绕清晰的领域对象和状态变化设计，不能仅以页面为边界组织后端代码。

### 5.2 需求分析与待确认问题

需求分析需要输出结构化分析结果，并能识别需要产品、需求方或测试人员进一步确认的问题。

待确认问题应有独立、可追踪的记录，至少能表达：

- 所属需求分析结果。
- 问题描述。
- 当前确认状态。
- 确认结论或补充说明。
- 确认人和确认时间。

具体状态枚举和字段在领域建模阶段确定。

### 5.3 测试点生成前置条件

**核心业务规则：当需求分析记录中仍存在待确认问题时，不允许执行测试点生成。**

该规则必须由后端 Service 层强制执行，不能只通过前端禁用按钮实现。

测试点生成服务必须读取对应需求分析记录及其问题确认记录，并在创建 AI Task 或开始生成前校验：

1. 分析记录存在且属于当前组织和项目。
2. 分析记录状态允许进入测试点生成。
3. 该分析记录下不存在未解决的待确认问题。
4. 当前用户具有测试点生成权限。
5. 请求引用的需求分析版本与生成上下文一致。

只要仍有待确认问题，服务端应返回明确的业务错误，不创建实际生成任务，也不产生部分测试点结果。应通过 Service 单元测试和 API 集成测试覆盖该规则，并考虑并发确认场景，避免检查与任务创建之间发生状态竞争。

### 5.4 测试用例生成与质量校验

测试用例生成应记录来源测试点、生成批次、Prompt 版本、模型配置和任务执行信息。

生成结果通过必要的自动化质量校验保障基本正确性：

- **生成**：根据符合业务准入条件的测试点产出测试用例。
- **结构校验**：检查必填字段、数据类型、枚举值和输出格式，可使用 Pydantic Schema。
- **业务校验**：检查测试用例与来源测试点的关联、关键字段完整性及必要的业务约束。
- **追溯校验**：确保生成结果能够追溯到来源需求分析、测试点和生成批次。

上述校验属于系统自动执行的数据与业务正确性保障，不构成人工审核或 AI Reviewer 流程。V2.0 当前版本不设置审核通过状态，也不以人工审核通过作为测试用例生成或后续操作的前置条件。

---

## 六、AI Workflow 架构

### 6.1 目标

将模型调用、Prompt 管理、任务状态、执行日志和用量统计统一纳入 AI Platform。AI 任务不依赖浏览器生命周期，页面关闭后任务仍可在服务端继续运行。

### 6.2 主要组件

- **Provider Manager**：模型供应商和连接配置。
- **Model Config Manager**：模型名称、参数和组织级配置。
- **Prompt Manager**：模板、版本、变量和发布状态。
- **Task Manager**：任务创建、状态流转、取消和重试。
- **Dispatcher**：任务路由和队列投递。
- **Worker**：执行模型调用和业务处理。
- **Task Event Publisher**：发布任务状态和进度事件。
- **Usage Tracker**：Token、请求次数和成本估算记录。
- **Audit Logger**：记录关键管理操作。

### 6.3 Provider 抽象

业务服务不应直接依赖特定模型厂商 SDK。统一 Provider 接口应覆盖生成请求、连接验证、响应规范化、用量提取和异常分类等能力。

支持 DeepSeek、OpenAI 及兼容接口等供应商时，应通过 Provider Adapter 扩展，而不是在业务流程中散布厂商判断。

API Key 等凭据必须加密保存或通过安全配置注入，日志中不得输出密钥。

### 6.4 异步任务生命周期

当前 PR-05 首期任务状态以实现和字段字典为准：queued、running、succeeded、partial、failed、cancel_requested、cancelled。不要混用 pending / canceled 等未冻结枚举。

AITask 是执行状态权威记录；Attempt 独立记录每次执行，包含 attempt_no、worker_id、heartbeat_at、lease_until、开始/结束时间和脱敏错误。TaskEvent 以 task_id + sequence_no 追加保存；OutboxEvent 记录可靠投递、claim 次数与 lease，不作为任务状态事实来源。

任务创建事务原子写入业务 Analysis、AITask、初始 TaskEvent、OutboxEvent 和 IdempotencyRecord。Dispatcher 通过 PostgreSQL FOR UPDATE SKIP LOCKED claim Outbox 并提交 lease 后在事务外发布。首期 Publisher 通过 pg_notify 发送轻量唤醒；Worker 使用 LISTEN 接收通知，同时必须轮询 PostgreSQL 作为可靠回退。Worker 领取任务也使用 SKIP LOCKED；重试创建新 Attempt，不覆盖历史。

### 6.5 任务可靠性

必须设计并测试：

- 请求幂等：organization_id + actor_user_id + endpoint_key + idempotency_key；同键不同请求摘要冲突。
- Outbox 至少一次投递、claim 次数上限、lease 到期恢复和 Dispatcher 并发领取保护。
- Attempt heartbeat / lease、Worker 崩溃回收、最大尝试次数和指数退避。
- queued / running 取消语义；Provider 请求可能无法即时中断。
- 任务创建与 Outbox 原子提交；状态变化与 TaskEvent 同事务提交。
- Provider 网络调用在数据库事务之外执行。
- 组织上下文、项目权限和密钥脱敏。

PostgreSQL 是任务状态、投递记录和事件轨迹的权威存储。LISTEN/NOTIFY 只用于唤醒，不提供持久化、确认或重放；数据库轮询保证通知丢失或 listener 断线时仍可发现任务。首期不依赖 Redis/Celery。

### 6.6 SSE 进度推送

FastAPI API 负责向客户端提供 SSE；Worker 不持有浏览器连接。Worker 将事件先持久化为 TaskEvent，API 从 PostgreSQL 按 sequence_no 查询并推送，支持 Last-Event-ID / after_sequence 断点续传，并在空闲连接发送 keep-alive comment。

SSE 连接必须校验用户、组织、项目和任务访问权限。客户端断线不取消任务；重连后按事件游标补读，并重新获取任务快照、按 sequence_no 去重。SSE 与 LISTEN/NOTIFY 是不同通道：NOTIFY 只唤醒 Worker，不直接透传到浏览器。

## 七、前端架构与设计规范

### 7.1 产品体验方向

建议采用专业、现代、克制的 AI SaaS 风格，参考 Linear 的信息组织方式。重点是提升复杂需求、测试点和测试用例数据的阅读与操作效率，而不是堆叠装饰性卡片。

设计原则：

- 清晰的信息层级和导航结构。
- 统一的表格、表单、按钮、弹窗和反馈组件。
- 适中的信息密度，优先保证长文本和复杂数据可读性。
- 统一间距、字号、颜色和状态 Token。
- 明确的加载、空状态、错误、成功和权限不足反馈。

### 7.2 Light / Dark 主题

支持 Light、Dark 和跟随系统三种模式，默认跟随系统。使用统一设计 Token 管理，不以简单反转背景色实现主题。

需覆盖页面、侧栏、导航、表格、表单、弹窗、菜单、Tooltip、Hover、Active、Disabled、错误提示和数据可视化。

### 7.3 状态管理

TanStack Query 管理服务端数据，例如项目、需求、测试点、测试用例和 AI 任务。

Zustand 仅管理必要的客户端状态，例如侧栏状态、主题、临时 UI 状态和当前组织选择。不要把所有服务端数据复制到全局 Store。

### 7.4 页面模块规划

- 登录、注册和密码重置。
- 工作台。
- 项目管理。
- 需求文档与需求版本。
- 需求分析与问题确认。
- 测试点管理。
- 测试用例管理。
- AI 任务中心。
- AI Provider / 模型配置。
- Prompt 管理。
- 组织与成员。
- 个人设置。
- 系统设置。

最终页面清单以现有功能盘点和产品确认结果为准，不因重建而无意删除已有有效能力。

---

## 八、部署与运行架构

### 8.1 独立部署

目标是通过 Docker Compose 在客户服务器或私有环境部署完整系统。

主要服务：

- web
- api
- worker
- postgres
- redis
- minio（或外部 S3）

部署能力应覆盖：

- 环境变量和密钥配置。
- PostgreSQL 初始化和 Alembic 升级。
- 系统基础数据 Seed。
- 首个管理员初始化。
- AI Provider 配置。
- 文件存储配置。
- 日志与健康检查。
- 数据库和对象存储备份恢复。
- 服务升级与回滚说明。

### 8.2 SaaS 扩展

未来可在核心业务系统外增加 SaaS Control Plane，包括组织管理、订阅、套餐、配额和平台运营管理。第一阶段不实施完整计费体系。

未来可按客户隔离要求支持共享数据库、独立数据库、独立服务实例或独立对象存储。具体隔离等级属于后续产品与部署决策。

---

## 九、现有项目资产分析与重建策略

### 9.1 分析原则

现有项目是业务行为和产品能力的参考来源，不是新架构必须沿用的实现模板。

对每项功能和代码资产分类处理。旧系统中存在的审核相关实现仅作为历史源码盘点事实，不代表 V2.0 当前版本继续建设：

| 分类 | 处理方式 |
| --- | --- |
| 业务规则 | 梳理、确认后在新架构实现 |
| AI Prompt | 盘点版本、变量、输入输出和适用流程，评估复用 |
| 核心算法 | 评估正确性、耦合和可测试性，决定复用或重写 |
| UI 页面 | 盘点功能与交互，按新设计系统重建 |
| 数据访问代码 | 不沿用 SQLite 实现，按新 Repository 设计重写 |
| 历史数据库记录 | 不迁移 |
| 静态资源 / 文件 | 单独盘点，按资产价值决定是否重新整理使用 |

### 9.2 重点业务资产

重点分析但不限于：

- 需求分析逻辑和结构化输出。
- 待确认问题的识别、记录和确认规则。
- 测试点生成逻辑及其前置条件。
- 测试用例生成逻辑。
- Prompt 模板和版本。
- 数据校验规则。
- 自动化结构校验和业务规则校验。
- 需求、测试点和测试用例的版本追溯。
- Excel 等导入与导出能力。
- AI 模型配置与调用约束。

### 9.3 旧代码处理

旧系统中与人工审核、AI Reviewer、审核状态及审核权限相关的代码不迁入 V2.0 当前版本；不为其建立新表、API、页面或状态机。自动化 Validator 中具有明确结构或业务正确性价值的规则，可经评估后独立提取并重写。


现有代码中需要重点检查的服务示例：

- `core/requirement_analyzer.py`
- `core/testpoint_generation_service.py`
- `core/testcase_generation_service.py`
- `core/testcase_quality_recheck_service.py`

以上仅为初步盘点入口，最终以指定基线分支实际文件和调用关系为准。不能仅凭文件名推断内部实现。

重建目标结构：

```text
API Layer
    |
Application / Service Layer
    |
Domain Rules
    |
Repository Interfaces
    |
SQLAlchemy Implementations
    |
PostgreSQL
```

旧 SQLite 连接、SQL、Repository 和表结构不作为 V2.0 运行时依赖。

### 9.4 业务资产盘点交付物

进入核心开发前，应形成：

1. 现有页面和功能清单。
2. 业务流程与状态流转说明。
3. 关键业务规则清单。
4. Prompt 与模型调用清单。
5. 关键算法和服务依赖图。
6. 文件导入导出能力清单。
7. 保留、重写、废弃决策表。
8. 新旧功能验收对照表（只对照功能行为，不做历史数据映射）。

---

## 十、实施路线与阶段验收

本项目采用分阶段重建。**不设置旧数据库历史数据迁移阶段。**

### 阶段 0：现有工程与业务资产盘点

工作内容：

- 确认重建基线分支和目录结构。
- 盘点页面、功能、服务、数据访问和外部依赖。
- 梳理业务流程、状态和关键规则。
- 盘点 Prompt、模型配置、导入导出和静态资源。
- 标记保留、重写和废弃项。
- 确认 V2.0 的功能范围和非目标。

交付物：工程结构报告、功能清单、业务规则清单、资产处理清单、风险清单。

验收：每项现有核心功能都有明确处理结论；关键业务规则有可验证描述。

### 阶段 1：目标架构与领域设计

工作内容：

- 模块边界和依赖规则。
- 领域模型和业务流程。
- PostgreSQL ER 图和数据字典。
- 用户、组织和权限矩阵。
- API 模块与接口契约。
- AI Task 状态机和事件模型。
- 文件与密钥管理方案。
- 前端导航、页面结构和设计 Token。

交付物：架构文档、ER 图、数据字典、API 草案、权限矩阵、关键 ADR。

验收：核心实体、模块职责、业务规则和接口边界经过评审；不存在依赖旧数据库迁移才能成立的设计。

### 阶段 2：基础设施与工程骨架

工作内容：

- Monorepo 和代码规范。
- React + Vite + TypeScript 工程。
- FastAPI 工程。
- PostgreSQL 与 Alembic。
- Redis 与 Celery。
- MinIO / S3 接入。
- Docker Compose。
- CI、静态检查和基础测试。
- OpenAPI 文档和客户端类型生成流程。

验收：全新环境可启动所有基础服务；Alembic 可从空数据库完成初始化；前后端可独立运行和构建。

### 阶段 3：身份、组织与权限

工作内容：

- 邮箱注册、验证、登录和退出。
- 会话与密码重置。
- 组织创建与成员管理。
- RBAC 和权限依赖。
- 组织上下文。
- 多租户 Repository 约束。
- 管理员初始化流程。

验收：不同组织之间的数据访问隔离有效；不同角色只能执行授权操作；成员移除和会话撤销符合预期。

### 阶段 4：核心业务后端

工作内容：

- 项目管理。
- 需求文档与版本。
- 需求分析结果。
- 待确认问题及确认记录。
- 测试点批次与测试点。
- 测试用例批次与测试用例。
- 必要的结构校验、格式校验和业务规则校验。
- 导入导出 API。
- 业务版本与审计追踪。

验收：核心业务通过 API 完成闭环；关键规则在 Service 层执行；待确认问题未解决时测试点生成被后端拒绝。

### 阶段 5：AI Workflow

工作内容：

- Provider / Model 配置。
- Prompt 模板和版本。
- Task Manager 与状态机。
- Celery Dispatcher / Worker。
- Task Event 与 SSE。
- 重试、取消、幂等和异常恢复。
- Usage Tracking 与审计。

验收：AI 任务可异步执行；页面关闭后任务继续；重新进入页面可查询权威状态；异常和重试可追踪；组织权限不会因 Worker 执行而丢失。

### 阶段 6：React 前端与端到端流程

工作内容：

- 设计系统和全局布局。
- 登录、组织和成员页面。
- 项目与需求页面。
- 需求分析和问题确认页面。
- 测试点和测试用例页面。
- AI 任务中心。
- Provider / Prompt 设置。
- Light / Dark 主题。
- API 错误、加载和空状态处理。

验收：用户能够通过浏览器完成核心业务流程；前端不承担权威业务规则；权限和状态反馈清晰。

### 阶段 7：质量、部署与发布

工作内容：

- 后端单元与集成测试。
- 前端组件与页面测试。
- 核心流程 E2E 测试。
- 多租户和安全测试。
- AI Worker 故障恢复测试。
- Docker Compose 部署验证。
- 数据库备份恢复验证。
- 文档、升级和运维说明。
- 发布检查与问题清单。

验收：可在全新环境部署、初始化、使用和升级；核心流程及安全测试通过；备份恢复流程验证成功。

---

## 十一、质量保障体系

本章所述质量保障以自动化测试、Schema 校验、格式校验、业务规则校验和安全校验为核心，不建设人工审核或 AI Reviewer 体系。Validator 是自动化正确性检查，不是审核流程。

### 11.1 后端测试

- Domain / Service 单元测试。
- Repository 集成测试。
- API 集成测试。
- 数据库约束测试。
- 认证和权限测试。
- 多租户隔离测试。
- Alembic 空库初始化和升级测试。

### 11.2 前端测试

- 组件测试。
- 页面交互测试。
- 路由和权限展示测试。
- 表单校验测试。
- Light / Dark 主题测试。
- API 加载、空状态和异常状态测试。

### 11.3 AI Workflow 测试

- 正常执行。
- Provider 连接失败。
- 模型超时。
- 重试和退避。
- 取消任务。
- Worker 重启。
- 重复投递与幂等。
- 任务结果提交。
- SSE 断线重连。
- Token 和用量统计。
- 组织上下文传递。

### 11.4 核心业务规则测试

至少覆盖：

1. 需求分析不存在待确认问题时，允许按权限生成测试点。
2. 需求分析存在待确认问题时，禁止生成测试点。
3. 待确认问题全部解决后，重新校验并允许进入生成流程。
4. 测试点生成请求引用无权访问的分析记录时，拒绝请求。
5. 需求分析版本变化后，不能错误地使用过期分析结果生成测试点。
6. 并发确认和生成请求不会绕过前置条件。
7. 测试用例的结构和业务校验结果始终绑定明确版本。

### 11.5 安全测试

- 跨组织读取和修改。
- 跨组织资源关联。
- 文件越权访问。
- AI Task 越权查询和取消。
- Worker 组织上下文丢失。
- 成员移除后的访问撤销。
- 角色权限边界。
- 密码、Session、Token 和 API Key 保护。
- 输入校验、上传文件校验和速率限制。

---

## 十二、Monorepo 目录规划

建议初始目录：

```text
GameTest-AI/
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
│   ├── api/
│   │   ├── app/
│   │   │   ├── api/
│   │   │   ├── core/
│   │   │   ├── modules/
│   │   │   ├── infrastructure/
│   │   │   └── main.py
│   │   └── pyproject.toml
│   └── worker/
│       ├── app/
│       │   ├── tasks/
│       │   └── main.py
│       └── pyproject.toml
├── packages/
│   └── api-client/
├── migrations/
├── deploy/
│   ├── docker/
│   └── compose/
├── scripts/
├── tests/
│   ├── unit/
│   ├── integration/
│   ├── e2e/
│   └── security/
├── docs/
├── .env.example
├── docker-compose.yml
└── README.md
```

目录可随实际实现调整，但应保持业务模块边界和依赖方向清晰。避免把所有业务逻辑集中到一个全局 services 或 models 目录中而失去领域归属。

---

## 十三、关键架构决策记录（ADR）

| 编号 | 决策主题 | 当前结论 |
| --- | --- | --- |
| ADR-001 | 前后端架构 | React + TypeScript / FastAPI |
| ADR-002 | 后端架构模式 | 模块化单体 |
| ADR-003 | 主数据库 | 全新 PostgreSQL |
| ADR-004 | ORM | SQLAlchemy 2 |
| ADR-005 | Schema 版本管理 | Alembic |
| ADR-006 | 多租户 | 从第一天支持组织级隔离 |
| ADR-007 | 认证 | 邮箱 + 密码 |
| ADR-008 | 异步任务 | Celery + Redis |
| ADR-009 | 实时进度 | SSE |
| ADR-010 | 文件存储 | MinIO / S3 |
| ADR-011 | 前端状态 | TanStack Query + Zustand |
| ADR-012 | 主题 | Light / Dark / System |
| ADR-013 | 交付模式 | 独立部署优先，架构预留 SaaS |
| ADR-014 | 工程组织 | Monorepo |
| ADR-015 | 历史数据库内容 | 不迁移，不保留 SQLite 兼容层 |
| ADR-016 | 业务资产 | 保留经确认的业务规则和产品能力，按新架构重写或复用算法 |
| ADR-017 | 测试点生成门禁 | 存在待确认问题时，后端禁止测试点生成 |

ADR 在实现过程中可以补充技术细节，但若要改变以上已确认的基础决策，应先记录原因、影响和替代方案，再进行明确评审。

---

## 十四、V2.0 范围边界与验收标准

### 14.1 本次重建包含

- 独立前端和后端 API。
- 新的 PostgreSQL 数据模型。
- 用户、组织、成员和权限。
- 项目、需求、分析、问题确认、测试点和测试用例流程。
- AI Provider、Prompt 和异步任务体系。
- 文件存储与权限。
- 必要的结构校验、格式校验和业务规则校验。
- 独立部署、初始化、升级、备份和恢复。
- 现有业务能力的盘点、迁移式重实现和验收。

### 14.2 本次重建不包含

- 人工审核体系、AI Reviewer 体系及 Reviewer 人工确认。
- 测试点或测试用例的审核状态机、审核记录、审核页面、审核 API 和审核权限。
- SQLite 历史数据迁移。
- 历史数据库记录清洗、转换和映射。
- 旧数据库兼容层或双写机制。
- 第一阶段微服务拆分。
- 第一阶段完整 SaaS 计费和订阅运营后台。
- 未经评估就复制旧系统的页面结构或数据库结构。

### 14.3 总体验收标准

V2.0 至少满足：

1. 能从空 PostgreSQL 数据库完成 Alembic 初始化。
2. 运行时不依赖旧 SQLite 数据库，不包含历史数据兼容逻辑。
3. 用户、组织和 RBAC 可用，多组织隔离测试通过。
4. 核心需求到测试用例业务闭环可用。
5. 存在待确认问题时，后端阻止测试点生成。
6. AI 任务支持异步执行、状态查询、进度推送、重试和取消。
7. Prompt、模型配置和关键业务结果具备必要追溯信息。
8. 文件访问经过权限控制。
9. 前端支持 Light / Dark / System 主题。
10. 可通过 Docker Compose 在全新环境完成部署和初始化。
11. 备份与恢复流程经过验证。
12. 核心单元、集成、E2E 和安全测试达到发布要求。

验收重点是新系统功能行为、数据完整性和架构质量，不包括旧数据库历史记录数量或内容一致性。

---

## 十五、后续待完成的设计工作

本方案已确定 V2.0 的基础方向，但不代表所有实现细节已经冻结。后续按以下顺序细化：

1. **现有工程盘点**：以 `release/v2.0.0` 为基线，读取实际目录、源码、配置和测试。
2. **业务功能盘点**：确认每个页面、功能、服务、输入输出和业务规则。
3. **业务领域建模**：明确实体、关系、状态机和不变量。
4. **PostgreSQL ER 设计**：从业务需求重新设计字段、约束、索引和版本模型，不以旧表结构为目标。
5. **API 契约设计**：定义资源、请求响应、错误码、分页、权限和任务接口。
6. **AI Workflow 详细设计**：定义任务类型、状态转换、事件格式、重试和恢复机制。
7. **前端信息架构**：定义导航、页面层级、交互规范和设计 Token。
8. **实施拆解**：将阶段拆分为可开发、可测试、可验收的任务。
9. **领域模型与 PostgreSQL 设计**：参见《V2.0 领域模型与 PostgreSQL 数据库设计.md》，作为后续 ER 图、数据字典、API 契约和 Alembic 设计的输入。
10. **核心 API 契约与业务时序**：参见《V2.0 核心 API 契约与关键业务时序设计.md》，作为前后端接口、异步任务、SSE、事务和验收测试的统一基线。
11. **SQLAlchemy 2、Alembic 与 FastAPI 项目骨架**：参见《V2.0 SQLAlchemy 2、Alembic 与 FastAPI 项目骨架设计.md》，作为后端 ORM、数据库迁移、分层结构与运行进程的实施基线。

所有实现决策应能追溯到业务需求、架构决策或明确的技术理由。

---

## 十六、最终目标

GameTest-AI V2.0 将从现有工具演进为具备完整身份与组织体系、规范业务流程、可追溯测试资产、统一 AI Workflow 和独立部署能力的游戏测试 AI 平台。

**核心原则：先理解业务，再设计领域模型；先建立稳定基础设施，再打通核心业务闭环；新数据库从零初始化，不迁移旧数据库内容；保留业务价值，不继承旧架构负担。**

当前文档定义 V2.0 基础架构方向。后续重建工作在 `refactor/v2.0.0-architecture` 分支推进，`release/v2.0.0` 保留为原始基线。

## 第六轮数据与接口冻结基线

- 字段级数据库设计：参见《V2.0 字段级数据字典冻结.md》。
- OpenAPI 3.1 契约：参见 docs/openapi-v2.yaml。
- ORM / Alembic 实施任务：参见《V2.0 ORM 与 Alembic 实施任务拆分.md》。

上述文件作为后续后端实现的冻结输入。未完成 OpenAPI 解析校验和迁移依赖图评审前，不应宣称契约或数据库实现已通过运行验证。


## PR-05 首期异步架构实施校准（2026-12-03）

本轮实现以 PostgreSQL Outbox + `pg_notify` / LISTEN + Polling 为首期机制，和原目标架构中“Redis / Celery”通用技术选型表述区分。首期 Worker 为独立进程入口 `python -m app.ai_platform.worker_process`，与 API 共用镜像和数据库，但独立运行。通知只缩短唤醒延迟；任务可靠性依靠 Outbox lease、SKIP LOCKED、Worker 数据库轮询、Attempt lease/heartbeat 和事务性 TaskEvent。

任务进度通过 FastAPI SSE 读取持久化 TaskEvent，按 sequence_no / Last-Event-ID 恢复；SSE 不是 Worker 到 API 的消息总线。当前已实现 RequirementAnalysis 与 TestPoint（`test_point_generation`）任务执行链路：PR-06 / G6 已交付 TestPoint Executor、ResultWriter，并完成真实 PostgreSQL + Dispatcher / Worker claim / Runtime / Provider Adapter 的一次消费与结果持久化联动；对应 P0 验收及边界见 `docs/implementation/PR-06-测试点生成与质量校验建设记录.md`。TestCase（`test_case_generation`）仍属于后续 PR-07 范围，不能据此声称其 Worker Executor 已交付。CI 已覆盖独立 OS Worker 进程、多 Docker Worker 副本持续运行、单容器 SIGKILL 后替换恢复，以及 12 Worker 同进程并发和 6 Docker Worker × 600 秒多进程 Soak（Backend CI #47106100841、Worker Docker Soak #47112964974）；这些是 PR-05 通用 Worker 证据，不等同于 G6 专项多容器 TestPoint Worker soak / restart。当前仍未完成 CPU/内存/数据库连接池资源饱和、饱和/故障期间吞吐与尾延迟、生产容量、Prometheus 告警联调和生产密钥轮换；这些 CI 证据不等于生产环境验收。

### ADR-008 与 ADR-020 的首期适用关系

架构历史决策表中的 ADR-008（Celery + Redis）保留为原始通用方案记录；PR-05 首期执行边界由后续 ADR-020 明确为 PostgreSQL Outbox + LISTEN/NOTIFY + Polling 与独立 Worker。不得把 ADR-008 的原始选型当作 PR-05 已部署事实。若未来决定引入 Celery/Redis 或其他 Broker，须先按 ADR 流程更新架构与运维基线。
