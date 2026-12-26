import test from "node:test";
import assert from "node:assert/strict";
import {
  parseWorkflowValidationResult,
  workflowValidationErrorDetail,
} from "../src/lib/workflows/validation.ts";

test("accepts the canonical successful response", () => {
  assert.deepEqual(parseWorkflowValidationResult({ valid: true, errors: [] }), { valid: true, errors: [] });
});

test("accepts a structured invalid response", () => {
  assert.deepEqual(parseWorkflowValidationResult({
    valid: false,
    errors: [{ path: "nodes[1].capability_ref", message: "Capability version is required." }],
  }), {
    valid: false,
    errors: [{ path: "nodes[1].capability_ref", message: "Capability version is required." }],
  });
});

test("rejects success responses containing errors", () => {
  assert.equal(parseWorkflowValidationResult({ valid: true, errors: [{ path: "x", message: "bad" }] }), null);
});

test("rejects invalid responses without an error", () => {
  assert.equal(parseWorkflowValidationResult({ valid: false, errors: [] }), null);
});

test("rejects malformed and oversized error collections", () => {
  assert.equal(parseWorkflowValidationResult({ valid: false, errors: [{ path: 1, message: "bad" }] }), null);
  assert.equal(parseWorkflowValidationResult({ valid: false, errors: Array(101).fill({ path: "x", message: "bad" }) }), null);
});

test("bounds error path and message lengths", () => {
  assert.equal(parseWorkflowValidationResult({ valid: false, errors: [{ path: "x".repeat(513), message: "bad" }] }), null);
  assert.equal(parseWorkflowValidationResult({ valid: false, errors: [{ path: "x", message: "m".repeat(2049) }] }), null);
});

test("extracts only bounded string error details", () => {
  assert.equal(workflowValidationErrorDetail({ detail: "Sign in required" }), "Sign in required");
  assert.equal(workflowValidationErrorDetail({ detail: { message: "secret" } }), null);
  assert.equal(workflowValidationErrorDetail({ detail: " " }), null);
  assert.equal(workflowValidationErrorDetail({ detail: "x".repeat(2049) }), null);
});
