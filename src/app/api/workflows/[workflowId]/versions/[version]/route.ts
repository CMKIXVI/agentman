import { NextRequest, NextResponse } from "next/server";
import { forwardWorkflowRequest, workflowAuthorization } from "@/lib/http/workflow-proxy";
import { workflowApiPath } from "@/lib/http/workflow-path";

export const runtime = "nodejs";
export const dynamic = "force-dynamic";

type RouteContext = { params: Promise<{ workflowId: string; version: string }> };

export async function GET(request: NextRequest, context: RouteContext) {
  const authorization = workflowAuthorization(request);
  if (authorization instanceof NextResponse) return authorization;
  const { workflowId, version } = await context.params;
  let path: string;
  try {
    path = workflowApiPath("workflows", workflowId, "versions", version);
  } catch {
    return NextResponse.json({ detail: "Invalid workflow version reference" }, { status: 400 });
  }
  return forwardWorkflowRequest(path, "GET", authorization);
}
