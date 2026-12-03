import { describe, expect, it } from "vitest";

import { formatKoreanDateOnly, parseKoreanDateOnly } from "./dateOnlyPolicy";

describe("date-only presentation policy", () => {
  it("keeps ISO wire values and renders Korean business dates", () => {
    expect(formatKoreanDateOnly("2026-12-03")).toBe("2026/12/03");
    expect(formatKoreanDateOnly("2026-12-03T09:00:00Z")).toBe("2026/12/03");
    expect(parseKoreanDateOnly("2026/12/03")).toBe("2026-12-03");
    expect(parseKoreanDateOnly("2026-12-03")).toBe("2026-12-03");
  });

  it("rejects impossible and locale-ambiguous dates", () => {
    expect(parseKoreanDateOnly("2026/02/30")).toBeNull();
    expect(parseKoreanDateOnly("12/03/2026")).toBeNull();
    expect(parseKoreanDateOnly("")).toBe("");
  });
});
