import test from "node:test";
import assert from "node:assert/strict";
import { resolveBackendOrigin } from "../src/lib/http/backend-origin.ts";

test("uses loopback development default only in development", () => {
  assert.equal(resolveBackendOrigin({ configured: undefined, nodeEnv: "development" }).origin, "http://127.0.0.1:8000");
  assert.throws(() => resolveBackendOrigin({ configured: undefined, nodeEnv: "production" }));
  assert.throws(() => resolveBackendOrigin({ configured: undefined, nodeEnv: "test" }));
});

test("canonicalizes a valid origin", () => {
  assert.equal(resolveBackendOrigin({ configured: "https://api.example.test:8443/", nodeEnv: "production" }).origin, "https://api.example.test:8443");
});

for (const configured of [
  "not a URL",
  "ftp://api.example.test",
  "http://api.example.test",
  "https://user:secret@api.example.test",
  "https://api.example.test/v1",
  "https://api.example.test/proxy/",
  "https://api.example.test?tenant=other",
  "https://api.example.test#fragment",
]) {
  test(`rejects unsafe backend origin: ${configured}`, () => {
    assert.throws(() => resolveBackendOrigin({ configured, nodeEnv: "production" }));
  });
}

test("permits HTTP only outside production", () => {
  assert.equal(resolveBackendOrigin({ configured: "http://localhost:8000", nodeEnv: "test" }).origin, "http://localhost:8000");
});

test("rejects URL userinfo in non-production too", () => {
  assert.throws(() => resolveBackendOrigin({ configured: "http://user:pass@localhost:8000", nodeEnv: "development" }));
});
