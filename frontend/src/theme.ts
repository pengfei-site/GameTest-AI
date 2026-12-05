import { create } from "zustand";
import { useEffect } from "react";
export type ThemeMode = "light" | "dark" | "system";
type ThemeState = { mode: ThemeMode; setMode: (mode: ThemeMode) => void };
const storageKey = "gametest-ui-theme";
function initialMode(): ThemeMode {
  try {
    const m = window.localStorage.getItem(storageKey);
    if (m === "light" || m === "dark" || m === "system") return m;
  } catch {
    /* Storage can be unavailable in restricted contexts. */
  }
  return "system";
}
export const useThemeStore = create<ThemeState>((set) => ({
  mode: initialMode(),
  setMode: (mode) => {
    try {
      window.localStorage.setItem(storageKey, mode);
    } catch {
      /* Keep the session preference if storage is blocked. */
    }
    set({ mode });
  },
}));
export function useTheme() {
  const mode = useThemeStore((s) => s.mode);
  useEffect(() => {
    const media = window.matchMedia?.("(prefers-color-scheme: dark)");
    const apply = () => {
      const resolved =
        mode === "system" ? (media?.matches ? "dark" : "light") : mode;
      document.documentElement.dataset.theme = resolved;
      document.documentElement.style.colorScheme = resolved;
    };
    apply();
    if (mode === "system") media?.addEventListener("change", apply);
    return () => media?.removeEventListener("change", apply);
  }, [mode]);
}
