import { NextRequest, NextResponse } from "next/server";
import { forwardWorkflowRequest, readWorkflowJson, workflowAuthorization } from "@/lib/http/workflow-proxy";

export const runtime = "nodejs";
export const dynamic = "force-dynamic";

export async function GET(request: NextRequest) {
  const authorization = workflowAuthorization(request);
  if (authorization instanceof NextResponse) return authorization;
  const limitRaw = request.nextUrl.searchParams.get("limit") ?? "50";
  const offsetRaw = request.nextUrl.searchParams.get("offset") ?? "0";
  if (!/^(?:[1-9][0-9]*)$/.test(limitRaw) || !/^(?:0|[1-9][0-9]*)$/.test(offsetRaw)) {
    return NextResponse.json({ detail: "Invalid workflow pagination" }, { status: 400 });
  }
  const limit = Number(limitRaw);
  const offset = Number(offsetRaw);
  if (!Number.isSafeInteger(limit) || limit > 100 || !Number.isSafeInteger(offset)) {
    return NextResponse.json({ detail: "Invalid workflow pagination" }, { status: 400 });
  }
  return forwardWorkflowRequest(`/v1/workflows?limit=${limit}&offset=${offset}`, "GET", authorization);
}

export async function POST(request: NextRequest) {
  const authorization = workflowAuthorization(request);
  if (authorization instanceof NextResponse) return authorization;
  const body = await readWorkflowJson(request);
  if (body instanceof NextResponse) return body;
  if (!("definition" in body) || !body.definition || typeof body.definition !== "object" || Array.isArray(body.definition)) {
    return NextResponse.json({ detail: "Expected an object containing a workflow definition" }, { status: 400 });
  }
  return forwardWorkflowRequest("/v1/workflows", "POST", authorization, body);
}
