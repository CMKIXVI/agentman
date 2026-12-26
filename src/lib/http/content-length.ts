export type DeclaredLength =
  | { kind: "absent" }
  | { kind: "valid"; bytes: number }
  | { kind: "invalid" };

/** Parse one canonical, non-negative decimal Content-Length value. */
export function parseDeclaredContentLength(value: string | null): DeclaredLength {
  if (value === null) return { kind: "absent" };
  if (!/^(0|[1-9]\d*)$/.test(value)) return { kind: "invalid" };
  const bytes = Number(value);
  return Number.isSafeInteger(bytes) ? { kind: "valid", bytes } : { kind: "invalid" };
}

/** Verify a declared length against the number of bytes actually consumed. */
export function matchesDeclaredContentLength(declared: DeclaredLength, actualBytes: number): boolean {
  if (!Number.isSafeInteger(actualBytes) || actualBytes < 0 || declared.kind === "invalid") return false;
  return declared.kind === "absent" || declared.bytes === actualBytes;
}
