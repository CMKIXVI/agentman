export type WorkflowRunInputResult =
  | { ok: true; value: Record<string, unknown> }
  | { ok: false; error: string };

const COMPANY_ID_PATTERN = /^[a-z0-9][a-z0-9._:-]{1,127}$/;

export function isSafeCompanyId(value: string): boolean {
  return COMPANY_ID_PATTERN.test(value);
}

export function parseWorkflowRunInput(raw: string): WorkflowRunInputResult {
  if (new TextEncoder().encode(raw).byteLength > 64 * 1024) {
    return { ok: false, error: "Run input exceeds the 64 KiB editor limit." };
  }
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

export function parseWorkflowRunEvents(value: unknown): Record<string, unknown>[] | null {
  const items = Array.isArray(value)
    ? value
    : value && typeof value === "object" && !Array.isArray(value) &&
        "items" in value && Array.isArray(value.items) &&
        "count" in value && value.count === value.items.length
      ? value.items
      : null;
  if (!items || items.length > 200) return null;

  // Array#some skips holes. A sparse page is malformed input just like an
  // explicit null record, so inspect every index before exposing the page.
  const events: Record<string, unknown>[] = [];
  for (let index = 0; index < items.length; index += 1) {
    const event: unknown = items[index];
    if (!event || typeof event !== "object" || Array.isArray(event)) return null;
    events.push(event as Record<string, unknown>);
  }
  return events;
}

export function isSafeWorkflowRunId(value: string): boolean {
  return value.length >= 1 && value.length <= 256 &&
    value !== "." && value !== ".." && !/[\/\\\u0000-\u001f]/.test(value);
}
