import { parseInput } from "./format";
import type { DraftChange, DraftField } from "./types";

export interface NewLine {
  style: string;
  color_name: string;
  sizes: Record<string, number>;
  unit_price: number;
}

/** Turn a reviewer's unsaved work into API changes. ``invalid`` when a typed value cannot be read. */
export function collectChanges(
  edits: Record<string, string>,
  removed: Set<string>,
  added: NewLine[],
  fields: Map<string, DraftField>,
): { changes: DraftChange[]; invalid: boolean } {
  const changes: DraftChange[] = [];
  let invalid = false;
  for (const [path, text] of Object.entries(edits)) {
    const line = /^lines\.([^.]+)\./.exec(path)?.[1];
    if (line && removed.has(line)) continue;
    const value = parseInput(path, text);
    if (value === undefined) {
      invalid = true;
      continue;
    }
    if ((value ?? "") !== (fields.get(path)?.value ?? "")) changes.push({ op: "replace", path, value });
  }
  for (const key of removed) changes.push({ op: "remove_line", path: `lines.${key}` });
  for (const line of added) {
    const quantity = Object.values(line.sizes).reduce((sum, qty) => sum + qty, 0);
    const amount = Math.round(quantity * line.unit_price * 100) / 100;
    changes.push({ op: "add_line", value: { ...line, amount } });
  }
  return { changes, invalid };
}
