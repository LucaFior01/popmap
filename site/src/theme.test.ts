import { describe, expect, it } from "vitest";
import { resolveTheme } from "./theme";

describe("theme choice (ADR 0031)", () => {
  it("uses the chosen theme, or the system's when the choice is system", () => {
    expect(resolveTheme("light", true)).toBe("light");
    expect(resolveTheme("dark", false)).toBe("dark");
    expect(resolveTheme("system", true)).toBe("dark");
    expect(resolveTheme("system", false)).toBe("light");
  });
});
