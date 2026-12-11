import { describe, expect, it } from "vitest";

import { extensionOf, formatBytes, isInProgress, percent, precheck, referenceLabel } from "./format";

describe("document format helpers", () => {
  it("prechecks files like the server", () => {
    expect(precheck(new File(["x"], "PO.PDF"))).toBeNull();
    expect(precheck(new File(["x"], "buyer.xlsm"))).toBeNull();
    expect(precheck(new File(["x"], "run.exe"))).toMatch(/not accepted/);
    expect(precheck(new File([], "a.pdf"))).toMatch(/empty/);
  });

  it("formats values", () => {
    expect(extensionOf("a.b.XLSX")).toBe(".xlsx");
    expect(extensionOf("noext")).toBe("");
    expect(formatBytes(512)).toBe("512 B");
    expect(formatBytes(3 * 1024 * 1024)).toBe("3.0 MB");
    expect(referenceLabel("PO:4501234567")).toBe("PO 4501234567");
    expect(percent("87.50")).toBe("88%");
    expect(percent(null)).toBe("—");
  });

  it("knows when processing is still running", () => {
    expect(isInProgress("SCANNING")).toBe(true);
    expect(isInProgress("READY")).toBe(false);
    expect(isInProgress(undefined)).toBe(false);
  });
});
