import { describe, expect, it } from "vitest";

import { deadlineState, docTypeLabel, formatDateTime, humanize, statusColor } from "./format";

describe("deadlineState", () => {
  const now = new Date("2026-12-10T08:00:00Z");

  it("puts escalation above everything", () => {
    expect(deadlineState("2026-12-20T00:00:00Z", true, now)).toBe("escalated");
  });

  it("flags overdue, due soon and on time", () => {
    expect(deadlineState("2026-12-10T07:59:00Z", false, now)).toBe("overdue");
    expect(deadlineState("2026-12-10T11:00:00Z", false, now)).toBe("due_soon");
    expect(deadlineState("2026-12-11T12:00:00Z", false, now)).toBe("on_track");
    expect(deadlineState(null, false, now)).toBe("on_track");
  });
});

describe("labels", () => {
  it("names SOP document types and humanizes unknown codes", () => {
    expect(docTypeLabel("SALES_CONTRACT")).toBe("Sales contract / GMPO");
    expect(docTypeLabel("SHIPMENT_GATE")).toBe("Shipment gate");
    expect(humanize("BUSINESS_HEAD")).toBe("Business head");
  });

  it("colours outcomes", () => {
    expect(statusColor("APPROVED")).toBe("success");
    expect(statusColor("REJECTED")).toBe("error");
    expect(statusColor("RETURNED")).toBe("warning");
    expect(statusColor("WAITING")).toBe("default");
  });

  it("formats missing or invalid dates as a dash", () => {
    expect(formatDateTime(null)).toBe("—");
    expect(formatDateTime("not a date")).toBe("—");
    expect(formatDateTime("2026-12-10T12:00:00Z", "Asia/Dhaka")).toContain("2026");
  });
});
