import test from "node:test";
import assert from "node:assert/strict";
import { workflowApiPath } from "../src/lib/http/workflow-path.ts";

test("builds the workflow collection path", () => {
  assert.equal(workflowApiPath("workflows"), "/v1/workflows");
});

test("encodes each identifier as one path segment", () => {
  assert.equal(workflowApiPath("workflows", "sales team", "versions", "1.0.0"), "/v1/workflows/sales%20team/versions/1.0.0");
});

test("encodes reserved delimiters rather than treating them as path structure", () => {
  assert.equal(workflowApiPath("workflow-runs", "run?debug=true"), "/v1/workflow-runs/run%3Fdebug%3Dtrue");
  assert.equal(workflowApiPath("workflows", "a#b"), "/v1/workflows/a%23b");
});

test("rejects empty identifiers", () => {
  assert.throws(() => workflowApiPath("workflows", ""), TypeError);
});

test("rejects dot path segments", () => {
  assert.throws(() => workflowApiPath("workflows", "."), TypeError);
  assert.throws(() => workflowApiPath("workflows", ".."), TypeError);
});

test("rejects slash and backslash path injection", () => {
  assert.throws(() => workflowApiPath("workflows", "a/b"), TypeError);
  assert.throws(() => workflowApiPath("workflows", String.raw`a\b`), TypeError);
});

test("rejects literal newline, tab, null, and DEL control bytes", () => {
  for (const control of ["\n", "\t", "\u0000", "\u007f"]) {
    assert.throws(() => workflowApiPath("workflows", `run${control}next`), TypeError);
  }
});

test("rejects identifiers beyond the API boundary", () => {
  assert.throws(() => workflowApiPath("workflows", "x".repeat(257)), TypeError);
  assert.equal(workflowApiPath("workflows", "x".repeat(256)).startsWith("/v1/workflows/"), true);
});

test("requires at least one resource segment", () => {
  assert.throws(() => workflowApiPath(), TypeError);
});
