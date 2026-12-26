import { NextRequest, NextResponse } from "next/server";
import { forwardWorkflowRequest, isSafeWorkflowIdentifier, workflowAuthorization } from "@/lib/http/workflow-proxy";

export const runtime = "nodejs";
export const dynamic = "force-dynamic";
type RouteContext = { params: Promise<{ runId: string }> };

export async function GET(request: NextRequest, context: RouteContext) {
  const authorization = workflowAuthorization(request);
  if (authorization instanceof NextResponse) return authorization;
  const { runId } = await context.params;
  const companyId = request.nextUrl.searchParams.get("company_id");
  if (!isSafeWorkflowIdentifier(runId) || !companyId || !isSafeWorkflowIdentifier(companyId)) {
    return NextResponse.json({ detail: "runId and company_id are required" }, { status: 400 });
  }
  return forwardWorkflowRequest(
    `/v1/workflow-runs/${encodeURIComponent(runId)}?company_id=${encodeURIComponent(companyId)}`,
    "GET",
    authorization,
  );
}
