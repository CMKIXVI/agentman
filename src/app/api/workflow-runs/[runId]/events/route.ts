import { NextRequest, NextResponse } from "next/server";
import { forwardWorkflowRequest, isSafeWorkflowIdentifier, parseBoundedPagination, workflowAuthorization } from "@/lib/http/workflow-proxy";

export const runtime = "nodejs";
export const dynamic = "force-dynamic";
type RouteContext = { params: Promise<{ runId: string }> };

export async function GET(request: NextRequest, context: RouteContext) {
  const authorization = workflowAuthorization(request);
  if (authorization instanceof NextResponse) return authorization;
  const { runId } = await context.params;
  const companyId = request.nextUrl.searchParams.get("company_id");
  const limitRaw = request.nextUrl.searchParams.get("limit") ?? "200";
  if (!isSafeWorkflowIdentifier(runId) || !companyId || !isSafeWorkflowIdentifier(companyId)) {
    return NextResponse.json({ detail: "runId and company_id are required" }, { status: 400 });
  }
  if (!/^(?:[1-9][0-9]*)$/.test(limitRaw) || !Number.isSafeInteger(Number(limitRaw)) ||
      Number(limitRaw) > 500) {
    return NextResponse.json({ detail: "Invalid event limit" }, { status: 400 });
  }
  const query = new URLSearchParams({ company_id: companyId, limit: limitRaw });
  return forwardWorkflowRequest(
    `/v1/workflow-runs/${encodeURIComponent(runId)}/events?${query.toString()}`,
    "GET",
    authorization,
  );
}
