import { NextRequest, NextResponse } from "next/server";
import { matchesDeclaredContentLength, parseDeclaredContentLength } from "@/lib/http/content-length";

export const runtime = "nodejs";
export const dynamic = "force-dynamic";

const MAX_REQUEST_BYTES = 256 * 1024;
const MAX_RESPONSE_BYTES = 256 * 1024;
const TIMEOUT_MS = 10_000;
const MAX_AUTHORIZATION_CHARS = 8_192;

async function readLimitedText(response: Response, maxBytes: number): Promise<{ text: string; bytes: number } | null> {
  if (!response.body) return { text: "", bytes: 0 };
  const reader = response.body.getReader();
  const decoder = new TextDecoder("utf-8", { fatal: true });
  let totalBytes = 0;
  let text = "";
  try {
    while (true) {
      const { done, value } = await reader.read();
      if (done) break;
      totalBytes += value.byteLength;
      if (totalBytes > maxBytes) {
        await reader.cancel();
        return null;
      }
      text += decoder.decode(value, { stream: true });
    }
    return { text: text + decoder.decode(), bytes: totalBytes };
  } catch {
    await reader.cancel().catch(() => undefined);
    return null;
  } finally {
    reader.releaseLock();
  }
}

function backendOrigin(): URL {
  const configured = process.env.AGENTMAN_API_URL;
  const raw = configured || (process.env.NODE_ENV === "development" ? "http://127.0.0.1:8000" : "");
  if (!raw) throw new Error("AGENTMAN_API_URL is not configured");
  const url = new URL(raw);
  if (!["http:", "https:"].includes(url.protocol) || url.username || url.password ||
      (process.env.NODE_ENV === "production" && url.protocol !== "https:")) {
    throw new Error("AGENTMAN_API_URL must be a safe HTTP(S) backend origin");
  }
  return url;
}

export async function POST(request: NextRequest) {
  const authorization = request.headers.get("authorization");
  if (!authorization || authorization.length > MAX_AUTHORIZATION_CHARS || !/^Bearer\s+\S+$/i.test(authorization)) {
    return NextResponse.json({ detail: "An authenticated bearer session is required" }, { status: 401 });
  }

  const contentType = request.headers.get("content-type") || "";
  if (!/^application\/json(?:\s*;|$)/i.test(contentType.trim())) {
    return NextResponse.json({ detail: "Content-Type must be application/json" }, { status: 415 });
  }
  const rawLength = request.headers.get("content-length");
  const parsedLength = parseDeclaredContentLength(rawLength);
  const declaredLength = parsedLength.kind === "valid" ? parsedLength.bytes : null;
  if (parsedLength.kind === "invalid") {
    return NextResponse.json({ detail: "Content-Length is invalid" }, { status: 400 });
  }
  if (declaredLength !== null && declaredLength > MAX_REQUEST_BYTES) {
    return NextResponse.json({ detail: "Workflow validation request is too large" }, { status: 413 });
  }

  let body: unknown;
  try {
    if (!request.body) {
      return NextResponse.json({ detail: "Request body is required" }, { status: 400 });
    }
    const reader = request.body.getReader();
    const chunks: Uint8Array[] = [];
    let totalBytes = 0;
    try {
      while (true) {
        const { done, value } = await reader.read();
        if (done) break;
        totalBytes += value.byteLength;
        if (totalBytes > MAX_REQUEST_BYTES) {
          await reader.cancel();
          return NextResponse.json({ detail: "Workflow validation request is too large" }, { status: 413 });
        }
        chunks.push(value);
      }
    } finally {
      reader.releaseLock();
    }
    if (declaredLength !== null && declaredLength !== totalBytes) {
      return NextResponse.json({ detail: "Content-Length does not match the request body" }, { status: 400 });
    }
    const bytes = new Uint8Array(totalBytes);
    let offset = 0;
    for (const chunk of chunks) {
      bytes.set(chunk, offset);
      offset += chunk.byteLength;
    }
    body = JSON.parse(new TextDecoder("utf-8", { fatal: true }).decode(bytes));
    if (!body || typeof body !== "object" || Array.isArray(body) ||
        !("definition" in body) || !body.definition || typeof body.definition !== "object" ||
        Array.isArray(body.definition)) {
      return NextResponse.json({ detail: "Expected an object containing a workflow definition" }, { status: 400 });
    }
  } catch {
    return NextResponse.json({ detail: "Request body must be valid JSON" }, { status: 400 });
  }

  let target: URL;
  try {
    target = new URL("/v1/workflows/validate", backendOrigin());
  } catch {
    return NextResponse.json({ detail: "Workflow backend is not configured safely" }, { status: 503 });
  }

  try {
    const upstream = await fetch(target, {
      method: "POST",
      headers: { authorization, "content-type": "application/json", accept: "application/json" },
      body: JSON.stringify(body),
      cache: "no-store",
      redirect: "error",
      signal: AbortSignal.timeout(TIMEOUT_MS),
    });
    const contentType = upstream.headers.get("content-type") || "";
    const rawResponseLength = upstream.headers.get("content-length");
    const parsedResponseLength = parseDeclaredContentLength(rawResponseLength);
    const responseLength = parsedResponseLength.kind === "valid" ? parsedResponseLength.bytes : null;
    if (!/^application\/json(?:\s*;|$)/i.test(contentType.trim()) ||
        (parsedResponseLength.kind === "invalid") ||
        (responseLength !== null && responseLength > MAX_RESPONSE_BYTES)) {
      return NextResponse.json({ detail: "Workflow backend returned an unsupported response" }, { status: 502 });
    }
    const responseBody = await readLimitedText(upstream, MAX_RESPONSE_BYTES);
    if (responseBody === null) {
      return NextResponse.json({ detail: "Workflow backend response exceeded the size limit" }, { status: 502 });
    }
    try {
      if (!matchesDeclaredContentLength(parsedResponseLength, responseBody.bytes)) {
        return NextResponse.json({ detail: "Workflow backend response length did not match its header" }, { status: 502 });
      }
      return NextResponse.json(JSON.parse(responseBody.text), { status: upstream.status, headers: { "cache-control": "no-store" } });
    } catch {
      return NextResponse.json({ detail: "Workflow backend returned invalid JSON" }, { status: 502 });
    }
  } catch {
    return NextResponse.json({ detail: "Workflow backend is unavailable or timed out" }, { status: 502 });
  }
}
