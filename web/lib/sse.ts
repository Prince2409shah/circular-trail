// Server-sent events are blocks of "event: name" and "data: json" lines with an empty line
// between them. The browser's EventSource cannot send a POST body, so we read them ourselves.

export type ServerEvent = { event: string; data: unknown };

/** Takes text in pieces of any size and returns the events that are complete so far. */
export function eventReader(): (piece: string) => ServerEvent[] {
  let rest = "";
  return (piece) => {
    // A piece can end between \r and \n, so the last \r waits for the next piece.
    rest = (rest + piece).replace(/\r\n/g, "\n");
    const blocks = rest.split("\n\n");
    rest = blocks.pop() ?? "";
    return blocks.flatMap((block) => {
      let event = "message";
      const data: string[] = [];
      for (const line of block.split("\n")) {
        if (line.startsWith("event:")) event = line.slice(6).trim();
        if (line.startsWith("data:")) data.push(line.slice(5).trim());
        // Lines that start with ":" are comments that keep the connection open.
      }
      return data.length ? [{ event, data: JSON.parse(data.join("\n")) }] : [];
    });
  };
}
