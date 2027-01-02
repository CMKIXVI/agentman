import test from "node:test";
import assert from "node:assert/strict";
import { isSafeCompanyId, isSafeWorkflowRunId, parseWorkflowRunEvents, parseWorkflowRunInput } from "../src/lib/workflows/run-input.ts";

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

test("run input enforces the editor byte limit", () => {
  const oversized = JSON.stringify({ value: "x".repeat(65 * 1024) });
  const result = parseWorkflowRunInput(oversized);
  assert.equal(result.ok, false);
  if (!result.ok) assert.match(result.error, /64 KiB/);
});

test("run event collections are bounded and contain object records", () => {
  assert.deepEqual(parseWorkflowRunEvents([{ event_type: "run.created" }]), [{ event_type: "run.created" }]);
  assert.deepEqual(parseWorkflowRunEvents({ items: [{ event_type: "run.created" }], count: 1 }), [{ event_type: "run.created" }]);
  assert.equal(parseWorkflowRunEvents({ items: [{ event_type: "run.created" }], count: 2 }), null);
  assert.equal(parseWorkflowRunEvents(null), null);
  assert.equal(parseWorkflowRunEvents([null]), null);
  assert.equal(parseWorkflowRunEvents(["run.created"]), null);
  assert.equal(parseWorkflowRunEvents(Array.from({ length: 201 }, () => ({}))), null);
});

test("runtime run identifiers cannot escape the same-origin route", () => {
  assert.equal(isSafeWorkflowRunId("run_01-abc"), true);
  assert.equal(isSafeWorkflowRunId(".."), false);
  assert.equal(isSafeWorkflowRunId("../other"), false);
  assert.equal(isSafeWorkflowRunId("run/other"), false);
  assert.equal(isSafeWorkflowRunId("x".repeat(257)), false);
});

test("company identifier validation rejects empty, uppercase and whitespace forms", () => {
  for (const value of ["", "Company:ops", " company:ops", "company:ops ", "company:ops\t"]) {
    assert.equal(isSafeCompanyId(value), false);
  }
});

test("run input byte accounting uses UTF-8 rather than JavaScript character count", () => {
  const multibyte = JSON.stringify({ value: "界".repeat(22 * 1024) });
  assert.equal(multibyte.length < 64 * 1024, true);
  assert.equal(new TextEncoder().encode(multibyte).byteLength > 64 * 1024, true);
  const result = parseWorkflowRunInput(multibyte);
  assert.equal(result.ok, false);
});

test("event parser accepts an empty page and rejects malformed envelope members", () => {
  assert.deepEqual(parseWorkflowRunEvents({ items: [], count: 0 }), []);
  assert.equal(parseWorkflowRunEvents({ items: [null], count: 1 }), null);
  assert.equal(parseWorkflowRunEvents({ items: [], count: "0" }), null);
});
