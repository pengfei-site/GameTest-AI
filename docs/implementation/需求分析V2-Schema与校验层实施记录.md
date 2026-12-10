# 需求分析 V2 Schema 与运行链路实施记录

- 当前状态：V2 运行链路已提交工作分支；G1 数据库迁移静态审查完成，等待真实 PostgreSQL 升级/降级验收
- 工作分支：`feature/requirement-analysis-v2-contract`
- 基线分支：`refactor/v2.0.0-architecture`
- 当前生产默认 Schema：`1.0`
- V2 候选 Schema：`2.0`（未启用）
- 最新已知实现提交：`8ebdcabb34158ae60898356c7290a116d666f866`
- 设计文档：[需求分析 Prompt V1 → V2 字段迁移与 Schema 契约](../requirements/需求分析Prompt-V1到V2迁移与Schema契约.md)
- 架构决策：[ADR-022：需求分析 Prompt V1 → V2 契约、兼容与启用策略](../decisions/ADR-022-需求分析Prompt-V1到V2契约兼容与启用策略.md)
- Prompt 文档：[需求分析 Prompt V2 正式文本与变量契约](../requirements/需求分析Prompt-V2文本与变量契约.md)

## 文档职责与决策依据

本文件记录实现范围、文件清单、验证证据和未完成事项；架构级兼容策略、Question 元数据保真要求及 V2 启用门禁以 ADR-022 为准。字段和 Prompt 细节分别由 requirements 下两份规格维护。

## 已完成实现

### V2 Schema 与 Prompt 资产

- [x] V1 → V2 字段迁移对照表。
- [x] V2 Pydantic 严格模型和 Draft 2020-12 JSON Schema。
- [x] 数值范围与 operator 一致性校验。
- [x] 编号唯一性、问题规则引用、警告对象引用校验。
- [x] 原文证据片段校验器。
- [x] Schema / Pydantic 结构一致性测试及非法字段、引用、范围、虚构证据等负向测试。
- [x] V2 System Prompt / User Prompt 常量、变量契约及 Prompt 资产测试。

### Executor、ResultWriter 与 Question 元数据保真

- [x] RequirementAnalysisTaskExecutor 根据冻结执行快照中的 `analysis_schema_version` 分流；`1.0` 保持 V1 解析行为，`2.0` 使用 V2 Prompt、严格 Schema 校验和原文证据校验；未知版本拒绝执行。
- [x] V2 的 `question_id` 映射到现有业务字段 `question_key`，并保留 `question_type`、`related_rule_ids`、`source_text`、`impact`、`suggested_resolution`。
- [x] ResultWriter 在持久化边界再次校验 V2 Schema、问题结构和原文证据，并写入全部问题元数据。
- [x] RequirementQuestion ORM、RequirementService、Requirements API 与前端只读展示已扩展对应字段。
- [x] 新增 Alembic revision `0017_requirement_question_v2`，为历史问题记录增加兼容字段。
- [x] 新增 Executor 映射/证据拒绝测试、ResultWriter 元数据持久化测试和前端展示测试。

## G1：数据库迁移静态审查

审查对象：`backend/alembic/versions/0017_requirement_question_v2_metadata.py`、`0016_auth_refresh_sessions.py`、`0015_project_restore_state.py`、`RequirementQuestion` ORM 模型、`Base.metadata` 命名约定及 Backend 测试目录。

### 静态审查结果

- [x] **迁移链关系**：`0017_requirement_question_v2` 的 `down_revision` 指向 `0016_auth_refresh_sessions`；`0016` 指向 `0015_project_restore_state`；`0015` 指向 `0014_test_cases`。静态文件检查未发现该链新增分支或第二个 head 的迹象；仍需在本地执行 Alembic history/heads 命令确认完整图。
- [x] **字段映射**：新增 `question_type`（VARCHAR(40), nullable）、`related_rule_ids`（JSONB, NOT NULL, 默认空数组）、`impact`（VARCHAR(20), nullable）、`suggested_resolution`（TEXT, nullable），与 ORM 列定义一致。
- [x] **历史数据兼容**：三个描述性元数据列允许 NULL；`related_rule_ids` 添加时提供 `'[]'::jsonb` server default，使既有记录可获得空数组，不要求伪造分类、影响或建议值。
- [x] **约束命名**：ORM 的 `Base.metadata` 使用 `ck_%(table_name)s_%(constraint_name)s` 命名规则；0017 显式创建的三个 CHECK constraint 名称与 ORM 最终名称一致。
- [x] **约束语义**：分类和影响值域与 ORM 一致；JSONB 列要求顶层类型为 array。数组元素的字符串类型由 V2 Pydantic 契约校验，数据库约束本身不逐项校验数组元素类型。
- [x] **降级顺序**：先删除 CHECK constraints，再删除列；静态顺序正确。
- [ ] **Alembic 实际图验证**：尚未执行 `alembic history` / `alembic heads`。
- [ ] **PostgreSQL 升级/降级验证**：尚未在隔离 PostgreSQL 测试库执行。
- [ ] **迁移专属测试**：当前 Backend 测试目录未发现专门覆盖 revision 0017 升级、降级及历史行默认值的迁移测试；需要在后续数据库验收阶段补齐。
- [ ] **降级数据影响确认**：降级会删除四个新列，因此一旦产生 V2 问题元数据，执行 downgrade 将永久丢弃这些元数据。该行为是当前迁移的结构性回滚结果，生产环境不得把 downgrade 当作无损回滚。

### G1 结论

静态审查未发现 0017 的字段定义、历史数据默认值、约束命名或降级操作顺序存在静态阻断问题。G1 仅表示静态代码审查通过，不代表 PostgreSQL 执行通过；在完成隔离数据库升级、数据兼容断言、降级及再次升级验证前，不得将迁移标记为运行验收通过。

## 验证记录与限制

- 已有 V2 Schema / Prompt 单元测试，以及 Executor/ResultWriter 的 V2 链路测试；这些测试尚不能替代真实数据库迁移测试。
- GitHub 上已确认实现提交存在；该提交关联的 Push Workflow 仅有 Shell Script Line Endings 成功记录，不能作为 Backend、Frontend 或 PostgreSQL 验收证据。
- 本工作分支未触发 Backend CI：仓库 Backend CI 的 push 触发分支限定为 `refactor/v2.0.0-architecture`，pull_request 触发要求目标分支为该主线；当前尚未创建 PR。
- Ruff、Mypy、完整 pytest、Frontend Vitest/TypeScript build 均需以实际执行结果为准；未取得结果前不标记通过。
- 尚未执行真实模型调用，也未使用可追溯的真实需求原文完成 V1/V2 同样本质量对比。Legacy V1 测试中的 Schema 示例不能替代原始需求样本。

## V2 启用边界

- V1 默认版本保持 `1.0`，不得替换或改变现有 V1 执行路径。
- V2 当前只是候选能力；只有请求明确指定 `analysis_schema_version=2.0` 且 Prompt 文本、变量契约、输出 JSON Schema 完全匹配时才允许创建对应任务。
- 当前没有注册或激活新的数据库 Prompt Version；在 Backend/Frontend 测试、真实 PostgreSQL 迁移、运行链路和真实样本验收完成前，不启用 V2。
- 前端当前仅支持读取和展示 V2 问题元数据；澄清事件编辑交互不属于本次交付。

## 后续验收顺序

1. G2：Backend Ruff、Mypy、相关测试与完整 pytest。
2. G3：Frontend Vitest 与 TypeScript build。
3. G4：隔离 PostgreSQL 执行 Alembic 升级、历史数据兼容断言、降级、再次升级，并补充迁移专属测试。
4. G5：验证 V1/V2 Executor → ResultWriter → ORM → API → 前端的数据保真。
5. G6：真实需求样本与模型验收、文档最终同步；之后再评估 V2 Prompt Version 注册和启用。

任何阶段均不得在未获得真实执行证据时标记通过。


## PR-11：首轮 CI 失败定位与修复记录

首轮 GitHub Actions 运行：`48479443520`（Backend CI）、`48479443559`（Frontend CI）、`48479443587`（PostgreSQL 16.16 E2E Role Isolation Drill）。Staging Compose Validation（`48479443534`）与 Shell Script Line Endings（`48479443646`）通过。

### 已确认根因与本轮修复

- Backend CI：Ruff format 检查指出 6 个 Python 文件存在纯格式差异；按 Ruff 输出逐项修正，不改动业务逻辑。首轮因此未执行后续 Ruff、Mypy、Alembic 与 pytest；修复后必须以新 CI 结果确认。
- Frontend CI：V2 问题文本与编号 `Q001 ·` 位于同一标题节点，原测试使用完整纯文本精确匹配，导致 Testing Library 无法匹配。改为按标题角色和问题文本正则匹配，验证真实可访问标题，不更改页面行为。
- PostgreSQL Role Isolation：工作流在 PR 分支执行 `alembic upgrade head`，当前分支 head 已包含 `0017_requirement_question_v2`，但基线及回滚断言仍固定要求 `0016_auth_refresh_sessions`。34 张表、11 个函数、13 个触发器、75 个外键等对象清单断言均已通过。将两个 revision 断言更新为当前分支真实 head `0017_requirement_question_v2`，不放宽其他对象和权限断言。

### 修复提交后的验收状态

以上变更仅完成代码修复与工作流断言对齐；在新一轮 GitHub Actions 完成前，不标记 Backend、Frontend 或 PostgreSQL 验收通过。V2 仍未启用，PR 不合并，生产数据库不执行迁移。


### CI 复验补充

- GitHub Actions 自动格式化提交 `cc4cece82cecedeaa0bdc4fbc26fcbc1da255520` 已按仓库现有 Prettier 配置格式化 `frontend/src/RequirementsPage.test.tsx` 与 `frontend/src/RequirementsPage.tsx`。对应 Push Frontend CI 的 lint、typecheck、Vitest、Prettier、build 和开发服务器 smoke test 均通过；Chromium 浏览器验收结果以该运行最终结论为准。
- PR 复验的 PostgreSQL 16.16 E2E Role Isolation Drill 已通过，证明 `0017_requirement_question_v2` 作为当前基线 head 的修正有效。
- Backend Ruff 复验仅剩 `tests/test_requirement_analysis_v2_schema.py` 一处断言换行格式差异，按 Ruff 输出修正；随后继续观察 Mypy、Alembic 与 pytest 结果。
- 临时为 feature 分支开放 Frontend CI push 触发的配置现已恢复为仅在架构主线 push 时运行；不会保留临时分支触发规则。


- Backend CI 复验的 Ruff format 已通过；Ruff lint 新发现 V2 Prompt 多行字符串中 14 处 E501（Unicode 显示宽度导致的长行）。已仅调整 Prompt 段落换行，保持语句、字段、约束和指令内容不变；待新 CI 复验 Ruff/Mypy/pytest。

- Backend Ruff lint 复验确认 V2 Schema 模块存在一个未使用的 `re` 导入（F401），已移除；此前 Prompt 长行 E501 已清除。下一轮 CI 将继续验证 Mypy、Alembic 与 pytest。

- Backend Mypy 首轮复验发现 `execution.py` 中 V1 问题映射的局部字典推断过窄，以及 ResultWriter 对 `question_no` 的 `object` 值直接转整数。已为 V1 局部字典声明统一值类型，并在持久化前执行整数类型校验；待 CI 复验。

- DB-14 非空 PostgreSQL 迁移矩阵首轮执行到最后的 revision 断言时，确认脚本 `backend/scripts/verify_db14_migration_matrix.py` 仍将升级终点固定为 `0016_auth_refresh_sessions`。该矩阵实际执行 `alembic upgrade head`，因此现已将预期终点与注释同步到 `0017_requirement_question_v2`；历史数据有效升级、无效来源链拒绝与事务回滚断言均保留，待 CI 复验。

- Backend CI 最后一项 Docker Worker 容器重启恢复 E2E 失败，根因为测试夹具仍传入已废弃的 `analysis_schema_version="v1"`，而当前契约要求 `1.0`。已将夹具修正为正式 V1 版本标识；Worker 恢复、Outbox 重放及 Attempt lease 超时断言未作修改，待 CI 复验。


## PR-11 首轮 CI 失败修复：最终验收结果

最终验收提交：`cfc3bbede5126d126fc65d102bdac956101184d6`。以下五项工作流均针对该提交完成，结论全部为 success：

- Backend CI：`48482702885`。Ruff format（104 files）、Ruff、Mypy（66 source files）、Alembic 空数据库升级均通过；单元/API 测试 `199 passed, 2 skipped`；DB-14 非空 PostgreSQL 迁移矩阵通过（有效历史升级成功、无效来源链拒绝且回滚）；Docker Worker 容器重启恢复 E2E `4 passed`，并完成额外恢复验收 `1 passed`。
- Frontend CI：`48482702874`。Lint、Typecheck、Vitest、Prettier、生产构建、Vite smoke test、真实 Chromium authentication lifecycle smoke 全部通过。
- PostgreSQL 16.16 E2E Role Isolation Drill：`48482702868`，forward / rollback 全流程通过。
- Staging Compose Validation：`48482702862`。Compose/Caddy 验证、镜像构建、Staging PostgreSQL roles/migrations/ACL、数据库与文件卷备份及隔离恢复、Web 容器 smoke test 全部通过。
- Shell Script Line Endings：`48482702872`，通过。

### 最终状态与边界

PR #11 仍为 Draft、未合并；feature 分支相对 `refactor/v2.0.0-architecture` ahead 21 / behind 0。临时 Frontend CI push 分支过滤已恢复为仅架构主线。V1 仍为默认 Schema，V2 尚未启用；未执行生产数据库迁移、未激活 V2 Prompt Version，也未合并到架构主线。


## G2：0017 Alembic Migration 真实 PostgreSQL 专项验收

状态：**G2 通过。** 真实 PostgreSQL 专项脚本及同一提交的全部五项 GitHub Actions 工作流均已完成，结论全部为 success。

### 本轮新增

- 新增 `backend/scripts/verify_requirement_question_0017_migration.py`，使用 CI 提供的 PostgreSQL 连接配置创建独立临时数据库（名称带 `gametest_ai_0017_` 前缀），不复用、不清空 Backend CI 主数据库。
- 在临时数据库中建立 revision `0016_auth_refresh_sessions` 对应的最小历史 Question 表结构，并插入一条升级前已存在的历史问题记录；随后通过真实 Alembic 命令执行 `upgrade head`，不是 mock migration 或 SQLite 测试。
- 验证升级后 revision、四个字段、旧字段/旧记录保留，以及 `related_rule_ids` 的 JSONB 空数组默认值；验证三个描述性字段保持 NULL。
- 验证 PostgreSQL 拒绝非法 `question_type`、非法 `impact`、非数组 JSONB 和 NULL 的 `related_rule_ids`；并验证合法 V2 元数据可正常写入。
- 验证 `downgrade 0016_auth_refresh_sessions` 后四个 V2 字段被删除、旧 Question 字段与记录仍保留；再次升级后旧记录的 V2 元数据回到 NULL / 空数组默认值。
- 临时数据库在脚本退出时终止连接并删除；不触碰生产数据库或 Staging 数据库。
- Backend CI 新增独立步骤执行该脚本，作为 0017 的真实 PostgreSQL 验收入口。

### 验收边界

该专项测试有意隔离 0017 的迁移增量：历史表采用与 0016 中 `requirement_questions` 旧列一致的最小结构，避免为测试构造整套组织、项目、用户和需求分析业务种子数据。它能验证 0017 的真实 PostgreSQL DDL、约束、默认值、历史行兼容及 downgrade/re-upgrade 行为；它不替代 Backend CI 已有的完整 Alembic 空库升级，也不声称验证了生产数据库中的真实历史数据分布。

降级会永久删除四个 V2 元数据列及其值。专项脚本明确验证此数据损失边界；因此生产环境不能把 0017 downgrade 作为无损回滚方案。

### G2 最终验收结果

最终验收 Head：`2ff9a03d71a20b849355e3646d523f107ece1b11`。

- Backend CI：`48485134302`，completed / success。Ruff format、Ruff、Mypy、Alembic 空库升级、Migration 0017 真实 PostgreSQL 专项验收、Unit/API 测试、DB-14 非空迁移矩阵、Docker Worker 镜像构建、隔离数据库准备、Docker Worker 容器重启恢复 E2E，以及 Job 清理步骤全部成功。
- Frontend CI：`48485134280`，completed / success。
- PostgreSQL 16.16 E2E Role Isolation Drill：`48485134300`，completed / success。
- Staging Compose Validation：`48485134273`，completed / success。
- Shell Script Line Endings：`48485134393`，completed / success。

Migration 0017 专项步骤在 Backend CI Job 第 14 步成功；其后的 Unit/API 测试、DB-14 迁移矩阵、Docker Worker E2E 及容器清理均继续完成并成功。Backend CI 整体 Job 与 PowerShell runtime parse Job 均为 success。五项工作流全部针对上述同一 Head SHA。

**G2 验收结论：通过。** 本结论限于隔离 PostgreSQL 中 0017 migration 的 DDL、约束、默认值、历史行兼容和 downgrade/re-upgrade 行为，不等同于生产数据库迁移授权，也不证明生产数据已完成迁移。

### 最终状态与边界

PR #11 仍为 Draft、未合并；V1 仍为默认 Schema，V2 尚未启用；未激活 V2 Prompt Version，未执行生产数据库迁移。downgrade 会删除 V2 元数据列和值，不能作为无损回滚。
