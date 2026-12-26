import { NextRequest, NextResponse } from "next/server";

export const runtime = "nodejs";
export const dynamic = "force-dynamic";

const MAX_REQUEST_BYTES = 256 * 1024;
const MAX_RESPONSE_BYTES = 256 * 1024;
const TIMEOUT_MS = 10_000;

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
  if (!authorization || !/^Bearer\s+\S+$/i.test(authorization)) {
    return NextResponse.json({ detail: "An authenticated bearer session is required" }, { status: 401 });
  }

  const declaredLength = Number(request.headers.get("content-length") || "0");
  if (declaredLength > MAX_REQUEST_BYTES) {
    return NextResponse.json({ detail: "Workflow validation request is too large" }, { status: 413 });
  }

  let body: unknown;
  try {
    const raw = await request.text();
    if (new TextEncoder().encode(raw).byteLength > MAX_REQUEST_BYTES) {
      return NextResponse.json({ detail: "Workflow validation request is too large" }, { status: 413 });
    }
    body = JSON.parse(raw);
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
    const length = Number(upstream.headers.get("content-length") || "0");
    if (!contentType.toLowerCase().includes("application/json") || length > MAX_RESPONSE_BYTES) {
      return NextResponse.json({ detail: "Workflow backend returned an unsupported response" }, { status: 502 });
    }
    const responseBody = await upstream.text();
    if (new TextEncoder().encode(responseBody).byteLength > MAX_RESPONSE_BYTES) {
      return NextResponse.json({ detail: "Workflow backend response exceeded the size limit" }, { status: 502 });
    }
    try {
      return NextResponse.json(JSON.parse(responseBody), { status: upstream.status, headers: { "cache-control": "no-store" } });
    } catch {
      return NextResponse.json({ detail: "Workflow backend returned invalid JSON" }, { status: 502 });
    }
  } catch {
    return NextResponse.json({ detail: "Workflow backend is unavailable or timed out" }, { status: 502 });
  }
}
