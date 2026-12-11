// Light, dark or the system's choice (ADR 0031). The choice is the viewer's
// preference, not part of what the map shows, so it is kept in the browser
// (localStorage) rather than in the link.

import type { Theme } from "./colour";

export type ThemeChoice = "light" | "dark" | "system";

export const THEME_CHOICES: readonly ThemeChoice[] = ["light", "dark", "system"];

const STORAGE_KEY = "popmap-theme";

/** The theme to draw: the choice itself, or the system's when the choice is "system". */
export function resolveTheme(choice: ThemeChoice, systemPrefersDark: boolean): Theme {
  if (choice === "system") return systemPrefersDark ? "dark" : "light";
  return choice;
}

/** The stored choice; "system" when there is none or storage is blocked. */
export function storedChoice(): ThemeChoice {
  try {
    const value = window.localStorage.getItem(STORAGE_KEY);
    return THEME_CHOICES.find((choice) => choice === value) ?? "system";
  } catch {
    return "system";
  }
}

export function storeChoice(choice: ThemeChoice): void {
  try {
    window.localStorage.setItem(STORAGE_KEY, choice);
  } catch {
    // Private browsing can refuse storage; the choice then lasts until the page closes.
  }
}

/** Call `changed` whenever the system switches between light and dark. */
export function watchSystemTheme(changed: (prefersDark: boolean) => void): boolean {
  const query = window.matchMedia("(prefers-color-scheme: dark)");
  query.addEventListener("change", (event) => changed(event.matches));
  return query.matches;
}
