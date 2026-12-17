# Requirement Analysis 1.0 验收过程与证据记录

- 文档状态：持续更新中的正式验收台账
- 验收对象：Requirement Analysis 1.0（RA1）
- 代码仓库：`pengfei-site/GameTest-AI`
- 当前验收分支：`feature/enable-requirement-analysis-1.0`
- PR：[#16 Enable Requirement Analysis 1.0](https://github.com/pengfei-site/GameTest-AI/pull/16)
- 初始验收基线 HEAD：`69e120ee12a12c5b4a990dd62443c392b88c802e`
- 本次记录更新时最新分支 HEAD：`e6a5f31ed9d16d511e6af130df41d4d5b271fd85`
- 记录原则：只记录已观察到的事实；区分自动化测试、用户本地执行、真实 Provider 评测和浏览器人工验收。未执行标记为待验收，失败证据不得删除或改写为通过。

## 1. 验收依据与范围

### 1.1 权威文档

- [Requirement Analysis 1.0 业务流程与领域规格](../requirements/Requirement-Analysis-1.0-业务流程与领域规格.md)：业务职责、输入输出、Evidence、确认状态及业务流程。
- [Requirement Analysis 1.0 Schema 与 Validator 契约](../requirements/Requirement-Analysis-1.0-Schema与Validator契约.md)：机器可验证结构和校验边界。
- [Requirement Analysis 1.0 Prompt 设计与变量契约](../requirements/Requirement-Analysis-1.0-Prompt设计与变量契约.md)：正式 Prompt 和变量约束。
- [G4-SAMPLE-001 冻结回归基准](../requirements/Requirement-Analysis-1.0-Regression-Baseline-G4-SAMPLE-001.md)：固定样本、哈希和人工核对基准。
- [ADR-022](../decisions/ADR-022-需求分析业务契约版本治理与历史兼容策略.md)：契约身份隔离、历史兼容和执行门禁。
- [PR-05 本地 Provider E2E 手册](../deployment/PR-05-local-provider-e2e.md)：本地 Provider / Worker 环境操作边界。

历史 V2 实施记录与历史 G4 记录仅用于追溯，不作为 RA1 当前执行指南。G4 隔离 Runner 与正式 API / Worker 业务链路是两种不同验收对象，结果分别记录。

### 1.2 本轮验收目标

1. 验证 RA1 Gate 与契约身份约束。
2. 验证正式需求文档上传、文档版本创建及分析任务创建。
3. 验证 Worker 领取并执行正式任务，且 Executor 使用冻结的 RA1 契约身份。
4. 验证 Provider 响应、Schema / Business / Evidence Validator、ResultWriter 和数据库持久化。
5. 验证前端能够读取并展示正式分析结果。
6. 独立执行 G4-SAMPLE-001 真实 Provider 样本回归，评估事实覆盖、未决事项误固化、Evidence 精确性及无依据断言。
7. 核实 Legacy、历史 V2 与 RA1 身份隔离及关键负向路径。

真实 Provider 调用会向所选外部 Provider 发送冻结样本或正式需求内容，并可能产生费用。必须在触发该调用前取得用户针对该次调用的明确确认。模型配置枚举等不发送样本、不调用 Provider 的只读检查，应与真实调用分开记录。

### 1.3 明确不在本轮授权内

- 合并 PR #16。
- 生产环境部署、生产数据库迁移或生产数据修改。
- 未经用户明确确认触发真实 Provider 请求。
- 恢复或重跑历史 G4 run-006 / run-007，或追溯补造 run-001～run-005 的记录。

## 2. 验收总览

| 验收项 | 当前状态 | 证据 / 说明 |
|---|---|---|
| RA1 代码与 Gate 最小改动 | 已提交，待本地核对 | PR #16；验收基线 HEAD 见文档头部 |
| Backend CI | 通过（用户确认） | [GitHub Actions run 49791451580](https://github.com/pengfei-site/GameTest-AI/actions/runs/49791451580)；对应 HEAD `69e120ee12a12c5b4a990dd62443c392b88c802e` |
| 本地分支、工作区与 HEAD 同步核对 | 待验收 | 尚未取得本轮用户终端输出 |
| 本地服务、数据库、Worker 健康检查 | 待验收 | 不推断 Docker 容器当前运行状态 |
| 正式上传 API 与 DocumentVersion | 通过 | Document `ecc5a910-69b2-4542-bccb-e4f0f20487d1`；Version `9c3df26c-2729-4316-85cb-68bb7338b639`；version 1；parse_status `succeeded`；python-docx 1.2.0；1,059 字符、91 段落、1 个表格；SHA-256 `40855aa280fa049e51fadfd90afdccf187e520fe122126b3b8efd8a79adcd337`。通过 curl 保存原始 JSON 并显式 UTF-8 解码的 GET 核验，文件名及正文中文正常；此前乱码是 PowerShell 5.1 自动响应解码显示问题 |
| 正式分析任务创建与 RA1 身份快照 | 待验收 | 尚无本轮任务 ID / 快照证据 |
| Worker + Provider + ResultWriter 正式链路 | 第四次真实调用失败 | Task `59fec73c-2667-4380-b63b-f1f3b9b92bf4`；HTTP 200 响应头已收到，但响应体 0 bytes，ReadTimeout；详见 2026-12-17 记录 |
| 数据库结果持久化与关联核验 | 待验收 | 尚无本轮 SQL / API 读取证据 |
| 前端真实结果读取与展示 | 待验收 | 尚无本轮浏览器验收确认 |
| G4-SAMPLE-001 离线固定回归 | 既有基线已通过 | 仅证明固定模拟响应回归，不证明真实模型质量 |
| G4-SAMPLE-001 真实 Provider 回归 | 待用户明确确认后执行 | 不自动触发 |
| Legacy / 历史 V2 / RA1 隔离负向验收 | 待验收 | 结合本地测试与 API / DB 证据记录 |
| PR 合并与生产发布 | 不在本轮范围 | 需另行明确授权 |

## 3. 过程记录

### 2026-12-16：验收启动与 CI 基线确认

- 验收分支：`feature/enable-requirement-analysis-1.0`。
- PR：[#16](https://github.com/pengfei-site/GameTest-AI/pull/16)。
- 代码验收 HEAD：`69e120ee12a12c5b4a990dd62443c392b88c802e`。
- 改动范围：启用 RA1 Gate；保留仅允许 `requirement-analysis-1.0` 的身份约束；补充 Gate 启用状态及拒绝其他身份的测试；修正仍断言 Gate 关闭的旧测试。
- CI：用户确认 Backend CI 通过；对应 Actions run [49791451580](https://github.com/pengfei-site/GameTest-AI/actions/runs/49791451580)。
- 本条证据只证明该 HEAD 的 Backend CI 通过，不代表本地 E2E、真实 Provider、前端浏览器或生产验收通过。
- 本地工作区、容器、数据库和 Worker 状态尚未取得本轮执行证据。
- **本阶段结论：** 代码 CI 门禁通过；进入本地正式链路验收准备。尚不能宣布 RA1 端到端验收通过。


### 2026-12-16 — 正式需求文档创建与 DOCX 上传

- 执行环境：用户本地 Windows PowerShell 5.1；本地 E2E API `http://127.0.0.1:8000`。
- 目标项目：`DeepSeek E2E e5b6b276ed`；project_id `30e75535-c1a4-452f-a4fd-3ef7f89955e2`；organization_id `0a729237-fbb5-410e-a627-a1835c9caee5`。
- 操作授权：用户明确授权仅创建需求文档记录并上传 DOCX；未授权创建分析任务或触发 Provider。
- 输入文件：`游戏功能策划案：每日签到系统.docx`（用户本地路径）；原文件大小此前只读检查为 13,578 bytes。
- Document ID：`ecc5a910-69b2-4542-bccb-e4f0f20487d1`。
- Version ID：`9c3df26c-2729-4316-85cb-68bb7338b639`；version_no `1`。
- 上传响应：`parse_status=succeeded`；parser `python-docx` version `1.2.0`；`content_type=application/vnd.openxmlformats-officedocument.wordprocessingml.document`。
- 解析元数据：`character_count=1059`、`paragraph_count=91`、`table_count=1`；content SHA-256 `40855aa280fa049e51fadfd90afdccf187e520fe122126b3b8efd8a79adcd337`。
- 异常：API 响应的 `original_filename` 显示为乱码（`娓告垙鍔熻兘绛栧垝妗堬細姣忔棩绛惧埌绯荤粺.docx`）。解析成功不等于原始文件名编码正确；需通过只读 GET / DB 记录核实并定位编码发生层，不要重传或创建重复文档。
- 结论：文档创建、文件上传及 DOCX 解析成功；文件名编码问题待核实。该步骤不包含分析任务创建，也没有本轮 Provider 请求证据。
- 下一步：只读核验 document/version API 返回及持久化文件名；确认后再单独请求用户授权创建 RA1 分析任务。


### 2026-12-16 — DocumentVersion 原始 UTF-8 响应核验

- 对象：document `ecc5a910-69b2-4542-bccb-e4f0f20487d1`；version `9c3df26c-2729-4316-85cb-68bb7338b639`。
- 方法：使用 `curl.exe` 保存 GET 原始 JSON 响应，再通过 .NET `UTF8.GetString` 显式解码；只读操作。
- 结果：`original_filename` 正确显示为“游戏功能策划案：每日签到系统.docx”；`extracted_text` 中文正文正常显示。
- SHA-256 与上传响应一致：`40855aa280fa049e51fadfd90afdccf187e520fe122126b3b8efd8a79adcd337`。
- 结论：文件名及提取正文未损坏；此前 `Invoke-RestMethod` 输出乱码属于 PowerShell 5.1 响应字符集解码/显示问题。关闭文件名编码异常，不重传、不创建新版本。
- 正式文档创建、DOCX 上传、版本持久化及解析验收通过。尚未创建分析任务，尚无本轮真实 Provider 调用。

## 4. 后续逐次执行日志模板

每次执行后追加新条目，不覆盖既有日志：

### YYYY-MM-DD HH:mm（时区）— 验收步骤 / 编号

- 执行环境：
- 分支 / HEAD：
- 操作目的与命令（脱敏）：
- 输入样本标识及 SHA-256（如适用）：
- 实际结果：
- 关键 ID：document_id / version_id / task_id / analysis_id / provider_request_id（按实际情况填写）
- Provider / model / 参数 / token 用量 / finish reason / 耗时（仅真实调用时填写；未知项明确写未知）：
- 自动化测试或 SQL 核验：
- 证据位置：Actions URL、脱敏终端输出、API 响应摘要或浏览器验收说明：
- 结论：通过 / 失败 / 阻塞 / 待验收
- 缺陷与下一步：

不得在仓库提交 API Token、Provider Secret、原始策划文档、未脱敏需求正文或完整模型输出。涉及真实样本的公开记录仅保留样本编号、哈希、脱敏指标和必要运行元数据。

## 5. 验收关闭条件

只有在本记录中所有适用的必需项目均有可复核证据，且阻断性问题关闭后，才能给出对应范围的验收结论。必须分别给出：
- 自动化质量门禁结论；
- 正式 API / Worker 端到端结论；
- 真实 Provider 样本质量结论；
- 前端真实浏览器验收结论。

某一项通过不得替代其他项目。若因环境或外部 Provider 原因无法执行，应保留阻塞状态和证据，不得将其折算为通过。


## 6. 文档基线差异（待同步）

本次启动核对发现，部分既有文档保留了 Gate 启用前的状态描述：

- 《Requirement Analysis 1.0 业务流程与领域规格》说明正式创建路径仍 fail-closed，并写明正式创建返回 422。
- 《G4 真实需求样本与模型质量验收记录》第 10 节仍记录 `REQUIREMENT_ANALYSIS_CONTRACT_ENABLED=False`。
- 本轮代码验收基线 `69e120ee12a12c5b4a990dd62443c392b88c802e` 已将 Gate 常量设为启用，Backend CI 对应测试通过（见第 2、3 节）。

以上是文档状态与当前代码状态之间的待同步差异，不得把旧文档中的 Gate 关闭状态当作当前代码事实。也不得仅凭 CI 通过就宣称本地运行时已完成验证。待本地 Gate / API 检查取得证据后，再按实际结果修订正式规格和 G4 当前状态段；历史过程与旧状态应保留为带日期的历史记录，不静默覆盖。


### 2026-12-17 02:02 UTC — 正式 RA1 第四次真实 Provider 调用失败

- 执行环境：用户本地 Windows / Docker Compose E2E；项目 `DeepSeek E2E e5b6b276ed`。
- 分支 / HEAD：`feature/enable-requirement-analysis-1.0`；本次记录更新时本地 HEAD 为 `e6a5f31ed9d16d511e6af130df41d4d5b271fd85`。任务执行发生在最新诊断元数据补丁部署之前。
- 输入样本：Document `ecc5a910-69b2-4542-bccb-e4f0e20487d1`；Version `9c3df26c-2729-4316-85cb-68bb7338b639`；SHA-256 `40855aa280fa049e51fadfd90afdccf187e520fe122126b3b8efd8a79adcd337`。
- 配置身份：Organization `0a729237-fbb5-410e-a627-a1835c9caee5`；Project `30e75535-c1a4-452f-a4fd-3f7f89955e2`；Provider Config `dc16d119-5954-4b5b-aca7-3bd8521f874f`；Model Config `18fb7271-9fa7-4c84-85f2-192f72f8d4f2`（`deepseek-flash`）；正式 RA1 Prompt Version `5f256328-07b4-4102-bc8f-119d877157ca`。
- 请求参数：`max_tokens=34000`、`temperature=0.1`、`response_format=json_object`；`analysis_contract_version=requirement-analysis-1.0`；`analysis_schema_version=1.0`；`project_context_sources=[]`。本次任务只产生 1 个 attempt。
- Analysis ID：`d4284305-f0b8-422d-b2a6-229990d15483`；Task ID：`59fec73c-2667-4380-b63b-f1f3b9b92bf4`；Attempt ID：`518c6ed1-677b-40c0-b57d-66120afeafc4`。
- API 创建结果：HTTP 202，任务进入队列；Analysis revision 4，`is_current=true`。数据库确认任务绑定上述 Model Config 和 Prompt Version。
- 实际执行结果：Task `failed`；`error_code=PROVIDER_UNAVAILABLE`；诊断阶段 `provider_http_response_body_timeout_no_bytes`；异常类型 `ReadTimeout`。开始时间 `2026-12-17 02:02:51.992459+00`，结束时间 `2026-12-17 02:03:52.316789+00`（UTC）。
- 传输证据：Worker 日志记录 HTTP `200 OK`；响应头约 274.75 ms 收到；请求总耗时约 60,276.71 ms；响应体收到 0 bytes；`Content-Length` 未提供；Provider request ID 未取得；响应体未完成。没有进入 JSON 解析或 Schema / Business / Evidence Validator 阶段的证据。
- Attempt：仅 1 次；Worker ID `local-provider-e2e-worker`；`result_write_failed=false`。未发生自动重试。
- 诊断边界：证据能确认响应头已到达、响应体首字节等待超时；不能据此断定故障来自 DeepSeek 服务端、代理或网络中间环节。
- 结论：第四次正式 RA1 真实 Provider 调用失败。不得记为模型质量评测通过，也不得将其与 G4-SAMPLE-001 独立真实样本回归混为一项。

### 2026-12-17 — Provider 响应传输诊断元数据补丁与本地 Worker 部署核验

- 代码提交：`243aa9bc289068a2e04f20c54581c7051e0c2e12`（安全传输元数据）；`e6a5f31ed9d16d511e6af130df41d4d5b271fd85`（测试覆盖）。
- 改动范围：为 Provider 响应记录 HTTP 版本及白名单响应头诊断；白名单仅包括 `content-type`、`transfer-encoding`、`content-encoding`、`server`、`date`。不记录 Cookie、Authorization 或任意响应头。
- 测试：用户本地执行 `backend/tests/test_provider_adapters.py`，结果 `21 passed in 0.83s`；用户确认 GitHub CI 通过。CI 运行 URL / run ID 未在本次记录中取得，故不补写。
- 本地容器部署：用户确认本地 Git HEAD 为 `e6a5f31ed9d16d511e6af130df41d4d5b271fd85`；仅重建并强制重新创建 Compose `worker` 服务（profile `runtime`，build context `backend`，Dockerfile `Dockerfile`），未重建 API 或 PostgreSQL。
- 运行代码核验：容器内 `OpenAICompatibleAdapter` 源码检查 `response_http_version=True`、`response_header_diagnostics=True`。
- 运行状态核验：Worker 启动日志为 `AI worker process started`；`ai_worker_heartbeats` 中 `local-provider-e2e-worker` 状态 `active`，进程 ID 1；新启动时间 `2026-12-17 02:20:17 UTC`，最后心跳 `2026-12-17 02:20:57 UTC`。
- 队列核验：`ai_tasks` 共 4 条，全部 `failed`；无 queued / retrying / pending / running 任务；`ai_task_attempts` 共 4 条，全部 failed。
- 结论：诊断补丁的本地测试、CI（用户确认）、Worker 镜像重建、运行源码字段核验及 Worker 心跳核验通过。该补丁仅增加诊断观测，不构成第四次故障已修复的证据。
- 后续：第五次真实 Provider 调用尚未执行，必须取得用户针对该次请求的明确确认；调用前保持 Prompt、Schema、Model Config 和超时参数不变，并记录新增传输诊断字段。PR #16 尚未合并，未生产部署。
