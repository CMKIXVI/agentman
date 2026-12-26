export const MAX_AUTHORIZATION_CHARS = 8_192;

/** Build trusted upstream headers without allowing extension headers to replace identity. */
export function workflowForwardHeaders(
  authorization: string,
  additionalHeaders: Record<string, string> = {},
): Headers {
  if (authorization.length > MAX_AUTHORIZATION_CHARS || !/^Bearer\s+\S+$/i.test(authorization)) {
    throw new TypeError("A valid bearer authorization header is required");
  }
  const headers = new Headers({ accept: "application/json" });
  for (const [name, value] of Object.entries(additionalHeaders)) {
    if (name.toLowerCase() !== "idempotency-key" ||
        value.length < 1 || value.length > 128 ||
        !/^[A-Za-z0-9][A-Za-z0-9._:-]*$/.test(value)) {
      throw new TypeError("Unsupported workflow proxy header");
    }
    headers.set("Idempotency-Key", value);
  }
  headers.set("authorization", authorization);
  return headers;
}

export function parseBoundedPagination(limitRaw: string, offsetRaw: string): { limit: number; offset: number } | null {
  if (!/^(?:[1-9][0-9]*)$/.test(limitRaw) || !/^(?:0|[1-9][0-9]*)$/.test(offsetRaw)) return null;
  const limit = Number(limitRaw);
  const offset = Number(offsetRaw);
  if (!Number.isSafeInteger(limit) || limit > 100 || !Number.isSafeInteger(offset)) return null;
  return { limit, offset };
}

export function isSafeIdempotencyKey(value: string | null): value is string {
  return value !== null && value.length >= 1 && value.length <= 128 &&
    /^[A-Za-z0-9][A-Za-z0-9._:-]*$/.test(value);
}

export function isSafeWorkflowIdentifier(value: string): boolean {
  return value.length >= 1 && value.length <= 256 &&
    value !== "." && value !== ".." && !/[\/\\\u0000-\u001f]/.test(value);
}
