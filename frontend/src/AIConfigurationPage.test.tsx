import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { cleanup, render, screen } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { ApiError } from "./api";
import { AIConfigurationPage } from "./AIConfigurationPage";
import { useAuthStore } from "./authStore";
import { getOrganizationPermissions } from "./identity";

vi.mock("./identity", () => ({
  getOrganizationPermissions: vi.fn(),
}));

const authorizedPermissions = {
  data: {
    organization_id: "org-1",
    role_code: "owner",
    permission_codes: ["ai_config.read"],
  },
  meta: { request_id: "request-permissions" },
};

function renderPage(
  client = new QueryClient({
    defaultOptions: { queries: { retry: false } },
  }),
) {
  return render(
    <QueryClientProvider client={client}>
      <AIConfigurationPage />
    </QueryClientProvider>,
  );
}

afterEach(() => {
  cleanup();
});

beforeEach(() => {
  useAuthStore
    .getState()
    .setIdentity(
      { id: "user-1", email: "tester@example.com", display_name: "Tester" },
      [
        {
          id: "org-1",
          name: "Test organization",
          slug: "test-org",
          status: "active",
          created_at: "2026-01-01T00:00:00Z",
        },
      ],
    );
  useAuthStore.getState().selectOrganization("org-1");
  vi.mocked(getOrganizationPermissions).mockReset();
  vi.mocked(getOrganizationPermissions).mockResolvedValue(
    authorizedPermissions,
  );
});

describe("AI configuration center", () => {
  it("renders center for read-authorized organization", async () => {
    renderPage();

    expect(
      await screen.findByRole("heading", { name: "AI 配置中心" }),
    ).toBeInTheDocument();
    expect(screen.getByText(/配置写入暂未开放/)).toBeInTheDocument();
    expect(getOrganizationPermissions).toHaveBeenCalledWith("org-1");
  });

  it("denies access without read permission", async () => {
    vi.mocked(getOrganizationPermissions).mockResolvedValueOnce({
      ...authorizedPermissions,
      data: {
        ...authorizedPermissions.data,
        permission_codes: [],
      },
    });

    renderPage();

    expect(
      await screen.findByRole("heading", { name: "无权访问 AI 配置中心" }),
    ).toBeInTheDocument();
    expect(screen.queryByText(/配置写入暂未开放/)).not.toBeInTheDocument();
  });

  it.each([403, 404])(
    "denies access when the permission endpoint returns %s",
    async (status) => {
      vi.mocked(getOrganizationPermissions).mockRejectedValueOnce(
        new ApiError("Permission denied", status, "permission_denied"),
      );

      renderPage();

      expect(
        await screen.findByRole("heading", { name: "无权访问 AI 配置中心" }),
      ).toBeInTheDocument();
      expect(screen.queryByText(/配置写入暂未开放/)).not.toBeInTheDocument();
    },
  );

  it("does not use cached permission during a refresh", async () => {
    let resolvePermissions!: (value: typeof authorizedPermissions) => void;
    const pendingPermissions = new Promise<typeof authorizedPermissions>(
      (resolve) => {
        resolvePermissions = resolve;
      },
    );
    vi.mocked(getOrganizationPermissions).mockReturnValueOnce(
      pendingPermissions,
    );

    const client = new QueryClient({
      defaultOptions: { queries: { retry: false } },
    });
    client.setQueryData(
      ["organization-permissions", "org-1", "user-1"],
      authorizedPermissions,
    );

    renderPage(client);

    expect(await screen.findByRole("status")).toHaveTextContent(
      "正在加载组织权限",
    );
    expect(
      screen.queryByRole("heading", { name: "AI 配置中心" }),
    ).not.toBeInTheDocument();

    resolvePermissions({
      ...authorizedPermissions,
      data: {
        ...authorizedPermissions.data,
        permission_codes: [],
      },
    });

    expect(
      await screen.findByRole("heading", { name: "无权访问 AI 配置中心" }),
    ).toBeInTheDocument();
  });
});
