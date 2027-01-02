import { NextRequest, NextResponse } from "next/server";
import { forwardWorkflowRequest, isSafeWorkflowIdentifier, workflowAuthorization } from "@/lib/http/workflow-proxy";
import { workflowApiPath } from "@/lib/http/workflow-path";

export const runtime = "nodejs";
export const dynamic = "force-dynamic";
type RouteContext = { params: Promise<{ runId: string }> };

export async function GET(request: NextRequest, context: RouteContext) {
  const authorization = workflowAuthorization(request);
  if (authorization instanceof NextResponse) return authorization;
  const { runId } = await context.params;
  const companyId = request.nextUrl.searchParams.get("company_id");
  if (!isSafeWorkflowIdentifier(runId) || companyId === null || !isSafeWorkflowIdentifier(companyId)) {
    return NextResponse.json({ detail: "runId and a valid company_id are required" }, { status: 400 });
  }
  let path: string;
  try {
    path = workflowApiPath("workflow-runs", runId);
  } catch {
    return NextResponse.json({ detail: "Invalid run reference" }, { status: 400 });
  }
  const query = new URLSearchParams({ company_id: companyId });
  return forwardWorkflowRequest(`${path}?${query.toString()}`, "GET", authorization);
}
