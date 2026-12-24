// Whether the notes about the data are shown. They can fill a phone's screen,
// so the viewer can hide them. Like the theme, the choice is kept in the
// browser (localStorage) rather than in the link.

import { t, type StringKey } from "./i18n";
import type { Language } from "./state";

const STORAGE_KEY = "popmap-notes";

export function storedHidden(): boolean {
  try {
    return window.localStorage.getItem(STORAGE_KEY) === "hidden";
  } catch {
    return false;
  }
}

export function storeHidden(hidden: boolean): void {
  try {
    window.localStorage.setItem(STORAGE_KEY, hidden ? "hidden" : "shown");
  } catch {
    // Private browsing can refuse storage; the choice then lasts until the page closes.
  }
}

/** What the button says. Hidden notes are still counted, so nobody misses that they exist. */
export function toggleLabel(lang: Language, hidden: boolean, count: number): string {
  const key: StringKey = !hidden ? "notes_hide" : count === 1 ? "notes_show_one" : "notes_show";
  return t(lang, key, { count });
}
