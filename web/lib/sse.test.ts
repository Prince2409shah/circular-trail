import assert from "node:assert/strict";
import { test } from "node:test";
import { eventReader } from "./sse.ts";

const STREAM = ': ping\r\n\r\nevent: step\r\ndata: {"name":"write"}\r\n\r\nevent: answer\r\ndata: {"note":"₹50,000"}\r\n\r\n';
const EXPECTED = [
  { event: "step", data: { name: "write" } },
  { event: "answer", data: { note: "₹50,000" } },
];

test("events arrive the same, however the network cuts the text", () => {
  for (const size of [1, 2, 7, 1000]) {
    const read = eventReader();
    const got = [];
    for (let i = 0; i < STREAM.length; i += size) got.push(...read(STREAM.slice(i, i + size)));
    assert.deepEqual(got, EXPECTED, `pieces of ${size}`);
  }
});

test("an unfinished event is not given out", () => {
  assert.deepEqual(eventReader()('event: step\ndata: {"name":"wr'), []);
});
