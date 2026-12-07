# E2E PostgreSQL Role Isolation 实施记录

> 本文从 `backend/scripts/postgres/e2e/README.md` 迁移而来，集中记录 PostgreSQL E2E 环境的角色隔离实施、执行证据、验收结果、故障处理与遗留事项。可执行脚本及其运行入口仍保留在 `backend/scripts/postgres/e2e/`。

Status: **2026-12-07 acceptance snapshot:** PostgreSQL Runtime role isolation and catalog verification passed; API Runtime database identity passed; Worker process startup, Worker Runtime database identity, active heartbeat refresh, notification database session, one dispatched Outbox event, and one succeeded `requirement_analysis` task were observed locally. Full per-task-type polling and a fresh Outbox dispatch smoke test remain open. The initial Worker startup failure caused by malformed Base64 secret configuration is historical and was superseded by the later successful startup observations. Backend CI #47809686425 passed on the architecture branch, including lint/type checks, Alembic empty/non-empty migration checks, the full pytest suite, and Docker Worker restart-recovery E2E. The corrected three-task-type routing test also passed locally (1 passed, 2.32s).

**Runbook authority:** the current role split and execution order near the top of this file are authoritative. Later dated execution records preserve historical names, commands, and next-gate statements from earlier phases; do not execute those historical next-gate instructions in place of the current sequence. These files are an operational package for the existing Docker PostgreSQL database `gametest_ai_e2e`. They do not create, migrate, or modify any database until an operator explicitly runs them.

## Safety boundary

- Never run `docker compose down -v`, `docker volume prune`, or delete the PostgreSQL named volume.
- Take and verify a PostgreSQL backup before any write phase.
- Stop API, Worker, migration jobs, and all other E2E writers before ownership/ACL changes.
- The original gametest_e2e identity is the PostgreSQL cluster bootstrap superuser. Do not attempt to remove its SUPERUSER attribute; it will be renamed to postgres and locked with NOLOGIN. A new, ordinary gametest_e2e login is the application Runtime.
- Keep a separately authenticated cluster administrator session. Do not put passwords in these files, shell history, or Git.
- The observed 2026-12-07 E2E baseline is PostgreSQL 16.16; 33 ORM business tables plus `alembic_version` (34 ordinary tables), 128 indexes, 228 constraints, 75 validated foreign keys, 11 public functions, 13 enabled user triggers, no sequences, and revision `0016_auth_refresh_sessions`. At the original baseline, all 34 tables and 11 functions were owned by gametest_e2e; the local ownership-transfer phase has since moved them to gametest_e2e_owner.

## Bootstrap identity split and replacement Runtime (2026-12-07)

The failed legacy-role demotion exposed a PostgreSQL bootstrap-superuser restriction. The old gametest_e2e role cannot have SUPERUSER removed. The approved correction is a rename-and-replace transition:

| Identity | Final name | Final purpose |
|---|---|---|
| Existing bootstrap superuser | postgres | Protected cluster bootstrap identity; remains SUPERUSER, becomes NOLOGIN |
| Recovery administrator | gametest_admin | Separate LOGIN SUPERUSER NOINHERIT recovery/maintenance identity; unchanged |
| Object owner | gametest_e2e_owner | NOLOGIN owner of database/schema/business objects; unchanged |
| Migrator | gametest_e2e_migrator | LOGIN migration identity; SET ROLE to Owner, no automatic inheritance; unchanged |
| New application role | gametest_e2e | LOGIN Runtime; NOINHERIT, no elevated attributes, exact 33-table ACL |

The PostgreSQL role rename preserves the original role object/OID, so ownership and ACL references follow the renamed bootstrap identity. PostgreSQL clears an MD5-encrypted password verifier when a role is renamed; the bootstrap account is intended to become NOLOGIN, but if emergency rollback must restore LOGIN, first set a new password interactively with psql \\password postgres. The rollback script fails closed if no password verifier exists. 04_apply_runtime_acl.sql therefore explicitly revokes the inherited old Runtime grants from postgres before granting the same 33-table matrix to the newly created gametest_e2e role. The bootstrap identity is not demoted; 06_demote_legacy_runtime.sql is retained as the historical filename but now only sets postgres NOLOGIN after checking the replacement Runtime and database ownership.

**Local state (updated 2026-12-07):** recovery administrator and Migrator are independently authenticated; database ownership, 34-table/11-function ownership, bootstrap rename, replacement Runtime creation, and Alembic migration smoke (exit code 0) are complete. The corrected Compose `runtime-acl` service has now emitted all three acceptance markers: `MIGRATOR_SET_ROLE_PASS`, `RUNTIME_LOGIN_PASS`, and `RUNTIME_ACL_CATALOG_PASS`. Its output also shows the Runtime role has no elevated attributes and `postgres` is `SUPERUSER`/`NOLOGIN`. Do not rerun 00_rename_bootstrap_role.sql, 00_create_runtime_role.sql, 01_create_roles.sql, 02_transfer_database_owner.sql, 03_transfer_object_ownership.sql, or the ownership/ACL transition scripts as a setup sequence. The PowerShell native process exit code was subsequently confirmed as `RUNTIME_ACL_EXIT_CODE=0`. API/Worker remain stopped. Proceed to application-level Runtime acceptance before resuming both services.

For a brand-new local Compose volume, init/01_provision_local_roles.sh provisions separate bootstrap, recovery-admin, Runtime, Owner, and Migrator identities. The Compose migration service connects as Migrator and sets DATABASE_MIGRATION_ROLE=gametest_e2e_owner; the API and Worker connect as Runtime. The one-shot runtime-acl service applies the exact ACL matrix, verifies fresh Migrator/Runtime logins, locks the bootstrap login, and verifies the catalog before API/Worker start. The init script only runs on first initialization of an empty PostgreSQL data directory; it does not modify an existing volume.

## Intended identities

- postgres: original cluster bootstrap superuser after rename; remains SUPERUSER and is set to NOLOGIN after the replacement Runtime is ready. PostgreSQL prevents removing its SUPERUSER attribute.
- gametest_admin: separately authenticated recovery administrator; local fresh TCP/password login passed on 2026-12-07. SUPERUSER, LOGIN, NOINHERIT.
- gametest_e2e_owner: NOLOGIN owner of the database, public schema, and migrated business objects.
- gametest_e2e_migrator: LOGIN migration identity; may SET ROLE to Owner but does not inherit Owner privileges automatically.
- gametest_e2e: newly created non-superuser Runtime login. It receives only the explicit 33-table permission matrix; it has no membership, no schema CREATE, no sequence privileges, and no access to alembic_version.

**Historical baseline:** before the local ownership migration, gametest_e2e was the cluster bootstrap superuser and owned the database, 34 ordinary tables, and 11 public functions. The role rename will preserve the bootstrap role object and its existing dependencies under the new name postgres. The replacement Runtime is a different PostgreSQL role object.

## Files and execution order

The historical numbered sequence below describes how the role-isolation migration was built. **It has already been executed on the current local database. Do not replay it as a runbook.** The current operational state and next gate are recorded in "Current local execution commands" and the dated acceptance record below.

1. `00_preflight.sql` and `00_capture_baseline.sql` — read-only baseline capture.
2. `00_rename_bootstrap_role.sql` and `00_create_runtime_role.sql` — completed; the original bootstrap role is now `postgres` and a new `gametest_e2e` Runtime login exists.
3. `02_transfer_database_owner.sql` and `03_transfer_object_ownership.sql` — completed; database, schema, 34 ordinary tables, and 11 public functions are owned by `gametest_e2e_owner`.
4. `04_apply_runtime_acl.sql` — completed in the Compose acceptance transaction; Runtime has the exact 33-business-table permission matrix and no `alembic_version`, sequence, schema CREATE, or function EXECUTE grants.
5. `verify_migrator_set_role.sql` and `verify_runtime_login.sql` — both fresh-login checks passed in the Compose acceptance run.
6. `06_demote_legacy_runtime.sql` — historical filename; the corrected script locks the renamed bootstrap `postgres` role with NOLOGIN after the replacement Runtime checks pass. Completed.
7. `05_verify_catalog.sql` — emitted `RUNTIME_ACL_CATALOG_PASS` in the Compose acceptance run; the operator then confirmed `RUNTIME_ACL_EXIT_CODE=0`.
## Worker startup attempt — BLOCKED by local secret configuration (2026-12-07)

The operator started the Worker after API Runtime acceptance. Compose reported the Worker container as `Restarting (1)`; the API remained healthy and PostgreSQL remained healthy.

The Worker traceback terminates during `run_worker_process()` initialization while calling `create_secret_store(settings)`:

```text
binascii.Error: Only base64 data is allowed
ValueError: AI secret encryption key must be valid base64
SecretStoreError: AI secret encryption configuration is invalid
```

Repository inspection confirms that `docker-compose.local-e2e.yml` passes the same `AI_SECRET_ENCRYPTION_KEY` environment variable to both API and Worker. `backend/app/ai_platform/secrets.py` decodes it with strict Base64 validation and then requires exactly 32 decoded bytes for AES-256-GCM. The value must therefore be a Base64 encoding of 32 random bytes (44 Base64 characters including padding in the normal canonical representation). Do not paste the key into chat, logs, documentation, or Git.

**Result: Worker acceptance BLOCKED before database connection / Worker runtime startup.** This traceback is a configuration-validation failure; it does not indicate a PostgreSQL ACL regression. Heartbeat, Outbox Dispatcher, Notification Listener, and task runtimes have not yet been accepted.

**Safe recovery procedure:** stop the restarting Worker; validate the effective Compose-injected key without printing it (presence, strict Base64 validity, and decoded byte length only). If the existing key is a placeholder or malformed, replace it locally with a securely generated Base64 32-byte key. Before replacing an existing key, establish whether any AI provider credentials have already been encrypted in this local database: replacing the key makes prior ciphertext undecryptable unless the old key is retained in the configured keyring. Use the same effective key for API and Worker. Recreate the Worker after validation and inspect startup logs. Never rotate a key merely to silence the startup error without checking encrypted data and key-version requirements.

## Application Runtime acceptance — API PASS (2026-12-07)

After the Runtime ACL Compose gate completed with exit code 0, the operator started only the API service:

```powershell
docker compose --env-file .env.local-e2e -f docker-compose.local-e2e.yml up -d api
docker compose --env-file .env.local-e2e -f docker-compose.local-e2e.yml ps
Invoke-RestMethod http://localhost:18000/health/live
```

Compose reported PostgreSQL healthy, the one-shot `migrate` and `runtime-acl` dependencies exited successfully, and the API container started. The liveness endpoint returned:

```text
status
------
ok
```

The operator then executed a SQLAlchemy probe inside the running API container, using the application's actual `get_settings()` and `create_engine()` configuration, and queried the database identity plus `public.users`:

```text
{'session_user': 'gametest_e2e', 'current_user': 'gametest_e2e', 'current_database': 'gametest_ai_e2e', 'users_count': 1}
```

**Result: API Runtime acceptance PASS.** This proves that the API's configured database engine establishes a real connection as the replacement non-superuser Runtime identity `gametest_e2e` and can perform the granted SELECT against `public.users`. The liveness response alone is only a process check; the SQLAlchemy probe is the database-authentication/authorization evidence.

**Current service state:** API is running; PostgreSQL is healthy; the one-shot migration and Runtime ACL containers exited successfully. Worker has not yet been started and remains pending its own Runtime acceptance. Do not treat API acceptance as Worker acceptance.

**Next gate:** start only the Worker service, inspect its startup logs and process health, then run the available Worker-specific heartbeat/dispatcher/runtime checks. Keep the successful API service running.

### Worker process startup — observed (2026-12-07)

The operator started the Worker service while keeping API running:

```powershell
docker compose --env-file .env.local-e2e -f docker-compose.local-e2e.yml up -d worker
docker compose --env-file .env.local-e2e -f docker-compose.local-e2e.yml ps
docker compose --env-file .env.local-e2e -f docker-compose.local-e2e.yml logs --tail 200 worker
```

Compose reported PostgreSQL healthy, API healthy, and Worker up. The Worker log contained:

```text
INFO:__main__:AI worker process started
```

**Status: process startup observed; Worker Runtime acceptance is not yet complete.** This log confirms the process reached its startup log statement, but does not independently prove the Worker's actual database identity/permissions, heartbeat persistence, Outbox Dispatcher operation, PostgreSQL notification listening, or task-runtime polling/execution.

The API Runtime acceptance remains PASS as recorded above. The next gate is a real SQLAlchemy connection probe executed inside the Worker container using the Worker's own settings, followed by evidence-based heartbeat/dispatcher/listener/runtime checks. Do not mark Worker acceptance PASS based on container state or this single log line.

#### Worker Runtime database identity — PASS (2026-12-07)

The operator executed the same SQLAlchemy probe inside the Worker container, using `get_settings()` and the application's `create_engine()`. The result was:

```text
WORKER_RUNTIME_DB_IDENTITY: {'session_user': 'gametest_e2e', 'current_user': 'gametest_e2e', 'current_database': 'gametest_ai_e2e', 'users_count': 1}
WORKER_RELATED_TABLES: ['ai_task_attempts', 'ai_task_events', 'ai_tasks', 'ai_worker_heartbeats', 'outbox_events']
```

**Result: Worker Runtime database identity PASS.** The Worker's configured SQLAlchemy connection authenticates as the replacement Runtime role `gametest_e2e` and can query `public.users`. The related-table inventory confirms the expected heartbeat, task, attempt, event, and outbox tables are visible in the schema.

A subsequent `docker compose ... logs --since 2m worker` returned only `INFO:__main__:AI worker process started`. This is not a failure by itself: the process code starts its long-running components without emitting a success log for each component. It also does not prove that heartbeat persistence, the dedicated PostgreSQL LISTEN connection, or dispatcher polling is healthy. Those require direct database observations.

#### Worker heartbeat, notification session, and persisted workload observations (2026-12-07)

The operator queried the Worker database while the Worker remained running. Results:

```text
WORKER_HEARTBEATS:
{'worker_id': 'local-provider-e2e-worker', 'status': 'active', 'process_id': 1, 'started_at': '2026-12-07T10:32:06.840681+00:00', 'last_seen_at': '2026-12-07T10:36:07.113199+00:00', 'stopped_at': None, 'seconds_since_last_seen': 9}
WORKER_NOTIFICATION_LISTENERS:
{'pid': 867, 'usename': 'gametest_e2e', 'application_name': 'gametest-ai-listener-cebad64ec36ddc52', 'state': 'idle', 'wait_event_type': 'Client', 'wait_event': 'ClientRead'}
OUTBOX_STATUS_COUNTS:
{'status': 'dispatched', 'event_count': 1}
AI_TASK_STATUS_COUNTS:
{'business_type': 'requirement_analysis', 'status': 'succeeded', 'task_count': 1}
```

Evidence interpretation:
- **Process heartbeat observed active:** the configured Worker ID has an active row, PID 1, a non-null start/last-seen timestamp, no stop timestamp, and the observed last-seen age was 9 seconds at query time.
- **Dedicated notification connection observed:** PostgreSQL reports a separate session authenticated as `gametest_e2e`, with the expected Worker listener application name. `idle / ClientRead` is consistent with an async listener connection waiting for client activity; `pg_stat_activity` alone does not independently expose the registered LISTEN channel.
- **Outbox persisted state observed:** one event is `dispatched`. This is evidence of a dispatched event in the database, not by itself proof that a fresh dispatch cycle occurred during this observation.
- **Task persisted state observed:** one `requirement_analysis` task is `succeeded`. This confirms a successful persisted task record, but does not independently prove that each of the three task-type runtime loops has polled or executed a task during this session.

**Status: Worker heartbeat and notification database session observed; end-to-end Worker runtime acceptance remains partially open.** A second heartbeat observation is required to establish that `last_seen_at` advances while the process remains running. The listener's active PostgreSQL session is present, but channel registration and per-runtime polling still need stronger evidence. Do not label all Worker components fully accepted from these aggregate counts alone.

#### Worker heartbeat periodic-refresh verification (2026-12-07)

The operator queried the same Worker heartbeat twice on one SQLAlchemy connection, with a 15-second PostgreSQL sleep between observations:

```text
HEARTBEAT_OBSERVATION_1:
worker_id=local-provider-e2e-worker
status=active
last_seen_at=2026-12-07T10:37:17.183072+00:00
stopped_at=NULL
seconds_since_last_seen=8

HEARTBEAT_OBSERVATION_2:
worker_id=local-provider-e2e-worker
status=active
last_seen_at=2026-12-07T10:37:37.199272+00:00
stopped_at=NULL
seconds_since_last_seen=-12
```

The persisted `last_seen_at` advanced by approximately 20.016 seconds while the Worker remained `active` and `stopped_at` remained NULL. **Periodic heartbeat refresh: PASS.**

The negative second observation age is an artifact of PostgreSQL's `now()` semantics: `now()` is fixed at the start of the current transaction. Both observations were made in the same transaction around a 15-second sleep, while the Worker independently updated `last_seen_at`; therefore the second timestamp can be later than that transaction's fixed `now()`. This is not a future-dated heartbeat or a Worker clock error. For a live age measurement after a delay within the same transaction, use `clock_timestamp()` (or start a new transaction) rather than `now()`.

Combined with the prior active heartbeat row and listener session observation, this closes the periodic process-heartbeat check. It does not by itself close per-task-type runtime polling or a newly executed Outbox dispatch smoke test.

#### Worker task-execution acceptance entry-point audit (2026-12-07)

A source audit was performed before submitting another task to the running local E2E stack.

1. `scripts/local_provider_e2e.py` is an executable API-driven real-provider E2E path. It provisions disposable organization/project/provider/model/prompt/requirement fixtures, submits one `requirement_analysis` task with an idempotency key, waits for a terminal state, and checks the persisted analysis hashes, monotonic TaskEvents, exactly one succeeded Attempt, dispatched Outbox rows, and one IdempotencyRecord. It requires `DEEPSEEK_API_KEY` and performs one external model call. It covers requirement analysis only.
2. `backend/tests/test_ai_tasks.py` covers task creation/idempotency, transitions, Attempt behavior, and Outbox dispatch/lease/concurrency using the test database and a recording publisher. It is not an end-to-end test of the running Compose Worker process or PostgreSQL LISTEN delivery.
3. `backend/tests/test_worker_docker_recovery.py::test_docker_worker_container_restart_recovers_expired_attempt` uses a local blocking mock OpenAI-compatible HTTP provider and real Docker Worker containers. It verifies listener reconnect after backend termination, dispatcher publish-before-mark crash/replay, duplicate notification idempotency, Worker process kill, expired Attempt lease recovery, retry Outbox creation, and graceful stopped heartbeat. It is gated by `AI_WORKER_DOCKER_E2E=1` and requires `AI_WORKER_DOCKER_TEST_IMAGE` plus the test database URL. It is a recovery scenario, not a normal three-task-type acceptance against the already-running Compose Worker.
4. `backend/app/ai_platform/worker_process.py` constructs three independent `AITaskRuntime` instances for `requirement_analysis`, `test_point_generation`, and `test_case_generation`; all three are selected unless `AI_WORKER_TASK_TYPE` narrows the process. Each runtime claims only its configured task type. The Outbox dispatcher and notification listener are separate concurrent components.

**Acceptance decision:** do not rerun `scripts/local_provider_e2e.py` without explicitly authorizing another paid DeepSeek call. The existing succeeded requirement-analysis row is not evidence that the other two runtimes have processed tasks. The next meaningful proof should use a controlled mock provider and task fixtures for each supported task type, with assertions against the actual Worker process, Attempt, TaskEvent, and Outbox rows. The existing Docker recovery test is useful prior coverage but should not be misrepresented as that three-type smoke test. No task or production-like data was created by this source audit.

#### Three task-type PostgreSQL notification and runtime-routing test (2026-12-07)

Added executable test: `backend/tests/test_worker_task_type_routing.py`.

The test provisions uniquely suffixed organization/provider/model/prompt/task fixtures in the configured test database, then exercises:

- A real asyncpg `LISTEN gametest_ai_task_ready` session and verifies its application name is visible in `pg_stat_activity`.
- The production `OutboxDispatcher` with the production `PostgresNotifyPublisher`; all three queued task Outbox rows must become `dispatched`.
- Delivery of PostgreSQL NOTIFY to the real `PostgresNotifyListener` and its shared wake event.
- Three concurrent production `AITaskRuntime` instances, each configured for exactly one task type: `requirement_analysis`, `test_point_generation`, and `test_case_generation`.
- Real PostgreSQL `AITaskWorker.claim_one/finish_attempt` persistence: exactly one succeeded Attempt per task, the expected worker ID, and ordered `task.queued -> task.started -> task.succeeded` events.
- Per-type executor assertions that no runtime receives another task type.

The executor is a deterministic test double. This test **does not** call an external model provider and does not validate the three production business executors or their ResultWriter outputs. Those remain separate follow-up coverage; do not describe this test as full three-type business E2E acceptance.

Run from `backend/`:

```powershell
.\.venv\Scripts\python.exe -m pytest tests/test_worker_task_type_routing.py -q
```

The test uses `db_config.get_test_database_url()`, which requires `TEST_DATABASE_URL` to use the `postgresql+asyncpg` driver and a dedicated database name ending in `_test`. Do **not** point it at the running local E2E database (`gametest_ai_e2e`). It expects the test database schema/catalog used by the backend test suite. It creates uniquely suffixed fixture and append-only audit records; it intentionally does not delete TaskEvent or PromptVersion history.

#### Post-merge CI finding: task-routing test completion race (2026-12-07)

The first CI run after merging G8 Slice 03 into `refactor/v2.0.0-architecture` reported **146 passed, 1 failed, 2 skipped** in Backend CI. The only failure was `tests/test_worker_task_type_routing.py::test_worker_runtimes_claim_only_their_configured_task_type`: the assertion observed an `AITask` still in `running` immediately after the test executor's completion event had fired.

Root cause: the test double set its asyncio completion event inside `execute()`, before `AITaskRuntime._process()` called `AITaskWorker.finish_attempt()` and committed the terminal task/Attempt/Event state. The test therefore synchronized on executor return, not on persisted completion. This was a test synchronization race; it did not establish a Worker production failure.

Correction committed on the architecture branch: `3871183c54075eb4a9331f0947508529ecbdc0c8`. The test now polls the isolated test database until all three tasks are durably `succeeded` (bounded by a 15-second deadline) before checking Attempt and TaskEvent records. The corrected test still uses the real PostgreSQL LISTEN/NOTIFY, Outbox Dispatcher, Worker and three task-type Runtime loops, with deterministic executors and no external provider calls.

**Initial status (superseded by the verification below):** correction committed; rerun Backend CI and the local isolated test were pending at the time this entry was first written. The initial Backend CI failure remains recorded as historical evidence and is not retroactively described as a pass.

**Final verification — PASS (2026-12-07):** Backend CI run [#47809686425](https://github.com/pengfei-site/GameTest-AI/actions/runs/47809686425) completed successfully on `refactor/v2.0.0-architecture`. Its `backend` job passed all steps, including the full `uv run pytest` suite, Ruff format/lint, Mypy, Alembic empty-database upgrade/check, DB-14 non-empty PostgreSQL migration matrix, and Docker Worker container restart-recovery E2E. The CI run's branch-push formatting step committed the resulting source formatting as `d543c15e2d26321e653a95c254715a0c65b30885`; the branch HEAD is now that commit.

The operator then synchronized the local branch (`git pull --ff-only`: Already up to date; `git status --short`: clean) and ran `pytest tests/test_worker_task_type_routing.py -q` on local HEAD `d543c15e`. Result: **1 passed in 2.32s**. This closes the previously pending targeted-test verification. The deterministic executor remains intentionally a test double; this test validates PostgreSQL claim/Attempt/event transitions and routing for all three task types, not external provider calls or business ResultWriter behavior.

The cancelled intermediate Backend CI run and the initial failing run remain historical records; the successful rerun is the authoritative result.

## Current local execution commands (Windows PowerShell)

The Compose `runtime-acl` acceptance has run. The operator stopped API and Worker, then ran:

```powershell
docker compose --env-file .env.local-e2e -f docker-compose.local-e2e.yml stop api worker
docker compose --env-file .env.local-e2e -f docker-compose.local-e2e.yml run --rm --no-deps runtime-acl
```

The supplied output contains all required markers:
- `MIGRATOR_SET_ROLE_PASS`
- `RUNTIME_LOGIN_PASS`
- `RUNTIME_ACL_CATALOG_PASS`

It also shows the Runtime role with `rolsuper=false`, `rolcreatedb=false`, `rolcreaterole=false`, `rolcanlogin=true`, `rolinherit=false`, `rolreplication=false`, and `rolbypassrls=false`. The renamed bootstrap role `postgres` remains SUPERUSER but has `rolcanlogin=false`. Runtime can connect and use the schema, cannot create in the database/schema, and cannot read `alembic_version`. The catalog marker was emitted by `05_verify_catalog.sql`.

**Immediate operator confirmation:** in the same PowerShell session, capture `$LASTEXITCODE` from the preceding Compose command:

```powershell
Write-Output "RUNTIME_ACL_EXIT_CODE=$LASTEXITCODE"
```

**Confirmed by operator:** `RUNTIME_ACL_EXIT_CODE=0`. The one-shot Compose command completed successfully; this is not, by itself, application-level API/Worker acceptance.

After exit code 0, continue with application-level Runtime acceptance using the real API/Worker configuration. Keep API/Worker stopped until that acceptance plan is reviewed and executed. Never rerun the completed bootstrap rename, Runtime creation, database-owner transfer, object-owner transfer, or one-time local provisioning scripts.

### Compose invocation shape

`docker-compose.local-e2e.yml` now uses `runtime-acl.entrypoint: ["/bin/sh"]` and a two-item `runtime-acl.command` list: `"-ec"` followed by one folded scalar containing all five shell commands. The doubled dollar signs in `$$MIGRATOR_PASSWORD` and `$$RUNTIME_PASSWORD` defer variable expansion to the container shell. This exact structure was confirmed by the operator's `docker compose config runtime-acl` output before the successful acceptance run.

## One-command read-only preflight (Windows PowerShell)

From the repository root, first ensure Docker reports the existing E2E PostgreSQL container as running and that non-interactive psql -w authentication is already configured inside the container for the configured login. The runner deliberately uses -w: it fails instead of prompting or hanging, and it never accepts a password on the command line.

```powershell
.\backend\scripts\postgres\e2e\run_readonly_preflight.ps1
```

The runner performs only these steps:

1. Confirms the named container exists and is running.
2. Runs 00_preflight.sql using the configured preflight login.
3. Runs 00_capture_baseline.sql using the separately authenticated gametest_admin login.
4. Saves separate timestamped output files under artifacts/postgres-e2e.

It stops on the first failure and preserves the output collected for the failed step. It does not create roles, change passwords, alter ACLs/ownership, run Alembic, or write application data. Do not commit the evidence directory; it may contain sensitive schema and infrastructure metadata. If the runner fails because psql -w cannot authenticate, stop and configure the approved local authentication mechanism before retrying; do not weaken PostgreSQL authentication or place secrets in this repository.

## Static SQL audit gate

The current repository pass checks every forward and rollback script for dollar-quoted PL/pgSQL block delimiter balance, transaction boundaries, connection-database guards, and the documented execution order. This review found malformed dollar-quote terminators in the baseline capture, ACL verification, and database-owner rollback scripts; those delimiters have been corrected and re-fetched from the branch.

A live PostgreSQL 16.16 read-only run completed on 2026-12-07 at 14:03:11. The PowerShell runner reported PASS for both `00_preflight.sql` and `00_capture_baseline.sql`; the section 21 `ORDER BY` alias defect was therefore corrected and runtime-verified. Evidence files are `artifacts/postgres-e2e/preflight-20261207-140311.txt` and `artifacts/postgres-e2e/baseline-20261207-140311.txt` (local, intentionally not committed).

The captured baseline reports: database `gametest_ai_e2e` owned by `gametest_e2e`; `public` owned by `pg_database_owner` with PUBLIC USAGE but no PUBLIC CREATE; 34 ordinary tables and 11 functions owned by `gametest_e2e`; 128 indexes; 228 constraints; 75/75 validated FKs; 13/13 enabled user triggers; no sequences; and Alembic revision `0016_auth_refresh_sessions`. The relation and function ACL fields are NULL, meaning there are no explicit per-object ACL entries. In particular, NULL function ACL must not be mistaken for absence of effective PUBLIC EXECUTE: PostgreSQL's built-in default grants EXECUTE on newly-created functions to PUBLIC. The ACL migration must explicitly revoke that default exposure and verify the resulting effective privileges. The capture found no database-level ACL entries, no table-level ACL entries, no default-privilege rows, no role/database settings, and no `pg_shdepend` dependencies for the not-yet-created migration roles.

This completes the **read-only preflight and baseline capture** only; it does not establish role authentication, forward migration success, rollback success, or non-superuser Runtime behavior. Backup recoverability was subsequently verified by the isolated restore drill recorded below. No role, owner, ACL, or source-database application data was changed by the read-only capture or restore drill.

## Rollback order

Rollback is a controlled sequence, not an atomic inverse. Stop all writers and use the separately authenticated gametest_admin. The bootstrap role remains named postgres throughout rollback; it is not renamed back to gametest_e2e because that name belongs to the replacement Runtime until cleanup.

1. rollback/04_restore_pre_migration_public_acl.sql — remove explicit grants from the replacement Runtime and renamed bootstrap role; restore the observed PUBLIC database/schema grants.
2. rollback/01_restore_object_owners.sql — restore table/function/type owners to bootstrap postgres, then restore public schema owner to pg_database_owner.
3. rollback/02_restore_database_owner.sql — restore database owner to bootstrap postgres.
4. rollback/05_cleanup_role_dependencies.sql — verify ownership is restored, then remove Runtime/Owner/Migrator grants and default-privilege dependencies in this database.
5. rollback/06_drop_migration_roles.sql — drop replacement Runtime, Owner, and Migrator roles; PostgreSQL rejects the operation if another database still references them.
6. rollback/07_restore_public_function_execute.sql — restore baseline effective PUBLIC EXECUTE behavior after role cleanup.
7. rollback/03_restore_legacy_superuser.sql — emergency-only; restore the original bootstrap role attributes and LOGIN state on postgres. If the original password verifier was MD5 and was cleared by the rename, set a new password interactively with psql \\password postgres first; the script checks for a verifier.
8. Re-check the catalog and compare it with the original pre-rename baseline.

The rollback scripts restore the observed object/ACL posture but do not replace a verified backup. The bootstrap role name remains postgres after rollback; this is intentional and avoids reusing the Runtime name for the protected cluster identity.

## Running from PowerShell

Run from the repository root. PowerShell does not support the `< file.sql` syntax used by cmd.exe. Pipe the script content to `docker exec -i` instead:

```powershell
Get-Content -Raw .\backend\scripts\postgres\e2e\00_preflight.sql |
  docker exec -i gametest-ai-local-e2e-postgres-1 psql -X -U gametest_admin -d gametest_ai_e2e -v ON_ERROR_STOP=1
```

For scripts that connect to `postgres`, use `-d postgres` and the approved administrator identity. Do not put passwords in command arguments or repository files; use the configured secure interactive authentication path.

## Critical implementation caveats

- Database ownership transfer is run against maintenance database `postgres`; it is not part of the target database transaction. PostgreSQL 16 requires the executing role to have `CREATEDB` and be able to `SET ROLE` to the new owner; a database-level `CREATE` grant is not the prerequisite.
- The 34 ordinary-table count includes `alembic_version`; only the 33 ORM business tables receive Runtime grants.
- Trigger functions are not SECURITY DEFINER. Runtime does not need direct EXECUTE to cause a table trigger to fire. PUBLIC EXECUTE is revoked.
- PostgreSQL ownership confers inherent object privileges; ACL catalog output must be interpreted alongside ownership and role membership.
- Migrator's role membership must permit SET ROLE without automatic privilege inheritance. `verify_migrator_set_role.sql` tests this using a fresh Migrator connection; a catalog-only membership check is insufficient.
- Role cleanup is deliberately split across the target database and the maintenance database. `DROP OWNED` is permitted only after object ownership has been restored; `DROP ROLE` is last and must fail closed if any other database still depends on either role. The baseline capture inventories `pg_shdepend` across the cluster. If Owner/Migrator dependencies exist in databases other than `gametest_ai_e2e`, stop: the supplied cleanup script is intentionally scoped to the E2E database, and each additional database requires its own reviewed cleanup before `DROP ROLE`.
- The current table permission matrix includes DELETE only on `idempotency_records`; physical deletion of `stored_files` remains a separate maintenance operation.
- Future tables need an explicit Runtime grant decision in their migration. Default privileges deliberately do not grant blanket access to Runtime.
- Owner's future function default EXECUTE is revoked globally, not per-schema: PostgreSQL per-schema default ACLs cannot subtract global defaults. Rollback restores the effective PUBLIC EXECUTE default for the newly-created Owner role; this is behaviorally equivalent but not catalog-identical to the original absence of a `pg_default_acl` row.
- Do not run rollback scripts blindly after application traffic resumes. Stop writers, inspect current ownership/ACL state, and restore from the verified backup if rollback cannot be proven safe.

## Forward/rollback script review and live acceptance (2026-12-07)

The current Migrator verifier is a post-ownership-transfer gate. Before SET ROLE, Migrator must not have schema CREATE; after SET ROLE, Owner must have both database CREATE and public Schema CREATE so Alembic can run DDL and migration initialization DML. The forward ownership script retains Owner's explicit public Schema privileges. The PostgreSQL 16.16 CI drill executes this verifier after ownership transfer and passes it.

The 33-table Runtime matrix is checked against the observed catalog and by both catalog-level and fresh-login acceptance. The original bootstrap role is renamed to postgres; the new gametest_e2e Runtime is a separate role object with no membership. CI exercises the same rename script, exact ACL transfer, Migrator/Owner SET ROLE, Alembic no-op migration, Runtime fresh login, bootstrap NOLOGIN lock, and full rollback.

The rollback guard restores the captured BYPASSRLS attribute and refuses to restore bootstrap LOGIN if the role has no password verifier. PostgreSQL clears an MD5 password verifier on role rename; in that case an operator must set a new password interactively before emergency rollback enables LOGIN.

This section records the current reviewed implementation. CI evidence is recorded below; it does not replace the pending local operator execution.

## Isolated PostgreSQL 16.16 CI drill

The branch-scoped GitHub Actions workflow `.github/workflows/postgres-e2e-role-isolation.yml` executes the complete forward-and-rollback drill against a disposable PostgreSQL 16.16 service container. It starts with the original bootstrap login named gametest_e2e, executes the real rename to postgres, creates the replacement Runtime, applies the role/ownership/ACL scripts, verifies fresh Migrator and Runtime logins, runs Alembic as Migrator/Owner, locks bootstrap login, and executes the rollback scripts to assert restoration of the baseline security posture.

The workflow runs for pushes to and pull requests targeting `refactor/v2.0.0-architecture` from `feat/g8-slice-03-project-management`, when this E2E package, Alembic, backend configuration/dependency metadata, Compose configuration, or the workflow itself changes. It does not connect to the operator's local Docker PostgreSQL instance or the observed `gametest_ai_e2e` database. CI evidence is uploaded as a run artifact for 14 days.

The successful runs recorded below are live disposable-database execution evidence for the scripts. The operator's real E2E database still requires a separately approved maintenance window and fresh local acceptance; this CI drill is not authorization to modify it.

## Live PostgreSQL 16.16 CI drill result (2026-12-07)

The branch-scoped workflow completed successfully on `feat/g8-slice-03-project-management`:

- Workflow run: [47767784958](https://github.com/pengfei-site/GameTest-AI/actions/runs/47767784958)
- Tested commit: `b087acebe104e258ebeb21d072378c55d4469d15`
- Result: **success**; every workflow step passed, including all forward migration, Runtime, rollback, catalog restoration, and evidence-upload steps.
- Evidence artifact: `postgres-16.16-e2e-role-isolation-47767784958` (artifact ID `16037112805`, 34,256 bytes; GitHub retention through 2026-12-21).

The live drill exposed and corrected three rollback/verification defects before the successful run:

1. The rollback object-owner restoration omitted independent enum/range/multirange/domain type owners. The rollback now returns those types to `gametest_e2e` before role cleanup.
2. The cleanup guard treated the Owner role's `pg_default_acl` ownership dependency as an application object still owned by that role. The guard now excludes default-privilege catalog rows from the object-ownership refusal check; `DROP OWNED` then removes those database-local default ACL dependencies.
3. The final CI assertion for PUBLIC function EXECUTE was inverted. It now verifies that every public function retains effective PUBLIC EXECUTE after the rollback grant.

That historical run verified the then-planned forward path (Owner/Migrator creation, ownership transfer, Runtime ACL matrix, Migrator login/SET ROLE, and legacy Runtime demotion). The demotion design was later corrected after the local bootstrap protection error. and the complete rollback path (ACL restoration, object/type/schema ownership restoration, database ownership restoration, role dependency cleanup and role deletion, PUBLIC function EXECUTE restoration, legacy role attribute restoration, and final baseline catalog assertions).

**Scope:** this result is from a disposable PostgreSQL 16.16 GitHub Actions service container only. It does not change or authorize changes to the operator's local `gametest_ai_e2e` database. Production-like E2E execution still requires the separately documented recovery-admin, backup, writer-stop, and maintenance-window safeguards.


## Replacement Runtime architecture CI result (2026-12-07)

The revised branch-scoped PostgreSQL 16.16 workflow completed successfully after replacing the impossible bootstrap-superuser demotion with an actual bootstrap role rename to postgres, a NOLOGIN lock, and a distinct Runtime role.

- Workflow run: [47782399383](https://github.com/pengfei-site/GameTest-AI/actions/runs/47782399383)
- Tested commit: 34c3457186019e28dca00fbcca81a6dab28da0f7
- Result: **success**; every step passed, including Runtime creation, Owner/Migrator provisioning, database/schema/table/function ownership transfer, exact Runtime ACL application, fresh Migrator authentication and SET ROLE, bootstrap NOLOGIN lock, catalog verification, non-superuser Runtime login, Alembic no-op migration through Migrator with DATABASE_MIGRATION_ROLE=gametest_e2e_owner, complete rollback, and baseline security assertions.
- Evidence artifact: postgres-16.16-e2e-role-isolation-47782399383 (artifact ID 16043660693; 33,692 bytes; SHA-256 4ee8d68b4c9818cf9f992f1fae37a4a540a9ae2d8761680dd918e9bc01f7e578; retained through 2026-12-21).

The immediately preceding run 47782018705 reached the end of rollback but failed because rollback/07_restore_public_function_execute.sql still expected the old owner name gametest_e2e. The owner assertion was corrected to postgres. The next complete run passed, including the previously failing rollback stage.

The Runtime login acceptance is packaged as verify_runtime_login.sql and is executed by both CI and the operator after the local role replacement, before Bootstrap is locked NOLOGIN. The Migrator verifier additionally checks Owner database/schema DDL privileges after SET ROLE. The Alembic smoke test verifies the new configuration path: the migration connection authenticates as gametest_e2e_migrator, executes SET ROLE gametest_e2e_owner for the migration transaction, and resets the role afterward. The local Compose configuration now separates bootstrap, recovery administrator, Migrator, and Runtime credentials; its migration service uses the Migrator connection, while API and Worker use Runtime.

**Scope:** this is disposable PostgreSQL 16.16 CI evidence only. It does not rename or create roles in the operator's local PostgreSQL cluster. The local bootstrap rename and new Runtime creation are still pending operator execution. Do not resume local API/Worker writers until the local sequence and fresh-connection acceptance tests pass.

### Reusable acceptance scripts and Compose validation — PASS (2026-12-07)

A follow-up full drill validated the reusable local acceptance scripts and Compose configuration:

- Workflow run: [47783865338](https://github.com/pengfei-site/GameTest-AI/actions/runs/47783865338)
- Tested commit: 2fd51b1750c5a62d2125e3f9045b7162d9f5b8a4
- Result: **success**. The run passed `docker compose config --quiet` and `sh -n` for the local bootstrap script, the complete PostgreSQL 16.16 forward/rollback drill, Migrator SET ROLE and DDL privilege checks, Alembic migration smoke, and the new `verify_runtime_login.sql` fresh Runtime acceptance.
- Evidence artifact: postgres-16.16-e2e-role-isolation-47783865338 (artifact ID 16043927356; 33,692 bytes; SHA-256 ade84655298990b02c4173744561e2a88edc14fd6dde7e606d1aff47b2127e3f; retained through 2026-12-21).

The Runtime verifier is now a committed SQL file used by both CI and the operator. The Migrator verifier now checks that the Migrator has no schema CREATE before SET ROLE and that Owner has the required database/schema CREATE after SET ROLE. These are disposable CI results; the operator's local role rename and replacement Runtime provisioning are still pending.

### Real bootstrap rename CI acceptance — PASS (2026-12-07)

The CI fixture now starts with the same identity shape as the existing local cluster: the original cluster bootstrap superuser is named gametest_e2e and no postgres role exists. The drill executes 00_rename_bootstrap_role.sql as gametest_admin and renames that original role to postgres before creating the replacement Runtime.

- Workflow run: [47785174751](https://github.com/pengfei-site/GameTest-AI/actions/runs/47785174751)
- Tested commit: ab26180fff1967ef125c8f63f12cff06a49583b1
- Result: **success**. Actual bootstrap rename, Runtime role recreation, Owner/Migrator grants, database/schema/object ownership, 33-table ACL, Migrator login/SET ROLE, Alembic migration smoke, bootstrap NOLOGIN, fresh Runtime login, and the full rollback all passed.
- Evidence artifact: postgres-16.16-e2e-role-isolation-47785174751 (artifact ID 16044626646; 33,689 bytes; SHA-256 c18d49d4b2429cda8bee0ca780f42c08c88649a1b71beeef6899a79785418f90; retained through 2026-12-21).

This run directly exercises the same old-name-to-postgres rename that the local operator will perform; it is stronger evidence than the earlier CI fixture that began with a role already named postgres. A prior attempt failed only because the new rollback password-verifier guard had a malformed dollar-quote terminator; the delimiter was corrected, and this complete run passed.

### Final forward-order CI acceptance — PASS (2026-12-07)

The final run verifies both independent login paths **before** locking the bootstrap login, then verifies the final NOLOGIN catalog state:

- Workflow run: [47785800670](https://github.com/pengfei-site/GameTest-AI/actions/runs/47785800670)
- Tested commit: ecc1f5eeed7e7a9124dce792ba08d625c6d2fd26
- Result: **success**. Actual gametest_e2e → postgres bootstrap rename, replacement Runtime creation, Migrator Owner membership, ACL application, Migrator SET ROLE and Alembic smoke, fresh Runtime login, bootstrap NOLOGIN lock, final catalog assertions, full rollback, and Compose/init-script validation all passed.
- Evidence artifact: postgres-16.16-e2e-role-isolation-47785800670 (artifact ID 16043468695; 33,689 bytes; SHA-256 4f1df30fc2ebe492968f9e2d52a9107d453124091b9656244ca09f58ec2df5fc; retained through 2026-12-21).

This is the current PostgreSQL role-isolation acceptance reference. Local execution remains a separate operator-controlled action; CI does not modify the local Docker volume.

### Latest branch-head rerun — PASS (2026-12-07)

The current branch-head PostgreSQL drill includes explicit success markers in the Migrator and catalog verifier scripts:

- Workflow run: [47787914731](https://github.com/pengfei-site/GameTest-AI/actions/runs/47787914731)
- Tested commit: 517f4e53490a01717ec5629c9eb11b7705d68fba
- Result: **success**; actual bootstrap rename, replacement Runtime creation, Migrator/Owner SET ROLE, Alembic smoke, fresh Runtime login, bootstrap NOLOGIN, final catalog verifier, full rollback, and Compose/init-script validation all passed.
- Evidence artifact: postgres-16.16-e2e-role-isolation-47787914731 (artifact ID 16046210280; 33,689 bytes; SHA-256 1621e5b5f37105774ee8e08826e1cc639e3746ce418a9094fedd9a48bdc06746; retained through 2026-12-21).

### Compose safety-order correction — PASS (2026-12-07)

The local Compose runtime-acl one-shot now performs the fresh Migrator login/SET ROLE test and fresh Runtime password-login test **before** locking the bootstrap postgres role to NOLOGIN. The final catalog verifier runs only after the lock.

- Workflow run: [47790749779](https://github.com/pengfei-site/GameTest-AI/actions/runs/47790749779)
- Tested commit: e642818111b840a367b4693e79da8d7d83f8e593
- Result: **success**. PostgreSQL 16.16 exercised the full rename, replacement Runtime, Owner/Migrator, 33-table ACL, fresh login checks, Alembic smoke, Bootstrap NOLOGIN, final catalog verification, and rollback. Compose validation also passed.

### Compose shell-command invocation correction — PASS (2026-12-07)

The initial scalar-command configuration paired `command: >-` with `entrypoint: ["/bin/sh", "-ec"]`. The operator's rendered `docker compose config runtime-acl` output proved that Compose split the command into argv entries, leaving `psql` in the shell script position and its flags as shell positional parameters. The service consequently attempted a local Unix socket instead of TCP to `postgres`.

The corrected configuration is `entrypoint: ["/bin/sh"]` plus a two-item `command` list: `"-ec"` and one folded scalar containing the full shell script. Password variables are escaped as `$MIGRATOR_PASSWORD` and `$RUNTIME_PASSWORD` so Compose passes literal dollar signs to the container shell.

- Earlier PostgreSQL role-isolation workflow: [47793474343](https://github.com/pengfei-site/GameTest-AI/actions/runs/47793474343), success for the PG16 forward/rollback drill; it did not catch the local Compose argv shape.
- Compose correction was committed on the project branch; the operator confirmed the corrected two-argument shape with `docker compose config runtime-acl`.
- Local execution result: all three acceptance markers were emitted; details are recorded in "Local Compose runtime ACL acceptance — PASS" below. The PowerShell process exit code is being captured separately before application services resume.

### Local Compose runtime ACL acceptance — PASS (2026-12-07)

The operator first stopped both local E2E application services:

```powershell
docker compose --env-file .env.local-e2e -f docker-compose.local-e2e.yml stop api worker
```

Then executed the one-shot service:

```powershell
docker compose --env-file .env.local-e2e -f docker-compose.local-e2e.yml run --rm --no-deps runtime-acl
```

The supplied PostgreSQL 16.16 output confirms:

- `04_apply_runtime_acl.sql` completed its transaction and printed `COMMIT`.
- Fresh Migrator login and `SET ROLE` verification emitted `MIGRATOR_SET_ROLE_PASS` for `session_user=current_user=gametest_e2e_migrator`.
- Fresh Runtime login verification emitted `RUNTIME_LOGIN_PASS` for `session_user=current_user=gametest_e2e`; the verifier reported `users_select=t` and `alembic_select=f`, followed by a successful Runtime SELECT smoke.
- The bootstrap lock step executed `ALTER ROLE`. The resulting role inventory showed the new `gametest_e2e` Runtime has no SUPERUSER/CREATEDB/CREATEROLE/REPLICATION/BYPASSRLS attributes and has LOGIN/NOINHERIT; the original `postgres` bootstrap role remains SUPERUSER but has `rolcanlogin=false`.
- `05_verify_catalog.sql` emitted `RUNTIME_ACL_CATALOG_PASS` as `gametest_admin` on `gametest_ai_e2e`. Its displayed database and schema checks showed Owner ownership, Runtime CONNECT/USAGE, and no Runtime CREATE.

**Result:** all three required acceptance markers were present in the operator-provided output. This resolves the Compose command invocation failure and completes the local Runtime ACL/bootstrap isolation gate. The operator subsequently captured `RUNTIME_ACL_EXIT_CODE=0` in the same PowerShell session. The API and Worker were stopped for this run and remain stopped pending application-level Runtime acceptance.

## Operator backup capture and restore gate

The original backup and isolated restore drill were completed locally on 2026-12-07 before ownership/ACL writes. This section preserves the exact tooling and historical evidence; the current next local action is the bootstrap rename and replacement Runtime provisioning described at the top. The helper `create_verified_backup.ps1`:

- Runs `pg_dump -Fc` against the existing `gametest_ai_e2e` database using the separately authenticated `gametest_admin` login.
- Writes the archive under `artifacts/postgres-e2e/backups` on the operator workstation; temporary copies use the container's `/tmp`, not the PostgreSQL data volume.
- Runs `pg_restore --list` against the copied archive and records the table-of-contents output and SHA-256 checksum.
- Does not create/drop databases, alter roles, change ACLs/ownership, run Alembic, or modify application rows.

Run from the repository root in Windows PowerShell:

```powershell
.\backend\scripts\postgres\e2e\create_verified_backup.ps1
```

The archive-list check proves that PostgreSQL client tools can parse the backup; it is **not** a restore test. Before any forward migration write, the operator must separately approve and perform a restore into a uniquely named isolated verification database on the same local PostgreSQL instance (or another isolated PostgreSQL 16.16 instance), then verify the restored database inventory and Alembic revision. Do not restore over `gametest_ai_e2e`. Do not run `01_create_roles.sql` or any ownership/ACL/demotion script until that restore test and the separate recovery-admin login test have passed.

Backup artifacts may contain application data and must remain access-controlled, outside Git, and retained according to the operator's recovery policy. Never upload them to the repository or a public artifact store.


### Isolated restore verification (completed 2026-12-07)

After the backup helper reports archive integrity success, perform an actual restore test using the generated archive. This creates one new, isolated database named `gametest_ai_e2e_restore_drill_20261207`; it does not connect to or restore over `gametest_ai_e2e`.

From the repository root in PowerShell, use the exact archive path printed by the backup command:

```powershell
.\backend\scripts\postgres\e2e\verify_backup_restore.ps1 -BackupFile ".\artifacts\postgres-e2e\backups\gametest_ai_e2e-20261207-151138.dump"
```

The restore helper:

- Refuses to run if the isolated target database already exists; it never drops or overwrites a database.
- Creates the isolated target from `template0`, owned by `gametest_e2e_owner`.
- Restores with `pg_restore --exit-on-error`.
- Checks 34 ordinary tables, 11 public functions, 75/75 validated foreign keys, 13 enabled user triggers, and Alembic revision `0016_auth_refresh_sessions`.
- Retains the restored database for inspection. It does not automatically drop it, including after a partial failure.

This restore drill created a separate database in the local PostgreSQL cluster and did not modify source database objects or rows. It passed and the isolated target remains retained. The role rename/replacement Runtime transition remains a separate pending local action.


### Local PostgreSQL 16.16 backup restore drill — PASS (2026-12-07)

The operator executed `verify_backup_restore.ps1` against the local Docker PostgreSQL cluster using the archive created by `create_verified_backup.ps1`.

- Backup: `gametest_ai_e2e-20261207-151138.dump`
- Size: 166,642 bytes
- SHA256: `06334708DC81000C1F53768D25D05C0B18A44CDE5B93D4D29DC8F45FE99D8182`
- Isolated restore database: `gametest_ai_e2e_restore_drill_20261207`
- Restore command: `pg_restore --exit-on-error`
- Result: `RESTORE_DRILL_PASS`
- Verified: 34 ordinary tables, 11 public functions, 75/75 validated FKs, 13 enabled user triggers, Alembic revision `0016_auth_refresh_sessions`.

The operator output reported `BACKUP RESTORE DRILL PASSED`. The original `gametest_ai_e2e` database was not used as the restore target. The isolated restore database is intentionally retained for inspection; no cleanup was performed. This proves that this captured archive can be restored and that its structural/Alembic inventory matches the recorded baseline. It does not prove application-level data correctness, independent administrator authentication, or permission-migration/rollback behavior.

**Historical next gate (completed later):** independently provision and login-test the recovery administrator and Migrator. Both were subsequently completed and recorded in the sections below.


## Recovery administrator provisioning — operator-authorized next action

The operator authorized preparation and progression of the independent recovery administrator. The source database backup passed an isolated restore drill. The local recovery administrator has now been provisioned and independently authenticated as documented below. The observed bootstrap inventory remains the original baseline snapshot, not a claim that the baseline is still the live catalog state.

The recovery administrator was independently authenticated before the ownership/ACL migration. It is intentionally a cluster SUPERUSER because the forward/rollback scripts explicitly require a superuser session. The original plan to demote gametest_e2e was superseded after PostgreSQL identified it as the protected bootstrap superuser. It was created as `NOLOGIN` first, then enabled for LOGIN only after an interactive password had been configured.

From the repository root in Windows PowerShell:

1. Create the role as `NOLOGIN` using the existing bootstrap login:

```powershell
Get-Content -Raw .\backend\scripts\postgres\e2e\00_provision_recovery_admin.sql |
  docker exec -i gametest-ai-local-e2e-postgres-1 psql -X -w -U gametest_e2e -d postgres -v ON_ERROR_STOP=1
```

2. Open an interactive psql session and set its password. The password is entered at hidden prompts and is not part of command arguments, shell history, or repository files:

```powershell
docker exec -it gametest-ai-local-e2e-postgres-1 psql -X -U gametest_e2e -d postgres
```

At the `postgres=#` prompt, run:

```text
\password gametest_admin
\q
```

3. Enable LOGIN only after the password verifier has been set:

```powershell
Get-Content -Raw .\backend\scripts\postgres\e2e\00_enable_recovery_admin_login.sql |
  docker exec -i gametest-ai-local-e2e-postgres-1 psql -X -w -U gametest_e2e -d postgres -v ON_ERROR_STOP=1
```

4. Verify a **fresh TCP/password-authenticated connection**, not the existing local socket session:

```powershell
docker cp .\backend\scripts\postgres\e2e\verify_recovery_admin_login.sql gametest-ai-local-e2e-postgres-1:/tmp/verify_recovery_admin_login.sql
docker exec -it gametest-ai-local-e2e-postgres-1 psql -X -h 127.0.0.1 -U gametest_admin -d postgres -W -f /tmp/verify_recovery_admin_login.sql
```

Enter the password at the prompt. The required final output is `RECOVERY_ADMIN_LOGIN_PASS`, with both `session_user` and `current_user` equal to `gametest_admin`. This validates an independent login through TCP password authentication.

The role creation, password assignment, and LOGIN activation are local PostgreSQL cluster writes and must be run by the operator. The provisioning SQL refuses to overwrite an existing role; if any step fails or the role already exists, stop and inspect rather than rerunning or dropping it. Do not proceed to Owner/Migrator creation or database ownership changes yet. First return the complete command output from the independent login test for review.


### Local recovery administrator login verification — PASS (2026-12-07)

The operator executed the recovery-admin provisioning sequence against the local Docker PostgreSQL 16.16 cluster. The first step created `gametest_admin` as `NOLOGIN SUPERUSER NOINHERIT`; the password was then set interactively with psql `\\password`, and `00_enable_recovery_admin_login.sql` enabled LOGIN after confirming a password verifier existed.

The operator copied `verify_recovery_admin_login.sql` into the PostgreSQL container and ran it over a fresh TCP connection to `127.0.0.1` using password authentication. The output was:

```text
RECOVERY_ADMIN_LOGIN_PASS | gametest_admin | gametest_admin | postgres | 16.16
```

The verifier confirmed `session_user = current_user = gametest_admin`, `rolsuper=true`, `rolcanlogin=true`, and `rolinherit=false`. This is the independent recovery-administrator authentication gate. The password was not recorded in command arguments, SQL files, or Git.

**Scope:** this was a local role/authentication change only. It did not modify `gametest_ai_e2e` tables or application data, transfer database/schema/object ownership, change Runtime ACLs, or demote `gametest_e2e`. The isolated restore database remains retained. Owner/Migrator provisioning and interactive Migrator password setup have since been completed; see the observed bootstrap state and current verifier correction above. The corrected fresh Migrator authentication/SET ROLE test subsequently passed. The database-owner, object-owner, and first ACL phases were then completed locally. The next local write is now the bootstrap rename and replacement Runtime sequence described at the top of this file.


### Local database-owner transfer — PASS (2026-12-07)

The operator copied 02_transfer_database_owner.sql into the running PostgreSQL container and executed it through a fresh TCP/password-authenticated gametest_admin session connected to the maintenance database postgres.

The complete command result was:

```text
DO
SET
RESET
ALTER DATABASE
     datname     |   database_owner
-----------------+--------------------
 gametest_ai_e2e | gametest_e2e_owner
(1 row)
```

**Result: PASS.** The database owner is now gametest_e2e_owner. The script preconditions passed, including the controlled superuser session, expected prior database owner, and Owner role membership/SET ROLE check.

**Exact scope:** this step changed only the database owner. It did not transfer the public schema, the 34 ordinary tables, or the 11 public functions; did not change Runtime ACLs; did not demote gametest_e2e; and did not run Alembic or alter application rows. Keep API, Worker, migration jobs, and all other writers stopped through the remaining ownership/ACL transition steps.

**Next gate:** review and execute 03_transfer_object_ownership.sql against gametest_ai_e2e using a fresh TCP/password-authenticated gametest_admin connection. That script is one transaction and transfers the public schema, all 34 ordinary tables (including alembic_version), and all 11 public functions to gametest_e2e_owner. It checks table/column/index/constraint fingerprints, function definitions/security/volatility, trigger definitions/states, foreign-key definitions/validation, Alembic revision, and final table/function ownership before commit. If any assertion fails, ON_ERROR_STOP must stop execution and the transaction must roll back. Do not proceed to the Runtime ACL script or legacy-role demotion until the operator returns the full successful output and this result is recorded.


### Local schema/table/function ownership transfer — PASS (2026-12-07)

The operator executed `03_transfer_object_ownership.sql` against the local `gametest_ai_e2e` database through a fresh TCP/password-authenticated `gametest_admin` connection. The script completed its single transaction and committed successfully. The complete output was:

```text
BEGIN
DO
SELECT 34
SELECT 11
SELECT 13
SELECT 75
SELECT 1
GRANT
ALTER SCHEMA
GRANT
DO
DO
COMMIT
```

**Result: PASS.** The script's preconditions and pre-migration inventory checks passed (34 ordinary tables, 11 public functions, 13 user triggers, 75 foreign keys, and one Alembic revision row). It transferred `public` schema ownership, all 34 ordinary tables (including `alembic_version`), and all 11 public functions to `gametest_e2e_owner`. Its post-transfer fingerprint and ownership assertions completed, and the transaction committed.

**Exact scope:** this phase changed schema/table/function ownership and granted the Owner its required schema DDL privileges. It did not apply the Runtime ACL matrix, revoke PUBLIC function EXECUTE, demote `gametest_e2e`, run Alembic, or intentionally alter application rows. Keep API, Worker, migration jobs, and other writers stopped until the ACL and verification gates are complete.

**Next gate:** review and execute `04_apply_runtime_acl.sql` in `gametest_ai_e2e` using the independently authenticated `gametest_admin` connection. This is a separate transactional security change: it revokes PUBLIC database/schema/table/function privileges, removes direct Runtime/Migrator grants before applying the exact 33-table Runtime matrix, revokes Owner's future PUBLIC function EXECUTE default, and asserts the resulting ACL allowlists. Do not run `06_demote_legacy_runtime.sql` until the ACL transaction succeeds and the post-demotion verification plan is ready. The ACL change and legacy role demotion are separate phases.


### Local Runtime ACL migration — PASS (2026-12-07)

The operator executed `04_apply_runtime_acl.sql` against the local Docker PostgreSQL 16.16 database `gametest_ai_e2e` through a fresh TCP/password-authenticated `gametest_admin` connection. The SQL file was copied into the existing container and run with `psql -X -h 127.0.0.1 -U gametest_admin -d gametest_ai_e2e -W -v ON_ERROR_STOP=1`. The complete operator output was:

```text
BEGIN
DO
REVOKE
REVOKE
GRANT
REVOKE
REVOKE
GRANT
REVOKE
REVOKE
REVOKE
REVOKE
REVOKE
REVOKE
GRANT
GRANT
GRANT
GRANT
ALTER DEFAULT PRIVILEGES
DO
DO
DO
COMMIT
```

**Result: PASS.** The transaction reached `COMMIT` with no SQL error. The preconditions, Owner post-transfer privilege checks, exact 33-business-table Runtime ACL matrix assertions, absence of unintended Runtime direct table grants, PUBLIC table/function ACL checks, and final ACL-principal allowlist assertions all completed successfully.

**Applied scope:** PUBLIC database/schema/table/function access was revoked as defined by the script; direct Runtime and Migrator grants were cleared; Runtime received only the specified table privileges across the 33 ORM business tables. `alembic_version` was not granted to Runtime, no sequence privileges were granted, and Owner's future function default EXECUTE for PUBLIC was revoked. The script ran as one transaction and committed.

**Not yet done:** this step did not demote the legacy `gametest_e2e` role, did not run `05_verify_catalog.sql`, did not perform fresh Runtime non-superuser/application acceptance, did not run Alembic migration smoke tests, and did not resume API/Worker/writers. Keep all E2E writers stopped. Do not infer final Runtime readiness from the ACL transaction alone.

**Next gate:** before `06_demote_legacy_runtime.sql`, re-review the exact current script and verification SQL on this branch, confirm the independent `gametest_admin` TCP/password login and Migrator `SET ROLE` gate remain valid, and verify the demotion script's preconditions and scope. The demotion remains a separate, explicitly sequenced security transition. After it succeeds, update this record, then run the catalog verifier as the recovery administrator and conduct real Runtime and Migrator acceptance using fresh connections.


### Legacy Runtime role-membership pre-demotion check — PASS (2026-12-07)

After the Runtime ACL transaction committed, the operator performed a read-only cluster catalog query as a fresh TCP/password-authenticated `gametest_admin` connection against maintenance database `postgres`, filtering `pg_auth_members` for rows where the member role is `gametest_e2e`. The query returned:

```text
 granted_role | member_role | grantor_role | admin_option | inherit_option | set_option
--------------+-------------+--------------+--------------+----------------+------------
(0 rows)
```

**Result: PASS.** The legacy Runtime role has no role memberships. This satisfies the no-membership precondition in `05_verify_catalog.sql`; the earlier concern about a `pg_monitor` membership does not apply to the observed local database state. The query was read-only and made no database changes.

Historical review of the original `06_demote_legacy_runtime.sql` expected it to remove the legacy Runtime role's elevated attributes. That implementation was blocked by PostgreSQL's bootstrap-superuser protection and has been replaced. The current file only sets the renamed bootstrap role postgres to NOLOGIN after replacement Runtime preconditions pass.

**Next operator gate:** execute the reviewed 06 script only after confirming the recovery-admin TCP/password login is still available and the API/Worker/writers remain stopped. Then run `05_verify_catalog.sql` as `gametest_admin` on `gametest_ai_e2e` and capture its full output. Do not resume application writers until catalog verification and fresh Runtime/Migrator acceptance have passed.

### Local legacy Runtime demotion attempt — BLOCKED (2026-12-07)

The operator executed the then-current `06_demote_legacy_runtime.sql` through a fresh TCP/password-authenticated `gametest_admin` connection to the maintenance database `postgres`. Its precondition `DO` block passed, but the following statement failed:

```text
DO
psql:/tmp/06_demote_legacy_runtime.sql:18: ERROR:  permission denied to alter role
DETAIL:  The bootstrap user must have the SUPERUSER attribute.
```

A subsequent read-only catalog query confirmed:

- `session_user = current_user = gametest_admin`
- `gametest_admin.rolsuper = true`
- `gametest_e2e` still has SUPERUSER, CREATEDB, CREATEROLE, LOGIN, REPLICATION, and BYPASSRLS
- `gametest_e2e_owner` remains NOLOGIN and non-superuser
- `gametest_e2e_migrator` remains LOGIN and non-superuser
- `gametest_ai_e2e` remains owned by `gametest_e2e_owner`

**Result: BLOCKED, not PASS.** The error is PostgreSQL 16's explicit protection against removing SUPERUSER from the cluster's bootstrap superuser (the role identified internally by `BOOTSTRAP_SUPERUSERID`). It is not evidence that the authenticated `gametest_admin` connection lacks SUPERUSER; the operator's catalog query proves that connection is a superuser. The failed `ALTER ROLE` made no role-attribute change. The legacy role remains elevated.

**Safety state:** do not rerun the existing 06 script; do not run `05_verify_catalog.sql`; do not resume API, Worker, migration jobs, or other writers. The prior database/schema/table/function ownership transfers and Runtime ACL transaction remain applied.

**Required design correction:** the original plan incorrectly assumed that the bootstrap role could be demoted. PostgreSQL does not permit this. A replacement non-bootstrap Runtime login must be introduced and receive the exact intended Runtime ACL matrix, while the bootstrap superuser is retained as a protected administrative identity (preferably NOLOGIN after the replacement path is validated). The replacement identity and credential handoff, existing ACL transfer, verifier changes, CI forward/rollback coverage, and application connection configuration must be reviewed and scripted before any further local write. No replacement role has been created and no bootstrap-role attributes have been changed as part of this blocked attempt.


## 2026-12-07 — 历史备份时间点与 ACL 恢复差异复核

### 现场证据

- 历史归档：`gametest_ai_e2e-20261207-151138.dump`，166,642 bytes。
- SHA256：`06334708DC81000C1F53768D25D05C0B18A44CDE5B93D4D29DC8F45FE99D8182`。
- 创建时间：2026-12-07 15:11:38 UTC；TOC 显示 299 entries，Custom format，pg_dump 16.16。
- 操作者确认：备份时对象 Owner 名称为 `gametest_e2e`；之后才将对象 Owner 改为 `postgres`。归档 TOC 和 schema-only SQL 中的 `OWNER TO gametest_e2e` 因而符合备份时间点，不代表对象 Owner 恢复错误。
- 对 schema-only SQL 检索 `GRANT|REVOKE|DEFAULT PRIVILEGES|OWNER TO`，只命中 Owner 语句，未命中 ACL 语句；TOC 检索亦未发现独立 ACL / DEFAULT ACL 项目。
- 操作者确认，Runtime ACL 收紧（33 张业务表逐表授权、撤销 PUBLIC Schema 权限和 PUBLIC 函数 EXECUTE）发生在该备份生成之后。

### 恢复库 ACL 只读核查

恢复演练库 `gametest_ai_e2e_restore_drill_20261207` 的查询结果：

- Schema：PUBLIC USAGE；`pg_database_owner` CREATE / USAGE。
- 34 张普通表：权限汇总仅显示 `postgres` Owner 默认权限；未显示 Runtime 的业务 DML 授权。
- Sequence：0。
- Functions：11 个函数均有 PUBLIC EXECUTE 和 Owner EXECUTE。

此前原始 E2E 源库当前 ACL 查询确认：Runtime 在 33 张业务表上具有细粒度 DML；Schema 无 PUBLIC grant；11 个函数仅 Owner 有直接 EXECUTE；无 Sequence。

### 结论与纠正

本次 ACL 差异由**备份生成早于 ACL 收紧**造成。历史归档不包含之后实施的 ACL 状态，因此恢复库呈现较早权限状态不能证明 `pg_restore` 丢失了归档中已有 ACL。此前将其初步归因于恢复流程未应用 ACL 的判断予以修正。

历史恢复演练仍保留为结构 / 数据恢复 PASS：34 ordinary tables、11 public functions、75/75 validated FKs、13 enabled user triggers、Alembic revision `0016_auth_refresh_sessions`。但它**不构成当前权限模型恢复 PASS**，也不能代表当前 E2E 安全状态。

### 后续要求

1. 在当前 ACL 收紧状态之后重新生成一份代表当前状态的备份；新备份与旧备份均保留，不覆盖旧文件。
2. 备份时生成独立 ACL manifest，覆盖 Database / Schema / Tables / Sequences / Functions / default ACL / role membership。
3. 恢复脚本增加 ACL manifest 对比和逐项断言；结构 / 数据 PASS 与权限 PASS 分开输出。
4. 对 33 张业务表逐表比较 Runtime 权限；确保 `alembic_version` 无 Runtime DML、无 PUBLIC Schema USAGE、无 PUBLIC Function EXECUTE。
5. 记录数据库 Owner 与对象 Owner 为独立属性，避免将备份时 Owner 名称与之后变更混淆。
6. 当前工作站备份与 Docker named volume 仍属同一故障域，独立存储副本尚待完成。

**本次只读核查没有修改源库或恢复库，没有重新生成备份或重跑恢复脚本，也没有清理任何数据库 / volume。** API / Worker 曾处于运行状态；后续数据库写操作前仍须确认有序停写、备份和明确授权。


## 2026-12-07 — 当前 E2E 备份与 ACL Manifest 机制建设

### 已提交资产

- `backend/scripts/postgres/e2e/00_capture_acl_manifest.sql`：只读生成 JSON ACL / Owner manifest，覆盖 Database、相关角色属性 / 成员关系、public Schema、关系对象（含索引 Owner）、函数、Sequence 和 default ACL。
- `backend/scripts/postgres/e2e/create_verified_backup.ps1`：增加 `-ConfirmQuiesced`、独立管理员身份检查、E2E 零 client-session 检查、备份前后 Manifest 一致性检查、archive readability、ACL SQL 存在性检查及多文件 SHA256。
- `backend/scripts/postgres/e2e/05_verify_catalog.sql`：增加 PUBLIC Database / Schema / Relation / Function ACL、Migrator 直接表 ACL 和 default function ACL 的 fail-closed 检查。
- `backend/scripts/postgres/e2e/verify_backup_restore.ps1`：要求 dump + Manifest + Manifest SHA256；新建隔离数据库前拒绝重名；显式重建 per-database dump 未包含的数据库级 CONNECT ACL；分开报告结构 / 数据 PASS 和 Manifest PASS；失败保留恢复库。
- `backend/scripts/postgres/e2e/README.md`：补充操作步骤和边界。

### 实现设计

Manifest 对比不包含数据库名称，以允许恢复到唯一的新隔离库；但数据库 Owner 和数据库 ACL 仍然参与比较。Manifest 不采集密码哈希和业务数据。数据库级 ACL 不由单库 custom archive 负责恢复，因此恢复脚本按 E2E CONNECT allowlist 重建，并要求最终 Manifest 完全一致。

备份脚本先要求操作者确认停写，再检查目标数据库无任何 client backend（包括 idle session），执行源库 catalog / Runtime ACL 验收；随后在 pg_dump 前后各捕获一次 Manifest，并要求完全一致。此检查可发现备份窗口内 ACL / Owner / role metadata 发生变化，但不代替外部写入方停机确认。

### 当前执行状态

**本机当前状态备份与 ACL Manifest 已生成；隔离恢复尚未执行。** 2026-12-08 本机已先停止 Compose `api` / `worker`，保留 PostgreSQL 容器；`create_verified_backup.ps1 -ConfirmQuiesced` 成功，备份前后 Manifest 稳定，归档 TOC 可读。Dump：`gametest_ai_e2e-20261208-001531.dump`，180127 bytes，SHA256 `0C1BDCF3684C100240B2E7CBEF784C0DD7256031142302328A5281F3CA1C998C`；Manifest SHA256 `197AEF1A7700447561DA4238FACEE8F55006B569FB857161BAA6C81CCC2A736A`。复核发现 `verify_backup_restore.ps1` 曾被错误更新拼接破坏，已完整重建并复核扩展名 / hash / 新库保护 / 恢复后 Manifest 比对逻辑；新增 Windows PowerShell Parser CI job，等待 CI 结果。**在 Parser CI 通过前，不运行本机恢复脚本。** PostgreSQL 16.16 的 GitHub Actions role-isolation workflow 已加入真实 custom archive + ACL Manifest 隔离恢复 round-trip 步骤，并将目标架构分支纳入 push trigger。首轮 CI 已证明 Manifest SQL / JSON 解析通过；Runner 默认 PG18 `pg_restore` 对 PG16.16 server 发出不兼容的 `transaction_timeout` 设置，已修正为在 PostgreSQL 16.16 service container 内运行 `pg_dump` / `pg_restore`。修正后 GitHub Actions Run #197（`47863523284`）Success：Manifest JSON 解析、custom archive restore、完整 Manifest diff、Role Isolation rollback 均通过。

- 本机 Compose API / Worker 已停止；PostgreSQL 容器保持运行。
- 备份过程只读源库；未创建数据库或角色，未修改源库或历史恢复库 ACL。
- 新 dump / Manifest / TOC / SHA256 / ACL SQL 证据已生成。
- 未覆盖或删除历史备份、恢复演练库或 PostgreSQL named volume。
- 新备份代表 2026-12-08 当前 ACL 状态；尚未通过隔离恢复证明可恢复性。

### 本机下一步 Gate

1. 本地 Compose 持续连接方为 `api` / `worker`：执行 `docker compose --env-file .env.local-e2e -f docker-compose.local-e2e.yml stop api worker`；停止其他手动测试进程 / 外部写入方，PostgreSQL 容器保持运行。
2. 运行 `create_verified_backup.ps1 -ConfirmQuiesced`；若 session check 不为 0，立即停止，不绕过检查。
3. 检查输出文件与 SHA256，确认 archive 包含 ACL SQL，Manifest 前后稳定。
4. 等待 Windows PowerShell Parser CI 通过；再选择一个不存在的新 `gametest_ai_e2e_*` 数据库名，运行 `verify_backup_restore.ps1`。
5. 只有结构 / 数据和 Manifest 两个 Gate 都 PASS，才关闭当前备份恢复验收。
6. 将 dump、Manifest 和 hash 证据复制到独立故障域存储并在目标端重新校验；本机 volume + 本机 artifacts 仍不是独立灾难恢复方案。


## 2026-12-08 — 当前状态备份与本机隔离恢复验收 — PASS

### 备份证据

- 源数据库：`gametest_ai_e2e`；执行备份前已停止 Compose `api` / `worker`，PostgreSQL 容器保持运行。
- Dump：`gametest_ai_e2e-20261208-001531.dump`，180,127 bytes。
- Dump SHA256：`0C1BDCF3684C100240B2E7CBEF784C0DD7256031142302328A5281F3CA1C998C`。
- ACL Manifest：`gametest_ai_e2e-20261208-001531.acl.json`。
- Manifest SHA256：`197AEF1A7700447561DA4238FACEE8F55006B569FB857161BAA6C81CCC2A736A`。
- 操作者读取 Manifest 确认 Database Owner 为 `gametest_e2e_owner`。Database ACL 精确记录 Owner 的 CONNECT / CREATE / TEMPORARY、Migrator 与 Runtime 各自 CONNECT；无 PUBLIC 数据库授权。

### CI 与恢复脚本修正

GitHub Actions Run #199（[47864715824](https://github.com/pengfei-site/GameTest-AI/actions/runs/47864715824)）Success：
- Windows PowerShell 7 Parser job 对 `create_verified_backup.ps1` 与 `verify_backup_restore.ps1` 解析通过。
- PostgreSQL role-isolation 前向 / 回滚以及 Manifest 往返检查通过。

本机执行前审查发现，恢复脚本由 `gametest_admin` 直接 GRANT CONNECT 会导致 ACL grantor 不匹配源 Manifest。已在恢复脚本中修正为管理员先清理目标数据库 ACL，再 `SET ROLE gametest_e2e_owner` 执行 Runtime / Migrator CONNECT 授权，最后 RESET ROLE。修正提交：`d2c1634bc6660654b07ea74510da6e4579d54465`。

### 本机真实隔离恢复 — PASS

操作者在本机 PostgreSQL 16.16 执行恢复脚本，目标数据库：`gametest_ai_e2e_restore_acl_20261208`。完整输出中的验收标记：

```text
RESTORE_STRUCTURE_DATA_PASS
RESTORE_ACL_MANIFEST_PASS
```

结构 / 数据验收细节：
- 34 张普通表（含 Alembic 表）。
- 11 个 public functions。
- 75/75 validated foreign keys。
- 13 个 enabled user triggers。
- Alembic revision：`0016_auth_refresh_sessions`。

ACL 验收：恢复库实际 Manifest 与源备份 Manifest 完全一致。源数据库 `gametest_ai_e2e` 未被作为恢复目标。

恢复库保留用于检查；实际恢复 Manifest 文件：
`artifacts/postgres-e2e/backups/gametest_ai_e2e_restore_acl_20261208.actual-acl.json`。

### 当前安全状态与剩余事项

- 本机 E2E 备份与隔离恢复的结构 / 数据 Gate、ACL Manifest Gate 均 PASS。
- 未覆盖或删除历史备份、旧恢复演练库、当前源库或 PostgreSQL named volume。
- API / Worker 在备份前已停止；恢复后未记录重新启动。保持当前停机状态，直到后续工作明确要求恢复服务。
- Dump、Manifest 和校验文件仍在本机 artifacts；尚无独立故障域存储副本。必须另行复制到独立存储并在目标端校验 SHA256。**本机恢复成功不等于灾难恢复副本已完成。**
- 该结果不开放 Dev 数据库初始化 Gate，也不授权任何 Dev 数据库写操作。


## 2026-12-08 — E2E 备份独立物理磁盘副本验收 — PASS

### 物理故障域证据

操作者通过 `Get-Disk`、`Get-Partition` 和 Docker Desktop WSL VHDX 路径核对：

- Disk 0：YMTC YMSS2CB08D25MC，NVMe，953.87 GB；C: 与 D: 均位于该物理设备。
- Docker Desktop 数据文件：`C:\Users\55169\AppData\Local\Docker\wsl\disk\docker_data.vhdx`（约 3.97 GB），位于 Disk 0。
- Disk 1：WD Elements SE SSD，USB，931.51 GB；E: 分区位于该独立物理设备。
- 因此 E: 备份副本与 Docker Desktop 数据所在物理设备不同，满足本次独立物理磁盘故障域副本要求。

### 复制与目标端校验

- 源目录：`artifacts/postgres-e2e/backups`。
- 目标目录：`E:\GameTest-AI-Backups\PostgreSQL-E2E\2026-12-08`。
- 备份批次：`gametest_ai_e2e-20261208-001531`。
- 六份文件均已复制：`.dump`、`.sha256.txt`、`.acl.json`、`.acl.sha256.txt`、`.toc.txt`、`.acl-statements.txt`。
- 操作者逐文件比较源盘与 E: 目标副本 SHA256，六项全部匹配（6 / 6）。
- 目标端校验收据：`COPY-SHA256-VERIFICATION.txt`。
- 完整终端验收标记：`BACKUP_COPY_SHA256_PASS`。

**结果：PASS。** 该验收基于操作者提供的完整终端输出；文档记录的是实际完成的复制与哈希比较，不将其扩大解释为一次新的恢复演练。

### 最终安全状态

- 当前 E2E 快照：备份生成 PASS；本机隔离恢复结构 / 数据 PASS；ACL Manifest 精确比对 PASS；独立物理磁盘副本 SHA256 PASS。
- 原始备份、E: 副本、恢复数据库 `gametest_ai_e2e_restore_acl_20261208` 和 Docker named volume 均保留，未覆盖或删除。
- API / Worker 继续保持停止；本记录不授权启动应用或执行其他数据库写操作。
- E: 与源数据位于不同物理设备，但仍在同一地点。**异地、离线、不可变 / 防勒索备份仍未完成**；不得将本次结果描述为完整异地灾备。


## 2026-12-08 — USB 独立备份副本真实恢复 — PASS

操作者直接将 E: USB 备份副本作为恢复输入，执行：

- Dump：`E:\GameTest-AI-Backups\PostgreSQL-E2E\2026-12-08\gametest_ai_e2e-20261208-001531.dump`
- ACL Manifest：`E:\GameTest-AI-Backups\PostgreSQL-E2E\2026-12-08\gametest_ai_e2e-20261208-001531.acl.json`
- Restore DB：`gametest_ai_e2e_restore_usb_20261208`

实际终端输出同时出现 `RESTORE_STRUCTURE_DATA_PASS` 与 `RESTORE_ACL_MANIFEST_PASS`，并确认源库 `gametest_ai_e2e` 未被作为恢复目标。

恢复结构 / 数据核对：34 张表、11 个 public functions、75/75 validated FKs、13 个 enabled user triggers，Alembic revision `0016_auth_refresh_sessions`。恢复库 ACL Manifest 与源备份 Manifest 精确一致。恢复库已保留；实际 Manifest 文件位于 E: 备份目录：`gametest_ai_e2e_restore_usb_20261208.actual-acl.json`。

**结果：PASS。** USB 副本不仅完成六份证据文件的 6 / 6 SHA256 匹配，而且直接从 USB 读取并完成 PostgreSQL 隔离恢复，证明该副本具备已验证的可恢复性。

### 当前完整验收链

1. 当前状态 E2E custom dump 生成与 SHA256 / ACL Manifest 证据生成：PASS。
2. 工作站本机隔离恢复，结构 / 数据与 ACL Manifest：PASS。
3. USB 独立物理磁盘副本，六份文件 SHA256 逐项匹配：PASS。
4. 直接从 USB 副本执行隔离恢复，结构 / 数据与 ACL Manifest：PASS。

仍未完成的范围：异地存储、离线保管策略、不可变 / 防勒索存储及定期恢复演练。USB 与工作站处于同一地点，不能称为异地灾备。

安全状态：源数据库、工作站原始备份、USB 副本、恢复数据库 `gametest_ai_e2e_restore_acl_20261208` 与 `gametest_ai_e2e_restore_usb_20261208`、Docker named volume 均保留；没有执行删除或卷清理。API / Worker 继续保持停止。本次恢复不授权 Dev 数据库初始化或任何额外数据库写操作。


## 2026-12-08 — E2E 数据库恢复后运行态验收启动

### 本阶段目标与安全边界

备份、工作站隔离恢复、USB 独立物理磁盘副本及 USB 直接恢复已完成。本阶段转向恢复后的运行态隔离核查，确认源库与两个恢复库、API / Worker 服务状态、生效数据库连接目标及各库活动连接之间的边界。

新增只读脚本：

- `backend/scripts/postgres/e2e/inspect_restore_runtime.ps1`

脚本检查 Compose 全部服务状态、解析 API / Worker 生效配置中的数据库连接目标（仅输出协议 / 用户 / 主机 / 端口 / 数据库名，不输出密码）、PostgreSQL 容器状态，并查询以下数据库的 Owner、Runtime / Migrator CONNECT / CREATE / TEMP 能力及活动连接：

- `gametest_ai_e2e`
- `gametest_ai_e2e_restore_acl_20261208`
- `gametest_ai_e2e_restore_usb_20261208`

执行命令：

~~~powershell
.\backend\scripts\postgres\e2e\inspect_restore_runtime.ps1
~~~

### 初始状态（核查前）

当时尚未取得本机只读核查输出；后续结果见本节追加的“2026-12-08 本机恢复后只读运行态核查 — PASS”。

预期 Gate：

1. API / Worker 保持停止；PostgreSQL 容器保持运行且健康。
2. 源库及两个恢复库均存在，两个恢复库 Owner 为 `gametest_e2e_owner`。
3. 两个恢复库没有任何 client backend 连接。
4. API / Worker 的生效 `DATABASE_URL` 均只指向源库 `gametest_ai_e2e`，绝不指向恢复库。
5. 核对所有 `gametest_ai_e2e%` 数据库的活动连接归属；无未知写入方或意外应用连接。

重要 ACL 解释：两个恢复库通过了完整 ACL Manifest 精确比对，因此它们保留与源库相同的 Runtime / Migrator CONNECT 权限是预期状态。不能通过撤销恢复库 CONNECT 来制造隔离，否则会破坏 Manifest 等价性。运行态隔离应通过确认应用连接配置仅指向源库、恢复库无活动连接来证明。

本阶段目前没有启动 API / Worker，没有修改数据库、角色、ACL、恢复库或卷，也没有删除任何备份。上述脚本只读，不构成服务恢复授权。只有本机输出经审阅并通过 Gate 后，才进入 API / Worker 恢复决策。


### 2026-12-08 本机恢复后只读运行态核查 — PASS

操作者执行 `backend/scripts/postgres/e2e/inspect_restore_runtime.ps1`，完整输出确认：

| 检查项 | 实际结果 | 判定 |
|---|---|---|
| PostgreSQL 容器 | `running; health=healthy` | PASS |
| API | `Exited (0)` | PASS（保持停止） |
| Worker | `Exited (0)` | PASS（保持停止） |
| Migrate / Runtime ACL 一次性服务 | 均 `Exited (0)` | PASS（已完成的一次性任务） |
| API DATABASE_URL | 用户 `gametest_e2e`，目标 `postgres:5432/gametest_ai_e2e` | PASS |
| Worker DATABASE_URL | 用户 `gametest_e2e`，目标 `postgres:5432/gametest_ai_e2e` | PASS |
| 源库 Owner | `gametest_e2e_owner` | PASS |
| 本机恢复库 Owner | `gametest_e2e_owner` | PASS |
| USB 恢复库 Owner | `gametest_e2e_owner` | PASS |
| 三库 Runtime 权限 | CONNECT=true，CREATE=false，TEMP=false | 与 ACL 基线一致 |
| 三库 Migrator CONNECT | true | 与 ACL Manifest 精确恢复结果一致 |
| E2E client sessions | 无 | PASS |
| Runtime / Migrator 应用角色会话 | 三库均为 0 | PASS |

数据库连接目标只输出了协议、用户名、主机、端口和数据库名；密码未输出。两个恢复库虽然保留 Runtime / Migrator CONNECT 权限，但 API / Worker 的有效配置均明确指向源库，且三个 E2E 数据库当前均无 client backend 会话。

**本阶段只读运行态隔离 Gate：PASS。** 源库与两个恢复库的所有权、应用配置目标及当前连接状态均符合预期。

### 后续服务恢复边界

本次核查没有启动 API / Worker。只读 Gate 通过不等于 API / Worker 启动后的健康检查、数据库读写路径、Worker 空闲轮询及任务处理验收通过。启动服务属于新的运行态写入行为，须经操作者明确授权后单独执行；在授权前继续保持 API / Worker 停止，不触碰两个恢复库。

## 2026-12-08 — API / Worker 受控恢复与运行态隔离复核 — PASS

### 恢复前置检查

操作者在启动 Worker 前，对源库的 Outbox、Task、Attempt 做了只读盘点：

- Outbox：1 条 `dispatched`，无活动 lease。
- AI Task：1 条 `succeeded`（`requirement_analysis`），没有 queued / running 等待执行记录。
- Attempt：1 条 `succeeded`，无活动 lease；其历史 `lease_until` 已过期，但 Attempt 已成功结束，不构成待恢复执行。
- 唯一 Outbox 记录的 `attempt_count=26`，状态仍为 `dispatched`。Dispatcher 仅领取 `pending` 及租约过期的 `dispatching` 记录，不会因 `next_attempt_at` 已到期而重新领取 `dispatched` 记录。该历史重试次数仍应作为独立调查项，不将其误判为待派发任务。

### API 受控恢复

操作者执行 `docker compose --env-file .env.local-e2e -f docker-compose.local-e2e.yml up -d api`。API 日志报告 Application startup complete，`GET /health/live` 返回 HTTP 200 / `{"status":"ok"}`。随后 Compose 状态显示 API `healthy`，PostgreSQL `healthy`。一次性 `migrate` / `runtime-acl` 依赖任务正常 Exited。

**结果：API 进程与 liveness Gate PASS。** 结合此前 API SQLAlchemy Runtime 身份探测结果（`session_user=current_user=gametest_e2e`、数据库 `gametest_ai_e2e`），Runtime 身份验收有独立连接证据；本次 health endpoint 本身不替代数据库身份证明。

### Worker 受控恢复

操作者执行 `docker compose --env-file .env.local-e2e -f docker-compose.local-e2e.yml up -d worker`。Compose 报告 Worker Started，之后状态为 `Up`；Worker 日志出现：

```text
INFO:__main__:AI worker process started
```

该日志仅作为进程启动证据，不单独视为轮询或任务执行成功。

### Worker 心跳与数据库连接隔离复核

Worker 启动后等待约 30 秒，操作者在源库执行只读查询，结果：

```text
worker_id=local-provider-e2e-worker
status=active
process_id=1
started_at=2026-12-07 17:01:40.575365+00
last_seen_at=2026-12-07 17:02:30.672965+00
heartbeat_age=00:00:09.590566
stopped_at=NULL
```

同一时点 `pg_stat_activity` 汇总只显示源数据库 `gametest_ai_e2e` 的 client backend：

- `gametest_e2e`：5 个连接，`application_name` 为空。
- `gametest_e2e`：1 个独立 listener 连接，`application_name=gametest-ai-listener-cebad64ec36ddc52`。
- 管理员当前只读核验连接：`gametest_admin`，`application_name=psql`。
- 所有应用 Runtime 会话均连接源库，用户为 `gametest_e2e`。
- 本机恢复库 `gametest_ai_e2e_restore_acl_20261208` 与 USB 恢复库 `gametest_ai_e2e_restore_usb_20261208` 均未出现在活动连接结果中，即本次查询时无 client backend 连接。

Listener 的独立连接证明 Worker 已建立专用 PostgreSQL 会话；`idle` 状态与监听连接等待通知相符。进程心跳 `active` 且更新时间约 9.6 秒，符合配置的 10 秒心跳周期。

连接池中五个空 `application_name` 会话仅凭本次聚合查询不能逐一归属 API 或 Worker；因此不将其做超出证据的服务级归属断言。此前 API / Worker 各自的 SQLAlchemy Runtime 探测已分别证明其有效数据库身份均为 `gametest_e2e`，数据库目标均为 `gametest_ai_e2e`。

### 任务与 Outbox 未发生异常变化

恢复后复查：

- `ai_tasks`：仍为 1 条 `succeeded`。
- `outbox_events`：仍为 1 条 `dispatched`。
- 未创建新任务；没有证据显示 Worker 重放或重新派发该历史 Outbox 事件。

### 本阶段结论与边界

**API liveness / Compose health：PASS。Worker process startup / active persisted heartbeat：PASS。Runtime 数据库角色与源库目标：PASS。两个恢复库无活动连接：PASS。**

本次验收证明服务已受控恢复、Worker 心跳持久化更新、专用 Listener 会话存在，且运行态连接没有进入两个恢复库。它不等同于重新执行真实 Provider 端到端任务，也不宣称三个 task-type polling loop 都已通过独立任务执行验收；新任务执行与 fresh Outbox dispatch smoke test 仍保留为后续独立 Gate。

安全边界继续有效：不得删除两个恢复库、备份副本或 PostgreSQL named volume；不得使用 `docker compose down -v` 或 `docker volume prune`。



## 2026-12-08 — Dev PostgreSQL 初始化脚本交付（静态审查）

本步骤承接此前已完成的 Docker PostgreSQL 现状盘点，不重复执行盘点，也不对数据库执行写操作。

### 已形成的 Dev 专属执行文件

目录：`backend/scripts/postgres/dev/`

- `01_preflight.sql`：连接维护库 `postgres`，只读确认管理员身份、PostgreSQL 16、E2E Owner、目标数据库 / 角色名称冲突。
- `02_create_roles.sql`：创建 `gametest_dev_owner`、`gametest_dev_migrator`、`gametest_dev`，并仅授予 Migrator 显式 SET ROLE Owner 的成员关系。
- `03_create_database.sql`：创建 `gametest_ai`，Owner 为 `gametest_dev_owner`。
- `04_configure_owner_defaults.sql`：配置数据库 / Schema 权限、Schema Owner 和 Owner 的函数默认权限。
- `05_apply_runtime_acl.sql`：在 Alembic 到达 `0016_auth_refresh_sessions` 后应用 33 张 ORM 业务表的逐表 Runtime ACL，并对 PUBLIC 函数执行权限收紧。
- `06_verify_catalog.sql`：只读核对角色、成员关系、数据库 / Schema / 表 / 函数权限、Owner、外键、触发器和 Alembic revision。
- `README.md`：记录执行顺序、密码交互设置方式、PowerShell 命令及失败保护边界。

### 静态审查修正

- 修正 `02_create_roles.sql` 中 PL/pgSQL `DO` 块的起始定界符，避免角色创建脚本在执行时发生语法错误。
- 将 `01_preflight.sql` 的保留数据库清单更新为实际存在的 ACL 恢复库和 USB 恢复库名称，避免沿用过期的 restore drill 名称。
- Dev SQL 全部使用明确目标库断言与 `ON_ERROR_STOP`；创建脚本拒绝覆盖已存在的数据库 / 角色，不包含 DROP、重建或清理逻辑。
- Runtime ACL 使用 Dev 专属 allowlist，不复用 E2E 的 SQL 执行文件；Dev Runtime 不获得 Owner / Migrator 成员关系、DDL、TRUNCATE、REFERENCES、TRIGGER 或 Alembic 表权限。
- 密码不写入 SQL、Git 或命令行参数，使用 psql `\\password` 交互设置。

### 当前状态

**文件已提交，数据库尚未执行创建。** 本次仅修改 GitHub 文件，没有连接 PostgreSQL、创建角色 / 数据库、设置密码、执行 Alembic 或修改任何 ACL。

接下来的操作是由操作者按 `backend/scripts/postgres/dev/README.md` 执行 Dev 建库与角色配置流程。若任一步失败，保留现场并停止，不执行 DROP / 重建回滚。E2E 源库、两个恢复库及 Docker named volume 均保持原样。


## 2026-12-08 — Dev PostgreSQL 初始化与角色隔离真实执行验收 — PASS

> **结果：Dev 数据库 `gametest_ai` 已在现有 PostgreSQL 16.16 Docker 实例中完成初始化；Alembic、Catalog、Runtime TCP 认证及最小权限实测全部通过。** 本节更新并取代前文“Dev 数据库尚未执行创建”的阶段性状态。E2E 源库及两个 E2E 恢复库未作为本次操作目标。

### 实际执行顺序与结果

1. 使用 `gametest_admin` 完成 Dev 角色和数据库创建；分别通过 psql 交互式 `\\password` 设置 `gametest_dev_migrator` 与 `gametest_dev` 密码。密码未写入脚本、Git 或文档。
2. 执行 `04_configure_owner_defaults.sql`，事务正常提交，完成 `gametest_ai` 的 Schema Owner、权限及 Owner 默认权限配置。
3. 通过容器 TCP 地址 `172.18.0.2` 使用 `gametest_dev_migrator` 登录成功；`current_database()=gametest_ai`，且 `pg_has_role(session_user, 'gametest_dev_owner', 'SET')=true`。
4. 使用临时 Python 脚本启动 Alembic，避免 PowerShell 将多行 Python 代码传给 `python -c` 时发生引号解析错误。脚本通过 `getpass()` 交互读取 Migrator 密码，在子进程环境中设置 `DATABASE_URL` 与 `DATABASE_MIGRATION_ROLE=gametest_dev_owner`，没有修改 `.env`。Alembic 从空库连续执行至 `0016_auth_refresh_sessions`，命令正常退出。
5. 执行 `05_apply_runtime_acl.sql`，事务以 `COMMIT` 正常结束。
6. 执行只读 `06_verify_catalog.sql`，返回 `DEV_CATALOG_VERIFY_PASS`，数据库为 `gametest_ai`，PostgreSQL 为 16.16，revision 为 `0016_auth_refresh_sessions`。

### Catalog 验收证据

- 34 张普通表（33 张业务表及 `alembic_version`）全部由 `gametest_dev_owner` 持有。
- `alembic_version` 对 Runtime 的 SELECT / INSERT / UPDATE / DELETE 权限均为 false。
- 11 个 public 保护函数全部由 `gametest_dev_owner` 持有；Runtime 的函数 EXECUTE 权限全部为 false，函数均非 SECURITY DEFINER。
- 业务表逐表权限与 Dev Runtime allowlist 一致；无额外的 TRUNCATE / REFERENCES / TRIGGER 权限。
- Catalog 验收脚本以 `ROLLBACK` 结束，这是只读验证事务的预期行为，不是失败或回滚初始化结果。

### Runtime 新鲜 TCP 登录与有效权限实测

操作者使用容器 TCP 地址 `172.18.0.2`，以 `gametest_dev` 通过密码认证建立独立 psql 会话。查询结果：

| 检查 | 实际结果 |
|---|---|
| `current_user / session_user` | `gametest_dev / gametest_dev` |
| `current_database()` | `gametest_ai` |
| 可 SET ROLE 为 `gametest_dev_owner` | false |
| public Schema USAGE | true |
| SELECT `public.users` | true |
| INSERT `public.users` | false |
| UPDATE `public.outbox_events` | true |
| SELECT `public.alembic_version` | false |

Migrator 的独立 TCP 密码认证及 SET ROLE Owner 能力此前已单独通过。以上 Runtime 探测是真实登录后的权限函数查询，不是管理员会话下的模拟授权检查。

### 最终结论与安全边界

**Dev PostgreSQL 初始化与数据库角色隔离：PASS。** 角色创建、数据库创建、Owner 默认权限、Alembic head、Runtime ACL、Catalog 断言及 Runtime TCP 有效权限均已完成。

本次只针对 `gametest_ai` 及 `gametest_dev_owner` / `gametest_dev_migrator` / `gametest_dev` 角色体系。没有删除或重建任何数据库，没有修改 E2E 源库及两个恢复库，没有删除 PostgreSQL named volume，也没有执行 `docker compose down -v` 或 `docker volume prune`。本次验收不代表 API / Worker 已使用 Dev 配置启动；应用接入与运行态验收属于后续独立步骤。
