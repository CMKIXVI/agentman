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

test("event parser rejects sparse arrays rather than skipping missing records", () => {
  const sparse = new Array(1);
  assert.equal(parseWorkflowRunEvents(sparse), null);
  const sparsePage = new Array(2);
  sparsePage[1] = { event_type: "run.completed" };
  assert.equal(parseWorkflowRunEvents(sparsePage), null);
});

test("event parser rejects arrays and primitives as event records", () => {
  for (const event of [[], 0, false, "", "run.started"]) {
    assert.equal(parseWorkflowRunEvents([event]), null);
  }
});

test("event parser preserves valid object records and does not mutate the source page", () => {
  const first = { event_type: "run.started", sequence: 1 };
  const second = { event_type: "run.completed", sequence: 2 };
  const source = [first, second];
  const parsed = parseWorkflowRunEvents(source);
  assert.deepEqual(parsed, source);
  assert.notEqual(parsed, source);
  assert.equal(parsed?.[0], first);
  assert.equal(parsed?.[1], second);
});

test("event parser enforces the exact maximum page size", () => {
  const maximum = Array.from({ length: 200 }, (_, sequence) => ({ sequence }));
  assert.equal(parseWorkflowRunEvents(maximum)?.length, 200);
  assert.equal(parseWorkflowRunEvents([...maximum, {}]), null);
});

test("event parser rejects inconsistent and malformed pagination envelopes", () => {
  for (const page of [
    { items: [], count: -1 },
    { items: [], count: 1 },
    { items: {}, count: 0 },
    { items: null, count: 0 },
    { items: [], count: 0.5 },
    { items: [], count: NaN },
  ]) {
    assert.equal(parseWorkflowRunEvents(page), null);
  }
});

test("run identifiers reject URL path separators and control characters", () => {
  for (const value of ["a/b", "a\\\\b", "a\\n", "a\\r", "a\\u0000", "a\\u001f"]) {
    assert.equal(isSafeWorkflowRunId(value), false);
  }
});

test("run identifiers accept opaque punctuation without treating it as a path", () => {
  for (const value of ["run_01", "run:01", "run.01", "run-01", "opaque%2Fsegment"]) {
    assert.equal(isSafeWorkflowRunId(value), true);
  }
});

test("company identifiers enforce the lower and upper byte-independent length bounds", () => {
  assert.equal(isSafeCompanyId("ab"), true);
  assert.equal(isSafeCompanyId("a".repeat(128)), true);
  assert.equal(isSafeCompanyId("a".repeat(129)), false);
});

test("company identifiers reject URL delimiters and non-ASCII lookalikes", () => {
  for (const value of ["company?x", "company#x", "company@x", "companyé", "公司", "company\\u200b"]) {
    assert.equal(isSafeCompanyId(value), false);
  }
});

test("run input accepts nested JSON values without rewriting them", () => {
  const raw = JSON.stringify({ nested: { list: [1, true, null, "x"] } });
  assert.deepEqual(parseWorkflowRunInput(raw), {
    ok: true,
    value: { nested: { list: [1, true, null, "x"] } },
  });
});

test("run input rejects whitespace-only and trailing-token JSON", () => {
  for (const raw of ["", "   ", "{} {}", "{ } trailing"]) {
    assert.equal(parseWorkflowRunInput(raw).ok, false);
  }
});

test("run input uses an inclusive 64 KiB UTF-8 boundary", () => {
  const exact = JSON.stringify({ value: "x".repeat(64 * 1024 - 12) });
  assert.equal(new TextEncoder().encode(exact).byteLength, 64 * 1024);
  assert.equal(parseWorkflowRunInput(exact).ok, true);
  assert.equal(parseWorkflowRunInput(exact + " ").ok, false);
});
