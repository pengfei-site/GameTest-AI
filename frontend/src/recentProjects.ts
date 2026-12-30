const MAX_RECENT_PROJECTS = 8;

function storageKey(organizationId: string) {
  return `gametest-recent-projects:${organizationId}`;
}

export function getRecentProjectIds(
  organizationId: string | null | undefined,
): string[] {
  if (!organizationId) return [];
  try {
    const stored = window.localStorage.getItem(storageKey(organizationId));
    if (!stored) return [];
    const parsed: unknown = JSON.parse(stored);
    if (!Array.isArray(parsed)) return [];
    return parsed
      .filter(
        (value): value is string =>
          typeof value === "string" && value.length > 0,
      )
      .slice(0, MAX_RECENT_PROJECTS);
  } catch {
    return [];
  }
}

export function recordRecentProjectVisit(
  organizationId: string,
  projectId: string,
) {
  if (!organizationId || !projectId) return;
  const current = getRecentProjectIds(organizationId);
  const next = [projectId, ...current.filter((id) => id !== projectId)].slice(
    0,
    MAX_RECENT_PROJECTS,
  );
  try {
    window.localStorage.setItem(
      storageKey(organizationId),
      JSON.stringify(next),
    );
  } catch {
    // Recent-project convenience is optional when browser storage is unavailable.
  }
}
