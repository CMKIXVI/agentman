import { NextRequest, NextResponse } from "next/server";
import { forwardWorkflowRequest, isSafeWorkflowIdentifier, parseBoundedPagination, workflowAuthorization } from "@/lib/http/workflow-proxy";
import { workflowApiPath } from "@/lib/http/workflow-path";

export const runtime = "nodejs";
export const dynamic = "force-dynamic";
type RouteContext = { params: Promise<{ runId: string }> };

export async function GET(request: NextRequest, context: RouteContext) {
  const authorization = workflowAuthorization(request);
  if (authorization instanceof NextResponse) return authorization;
  const { runId } = await context.params;
  const companyId = request.nextUrl.searchParams.get("company_id");
  const pagination = parseBoundedPagination(
    request.nextUrl.searchParams.get("limit") ?? "200",
    request.nextUrl.searchParams.get("offset") ?? "0",
  );
  if (!isSafeWorkflowIdentifier(runId) || companyId === null ||
      !isSafeWorkflowIdentifier(companyId) || !pagination) {
    return NextResponse.json({ detail: "runId, company_id, and valid pagination are required" }, { status: 400 });
  }
  let path: string;
  try {
    path = workflowApiPath("workflow-runs", runId, "events");
  } catch {
    return NextResponse.json({ detail: "Invalid run reference" }, { status: 400 });
  }
  const query = new URLSearchParams({
    company_id: companyId,
    limit: String(Math.min(pagination.limit, 500)),
    offset: String(pagination.offset),
  });
  return forwardWorkflowRequest(`${path}?${query.toString()}`, "GET", authorization);
}
