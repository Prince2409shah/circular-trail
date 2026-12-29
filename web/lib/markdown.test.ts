import assert from "node:assert/strict";
import { test } from "node:test";
import { blocks } from "./markdown.ts";

test("a report becomes headings, text and tables", () => {
  assert.deepEqual(blocks("# Title\n\nDRAFT labels.\n\n| Setup | nDCG |\n|---|---|\n| bm25 |  |\n\nEnd"), [
    { kind: "heading", text: "Title" },
    { kind: "text", text: "DRAFT labels." },
    { kind: "table", head: ["Setup", "nDCG"], rows: [["bm25", ""]] },
    { kind: "text", text: "End" },
  ]);
});
