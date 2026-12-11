import { describe, expect, it } from "vitest";
import type { UnitProperties } from "./data";
import { STRINGS, dateLabel, formatInteger, t, unitName } from "./i18n";
import { LAYERS } from "./layers";
import { SCOPES } from "./scope";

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
    expect(dateLabel("it", 2026, ["estimate"])).toBe("1° gennaio 2026 (stima)");
    expect(dateLabel("en", 2026, ["projection"])).toBe("1 January 2026 (projection)");
    expect(dateLabel("en", 2026, ["break"])).toBe("1 January 2026");
    expect(dateLabel("en", 2026, [], "2026-01-01")).toBe("1 January 2026");
    expect(dateLabel("en", 1951, [], "1951-11-04")).toBe("4 November 1951");
    expect(dateLabel("it", 1951, [], "1951-11-04")).toBe("4 novembre 1951");
    expect(formatInteger("en", 1234567)).toBe("1,234,567");
    expect(formatInteger("it", 1234567)).toBe("1.234.567");
  });

  const unit = (code: string, name: string, extra: Partial<UnitProperties> = {}): UnitProperties => ({
    unit_id: `x:${code}`, code, name, parent: "", cx: 0, cy: 0, ...extra,
  });

  it("uses common English names for Italian regions only in English", () => {
    expect(unitName("en", "region", unit("03", "Lombardia"))).toBe("Lombardy");
    expect(unitName("it", "region", unit("03", "Lombardia"))).toBe("Lombardia");
    expect(unitName("en", "region", unit("05", "Veneto"))).toBe("Veneto");
    expect(unitName("en", "province", unit("021", "Bolzano/Bozen"))).toBe("Bolzano/Bozen");
  });

  it("uses a unit's own name in the interface language when it has one", () => {
    const germany = unit("DE", "Deutschland", { name_en: "Germany" });
    expect(unitName("en", "country", germany)).toBe("Germany");
    expect(unitName("it", "country", germany)).toBe("Deutschland");
    const italy = unit("ITA", "Italy", { name_it: "Italia" });
    expect(unitName("it", "country", italy)).toBe("Italia");
  });

  it("has the strings every scope and layer needs", () => {
    const prefixes = ["scope", "about_intro", "about_concept_value", "about_reference_value",
      "about_validation_value"];
    for (const scope of SCOPES) {
      for (const prefix of prefixes) expect(STRINGS.en, `${prefix}_${scope}`).toHaveProperty(`${prefix}_${scope}`);
    }
    for (const layer of LAYERS) {
      expect(STRINGS.en).toHaveProperty(`source_${layer.scope}_${layer.level}`);
    }
    for (const scope of ["europe", "italy"]) expect(STRINGS.en).toHaveProperty(`detail_missing_${scope}`);
  });
});
