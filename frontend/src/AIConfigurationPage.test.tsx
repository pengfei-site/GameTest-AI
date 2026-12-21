import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { AIConfigurationPage } from "./AIConfigurationPage";
import { useAuthStore } from "./authStore";
import { getOrganizationPermissions } from "./identity";

vi.mock("./identity", () => ({
  getOrganizationPermissions: vi.fn(),
}));

beforeEach(() => {
  useAuthStore.getState().selectOrganization("org-1");
  vi.mocked(getOrganizationPermissions).mockResolvedValue({
    data: {
      organization_id: "org-1",
      role_code: "owner",
      permission_codes: ["ai_config.read"],
    },
    meta: { request_id: "request-permissions" },
  });
});

describe("AI configuration center", () => {
  it("shows the read-only configuration shell for an authorized organization", async () => {
    const client = new QueryClient({
      defaultOptions: { queries: { retry: false } },
    });
    render(
      <QueryClientProvider client={client}>
        <AIConfigurationPage />
      </QueryClientProvider>,
    );

    expect(
      await screen.findByRole("heading", { name: "AI 配置中心" }),
    ).toBeInTheDocument();
    expect(screen.getByText(/配置写入暂未开放/)).toBeInTheDocument();
    expect(getOrganizationPermissions).toHaveBeenCalledWith("org-1");
  });
});
