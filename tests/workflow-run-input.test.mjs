import test from "node:test";
import assert from "node:assert/strict";
import { isSafeCompanyId, parseWorkflowRunInput } from "../src/lib/workflows/run-input.ts";

test("company identifiers preserve generated company namespace", () => {
  assert.equal(isSafeCompanyId("company:operations"), true);
  assert.equal(isSafeCompanyId("tenant-01"), true);
  assert.equal(isSafeCompanyId("a"), false);
  assert.equal(isSafeCompanyId("company/operations"), false);
  assert.equal(isSafeCompanyId("../other"), false);
  assert.equal(isSafeCompanyId("company\noperations"), false);
  assert.equal(isSafeCompanyId("x".repeat(129)), false);
});

test("run input accepts JSON objects including empty objects", () => {
  assert.deepEqual(parseWorkflowRunInput("{}"), { ok: true, value: {} });
  assert.deepEqual(parseWorkflowRunInput('{"count":2,"enabled":true}'), {
    ok: true, value: { count: 2, enabled: true },
  });
});

test("run input rejects malformed JSON and non-object JSON roots", () => {
  assert.equal(parseWorkflowRunInput("{").ok, false);
  assert.equal(parseWorkflowRunInput("null").ok, false);
  assert.equal(parseWorkflowRunInput("[]").ok, false);
  assert.equal(parseWorkflowRunInput('"text"').ok, false);
  assert.equal(parseWorkflowRunInput("42").ok, false);
});
