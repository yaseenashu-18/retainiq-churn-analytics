// RetainAI dashboard production configuration + API client.
// Build-time env (Vite): VITE_API_BASE_URL, VITE_AUTH_ISSUER,
// VITE_AUTH_CLIENT_ID, VITE_DEMO_MODE. Production: DEMO_MODE=false,
// no embedded data, no in-browser training; all ingestion, scoring
// and CRM sync route through the backend with a JWT.

export const config = {
  apiBaseUrl: import.meta.env.VITE_API_BASE_URL as string,
  authIssuer: import.meta.env.VITE_AUTH_ISSUER as string,
  authClientId: import.meta.env.VITE_AUTH_CLIENT_ID as string,
  demoMode: import.meta.env.VITE_DEMO_MODE === "true",
};

if (!config.demoMode && !config.apiBaseUrl) {
  throw new Error("VITE_API_BASE_URL is required in production");
}

let accessToken: string | null = null;
export function setAccessToken(token: string | null) {
  accessToken = token;
}

async function request<T>(path: string, init: RequestInit = {}): Promise<T> {
  const res = await fetch(`${config.apiBaseUrl}${path}`, {
    credentials: "include",
    ...init,
    headers: {
      "Content-Type": "application/json",
      ...(accessToken ? { Authorization: `Bearer ${accessToken}` } : {}),
      ...(init.headers || {}),
    },
  });
  if (res.status === 401) throw new Error("session expired; login required");
  if (!res.ok) throw new Error(`API ${res.status}: ${await res.text()}`);
  return res.json() as Promise<T>;
}

export const api = {
  overview: () => request("/overview"),
  segments: () => request("/segments"),
  priorityCustomers: (limit = 50) =>
    request(`/customers/priority?limit=${limit}`),
  playbooks: () => request("/playbooks"),
  report: () => request("/report"),
  score: (records: unknown[]) =>
    request("/score", { method: "POST", body: JSON.stringify({ records }) }),
  // Upload: request signed URL, PUT file to org-scoped storage,
  // then backend ingests asynchronously; poll job status.
  requestUploadUrl: (filename: string) =>
    request<{ uploadUrl: string; objectKey: string; jobId: string }>(
      "/uploads/request-url",
      { method: "POST", body: JSON.stringify({ filename }) }),
  jobStatus: (jobId: string) => request(`/jobs/${jobId}`),
  exportScored: () => request("/exports/scored", { method: "POST" }),
};

// ---- Auth wiring: OIDC via backend, refresh token in HttpOnly cookie
export const auth = {
  login() {
    window.location.href = `${config.apiBaseUrl}/auth/login`;
  },
  async refresh(): Promise<boolean> {
    const res = await fetch(`${config.apiBaseUrl}/auth/refresh`, {
      method: "POST", credentials: "include",
      headers: { "Content-Type": "application/json" }, body: "{}",
    });
    if (!res.ok) { setAccessToken(null); return false; }
    const data = await res.json();
    setAccessToken(data.access_token);
    return true;
  },
  async logout() {
    await fetch(`${config.apiBaseUrl}/auth/logout`, {
      method: "POST", credentials: "include",
      headers: { "Content-Type": "application/json" }, body: "{}",
    });
    setAccessToken(null);
  },
};
