export type BackendOriginEnvironment = {
  configured: string | undefined;
  nodeEnv: string | undefined;
};

/**
 * Accept only an origin, never a URL containing a path, credentials, query, or fragment.
 * The returned URL is canonical and safe to use as the base for fixed API paths.
 */
export function resolveBackendOrigin(environment: BackendOriginEnvironment): URL {
  const raw = environment.configured ||
    (environment.nodeEnv === "development" ? "http://127.0.0.1:8000" : "");
  if (!raw) throw new Error("AGENTMAN_API_URL is not configured");

  let url: URL;
  try {
    url = new URL(raw);
  } catch {
    throw new Error("AGENTMAN_API_URL must be an absolute URL");
  }

  if (!["http:", "https:"].includes(url.protocol) ||
      url.username.length > 0 || url.password.length > 0 ||
      (environment.nodeEnv === "production" && url.protocol !== "https:") ||
      (url.pathname !== "/" && url.pathname !== "") ||
      url.search.length > 0 || url.hash.length > 0) {
    throw new Error("AGENTMAN_API_URL must be a safe HTTP(S) origin without credentials, path, query, or fragment");
  }

  return new URL(url.origin);
}
