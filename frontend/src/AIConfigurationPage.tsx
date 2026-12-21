import { useQuery } from "@tanstack/react-query";
import { useAuthStore } from "./authStore";
import { getOrganizationPermissions } from "./identity";

export function AIConfigurationPage() {
  const organizationId = useAuthStore((state) => state.activeOrganizationId);
  const userId = useAuthStore((state) => state.user?.id);
  const permissions = useQuery({
    queryKey: ["organization-permissions", organizationId, userId],
    queryFn: () => getOrganizationPermissions(organizationId!),
    enabled: Boolean(organizationId),
    retry: false,
    staleTime: 0,
    refetchOnMount: "always",
  });

  if (!organizationId) {
    return (
      <section className="empty">
        <h1>AI 配置中心</h1>
        <p>请先选择组织。</p>
      </section>
    );
  }
  if (permissions.isPending || permissions.isFetching) {
    return (
      <section className="empty" role="status">
        <p>正在加载组织权限…</p>
      </section>
    );
  }
  if (
    !permissions.isSuccess ||
    permissions.isError ||
    !permissions.data?.data.permission_codes.includes("ai_config.read")
  ) {
    return (
      <section className="empty" role="alert">
        <h1>无权访问 AI 配置中心</h1>
        <p>当前组织未授予 ai_config.read 权限，或权限查询失败。</p>
      </section>
    );
  }

  return (
    <section className="dashboard-page">
      <div className="welcome">
        <small>AI PLATFORM CONFIGURATION</small>
        <h1>AI 配置中心</h1>
        <p>管理当前组织的 AI Provider、Model 与 Prompt 配置。</p>
      </div>
      <section className="dashboard-section">
        <h2>配置管理基础框架</h2>
        <p>
          配置写入暂未开放。审计基础设施完成并通过验收前，所有配置变更均会被后端安全
          Gate 阻止。
        </p>
        <p>当前角色：{permissions.data.data.role_code}</p>
      </section>
    </section>
  );
}
