// Interface strings and number formats in English and Italian (SPEC section 8.5).
// The strings live in site/i18n/<lang>.json; a test checks both files have the same keys.

import en from "../i18n/en.json";
import it from "../i18n/it.json";
import regionNamesEn from "../i18n/region-names.en.json";
import type { Language, Level } from "./state";

export type StringKey = keyof typeof en;

export const STRINGS: Record<Language, Record<string, string>> = { en, it };

const LOCALES: Record<Language, string> = { en: "en-GB", it: "it-IT" };

/** The string `key` in `lang`, with `{name}` placeholders filled from `values`. */
export function t(
  lang: Language,
  key: StringKey,
  values: Record<string, string | number> = {},
): string {
  const template = STRINGS[lang][key] ?? key;
  return template.replace(/\{(\w+)\}/g, (_, name: string) => String(values[name] ?? `{${name}}`));
}

export function locale(lang: Language): string {
  return LOCALES[lang];
}

/** Whole numbers with the locale's thousands separator: 1,234,567 or 1.234.567. */
export function formatInteger(lang: Language, value: number, signed = false): string {
  return new Intl.NumberFormat(LOCALES[lang], {
    maximumFractionDigits: 0,
    signDisplay: signed ? "exceptZero" : "auto",
  }).format(value);
}

/** A number with a fixed count of decimals: 102.3 or 102,3. */
export function formatDecimal(lang: Language, value: number, digits: number, signed = false): string {
  return new Intl.NumberFormat(LOCALES[lang], {
    minimumFractionDigits: digits,
    maximumFractionDigits: digits,
    signDisplay: signed ? "exceptZero" : "auto",
  }).format(value);
}

/** A rate such as 0.0123 as "+1.23%". */
export function formatPercent(lang: Language, value: number, digits = 2): string {
  return new Intl.NumberFormat(LOCALES[lang], {
    style: "percent",
    minimumFractionDigits: digits,
    maximumFractionDigits: digits,
    signDisplay: "exceptZero",
  }).format(value);
}

/** "1 January 2026" or "1° gennaio 2026", with "(estimate)" for a provisional year. */
export function dateLabel(lang: Language, year: number, isEstimate = false): string {
  const date = t(lang, "date", { year });
  return isEstimate ? `${date} (${t(lang, "estimate")})` : date;
}

const REGION_NAMES_EN: Record<string, string> = regionNamesEn;

/**
 * A unit's name in the interface language. Names are ISTAT's official ones,
 * with their bilingual forms (Bolzano/Bozen). In English, regions with a
 * common English name use it (Lombardy, Tuscany).
 */
export function unitName(lang: Language, level: Level, code: string, official: string): string {
  if (lang === "en" && level === "region") return REGION_NAMES_EN[code] ?? official;
  return official;
}
