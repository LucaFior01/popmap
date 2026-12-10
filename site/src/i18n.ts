// Interface strings and number formats in English and Italian (SPEC section 8.5).
// The strings live in site/i18n/<lang>.json; a test checks both files have the same keys.

import en from "../i18n/en.json";
import it from "../i18n/it.json";
import regionNamesEn from "../i18n/region-names.en.json";
import type { UnitProperties } from "./data";
import type { Language } from "./state";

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

/**
 * "1 January 2026" or "1° gennaio 2026", followed by "(estimate)" or
 * "(projection)" when the figure carries that flag. When `refDate`, the
 * observation's exact date, is not 1 January (a census day, ADR 0015), the
 * label gives that date instead: "4 November 1951", "4 novembre 1951".
 */
export function dateLabel(lang: Language, year: number, flags: string[] = [], refDate?: string): string {
  const date =
    refDate !== undefined && !refDate.endsWith("-01-01")
      ? exactDate(lang, refDate)
      : t(lang, "date", { year });
  const notes = (["estimate", "projection"] as const).filter((flag) => flags.includes(flag));
  return notes.length > 0 ? `${date} (${notes.map((flag) => t(lang, flag)).join(", ")})` : date;
}

/** An ISO date ("1951-11-04") written out in the interface language. */
function exactDate(lang: Language, refDate: string): string {
  const [year, month, day] = [refDate.slice(0, 4), refDate.slice(5, 7), refDate.slice(8, 10)];
  const when = Date.UTC(Number(year), Number(month) - 1, Number(day));
  return new Intl.DateTimeFormat(LOCALES[lang], {
    day: "numeric",
    month: "long",
    year: "numeric",
    timeZone: "UTC",
  }).format(when);
}

const REGION_NAMES_EN: Record<string, string> = regionNamesEn;

/**
 * A unit's name in the interface language: its own name in that language
 * where the pipeline exported one (`name_en`, `name_it`), otherwise its
 * official name. Italian names are ISTAT's, with their bilingual forms
 * (Bolzano/Bozen); in English, Italian regions with a common English name
 * use it (Lombardy, Tuscany).
 */
export function unitName(lang: Language, level: string, unit: UnitProperties): string {
  const own = lang === "en" ? unit.name_en : unit.name_it;
  if (own) return own;
  if (lang === "en" && level === "region") return REGION_NAMES_EN[unit.code] ?? unit.name;
  return unit.name;
}
