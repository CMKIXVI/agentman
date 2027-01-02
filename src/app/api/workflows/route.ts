import { NextRequest, NextResponse } from "next/server";
import { forwardWorkflowRequest, parseBoundedPagination, readWorkflowJson, workflowAuthorization } from "@/lib/http/workflow-proxy";

export const runtime = "nodejs";
export const dynamic = "force-dynamic";

export async function GET(request: NextRequest) {
  const authorization = workflowAuthorization(request);
  if (authorization instanceof NextResponse) return authorization;
  const pagination = parseBoundedPagination(
    request.nextUrl.searchParams.get("limit") ?? "50",
    request.nextUrl.searchParams.get("offset") ?? "0",
  );
  if (!pagination) return NextResponse.json({ detail: "Invalid workflow pagination" }, { status: 400 });
  return forwardWorkflowRequest(
    `/v1/workflows?limit=${pagination.limit}&offset=${pagination.offset}`,
    "GET",
    authorization,
  );
}

export async function POST(request: NextRequest) {
  const authorization = workflowAuthorization(request);
  if (authorization instanceof NextResponse) return authorization;
  const body = await readWorkflowJson(request);
  if (body instanceof NextResponse) return body;
  if (body === null || typeof body !== "object" || Array.isArray(body) ||
      !("definition" in body) || !body.definition || typeof body.definition !== "object" ||
      Array.isArray(body.definition)) {
    return NextResponse.json({ detail: "Expected an object containing a workflow definition" }, { status: 400 });
  }
  return forwardWorkflowRequest("/v1/workflows", "POST", authorization, body);
}
