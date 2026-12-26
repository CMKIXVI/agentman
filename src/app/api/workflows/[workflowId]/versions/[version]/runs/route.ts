import { NextRequest, NextResponse } from "next/server";
import {
  forwardWorkflowRequest, isSafeIdempotencyKey, readWorkflowJson, workflowAuthorization,
} from "@/lib/http/workflow-proxy";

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
  if (!("company_id" in body) || typeof body.company_id !== "string" ||
      body.company_id.length < 1 || body.company_id.length > 256 ||
      ("input" in body && (!body.input || typeof body.input !== "object" || Array.isArray(body.input)))) {
    return NextResponse.json({ detail: "Expected company_id and an optional object input" }, { status: 400 });
  }
  const { workflowId, version } = await context.params;
  if (!workflowId || workflowId.length > 256 || workflowId.includes("/") ||
      !version || version.length > 128 || version.includes("/")) {
    return NextResponse.json({ detail: "Invalid workflow version reference" }, { status: 400 });
  }
  return forwardWorkflowRequest(
    `/v1/workflows/${encodeURIComponent(workflowId)}/versions/${encodeURIComponent(version)}/runs`,
    "POST",
    authorization,
    body,
    { "Idempotency-Key": key },
  );
}
