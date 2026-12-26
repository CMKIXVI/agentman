const MAX_SEGMENT_LENGTH = 256;
const SAFE_SEGMENT = /^[^/\\\\\\u0000-\\u001f\\u007f]+$/;

export function workflowApiPath(...segments: string[]): string {
  if (segments.length === 0) throw new TypeError("At least one workflow API path segment is required");
  const encoded = segments.map((segment) => {
    if (
      segment.length === 0 ||
      segment.length > MAX_SEGMENT_LENGTH ||
      segment === "." ||
      segment === ".." ||
      !SAFE_SEGMENT.test(segment)
    ) {
      throw new TypeError("Workflow API path contains an invalid resource identifier");
    }
    return encodeURIComponent(segment);
  });
  return `/v1/${encoded.join("/")}`;
}
