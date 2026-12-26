import test from "node:test";
import assert from "node:assert/strict";
import { parseDeclaredContentLength } from "../src/lib/http/content-length.ts";

test("distinguishes an absent Content-Length header", () => {
  assert.deepEqual(parseDeclaredContentLength(null), { kind: "absent" });
});

test("accepts canonical zero and positive decimal lengths", () => {
  assert.deepEqual(parseDeclaredContentLength("0"), { kind: "valid", bytes: 0 });
  assert.deepEqual(parseDeclaredContentLength("256"), { kind: "valid", bytes: 256 });
});

test("rejects signed, padded, fractional, and whitespace lengths", () => {
  for (const value of ["+1", "-1", "01", "1.0", " 1", "1 ", ""]) {
    assert.deepEqual(parseDeclaredContentLength(value), { kind: "invalid" }, value);
  }
});

test("rejects unsafe integer lengths", () => {
  assert.deepEqual(parseDeclaredContentLength("9007199254740992"), { kind: "invalid" });
});

test("rejects non-decimal and duplicate-looking values", () => {
  for (const value of ["1, 1", "1;foo=bar", "0x10", "1e3"]) {
    assert.deepEqual(parseDeclaredContentLength(value), { kind: "invalid" }, value);
  }
});
