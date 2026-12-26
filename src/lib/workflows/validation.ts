export type WorkflowValidationError = { path: string; message: string };
export type WorkflowValidationResult = { valid: boolean; errors: WorkflowValidationError[] };

const MAX_VALIDATION_ERRORS = 100;
const MAX_ERROR_PATH_LENGTH = 512;
const MAX_ERROR_MESSAGE_LENGTH = 2_048;

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === "object" && value !== null && !Array.isArray(value);
}

function hasOnlyKeys(value: Record<string, unknown>, allowed: readonly string[]): boolean {
  return Object.keys(value).every((key) => allowed.includes(key));
}

/** Treat API JSON as untrusted; HTTP success is not validation success. */
export function parseWorkflowValidationResult(value: unknown): WorkflowValidationResult | null {
  if (!isRecord(value) || !hasOnlyKeys(value, ["valid", "errors"]) ||
      typeof value.valid !== "boolean" || !Array.isArray(value.errors)) return null;
  if (value.errors.length > MAX_VALIDATION_ERRORS) return null;
  const errors: WorkflowValidationError[] = [];
  for (const item of value.errors) {
    if (!isRecord(item) || !hasOnlyKeys(item, ["path", "message"]) ||
        typeof item.path !== "string" || typeof item.message !== "string") return null;
    if (item.path.length > MAX_ERROR_PATH_LENGTH || item.message.length > MAX_ERROR_MESSAGE_LENGTH) return null;
    errors.push({ path: item.path, message: item.message });
  }
  if (value.valid !== (errors.length === 0)) return null;
  return { valid: value.valid, errors };
}

export function workflowValidationErrorDetail(value: unknown): string | null {
  if (!isRecord(value) || !hasOnlyKeys(value, ["detail"]) || typeof value.detail !== "string") return null;
  const detail = value.detail.trim();
  return detail.length > 0 && detail.length <= MAX_ERROR_MESSAGE_LENGTH ? detail : null;
}
