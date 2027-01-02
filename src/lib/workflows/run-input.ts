export type WorkflowRunInputResult =
  | { ok: true; value: Record<string, unknown> }
  | { ok: false; error: string };

const COMPANY_ID_PATTERN = /^[a-z0-9][a-z0-9._:-]{1,127}$/;

export function isSafeCompanyId(value: string): boolean {
  return COMPANY_ID_PATTERN.test(value);
}

export function parseWorkflowRunInput(raw: string): WorkflowRunInputResult {
  let value: unknown;
  try {
    value = JSON.parse(raw);
  } catch {
    return { ok: false, error: "Run input must be valid JSON." };
  }
  if (!value || typeof value !== "object" || Array.isArray(value)) {
    return { ok: false, error: "Run input must be a JSON object." };
  }
  return { ok: true, value: value as Record<string, unknown> };
}
