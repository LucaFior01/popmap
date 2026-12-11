import { describe, expect, it } from "vitest";
import en from "../i18n/en.json";
import it_ from "../i18n/it.json";
import { STORIES, currentStory, inFit, insideFit } from "./stories";

describe("stories (ADR 0037)", () => {
  it("each has a period that runs forwards and a title and line in both languages", () => {
    for (const story of STORIES) {
      expect(story.base).toBeLessThan(story.comparison);
      for (const strings of [en, it_] as Record<string, string>[]) {
        expect(strings[`story_${story.id}`]).toBeTruthy();
        expect(strings[`story_${story.id}_dek`]).toBeTruthy();
      }
    }
  });

  it("is recognised only while years, map and fit all match", () => {
    const miracle = { base: 1951, comparison: 1981, map: "choropleth" as const, fit: "italy" as const };
    expect(currentStory(miracle)?.id).toBe("miracle");
    expect(currentStory({ ...miracle, comparison: 1991 })).toBeNull();
    expect(currentStory({ ...miracle, fit: null })).toBeNull();
  });
});

describe("fitted regions", () => {
  it("picks the South's regions and provinces by ISTAT region code", () => {
    expect(inFit("south", "italy", "18", "18")).toBe(true); // Calabria
    expect(inFit("south", "italy", "080", "18")).toBe(true); // Reggio Calabria
    expect(inFit("south", "italy", "015", "03")).toBe(false); // Milano
  });

  it("picks Europe's regions, not its countries, and keeps the Gulf out of Africa", () => {
    expect(inFit("europe", "europe", "PL911", "PL91")).toBe(true);
    expect(inFit("europe", "italy", "018", "03")).toBe(true);
    expect(inFit("europe", "world", "UKR", "WORLD")).toBe(false);
    expect(inFit("africa", "world", "QAT", "WORLD")).toBe(false);
    expect(inFit("africa", "world", "NGA", "WORLD")).toBe(true);
    expect(inFit(null, "world", "QAT", "WORLD")).toBe(true);
  });

  it("holds while the map's centre is inside the region", () => {
    expect(insideFit("italy", [12.5, 42])).toBe(true);
    expect(insideFit("italy", [2.3, 48.9])).toBe(false);
  });
});
