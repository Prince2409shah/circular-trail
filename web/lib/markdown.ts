// Our own evaluation reports hold only headings, paragraphs and tables. A full Markdown library
// would be more code than this whole page.

export type Block =
  | { kind: "text"; text: string }
  | { kind: "heading"; text: string }
  | { kind: "table"; head: string[]; rows: string[][] };

const cells = (line: string) =>
  line.replace(/^\||\|\s*$/g, "").split("|").map((c) => c.trim());

export function blocks(markdown: string): Block[] {
  const out: Block[] = [];
  const lines = markdown.split(/\r?\n/);
  for (let i = 0; i < lines.length; i++) {
    const line = lines[i];
    if (line.startsWith("|") && lines[i + 1]?.startsWith("|---")) {
      const rows: string[][] = [];
      const head = cells(line);
      for (i += 2; lines[i]?.startsWith("|"); i++) rows.push(cells(lines[i]));
      i--;
      out.push({ kind: "table", head, rows });
    } else if (line.startsWith("#")) {
      out.push({ kind: "heading", text: line.replace(/^#+\s*/, "") });
    } else if (line.trim()) {
      out.push({ kind: "text", text: line });
    }
  }
  return out;
}
