import { describe, expect, it } from "vitest";
import { STRINGS, dateLabel, formatInteger, t, unitName } from "./i18n";

describe("interface strings", () => {
  it("has every key in both languages", () => {
    expect(Object.keys(STRINGS.it).sort()).toEqual(Object.keys(STRINGS.en).sort());
  });

  it("has no empty string", () => {
    for (const strings of Object.values(STRINGS)) {
      for (const value of Object.values(strings)) expect(value.trim()).not.toBe("");
    }
  });

  it("uses the same placeholders in both languages", () => {
    const placeholders = (s: string) => [...s.matchAll(/\{(\w+)\}/g)].map((m) => m[1]).sort();
    for (const key of Object.keys(STRINGS.en)) {
      expect(placeholders(STRINGS.it[key] ?? ""), key).toEqual(placeholders(STRINGS.en[key] ?? ""));
    }
  });

  it("fills placeholders and formats numbers by locale", () => {
    expect(t("en", "date", { year: 2026 })).toBe("1 January 2026");
    expect(dateLabel("it", 2026, true)).toBe("1° gennaio 2026 (stima)");
    expect(formatInteger("en", 1234567)).toBe("1,234,567");
    expect(formatInteger("it", 1234567)).toBe("1.234.567");
  });

  it("uses common English names for regions only in English", () => {
    expect(unitName("en", "region", "03", "Lombardia")).toBe("Lombardy");
    expect(unitName("it", "region", "03", "Lombardia")).toBe("Lombardia");
    expect(unitName("en", "region", "05", "Veneto")).toBe("Veneto");
    expect(unitName("en", "province", "021", "Bolzano/Bozen")).toBe("Bolzano/Bozen");
  });
});
