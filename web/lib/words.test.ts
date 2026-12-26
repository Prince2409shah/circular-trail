import assert from "node:assert/strict";
import { test } from "node:test";
import { period, plain } from "./words.ts";

test("notes from the server become readable", () => {
  assert.equal(
    plain("rbi-nbfc-kyc-2025 replaced this document on 2025-11-28"),
    "NBFC KYC Directions, 2025 replaced this document on 28 Nov 2025",
  );
});

test("a date never moves to the day before in another time zone", () => {
  assert.equal(period("2016-02-25", null), "since 25 Feb 2016");
});
