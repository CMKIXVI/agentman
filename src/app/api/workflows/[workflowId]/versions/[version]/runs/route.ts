import { NextRequest, NextResponse } from "next/server";
import {
  forwardWorkflowRequest, isSafeIdempotencyKey, isSafeWorkflowIdentifier, readWorkflowJson, workflowAuthorization,
} from "@/lib/http/workflow-proxy";
import { workflowApiPath } from "@/lib/http/workflow-path";

export const runtime = "nodejs";
export const dynamic = "force-dynamic";
type RouteContext = { params: Promise<{ workflowId: string; version: string }> };

export async function POST(request: NextRequest, context: RouteContext) {
  const authorization = workflowAuthorization(request);
  if (authorization instanceof NextResponse) return authorization;
  const key = request.headers.get("idempotency-key");
  if (!isSafeIdempotencyKey(key)) {
    return NextResponse.json({ detail: "A valid Idempotency-Key header is required" }, { status: 400 });
  }
  const body = await readWorkflowJson(request);
  if (body instanceof NextResponse) return body;
  if (body === null || typeof body !== "object" || Array.isArray(body) ||
      !("company_id" in body) || typeof body.company_id !== "string" ||
      !isSafeWorkflowIdentifier(body.company_id) ||
      ("input" in body && (!body.input || typeof body.input !== "object" || Array.isArray(body.input)))) {
    return NextResponse.json({ detail: "Expected a valid company_id and an optional object input" }, { status: 400 });
  }
  const { workflowId, version } = await context.params;
  let path: string;
  try {
    path = workflowApiPath("workflows", workflowId, "versions", version, "runs");
  } catch {
    return NextResponse.json({ detail: "Invalid workflow version reference" }, { status: 400 });
  }
  return forwardWorkflowRequest(path, "POST", authorization, body, { "Idempotency-Key": key });
}
