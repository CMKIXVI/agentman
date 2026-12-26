import { NextRequest, NextResponse } from "next/server";
import { matchesDeclaredContentLength, parseDeclaredContentLength } from "@/lib/http/content-length";
import { resolveBackendOrigin } from "@/lib/http/backend-origin";

export const MAX_WORKFLOW_PROXY_BYTES = 256 * 1024;
const MAX_AUTHORIZATION_CHARS = 8_192;

export function workflowAuthorization(request: NextRequest): string | NextResponse {
  const value = request.headers.get("authorization");
  if (!value || value.length > MAX_AUTHORIZATION_CHARS || !/^Bearer\\s+\\S+$/i.test(value)) {
    return NextResponse.json({ detail: "An authenticated bearer session is required" }, { status: 401 });
  }
  return value;
}

export async function readWorkflowJson(request: NextRequest): Promise<unknown | NextResponse> {
  const contentType = request.headers.get("content-type") || "";
  if (!/^application\\/json(?:\\s*;|$)/i.test(contentType.trim())) {
    return NextResponse.json({ detail: "Content-Type must be application/json" }, { status: 415 });
  }
  const declared = parseDeclaredContentLength(request.headers.get("content-length"));
  if (declared.kind === "invalid") {
    return NextResponse.json({ detail: "Content-Length is invalid" }, { status: 400 });
  }
  if (declared.kind === "valid" && declared.bytes > MAX_WORKFLOW_PROXY_BYTES) {
    return NextResponse.json({ detail: "Workflow request is too large" }, { status: 413 });
  }
  if (!request.body) return NextResponse.json({ detail: "Request body is required" }, { status: 400 });

  const reader = request.body.getReader();
  const chunks: Uint8Array[] = [];
  let total = 0;
  try {
    while (true) {
      const { done, value } = await reader.read();
      if (done) break;
      total += value.byteLength;
      if (total > MAX_WORKFLOW_PROXY_BYTES) {
        await reader.cancel();
        return NextResponse.json({ detail: "Workflow request is too large" }, { status: 413 });
      }
      chunks.push(value);
    }
  } catch {
    return NextResponse.json({ detail: "Workflow request could not be read" }, { status: 400 });
  } finally {
    reader.releaseLock();
  }
  if (!matchesDeclaredContentLength(declared, total)) {
    return NextResponse.json({ detail: "Content-Length does not match the request body" }, { status: 400 });
  }
  const bytes = new Uint8Array(total);
  let offset = 0;
  for (const chunk of chunks) {
    bytes.set(chunk, offset);
    offset += chunk.byteLength;
  }
  try {
    const parsed: unknown = JSON.parse(new TextDecoder("utf-8", { fatal: true }).decode(bytes));
    if (!parsed || typeof parsed !== "object" || Array.isArray(parsed)) {
      return NextResponse.json({ detail: "Expected a JSON object" }, { status: 400 });
    }
    return parsed;
  } catch {
    return NextResponse.json({ detail: "Request body must be valid JSON" }, { status: 400 });
  }
}

/** Build trusted upstream headers without allowing extension headers to replace identity. */
export function workflowForwardHeaders(
  authorization: string,
  additionalHeaders: Record<string, string> = {},
): Headers {
  if (authorization.length > MAX_AUTHORIZATION_CHARS || !/^Bearer\\s+\\S+$/i.test(authorization)) {
    throw new TypeError("A valid bearer authorization header is required");
  }
  const headers = new Headers({ accept: "application/json" });
  for (const [name, value] of Object.entries(additionalHeaders)) {
    if (name.toLowerCase() !== "idempotency-key" ||
        value.length < 1 || value.length > 128 ||
        !/^[A-Za-z0-9][A-Za-z0-9._:-]*$/.test(value)) {
      throw new TypeError("Unsupported workflow proxy header");
    }
    headers.set("Idempotency-Key", value);
  }
  headers.set("authorization", authorization);
  return headers;
}

export async function forwardWorkflowRequest(
  path: string,
  method: "GET" | "POST",
  authorization: string,
  body?: unknown,
  additionalHeaders: Record<string, string> = {},
): Promise<NextResponse> {
  let target: URL;
  let headers: Headers;
  try {
    target = new URL(path, resolveBackendOrigin({
      configured: process.env.AGENTMAN_API_URL,
      nodeEnv: process.env.NODE_ENV,
    }));
    headers = workflowForwardHeaders(authorization, additionalHeaders);
  } catch {
    return NextResponse.json({ detail: "Workflow backend is not configured safely" }, { status: 503 });
  }

  try {
    if (body !== undefined) headers.set("content-type", "application/json");
    const upstream = await fetch(target, {
      method,
      headers,
      ...(body === undefined ? {} : { body: JSON.stringify(body) }),
      cache: "no-store",
      redirect: "error",
      signal: AbortSignal.timeout(10_000),
    });
    const contentType = upstream.headers.get("content-type") || "";
    const declared = parseDeclaredContentLength(upstream.headers.get("content-length"));
    if (!/^application\\/json(?:\\s*;|$)/i.test(contentType.trim()) ||
        declared.kind === "invalid" ||
        (declared.kind === "valid" && declared.bytes > MAX_WORKFLOW_PROXY_BYTES) ||
        !upstream.body) {
      return NextResponse.json({ detail: "Workflow backend returned an unsupported response" }, { status: 502 });
    }
    const reader = upstream.body.getReader();
    const chunks: Uint8Array[] = [];
    let total = 0;
    try {
      while (true) {
        const { done, value } = await reader.read();
        if (done) break;
        total += value.byteLength;
        if (total > MAX_WORKFLOW_PROXY_BYTES) {
          await reader.cancel();
          return NextResponse.json({ detail: "Workflow backend response exceeded the size limit" }, { status: 502 });
        }
        chunks.push(value);
      }
    } finally {
      reader.releaseLock();
    }
    if (!matchesDeclaredContentLength(declared, total)) {
      return NextResponse.json({ detail: "Workflow backend response length did not match its header" }, { status: 502 });
    }
    const bytes = new Uint8Array(total);
    let offset = 0;
    for (const chunk of chunks) {
      bytes.set(chunk, offset);
      offset += chunk.byteLength;
    }
    const result: unknown = JSON.parse(new TextDecoder("utf-8", { fatal: true }).decode(bytes));
    return NextResponse.json(result, { status: upstream.status, headers: { "cache-control": "no-store" } });
  } catch {
    return NextResponse.json({ detail: "Workflow backend is unavailable or timed out" }, { status: 502 });
  }
}

export function parseBoundedPagination(limitRaw: string, offsetRaw: string): { limit: number; offset: number } | null {
  if (!/^(?:[1-9][0-9]*)$/.test(limitRaw) || !/^(?:0|[1-9][0-9]*)$/.test(offsetRaw)) return null;
  const limit = Number(limitRaw);
  const offset = Number(offsetRaw);
  if (!Number.isSafeInteger(limit) || limit > 100 || !Number.isSafeInteger(offset)) return null;
  return { limit, offset };
}

export function isSafeIdempotencyKey(value: string | null): value is string {
  return value !== null && value.length >= 1 && value.length <= 128 &&
    /^[A-Za-z0-9][A-Za-z0-9._:-]*$/.test(value);
}

export function isSafeWorkflowIdentifier(value: string): boolean {
  return value.length >= 1 && value.length <= 256 &&
    value !== "." && value !== ".." && !/[\\/\\\\\\u0000-\\u001f]/.test(value);
}
