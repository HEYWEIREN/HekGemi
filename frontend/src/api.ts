import type { CodexThread, CodexTurn, RpcFailure, RpcMethod, RpcParams, RpcResult, RpcSuccess, ThreadItem } from "./protocol/v2";
import type { RunSummary, WebConfig } from "./types";

let requestId = 0;
const rpcUrl = window.location.protocol === "tauri:" ? "http://127.0.0.1:8000/api/rpc" : "/api/rpc";

async function rpc<M extends RpcMethod>(method: M, params: RpcParams<M> = {} as RpcParams<M>): Promise<RpcResult<M>> {
  const response = await fetch(rpcUrl, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ id: ++requestId, method, params }),
  });
  const body = await response.json() as RpcSuccess<M> | RpcFailure;
  if (!response.ok || "error" in body) throw new Error("error" in body ? body.error.message : response.statusText);
  return body.result;
}

function summary(
  thread: CodexThread,
  turns: CodexTurn[] = [],
  items: ThreadItem[] = [],
  settings: { model?: string; permissionProfile?: string; task?: string } = {},
): RunSummary {
  const turn = turns.at(-1);
  const userMessage = items.find((item) => item.type === "userMessage");
  const task = settings.task || (userMessage?.type === "userMessage"
    ? userMessage.content.find((input) => input.type === "text")?.text
    : undefined);
  const status = thread.status.type === "active" ? "running" : turn?.status || "idle";
  return {
    id: thread.id,
    task: typeof task === "string" ? task : "Untitled task",
    cwd: thread.cwd,
    model_name: settings.model || "",
    mode: settings.permissionProfile === "danger-full-access" ? "yolo" : "confirm",
    agent_profile: "codex",
    status: status === "inProgress" ? "running" : status,
    started_at: turn?.startedAt || thread.createdAt,
    ended_at: turn?.completedAt || null,
    steps: 0,
    cost: 0,
    error: turn?.error?.message || "",
    initial_dirty: false,
    approval: null,
    last_event_id: 0,
  };
}

async function readThread(id: string) {
  return rpc("thread/read", {
    threadId: id,
    includeTurns: true,
    includeItems: true,
  });
}

export const api = {
  config: async (): Promise<WebConfig> => {
    const result = await rpc("config/read");
    const config = result.config as Record<string, Record<string, unknown>>;
    return {
      cwd: result.cwd,
      model_name: String(config.model?.model_name || ""),
      mode: "confirm",
      agent_profile: "codex",
      cost_limit: Number(config.agent?.cost_limit || 3),
      config_specs: [],
    };
  },
  runs: async () => {
    const result = await rpc("thread/list");
    return Promise.all(result.data.map(async (thread) => {
      const detail = await readThread(thread.id);
      return summary(thread, detail.turns, detail.items, {
        model: detail.model,
        permissionProfile: detail.permissionProfile,
      });
    }));
  },
  run: async (id: string) => readThread(id) as Promise<Record<string, unknown>>,
  diff: (id: string) => rpc("git/diff", { threadId: id }),
  start: async (payload: {
    task: string;
    cwd: string;
    model_name?: string;
    mode: "confirm" | "yolo";
    agent_profile: "default" | "codex";
    cost_limit?: number;
    config_specs: string[];
  }) => {
    const result = await rpc("thread/start", {
      cwd: payload.cwd,
      model: payload.model_name || "",
      permissionProfile: payload.mode === "yolo" ? "danger-full-access" : "workspace-write",
      confirmed: payload.mode === "yolo",
    });
    const turn = await rpc("turn/start", {
      threadId: result.thread.id,
      input: [{ type: "text", text: payload.task, text_elements: [] }],
    });
    return summary(result.thread, [turn.turn], [], {
      model: payload.model_name,
      permissionProfile: payload.mode === "yolo" ? "danger-full-access" : "workspace-write",
      task: payload.task,
    });
  },
  continueTurn: async (id: string, task: string) => {
    await rpc("turn/start", { threadId: id, input: [{ type: "text", text: task, text_elements: [] }] });
    const detail = await readThread(id);
    return summary(detail.thread, detail.turns, detail.items, {
      model: detail.model,
      permissionProfile: detail.permissionProfile,
    });
  },
  decide: async (
    id: string,
    approvalId: string,
    decision: "approve" | "reject",
    comment = "",
    scope: "once" | "turn" | "thread" = "once",
  ) => {
    await rpc("approval/resolve", { threadId: id, requestId: approvalId, decision, comment, scope });
    const detail = await readThread(id);
    return summary(detail.thread, detail.turns, detail.items, {
      model: detail.model,
      permissionProfile: detail.permissionProfile,
    });
  },
  stop: async (id: string) => {
    const current = await readThread(id);
    const turn = [...(current.turns || [])].reverse().find((item) => item.status === "inProgress");
    if (!turn) throw new Error("Thread has no active turn");
    await rpc("turn/interrupt", { threadId: id, turnId: turn.id });
    const detail = await readThread(id);
    return summary(detail.thread, detail.turns, detail.items, {
      model: detail.model,
      permissionProfile: detail.permissionProfile,
    });
  },
};
