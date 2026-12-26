import test from "node:test";
import assert from "node:assert/strict";
import { parseDeclaredContentLength, matchesDeclaredContentLength } from "../src/lib/http/content-length.ts";
import { isSafeIdempotencyKey, isSafeWorkflowIdentifier, parseBoundedPagination, workflowForwardHeaders } from "../src/lib/http/workflow-proxy.ts";

test("workflow registry pagination accepts only canonical bounded integers", () => {
  assert.deepEqual(parseBoundedPagination("50", "0"), { limit: 50, offset: 0 });
  assert.deepEqual(parseBoundedPagination("100", "9007199254740991"), { limit: 100, offset: 9007199254740991 });
  for (const pair of [["0", "0"], ["101", "0"], ["01", "0"], ["1.0", "0"], ["1", "-1"], ["1", "01"], ["1", "9007199254740992"]]) {
    assert.equal(parseBoundedPagination(pair[0], pair[1]), null);
  }
});

test("workflow run idempotency keys are bounded and header-safe", () => {
  assert.equal(isSafeIdempotencyKey("run-123:attempt_1"), true);
  assert.equal(isSafeIdempotencyKey("x".repeat(128)), true);
  for (const value of [null, "", " x", "x y", "x\r\ny", "x".repeat(129), "/admin"]) {
    assert.equal(isSafeIdempotencyKey(value), false);
  }
});

test("workflow resource identifiers reject path separators and control bytes", () => {
  for (const value of ["wf-1", "company 1", "release@1.0.0"]) assert.equal(isSafeWorkflowIdentifier(value), true);
  for (const value of ["", ".", "..", "../secret", "a/b", "a\\b", "x\n"]) {
    assert.equal(isSafeWorkflowIdentifier(value), false);
  }
});

test("workflow proxy length contract distinguishes absent, exact and mismatched bodies", () => {
  const absent = parseDeclaredContentLength(null);
  assert.equal(matchesDeclaredContentLength(absent, 12), true);
  const exact = parseDeclaredContentLength("12");
  assert.equal(matchesDeclaredContentLength(exact, 12), true);
  assert.equal(matchesDeclaredContentLength(exact, 11), false);
  assert.equal(matchesDeclaredContentLength(exact, -1), false);
});


test("forwarded caller identity cannot be replaced by extension headers", () => {
  const headers = workflowForwardHeaders("Bearer caller-token", { "Idempotency-Key": "intent-42" });
  assert.equal(headers.get("authorization"), "Bearer caller-token");
  assert.equal(headers.get("accept"), "application/json");
  assert.equal(headers.get("idempotency-key"), "intent-42");
});

test("workflow proxy rejects identity and routing header overrides", () => {
  for (const additional of [
    { authorization: "Bearer attacker-token" },
    { Authorization: "Bearer attacker-token" },
    { host: "attacker.invalid" },
    { "x-forwarded-for": "127.0.0.1" },
    { "idempotency-key": "bad key" },
    { "idempotency-key": "x".repeat(129) },
  ]) {
    assert.throws(() => workflowForwardHeaders("Bearer caller-token", additional), TypeError);
  }
});

test("workflow proxy rejects malformed caller authorization before fetch", () => {
  for (const authorization of ["", "Basic abc", "Bearer ", "Bearer x\\r\\ny", "Bearer " + "x".repeat(8193)]) {
    assert.throws(() => workflowForwardHeaders(authorization), TypeError);
  }
});
