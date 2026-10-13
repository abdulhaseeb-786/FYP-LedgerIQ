import { useCallback, useEffect, useState } from "react";

/**
 * Light, dark, or whatever the operating system is doing.
 *
 * Three notes, all of them things that bite in this particular product.
 *
 * `localStorage` is not guaranteed. Chromium throws on access -- not on write,
 * on *access* -- when storage is blocked, and the renderer here is an Electron
 * window whose partition an administrator may have locked down. Every read and
 * write is therefore wrapped, and a failure downgrades to "follow the system"
 * rather than taking the window down.
 *
 * `matchMedia` is not guaranteed either. jsdom does not implement it, so a
 * component that touches this module during a test would throw on import if
 * the call were not guarded.
 *
 * The class is applied synchronously, before React mounts, because a theme
 * applied in an effect is a theme the user watches arrive.
 */

export type Theme = "light" | "dark" | "system";

const STORAGE_KEY = "ledgeriq.theme";

function isTheme(value: unknown): value is Theme {
  return value === "light" || value === "dark" || value === "system";
}

function query(): MediaQueryList | null {
  if (typeof window === "undefined" || typeof window.matchMedia !== "function") {
    return null;
  }
  try {
    return window.matchMedia("(prefers-color-scheme: dark)");
  } catch {
    return null;
  }
}

export function systemPrefersDark(): boolean {
  return query()?.matches ?? false;
}

export function readTheme(): Theme {
  try {
    const stored = window.localStorage.getItem(STORAGE_KEY);
    if (isTheme(stored)) return stored;
  } catch {
    // Storage unavailable. Following the system is the right fallback: it is
    // the only preference we can still observe.
  }
  return "system";
}

function storeTheme(theme: Theme): void {
  try {
    window.localStorage.setItem(STORAGE_KEY, theme);
  } catch {
    // The choice still applies to this window; it just will not survive it.
  }
}

/** Whether `theme` resolves to dark right now. */
export function resolve(theme: Theme): boolean {
  return theme === "dark" || (theme === "system" && systemPrefersDark());
}

export function applyTheme(theme: Theme): void {
  if (typeof document === "undefined") return;
  document.documentElement.classList.toggle("dark", resolve(theme));
}

/**
 * Called once from the entry point, before the first render.
 *
 * index.html carries a copy of this that runs during parse, which is what
 * actually prevents the flash. This is the belt to that pair of braces, and
 * the one that matters when the renderer is loaded some other way -- a test,
 * or `vite preview`.
 */
export function bootstrapTheme(): Theme {
  const theme = readTheme();
  applyTheme(theme);
  return theme;
}

export function useTheme(): {
  theme: Theme;
  isDark: boolean;
  setTheme: (theme: Theme) => void;
} {
  const [theme, setThemeState] = useState<Theme>(readTheme);
  const [isDark, setIsDark] = useState(() => resolve(theme));

  const setTheme = useCallback((next: Theme) => {
    setThemeState(next);
    setIsDark(resolve(next));
    storeTheme(next);
    applyTheme(next);
  }, []);

  useEffect(() => {
    applyTheme(theme);
    if (theme !== "system") return;

    const media = query();
    if (!media) return;

    const onChange = () => {
      applyTheme("system");
      setIsDark(systemPrefersDark());
    };

    // Safari below 14 -- and, more to the point, some Electron builds pinned
    // to an older Chromium -- only have the deprecated listener pair.
    if (typeof media.addEventListener === "function") {
      media.addEventListener("change", onChange);
      return () => media.removeEventListener("change", onChange);
    }
    if (typeof media.addListener === "function") {
      media.addListener(onChange);
      return () => media.removeListener(onChange);
    }
    return undefined;
  }, [theme]);

  // A second window on the same profile -- or the settings screen in this one
  // -- changing the preference should not leave this window on the old theme.
  useEffect(() => {
    if (typeof window === "undefined") return undefined;

    const onStorage = (event: StorageEvent) => {
      if (event.key !== STORAGE_KEY) return;
      const next = isTheme(event.newValue) ? event.newValue : "system";
      setThemeState(next);
      setIsDark(resolve(next));
      applyTheme(next);
    };

    window.addEventListener("storage", onStorage);
    return () => window.removeEventListener("storage", onStorage);
  }, []);

  return { theme, isDark, setTheme };
}
