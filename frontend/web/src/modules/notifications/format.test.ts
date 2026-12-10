import { describe, expect, it } from "vitest";

import { badgeText, timeAgo } from "./format";

describe("timeAgo", () => {
  const now = new Date("2026-12-10T12:00:00Z");
  it("says how long ago, then falls back to the date", () => {
    expect(timeAgo("2026-12-10T11:59:30Z", now)).toBe("just now");
    expect(timeAgo("2026-12-10T11:55:00Z", now)).toBe("5 min ago");
    expect(timeAgo("2026-12-10T09:00:00Z", now)).toBe("3 h ago");
    expect(timeAgo("2026-12-09T11:00:00Z", now)).toBe("1 day ago");
    expect(timeAgo("2026-12-07T11:00:00Z", now)).toBe("3 days ago");
    expect(timeAgo("2026-11-01T11:00:00Z", now)).toContain("2026");
    expect(timeAgo("nonsense", now)).toBe("");
  });
});

describe("badgeText", () => {
  it("caps large counts", () => {
    expect(badgeText(7)).toBe("7");
    expect(badgeText(150)).toBe("99+");
  });
});
