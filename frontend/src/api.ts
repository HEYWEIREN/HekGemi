import type { CodexThread, CodexTurn, RpcFailure, RpcMethod, RpcParams, RpcResult, RpcSuccess, ThreadItem, UserInput } from "./protocol/v2";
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

function taskPreview(value: unknown, fallback = "Untitled task"): string {
  if (typeof value === "string" && value.trim()) return value;
  if (Array.isArray(value)) {
    const parts = value
      .map((item) => {
        if (typeof item === "string") return item;
        if (item && typeof item === "object" && "text" in item && typeof (item as { text: unknown }).text === "string") {
          return (item as { text: string }).text;
        }
        return "";
      })
      .filter(Boolean);
    if (parts.length) return parts.join("\n");
  }
  if (value && typeof value === "object" && "text" in value && typeof (value as { text: unknown }).text === "string") {
    const text = (value as { text: string }).text;
    if (text.trim()) return text;
  }
  return fallback;
}

function summary(
  thread: CodexThread,
  turns: CodexTurn[] = [],
  items: ThreadItem[] = [],
  settings: { model?: string; permissionProfile?: string; task?: string } = {},
): RunSummary {
  const turn = turns.at(-1);
  const userMessage = items.find((item) => item.type === "userMessage");
  const taskFromItems = userMessage?.type === "userMessage" ? userMessage.content : undefined;
  const task = settings.task || taskPreview(taskFromItems);
  const status = thread.status.type === "active" ? "running" : turn?.status || "idle";
  return {
    id: thread.id,
    task: taskPreview(task),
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

export type WorkspaceEntry = {
  name: string;
  path: string;
  type: string;
  size: number;
  mtime: number;
};

export type WorkspaceRead = {
  path: string;
  binary: boolean;
  truncated: boolean;
  content: string;
  size: number;
  mtime: number;
};

export function fileToDataUrl(file: File): Promise<string> {
  return new Promise((resolve, reject) => {
    const reader = new FileReader();
    reader.onload = () => resolve(String(reader.result || ""));
    reader.onerror = () => reject(reader.error || new Error("Failed to read image"));
    reader.readAsDataURL(file);
  });
}

export function fileToBase64(file: File): Promise<string> {
  return fileToDataUrl(file).then((url) => {
    const marker = "base64,";
    const index = url.indexOf(marker);
    return index >= 0 ? url.slice(index + marker.length) : url;
  });
}

export function fileToText(file: File): Promise<string> {
  return new Promise((resolve, reject) => {
    const reader = new FileReader();
    reader.onload = () => resolve(String(reader.result || ""));
    reader.onerror = () => reject(reader.error || new Error("Failed to read text"));
    reader.readAsText(file);
  });
}

export type PendingAttachment = {
  id: string;
  name: string;
  kind: "image" | "text";
  preview: string;
};

export async function filesToAttachments(files: File[]): Promise<PendingAttachment[]> {
  const attachments: PendingAttachment[] = [];
  for (const file of files) {
    const id = `${file.name}-${file.size}-${file.lastModified}-${Math.random().toString(36).slice(2, 7)}`;
    if (file.type.startsWith("image/")) {
      attachments.push({ id, name: file.name, kind: "image", preview: await fileToDataUrl(file) });
      continue;
    }
    const text = await fileToText(file);
    attachments.push({
      id,
      name: file.name,
      kind: "text",
      preview: text.length > 80_000 ? `${text.slice(0, 80_000)}\n…(truncated)` : text,
    });
  }
  return attachments;
}

function buildInput(text: string, attachments: PendingAttachment[] = []): UserInput[] {
  const textParts = [text.trim()].filter(Boolean);
  for (const item of attachments) {
    if (item.kind === "text") {
      textParts.push(`--- file: ${item.name} ---\n${item.preview}`);
    }
  }
  const body = textParts.join("\n\n") || "（见附件）";
  const input: UserInput[] = [{ type: "text", text: body, text_elements: [] }];
  for (const item of attachments) {
    if (item.kind === "image" && item.preview.startsWith("data:")) {
      input.push({ type: "image", url: item.preview });
    }
  }
  return input;
}

export const api = {
  rpc,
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
  configWrite: (key: string, value: unknown, cwd?: string) =>
    rpc("config/value/write", { key, value, cwd: cwd || "", scope: "user" }),
  doctor: (cwd?: string) => rpc("doctor", { cwd: cwd || "" }),
  runs: async (archived: boolean | null = false, searchTerm = "") => {
    const result = await rpc("thread/list", { archived: archived ?? false, searchTerm: searchTerm || undefined });
    const summaries = await Promise.all(
      result.data.map(async (thread) => {
        try {
          const detail = await readThread(thread.id);
          return summary(thread, detail.turns, detail.items, {
            model: detail.model,
            permissionProfile: detail.permissionProfile,
          });
        } catch {
          return summary(thread, [], [], {});
        }
      }),
    );
    return summaries;
  },
  run: async (id: string) => readThread(id) as Promise<Record<string, unknown>>,
  diff: (id: string) => rpc("git/diff", { threadId: id }),
  gitAction: (id: string, action: string, paths: string[] = [], confirmed = false) =>
    rpc("git/action", { threadId: id, action, paths, confirmed }),
  workspaceList: (params: { threadId?: string; cwd?: string; path?: string }) =>
    rpc("workspace/list", {
      threadId: params.threadId,
      cwd: params.cwd,
      path: params.path,
    }) as Promise<{ root: string; path: string; entries: WorkspaceEntry[] }>,
  workspaceRead: (params: { threadId?: string; cwd?: string; path: string; offset?: number; limit?: number }) =>
    rpc("workspace/read", {
      threadId: params.threadId,
      cwd: params.cwd,
      path: params.path,
      offset: params.offset,
      limit: params.limit,
    }) as Promise<WorkspaceRead>,
  workspaceWrite: (params: {
    threadId?: string;
    cwd?: string;
    path: string;
    content: string;
    expectedMtime?: number;
  }) =>
    rpc("workspace/write", {
      threadId: params.threadId,
      cwd: params.cwd,
      path: params.path,
      content: params.content,
      expectedMtime: params.expectedMtime,
    }) as Promise<{ path: string; size: number; mtime: number }>,
  pickDirectory: (initial = "") => rpc("workspace/pickDirectory", { initial }),
  pickFiles: (initial = "", multiple = true) => rpc("workspace/pickFiles", { initial, multiple }),
  importFiles: (params: {
    threadId?: string;
    cwd?: string;
    dest?: string;
    files: { name: string; contentBase64: string }[];
  }) =>
    rpc("workspace/import", {
      threadId: params.threadId,
      cwd: params.cwd,
      dest: params.dest || "",
      files: params.files,
    }),
  importFromDialog: (params: { threadId?: string; cwd?: string; dest?: string; initial?: string }) =>
    rpc("workspace/importFromDialog", {
      threadId: params.threadId,
      cwd: params.cwd,
      dest: params.dest || "",
      initial: params.initial || "",
    }),
  status: (id: string) => rpc("thread/status", { threadId: id }),
  compact: (id: string) => rpc("thread/compact/start", { threadId: id }),
  rename: (id: string, name: string) => rpc("thread/name/set", { threadId: id, name }),
  archive: (id: string) => rpc("thread/archive", { threadId: id }),
  unarchive: (id: string) => rpc("thread/unarchive", { threadId: id }),
  fork: (id: string, beforeTurnId?: string) =>
    rpc("thread/fork", { threadId: id, beforeTurnId: beforeTurnId || null }),
  setModel: (id: string, model: string) => rpc("thread/model/set", { threadId: id, model }),
  setPermissions: (id: string, permissionProfile: "read-only" | "workspace-write" | "danger-full-access", confirmed = false) =>
    rpc("thread/permissions/set", { threadId: id, permissionProfile, confirmed }),
  clientCommand: (id: string, command: string, argument = "") =>
    rpc("client/command", { threadId: id, command, argument }),
  review: (id: string) =>
    rpc("review/start", { threadId: id, target: { type: "uncommittedChanges" }, delivery: "inline" }),
  commandList: () => rpc("command/list"),
  commandTerminate: (sessionId: string) => rpc("command/terminate", { sessionId }),
  exec: (id: string, command: string, cwd?: string) =>
    rpc("command/exec", { threadId: id, command, cwd: cwd || "", pty: false }),
  steer: async (id: string, text: string, expectedTurnId: string, attachments: PendingAttachment[] = []) => {
    await rpc("turn/steer", {
      threadId: id,
      expectedTurnId,
      input: buildInput(text, attachments),
    });
  },
  start: async (payload: {
    task: string;
    cwd: string;
    model_name?: string;
    mode: "confirm" | "yolo";
    agent_profile: "default" | "codex";
    cost_limit?: number;
    config_specs: string[];
    attachments?: PendingAttachment[];
  }) => {
    const cwd = payload.cwd.trim();
    if (!cwd) throw new Error("请先填写工作目录（CWD）");
    const result = await rpc("thread/start", {
      cwd,
      model: payload.model_name || "",
      permissionProfile: payload.mode === "yolo" ? "danger-full-access" : "workspace-write",
      confirmed: payload.mode === "yolo",
    });
    const turn = await rpc("turn/start", {
      threadId: result.thread.id,
      input: buildInput(payload.task, payload.attachments || []),
    });
    return summary(result.thread, [turn.turn], [], {
      model: payload.model_name,
      permissionProfile: payload.mode === "yolo" ? "danger-full-access" : "workspace-write",
      task: payload.task,
    });
  },
  continueTurn: async (id: string, task: string, attachments: PendingAttachment[] = []) => {
    await rpc("turn/start", { threadId: id, input: buildInput(task, attachments) });
    const detail = await readThread(id);
    return summary(detail.thread, detail.turns, detail.items, {
      model: detail.model,
      permissionProfile: detail.permissionProfile,
    });
  },
  activeTurnId: async (id: string) => {
    const detail = await readThread(id);
    const turn = [...(detail.turns || [])].reverse().find((item) => item.status === "inProgress");
    return turn?.id || "";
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
