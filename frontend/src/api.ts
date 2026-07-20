import type { DiffResponse, RunSummary, WebConfig } from "./types";

async function request<T>(url: string, options?: RequestInit): Promise<T> {
  const response = await fetch(url, {
    headers: { "Content-Type": "application/json", ...options?.headers },
    ...options,
  });
  if (!response.ok) {
    const body = (await response.json().catch(() => null)) as { detail?: string } | null;
    throw new Error(body?.detail || `${response.status} ${response.statusText}`);
  }
  return response.json() as Promise<T>;
}

export const api = {
  config: () => request<WebConfig>("/api/config"),
  runs: () => request<RunSummary[]>("/api/runs"),
  run: (id: string) => request<Record<string, unknown>>(`/api/runs/${id}`),
  diff: (id: string) => request<DiffResponse>(`/api/runs/${id}/diff`),
  start: (payload: {
    task: string;
    cwd: string;
    model_name?: string;
    mode: "confirm" | "yolo";
    cost_limit?: number;
    config_specs: string[];
  }) => request<RunSummary>("/api/runs", { method: "POST", body: JSON.stringify(payload) }),
  decide: (id: string, requestId: string, decision: "approve" | "reject", comment = "") =>
    request<RunSummary>(`/api/runs/${id}/decision`, {
      method: "POST",
      body: JSON.stringify({ request_id: requestId, decision, comment }),
    }),
  stop: (id: string) => request<RunSummary>(`/api/runs/${id}/stop`, { method: "POST" }),
};
