const MAX_SEGMENT_LENGTH = 256;

export function workflowApiPath(...segments: string[]): string {
  if (segments.length === 0) throw new TypeError("At least one workflow API path segment is required");
  const encoded = segments.map((segment) => {
    if (
      segment.length === 0 ||
      segment.length > MAX_SEGMENT_LENGTH ||
      segment === "." ||
      segment === ".." ||
      segment.includes("/") ||
      segment.includes("\\") ||
      /[\u0000-\u001f\u007f]/.test(segment)
    ) {
      throw new TypeError("Workflow API path contains an invalid resource identifier");
    }
    return encodeURIComponent(segment);
  });
  return `/v1/${encoded.join("/")}`;
}
