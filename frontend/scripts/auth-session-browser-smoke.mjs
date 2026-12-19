// Browser smoke also covers Slice 04-D clarification and TestPoint readiness.
import process from "node:process";
import { URL } from "node:url";
import { Console } from "node:console";

import { chromium } from "playwright";

const logger = new Console({ stdout: process.stdout, stderr: process.stderr });
const baseUrl = process.env.AUTH_BROWSER_BASE_URL ?? "http://127.0.0.1:4173";
const browser = await chromium.launch({ headless: true });
const context = await browser.newContext();
const page = await context.newPage();

let refreshToken = "initial-refresh";
let accessToken = null;
let refreshCount = 0;
let expireProjectsOnce = false;
let loggedOut = false;
let requirementWorkspaceEnabled = false;
let forceRequirementRevisionConflict = true;
let requirementRevision = 2;
let requirementGenerationRequest = null;
let requirementGenerationIdempotencyKey = null;

const requirementProject = {
  id: "project-browser",
  organization_id: "org-browser",
  name: "浏览器验收项目",
  key: "BROWSER",
  description: "需求确认工作区浏览器验收",
  status: "active",
  created_by: "browser-user",
  created_at: "2026-12-18T00:00:00Z",
  updated_at: "2026-12-18T00:00:00Z",
  deleted_at: null,
  deleted_previous_status: null,
};
const requirementDocument = {
  id: "document-browser",
  title: "退款需求",
  description: "退款规则",
  status: "active",
  created_at: "2026-12-18T00:00:00Z",
};
const requirementVersion = {
  id: "version-browser",
  version_no: 1,
  original_filename: "refund.md",
  content_type: "text/markdown",
  extracted_text: "用户可申请退款。",
  content_sha256: "b".repeat(64),
  parse_status: "succeeded",
  created_at: "2026-12-18T00:00:00Z",
};
const requirementAnalysisId = "analysis-browser";
const requirementQuestionId = "question-browser";
const requirementAnalysis = () => ({
  id: requirementAnalysisId,
  document_version_id: requirementVersion.id,
  revision_no: 1,
  is_current: true,
  status: "succeeded",
  analysis_schema_version: "1.0",
  analysis_result: { summary: "退款规则分析" },
  analysis_sha256: "a".repeat(64),
  source_content_sha256: requirementVersion.content_sha256,
  clarification_revision: requirementRevision,
  created_at: "2026-12-18T00:00:00Z",
  finished_at: "2026-12-18T00:00:01Z",
});
const concurrentResolutionEvent = {
  id: "event-concurrent",
  question_id: requirementQuestionId,
  analysis_id: requirementAnalysisId,
  action: "resolved",
  resolution_text: "并发确认：仅未发货订单可以退款。",
  comment: "另一位用户已确认",
  revision_no: 3,
  actor_user_id: "browser-concurrent-user",
  created_at: "2026-12-18T00:00:02Z",
};
let requirementQuestion = {
  id: requirementQuestionId,
  analysis_id: requirementAnalysisId,
  question_no: 1,
  question_key: "REFUND_ELIGIBILITY",
  question_text: "退款申请需要明确哪些可退款条件？",
  source_text: "用户可申请退款。",
  current_status: "pending",
  latest_event: null,
};
const requirementEvents = [];
const requirementReadiness = () => {
  const canGenerate = requirementQuestion.current_status === "confirmed";
  return {
    analysis_id: requirementAnalysisId,
    can_generate_test_points: canGenerate,
    blockers: canGenerate
      ? []
      : [
          {
            code: "UNRESOLVED_QUESTIONS",
            message:
              "All clarification questions must be resolved before TestPoint generation",
            question_ids: [requirementQuestionId],
          },
        ],
    clarification_revision: requirementRevision,
  };
};

await context.addCookies([
  {
    name: "gt_refresh",
    value: refreshToken,
    domain: "127.0.0.1",
    path: "/api/v1/auth",
    httpOnly: true,
    sameSite: "Strict",
  },
]);

await page.route("**/api/v1/**", async (route) => {
  const request = route.request();
  const url = new URL(request.url());
  const path = url.pathname;
  const authorization = request.headers()["authorization"];

  if (path === "/api/v1/auth/refresh" && request.method() === "POST") {
    const cookie = request.headers()["cookie"] ?? "";
    if (loggedOut || !cookie.includes(`gt_refresh=${refreshToken}`)) {
      await route.fulfill({
        status: 401,
        body: JSON.stringify({ detail: "invalid refresh" }),
      });
      return;
    }
    refreshCount += 1;
    accessToken = `browser-access-${refreshCount}`;
    refreshToken = `browser-refresh-${refreshCount}`;
    await route.fulfill({
      status: 200,
      contentType: "application/json",
      headers: {
        "set-cookie": `gt_refresh=${refreshToken}; Path=/api/v1/auth; HttpOnly; SameSite=Strict`,
      },
      body: JSON.stringify({
        data: {
          access_token: accessToken,
          token_type: "bearer",
          expires_at: "2026-12-07T12:00:00Z",
        },
        meta: { request_id: "browser-refresh" },
      }),
    });
    return;
  }

  if (path === "/api/v1/auth/logout" && request.method() === "POST") {
    if (authorization !== `Bearer ${accessToken}`) {
      await route.fulfill({ status: 401, body: "{}" });
      return;
    }
    loggedOut = true;
    await route.fulfill({
      status: 204,
      headers: {
        "set-cookie":
          "gt_refresh=; Path=/api/v1/auth; Max-Age=0; HttpOnly; SameSite=Strict",
      },
    });
    return;
  }

  if (path === "/api/v1/me" && request.method() === "GET") {
    if (authorization !== `Bearer ${accessToken}`) {
      await route.fulfill({
        status: 401,
        body: JSON.stringify({ detail: "expired" }),
      });
      return;
    }
    await route.fulfill({
      status: 200,
      contentType: "application/json",
      body: JSON.stringify({
        data: {
          id: "browser-user",
          email: "browser@example.com",
          display_name: "Browser User",
        },
        meta: { request_id: "browser-me" },
      }),
    });
    return;
  }

  if (path === "/api/v1/me/organizations" && request.method() === "GET") {
    await route.fulfill({
      status: authorization === `Bearer ${accessToken}` ? 200 : 401,
      contentType: "application/json",
      body: JSON.stringify({
        data: [
          {
            id: "org-browser",
            name: "Browser Org",
            slug: "browser-org",
            status: "active",
            created_at: "2026-12-07T00:00:00Z",
          },
        ],
        meta: { request_id: "browser-orgs" },
      }),
    });
    return;
  }

  if (
    path === "/api/v1/organizations/org-browser/projects" &&
    request.method() === "GET"
  ) {
    if (expireProjectsOnce) {
      expireProjectsOnce = false;
      await route.fulfill({
        status: 401,
        body: JSON.stringify({ detail: "access token expired" }),
      });
      return;
    }
    await route.fulfill({
      status: authorization === `Bearer ${accessToken}` ? 200 : 401,
      contentType: "application/json",
      body: JSON.stringify({
        data: requirementWorkspaceEnabled ? [requirementProject] : [],
        meta: {
          request_id: "browser-projects",
          page: 1,
          page_size: 20,
          total: 0,
        },
      }),
    });
    return;
  }
  if (
    path === "/api/v1/projects/project-browser/requirement-documents" &&
    request.method() === "GET"
  ) {
    await route.fulfill({
      status: 200,
      contentType: "application/json",
      body: JSON.stringify({
        data: [requirementDocument],
        meta: { request_id: "browser-requirement-documents" },
      }),
    });
    return;
  }

  if (
    path ===
      "/api/v1/projects/project-browser/requirement-documents/document-browser/versions" &&
    request.method() === "GET"
  ) {
    await route.fulfill({
      status: 200,
      contentType: "application/json",
      body: JSON.stringify({
        data: [requirementVersion],
        meta: { request_id: "browser-requirement-versions" },
      }),
    });
    return;
  }

  if (
    path === "/api/v1/organizations/org-browser/ai/providers" &&
    request.method() === "GET"
  ) {
    await route.fulfill({
      status: 200,
      contentType: "application/json",
      body: JSON.stringify({
        data: [
          {
            id: "provider-browser",
            status: "active",
            credential_configured: true,
          },
        ],
        meta: { request_id: "browser-ai-providers" },
      }),
    });
    return;
  }

  if (
    path === "/api/v1/organizations/org-browser/ai/models" &&
    request.method() === "GET"
  ) {
    await route.fulfill({
      status: 200,
      contentType: "application/json",
      body: JSON.stringify({
        data: [
          {
            id: "model-browser",
            provider_config_id: "provider-browser",
            model_code: "browser-model",
            display_name: "Browser Model",
            is_enabled: true,
          },
        ],
        meta: { request_id: "browser-ai-models" },
      }),
    });
    return;
  }

  if (
    path === "/api/v1/organizations/org-browser/prompts" &&
    request.method() === "GET"
  ) {
    await route.fulfill({
      status: 200,
      contentType: "application/json",
      body: JSON.stringify({
        data: [
          {
            id: "prompt-browser",
            code: "requirement-analysis",
            name: "需求分析模板",
            business_type: "requirement_analysis",
            is_enabled: true,
          },
        ],
        meta: { request_id: "browser-prompts" },
      }),
    });
    return;
  }

  if (
    path ===
      "/api/v1/organizations/org-browser/prompts/prompt-browser/versions" &&
    request.method() === "GET"
  ) {
    await route.fulfill({
      status: 200,
      contentType: "application/json",
      body: JSON.stringify({
        data: [
          {
            id: "prompt-version-browser",
            prompt_template_id: "prompt-browser",
            version_no: 1,
          },
        ],
        meta: { request_id: "browser-prompt-versions" },
      }),
    });
    return;
  }

  if (
    path ===
      "/api/v1/projects/project-browser/requirement-documents/document-browser/analyses" &&
    request.method() === "GET"
  ) {
    await route.fulfill({
      status: 200,
      contentType: "application/json",
      body: JSON.stringify({
        data: [requirementAnalysis()],
        meta: { request_id: "browser-analyses" },
      }),
    });
    return;
  }

  if (
    path ===
      "/api/v1/projects/project-browser/analyses/analysis-browser/questions" &&
    request.method() === "GET"
  ) {
    await route.fulfill({
      status: 200,
      contentType: "application/json",
      body: JSON.stringify({
        data: [requirementQuestion],
        meta: { request_id: "browser-questions" },
      }),
    });
    return;
  }

  if (
    path ===
      "/api/v1/projects/project-browser/analyses/analysis-browser/generation-readiness" &&
    request.method() === "GET"
  ) {
    await route.fulfill({
      status: 200,
      contentType: "application/json",
      body: JSON.stringify({
        data: requirementReadiness(),
        meta: { request_id: "browser-readiness" },
      }),
    });
    return;
  }

  if (
    path ===
      "/api/v1/projects/project-browser/analyses/analysis-browser/questions/question-browser/events" &&
    request.method() === "GET"
  ) {
    await route.fulfill({
      status: 200,
      contentType: "application/json",
      body: JSON.stringify({
        data: requirementEvents,
        meta: { request_id: "browser-question-events" },
      }),
    });
    return;
  }

  if (
    path ===
      "/api/v1/projects/project-browser/analyses/analysis-browser/questions/question-browser/resolution-events" &&
    request.method() === "POST"
  ) {
    const input = request.postDataJSON();
    if (forceRequirementRevisionConflict) {
      forceRequirementRevisionConflict = false;
      requirementEvents.push(concurrentResolutionEvent);
      requirementQuestion = {
        ...requirementQuestion,
        current_status: "confirmed",
        latest_event: concurrentResolutionEvent,
      };
      requirementRevision = 3;
      await route.fulfill({
        status: 409,
        contentType: "application/json",
        body: JSON.stringify({
          error: {
            code: "CLARIFICATION_REVISION_CONFLICT",
            message: "Clarification revision changed",
          },
        }),
      });
      return;
    }
    if (input.expected_clarification_revision !== requirementRevision) {
      await route.fulfill({
        status: 409,
        contentType: "application/json",
        body: JSON.stringify({
          error: {
            code: "CLARIFICATION_REVISION_CONFLICT",
            message: "Clarification revision changed",
          },
        }),
      });
      return;
    }
    const event = {
      id: "event-revised",
      question_id: requirementQuestionId,
      analysis_id: requirementAnalysisId,
      action: input.action,
      resolution_text: input.resolution_text ?? null,
      comment: input.comment ?? null,
      revision_no: requirementRevision + 1,
      actor_user_id: "browser-user",
      created_at: "2026-12-18T00:00:03Z",
    };
    requirementEvents.push(event);
    requirementRevision += 1;
    requirementQuestion = {
      ...requirementQuestion,
      current_status: "confirmed",
      latest_event: event,
    };
    await route.fulfill({
      status: 201,
      contentType: "application/json",
      body: JSON.stringify({
        data: event,
        meta: { request_id: "browser-resolution-event" },
      }),
    });
    return;
  }

  if (
    path ===
      "/api/v1/projects/project-browser/analyses/analysis-browser/test-point-generation-batches" &&
    request.method() === "POST"
  ) {
    requirementGenerationRequest = request.postDataJSON();
    requirementGenerationIdempotencyKey =
      request.headers()["idempotency-key"] ?? null;
    if (
      requirementGenerationRequest.expected_clarification_revision !==
      requirementRevision
    ) {
      await route.fulfill({
        status: 409,
        contentType: "application/json",
        body: JSON.stringify({
          error: {
            code: "CLARIFICATION_REVISION_CONFLICT",
            message: "Clarification revision changed",
          },
        }),
      });
      return;
    }
    await route.fulfill({
      status: 202,
      contentType: "application/json",
      body: JSON.stringify({
        data: {
          task_id: "task-browser",
          resource_type: "test_point_generation_batch",
          resource_id: "batch-browser",
          status: "queued",
          status_url: "/api/v1/ai-tasks/task-browser",
          events_url: "/api/v1/ai-tasks/task-browser/events",
        },
        meta: { request_id: "browser-generation" },
      }),
    });
    return;
  }

  await route.fulfill({
    status: 404,
    body: JSON.stringify({ detail: `Unhandled browser test API: ${path}` }),
  });
});

try {
  await page.goto(baseUrl, { waitUntil: "networkidle" });
  await page
    .getByRole("heading", { name: "Browser Org", exact: true })
    .waitFor();
  if (!(await page.getByText("browser@example.com").isVisible())) {
    throw new Error(
      "Refresh-cookie session was not restored on initial page load.",
    );
  }

  const refreshCountBeforeReload = refreshCount;
  await page.reload({ waitUntil: "networkidle" });
  await page
    .getByRole("heading", { name: "Browser Org", exact: true })
    .waitFor();
  if (refreshCount <= refreshCountBeforeReload) {
    throw new Error(
      "Reload did not exchange the refresh cookie for a new access token.",
    );
  }

  expireProjectsOnce = true;
  await page.getByRole("link", { name: "项目中心", exact: true }).click();
  await page.getByRole("heading", { name: "项目管理" }).waitFor();
  // Wait for the project query (including a possible 401 -> refresh -> retry)
  // to finish before asserting the refresh counter; the page heading renders
  // before the asynchronous query settles.
  await page.getByRole("heading", { name: "当前组织还没有项目" }).waitFor();
  if (refreshCount < refreshCountBeforeReload + 2) {
    throw new Error(
      "An expired access-token response did not trigger refresh and retry.",
    );
  }

  requirementWorkspaceEnabled = true;
  await page.getByRole("link", { name: "需求中心", exact: true }).click();
  await page.getByRole("heading", { name: "需求管理" }).waitFor();
  await page.getByRole("button", { name: "打开分析工作区" }).click();
  await page.getByRole("heading", { name: "需求确认工作区" }).waitFor();
  await page.getByRole("button", { name: "查看确认历史" }).click();
  await page.getByText("尚无确认记录。").waitFor();

  await page.getByLabel("确认说明").fill("仅未发货订单可以申请退款。");
  await page.getByRole("button", { name: "提交确认记录" }).click();
  await page
    .getByText("确认记录已被其他人更新。页面已刷新最新状态，请核对后重新提交。")
    .waitFor();
  await page.getByText("已确认", { exact: true }).waitFor();
  if (requirementRevision !== 3) {
    throw new Error("The simulated concurrent revision was not applied.");
  }

  await page
    .getByLabel("确认说明")
    .fill("仅未发货订单可以申请退款，已发货订单不可退款。");
  await page.getByRole("button", { name: "提交确认记录" }).click();
  await page.getByText("确认事件已保存，并已重新读取服务端状态。").waitFor();
  if (requirementRevision !== 4) {
    throw new Error("The revised clarification event was not persisted.");
  }
  await page.getByRole("button", { name: "开始生成测试点" }).click();
  await page.getByText("测试点生成任务已创建").waitFor();
  if (
    requirementGenerationRequest?.expected_clarification_revision !== 4 ||
    !requirementGenerationIdempotencyKey
  ) {
    throw new Error(
      "TestPoint generation did not use the latest revision and idempotency key.",
    );
  }

  await page.reload({ waitUntil: "networkidle" });
  await page.getByRole("heading", { name: "需求管理" }).waitFor();
  await page.getByRole("button", { name: "打开分析工作区" }).click();
  await page.getByRole("heading", { name: "需求确认工作区" }).waitFor();
  await page.getByRole("button", { name: "查看确认历史" }).click();
  await page.getByText("修订 3 · 确认").waitFor();
  await page.getByText("修订 4 · 修订").waitFor();

  await page.getByRole("button", { name: "退出登录" }).click();
  await page.getByRole("heading", { name: "登录工作台" }).waitFor();
  await page.reload({ waitUntil: "networkidle" });
  await page.getByRole("heading", { name: "登录工作台" }).waitFor();
  logger.log(
    JSON.stringify({
      result: "passed",
      reload_session_restore: true,
      expired_access_token_refresh: true,
      logout_revokes_session: true,
      refresh_exchanges: refreshCount,
      requirement_clarification_conflict_refresh: true,
      requirement_revision_persistence_after_reload: true,
      test_point_generation_uses_latest_revision: true,
    }),
  );
} finally {
  await browser.close();
}
