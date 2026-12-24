import { describe, expect, it } from "vitest";
import { toggleLabel } from "./notes";

describe("the button for the notes", () => {
  it("counts the notes it hides", () => {
    expect(toggleLabel("en", false, 2)).toBe("Hide notes");
    expect(toggleLabel("en", true, 2)).toBe("Show 2 notes");
    expect(toggleLabel("en", true, 1)).toBe("Show 1 note");
    expect(toggleLabel("it", true, 1)).toBe("Mostra 1 nota");
  });
});
