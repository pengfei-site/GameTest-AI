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
        data: [],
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

  await route.fulfill({
    status: 404,
    body: JSON.stringify({ detail: `Unhandled browser test API: ${path}` }),
  });
});

try {
  await page.goto(baseUrl, { waitUntil: "networkidle" });
  await page.getByRole("heading", { name: /让测试工作更清晰/ }).waitFor();
  if (!(await page.getByText("browser@example.com").isVisible())) {
    throw new Error(
      "Refresh-cookie session was not restored on initial page load.",
    );
  }

  const refreshCountBeforeReload = refreshCount;
  await page.reload({ waitUntil: "networkidle" });
  await page.getByRole("heading", { name: /让测试工作更清晰/ }).waitFor();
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
    }),
  );
} finally {
  await browser.close();
}
