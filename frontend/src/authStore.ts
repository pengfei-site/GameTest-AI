import { create } from "zustand";
import { setAccessToken } from "./authToken";
import type { CurrentUser, Organization } from "./identity";

type AuthState = {
  accessToken: string | null;
  user: CurrentUser | null;
  organizations: Organization[];
  activeOrganizationId: string | null;
  setAccessToken: (token: string) => void;
  setIdentity: (user: CurrentUser, organizations: Organization[]) => void;
  selectOrganization: (organizationId: string | null) => void;
  clear: () => void;
};

export const useAuthStore = create<AuthState>((set) => ({
  accessToken: null,
  user: null,
  organizations: [],
  activeOrganizationId: null,
  setAccessToken: (token) => {
    setAccessToken(token);
    set({ accessToken: token });
  },
  setIdentity: (user, organizations) =>
    set((state) => ({
      user,
      organizations,
      activeOrganizationId:
        state.activeOrganizationId &&
        organizations.some((item) => item.id === state.activeOrganizationId)
          ? state.activeOrganizationId
          : (organizations[0]?.id ?? null),
    })),
  selectOrganization: (organizationId) =>
    set({ activeOrganizationId: organizationId }),
  clear: () => {
    setAccessToken(null);
    set({
      accessToken: null,
      user: null,
      organizations: [],
      activeOrganizationId: null,
    });
  },
}));
