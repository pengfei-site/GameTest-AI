# G5 / G6 / G7 Prompt Pack — Daily Sign-in System V5

**Target branch:** `refactor/v2.0.0-architecture`  
**Organization:** GameTest AI (`8e7fe89e-3b79-4f13-afff-e8162c151da1`)  
**Project:** 测试项目 (`4d2b38be-adf4-401b-b8f5-ea0f356a852f`)  
**Prompt pack:** `config/ai-prompts/g5-g6-g7-signin-v5.json`

## 1. Configuration intent

- G5 reuses the existing organization prompt template `requirement_analysis_acceptance_v1` and adds a new immutable prompt version.
- G6 and G7 each use an organization-level prompt with `code=default`, their respective `business_type`, and an enabled template. This is required by the current service selectors.
- The pack changes no provider, model, API credential, project, or AI Review setting.
- G5 selects an explicit `prompt_version_id`; G6/G7 select the latest version under the enabled matching template.
- G6/G7 output schemas document the accepted model-output payloads. Runtime deterministic validators remain authoritative; the executor does not use the stored JSON Schema as a replacement for code validation.

## 2. G5 — Requirement Analysis (schema 2.0)

### Runtime input variables

| Variable | Runtime source | Type passed to renderer |
|---|---|---|
| `requirement` | Frozen source requirement text | string |

Only `{{requirement}}` is supported by `RequirementAnalysisTaskExecutor._render_prompt`. Unknown variables fail execution.

### AI output contract

Top-level object: exactly `analysis_result`, `questions`. Unknown fields are rejected.

| Path | Runtime type / constraints |
|---|---|
| `analysis_result.modules[]` | required non-empty array; each item requires `module_key`, `module_name` |
| `modules[].module_key` | unique within the analysis; normalized to uppercase; pattern `^[A-Z][A-Z0-9_-]{0,99}$` |
| `modules[].module_name` | non-empty string, max 200; duplicate names are allowed |
| `analysis_result.summary` | required non-empty string, max 8000 |
| `analysis_result.business_rules[]` | optional array; each item requires `rule_id`, `module_key`, `rule_text`, `source_text`, `status` |
| `business_rules[].rule_id` | non-empty string, max 100; unique within the analysis |
| `business_rules[].module_key` | must reference an item in `modules[]` |
| `business_rules[].rule_text` | non-empty string, max 4000 |
| `business_rules[].source_text` | non-empty string, max 4000 |
| `business_rules[].status` | `confirmed` or `needs_confirmation` |
| `analysis_result.preconditions[]` | optional array of nonblank strings |
| `analysis_result.states[]` | optional array of nonblank strings |
| `analysis_result.numeric_constraints[]` | optional array; each item requires `name`, `value`; optional `unit`, `description` |
| `analysis_result.exception_cases[]` | optional array of nonblank strings |
| `questions[]` | required array (may be empty); each item requires `question_text`, `module_key`; optional `question_key`, `source_text` |
| `questions[].module_key` | must reference an item in `analysis_result.modules[]` |
| `questions[].question_key` | optional non-empty string, max 100; supplied keys must be unique |
| `questions[].source_text` | optional string, max 4000 |

The reserved module is exactly `module_key=OTHER`, `module_name=其他模块`. If the model omits OTHER, the server appends it. If the model supplies OTHER with a different display name, the server normalizes its name to the canonical label. A non-OTHER module cannot use the reserved display name. Any rule or question that cannot be reliably classified must explicitly reference OTHER. Missing or unknown references are rejected; they are not guessed.

The AI must not output `module_id` or `is_other`. The server generates UUIDs and persists module rows. The immutable `analysis_result.modules[]` snapshot then contains `module_id`, `module_key`, `module_name`, `is_other`; each business rule snapshot also receives its server-owned `module_id`. `RequirementQuestion.module_id` is persisted from its source question's module key. Confirmation events inherit the question's module ID in the service layer and the database enforces that relationship.

`questions[]` is the only source of clarification questions. The new schema does not accept `analysis_result.open_questions[]`; historical analysis JSON is retained unchanged. The manual analysis API has a compatibility adapter for legacy `module` / `open_questions` input, but the AI executor accepts only schema 2.0.

### Runtime persistence

The executor parses the exact top-level fields and validates all module references. The result writer:
1. Reuses the OTHER module row created when the analysis task was queued.
2. Creates additional module rows and server-generated IDs.
3. Adds module IDs to the immutable analysis snapshot and each business-rule snapshot.
4. Creates one clarification row per `questions[]` item using the referenced module ID.
5. Commits the analysis result, hash, modules, and questions in the same transaction as task completion.

Question keys missing from AI output are assigned `Q-001` style keys; duplicate keys are rejected. `analysis_schema_version` for new analyses is `2.0`. Historical schema 1.0 records are not rewritten.
 
### Prompt database installation

The repository prompt pack is updated to schema 2.0. To install its new immutable G5 PromptVersion in the local database, run from the repository root while the local API is available:

```powershell
.\scripts\configure-ai-prompts.ps1 -Stages G5
```

The script reuses the known G5 template and creates a new version only when the text or schemas differ. Prompt versions are listed newest-first, so the Requirements workspace defaults to the new version after installation. This repository change updates the prompt pack but does not claim that the user's local database has already been modified; the script's resulting version ID must be verified in the local API.
 
## 3. G6 — Test Point Generation

### Selector and runtime input variables

The service selector requires:
- `PromptTemplate.code = generation_profile` (default `default`)
- `business_type = test_point_generation`
- `is_enabled = true`
- organization-level prompt preferred over system-level prompt
- highest `version_no` selected

The executor supports exactly these prompt variables:

| Variable | Frozen snapshot source | Rendered form |
|---|---|---|
| `requirement_context` | full effective context | JSON string |
| `context_snapshot` | full effective context | JSON string |
| `analysis_result` | context.analysis_result | JSON string |
| `business_rules` | context.business_rules | JSON string |
| `resolved_questions` | context.resolved_questions | JSON string |
| `options` | execution options | JSON string |
| `generation_profile` | task snapshot | string |
| `context_sha256` | task snapshot | string |
| `batch_id` | task snapshot | string |
| `analysis_id` | task snapshot | string |

### Output contract

The executor accepts either the root collection or a wrapper containing only `test_point_collection`, but its fixed system message requests the root form. The output schema therefore describes the root form: exactly `points`. The model must not output `module`, `module_id`, `module_key`, or any other module-ownership field.

| Path | Runtime constraints |
|---|---|
| `points` | non-empty array |
| `points[].point_id` | non-empty string |
| `points[].requirement_id` | non-empty string; must identify exactly one confirmed source business rule |
| `points[].category` | one of `positive`, `negative`, `boundary`, `exception`, `state`, `data` |
| `points[].title` | non-empty string |
| `points[].test_objective` | non-empty string |
| `points[].coverage_description` | non-empty string |
| `points[].priority` | one of `P0`, `P1`, `P2`, `P3` |
| `points[].source_rule` | non-empty string; must exactly equal the referenced source rule's `rule_text` |

The model-output executor accepts no additional collection or point fields. The shared content validator permits an optional non-empty collection-level `module` only when validating already-persisted server-owned content for edit and G7 source admission; it is not part of the AI response contract. Point IDs must be unique. The validator rejects unknown and duplicate source rule IDs, excludes `needs_confirmation` rules, enforces exact source text, categories and priorities, and retains duplicate/similarity diagnostics.

### Server-owned module inheritance

G6 no longer has a collection-level module. The ResultWriter reads the batch's immutable `context_snapshot`, verifies its analysis identity, validates the frozen module list against database module rows scoped to the same analysis/organization/project, and builds a unique confirmed-rule map. For each generated point it uses `requirement_id` to resolve the source rule, then derives `module_id` and the display module name from that rule. The AI cannot assign module ownership: the executor parser rejects any collection-level module, and the ResultWriter independently accepts only the points-only result. The shared validator's optional module metadata path is used only for persisted/edit/source-admission content. TestPoint rows receive explicit `analysis_id` and `module_id`; the PostgreSQL insert trigger independently verifies that assignment against the frozen source rule. The module identity remains immutable after insertion.
### Clarification gate

Before generation, the service requires every clarification question to have a latest `resolved` or `revised` event with non-empty `resolution_text`. The three unresolved questions in the supplied V5 requirement therefore correctly block G6.

The deterministic validator excludes `needs_confirmation` rules. The ResultWriter independently revalidates the source-rule and module mapping before inserting any TestPoint.

## 4. G7 — Test Case Generation

### Selector and runtime input variables

The service selector requires:
- `PromptTemplate.code = generation_profile` (the API request supplies the profile; use `default`)
- `business_type = test_case_generation`
- `is_enabled = true`
- organization-level template preferred, otherwise system-level fallback
- latest prompt version selected

The executor supports exactly these variables:

| Variable | Frozen snapshot source | Rendered form |
|---|---|---|
| `test_point` | current snapshot content | JSON string |
| `test_point_snapshot` | immutable source snapshot | JSON string |
| `source_snapshot` | immutable source snapshot | JSON string |
| `context_snapshot` | frozen G6 context | JSON string |
| `requirement_context` | frozen G6 context | JSON string |
| `business_rules` | context.business_rules | JSON string |
| `options` | generation options | JSON string |
| `generation_profile` | task snapshot | string |
| `snapshot_id` | current source snapshot | string |
| `point_key` | current source snapshot | string |
| `context_sha256` | task snapshot | string |

### Output contract

Top-level object: exactly `candidates`.

| Path | Runtime constraints |
|---|---|
| `candidates` | array; empty array is permitted but reported as warning |
| `candidates[].title` | required non-empty string, max 200 |
| `candidates[].objective` | required non-empty string, max 2000 |
| `candidates[].preconditions` | optional array of non-empty strings, each max 1000; defaults to empty |
| `candidates[].steps` | required non-empty array |
| `steps[].step_no` | required integer, exactly 1..N in array order; booleans are rejected |
| `steps[].action` | required non-empty string, max 2000 |
| `steps[].expected_result` | required non-empty string, max 2000 |
| `candidates[].postconditions` | optional array of non-empty strings, each max 1000; defaults to empty |
| `candidates[].priority` | required one of `P0`, `P1`, `P2`, `P3` |
| `candidates[].test_data` | optional JSON object; defaults to empty object |

Unknown fields at the output, candidate, or step level are rejected. Duplicate normalized candidates are rejected. The prompt asks for all seven candidate fields, while the schema accurately records that the validator permits the three defaulted fields to be omitted.

The per-step `expected_result` is a required string, not a single case-level expected-result field. This preserves the step-by-step expected-result structure.

## 5. Source-specific handling — Daily Sign-in System V5

G5 must extract explicit rules from the document, including:
- one successful sign-in per account per server natural day;
- the server-day interval stated in the source;
- the seven-day reward amounts;
- consecutive-day reset and day-seven cycle restart;
- month transition does not automatically reset the consecutive count;
- reward grant failure must not mark the sign-in as successful;
- duplicate requests must not grant duplicate rewards;
- UI states, balance refresh, and stated error handling.

The following three items remain clarification questions, not confirmed features:
1. Cross-time-zone travel and the server-time-zone policy.
2. Whether missed dates can be backfilled.
3. Whether a monthly cumulative reward exists.

No prompt may invent the answer to these questions. G6 must remain blocked until the question-resolution records exist. Resolving a question does not by itself rewrite the frozen G5 analysis result; if the answer introduces a new rule, the requirement-analysis revision path must create a new confirmed analysis basis before that new behavior is used as a G6 source rule.

## 6. Database installation

Run from the repository root after pulling this commit:

```powershell
.\scripts\configure-ai-prompts.ps1 -Stages G5,G6
```

The script authenticates interactively against the local API, verifies that the signed-in user can access the exact GameTest AI organization, and uses the supported AI configuration API. It:
- adds a new G5 version to the known existing template;
- creates G6/G7 organization templates with `code=default` if absent;
- creates a new version only when matching prompt text/schema does not already exist;
- enables an existing matching G6/G7 template if it is disabled;
- does not alter providers, models, credentials, projects, or AI Review;
- never prints or writes the password or access token to disk.

The script is idempotent for an already-installed matching prompt version. It intentionally fails rather than creating a duplicate G5 template if the known G5 template ID is absent or has a mismatched type.
