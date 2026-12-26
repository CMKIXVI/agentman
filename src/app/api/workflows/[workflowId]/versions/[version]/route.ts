import { NextRequest, NextResponse } from "next/server";
import { forwardWorkflowRequest, workflowAuthorization } from "@/lib/http/workflow-proxy";

export const runtime = "nodejs";
export const dynamic = "force-dynamic";

type RouteContext = { params: Promise<{ workflowId: string; version: string }> };

function safePathSegment(value: string): boolean {
  return value.length > 0 && value.length <= 256 && !value.includes("/") && !value.includes("\\") && value !== "." && value !== "..";
}

export async function GET(request: NextRequest, context: RouteContext) {
  const authorization = workflowAuthorization(request);
  if (authorization instanceof NextResponse) return authorization;
  const { workflowId, version } = await context.params;
  if (!safePathSegment(workflowId) || !safePathSegment(version)) {
    return NextResponse.json({ detail: "Invalid workflow version reference" }, { status: 400 });
  }
  return forwardWorkflowRequest(
    `/v1/workflows/${encodeURIComponent(workflowId)}/versions/${encodeURIComponent(version)}`,
    "GET",
    authorization,
  );
}
