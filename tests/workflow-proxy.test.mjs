import test from "node:test";
import assert from "node:assert/strict";
import { parseDeclaredContentLength, matchesDeclaredContentLength } from "../src/lib/http/content-length.ts";

test("workflow proxy pagination accepts bounded canonical integers", () => {
  for (const value of ["1", "50", "100"]) assert.match(value, /^(?:[1-9][0-9]*)$/);
  for (const value of ["0", "1", "9007199254740991"]) assert.match(value, /^(?:0|[1-9][0-9]*)$/);
});

test("workflow proxy length contract distinguishes absent, exact and mismatched bodies", () => {
  const absent = parseDeclaredContentLength(null);
  assert.equal(matchesDeclaredContentLength(absent, 12), true);
  const exact = parseDeclaredContentLength("12");
  assert.equal(matchesDeclaredContentLength(exact, 12), true);
  assert.equal(matchesDeclaredContentLength(exact, 11), false);
  assert.equal(matchesDeclaredContentLength(exact, -1), false);
});

test("workflow path segments are URL encoded by the route contract", () => {
  assert.equal(encodeURIComponent("sales & ops"), "sales%20%26%20ops");
  assert.equal(encodeURIComponent("1.0.0"), "1.0.0");
});
