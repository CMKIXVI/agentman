import { NextRequest, NextResponse } from "next/server";
import { matchesDeclaredContentLength, parseDeclaredContentLength } from "@/lib/http/content-length";
import { resolveBackendOrigin } from "@/lib/http/backend-origin";
import { MAX_AUTHORIZATION_CHARS, workflowForwardHeaders } from "@/lib/http/workflow-guards";
export { isSafeIdempotencyKey, isSafeWorkflowIdentifier, parseBoundedPagination, workflowForwardHeaders } from "@/lib/http/workflow-guards";

export const MAX_WORKFLOW_PROXY_BYTES = 256 * 1024;

export function workflowAuthorization(request: NextRequest): string | NextResponse {
  const value = request.headers.get("authorization");
  if (!value || value.length > MAX_AUTHORIZATION_CHARS || !/^Bearer\s+\S+$/i.test(value)) {
    return NextResponse.json({ detail: "An authenticated bearer session is required" }, { status: 401 });
  }
  return value;
}

export async function readWorkflowJson(request: NextRequest): Promise<unknown | NextResponse> {
  const contentType = request.headers.get("content-type") || "";
  if (!/^application\/json(?:\s*;|$)/i.test(contentType.trim())) {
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
    if (!/^application\/json(?:\s*;|$)/i.test(contentType.trim()) ||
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

