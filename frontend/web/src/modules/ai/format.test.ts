import { describe, expect, it } from "vitest";

import { collectChanges } from "./changes";
import { draft } from "./fixtures";
import { bandOf, docTypeLabel, locatorLabel, parseInput, parseSizes, sizesOf } from "./format";

const fields = new Map(draft.fields.map((f) => [f.path, f]));

describe("AI formatting", () => {
  it("bands confidence by the company's thresholds", () => {
    expect([90, 89, 60, 59].map((c) => bandOf(c, 90, 60))).toEqual(["GREEN", "AMBER", "AMBER", "RED"]);
  });

  it("labels types and places", () => {
    expect(docTypeLabel("BUYER_PO")).toBe("Buyer PO");
    expect(locatorLabel({ page: 2 })).toBe("Page 2");
    expect(locatorLabel(null)).toBe("Not found in the document");
  });

  it("reads typed values by field", () => {
    expect(parseInput("lines.L001.sizes.M", "1,250")).toBe(1250);
    expect(parseInput("lines.L001.unit_price", "abc")).toBeUndefined();
    expect(parseInput("po_number", " 123 ")).toBe("123");
    expect(parseInput("season", "")).toBeNull();
  });

  it("reads sizes", () => {
    expect(parseSizes("S=10, 32/34=5")).toEqual({ S: 10, "32/34": 5 });
    expect(parseSizes("S=10, M")).toBeUndefined();
    expect(parseSizes("")).toBeUndefined();
    expect(sizesOf(draft.payload.lines ?? [])).toEqual(["S", "M", "L"]);
  });
});

describe("collectChanges", () => {
  it("sends only real changes and skips edits on removed lines", () => {
    const edits = { po_number: "PO-77", season: "SS27", "lines.L002.style": "X", "lines.L001.sizes.M": "250" };
    expect(collectChanges(edits, new Set(["L002"]), [], fields)).toEqual({
      invalid: false,
      changes: [
        { op: "replace", path: "season", value: "SS27" },
        { op: "replace", path: "lines.L001.sizes.M", value: 250 },
        { op: "remove_line", path: "lines.L002" },
      ],
    });
  });

  it("prices a new line and flags unreadable values", () => {
    const line = { style: "A", color_name: "RED", sizes: { S: 10, M: 5 }, unit_price: 2.5 };
    expect(collectChanges({}, new Set(), [line], fields).changes).toEqual([
      { op: "add_line", value: { ...line, amount: 37.5 } },
    ]);
    expect(collectChanges({ "lines.L001.sizes.M": "many" }, new Set(), [], fields).invalid).toBe(true);
  });
});
