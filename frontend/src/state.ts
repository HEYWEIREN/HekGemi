import type { AgentMessage, RawMessage, RunEvent, RunSummary } from "./types";

export type WorkbenchState = {
  run: RunSummary | null;
  messages: AgentMessage[];
  connected: boolean;
  lastSequence: number;
  pendingEvents: Record<number, RunEvent>;
  error: string;
};

export type StateAction =
  | { type: "select"; run: RunSummary; messages: AgentMessage[] }
  | { type: "event"; event: RunEvent }
  | { type: "ordered"; event: RunEvent }
  | { type: "connection"; connected: boolean }
  | { type: "error"; error: string }
  | { type: "clear" };

export const initialState: WorkbenchState = {
  run: null,
  messages: [],
  connected: false,
  lastSequence: 0,
  pendingEvents: {},
  error: "",
};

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

function normalizeRun(run: RunSummary): RunSummary {
  return {
    ...run,
    task: asDisplayString(run.task) || taskPreview(run.task),
    error: asDisplayString(run.error),
  };
}

export function reducer(state: WorkbenchState, action: StateAction): WorkbenchState {
  if (action.type === "clear") return initialState;
  if (action.type === "connection") return { ...state, connected: action.connected };
  if (action.type === "error") return { ...state, error: action.error };
  if (action.type === "select") {
    return { ...initialState, run: normalizeRun(action.run), messages: action.messages };
  }

  const { event } = action;
  if (action.type === "event" && event.type !== "snapshot") {
    if (event.seq <= state.lastSequence) return state;
    if (event.seq > state.lastSequence + 1) {
      return { ...state, pendingEvents: { ...state.pendingEvents, [event.seq]: event } };
    }
    let next = reducer(state, { type: "ordered", event });
    while (next.pendingEvents[next.lastSequence + 1]) {
      const sequence = next.lastSequence + 1;
      const queued = next.pendingEvents[sequence];
      const pendingEvents = { ...next.pendingEvents };
      delete pendingEvents[sequence];
      next = reducer({ ...next, pendingEvents }, { type: "ordered", event: queued });
    }
    return next;
  }
  if (event.type !== "snapshot" && event.seq <= state.lastSequence) return state;
  if (event.type === "snapshot") {
    const data = event.data as { run: RunSummary; messages: AgentMessage[] };
    const messages = (data.messages || []).map((item) => {
      const message = item.message || (item as unknown as RawMessage);
      return {
        message,
        content: asDisplayString(item.content) || contentText(message),
      };
    });
    return {
      ...state,
      run: normalizeRun(data.run),
      messages,
      lastSequence: event.seq,
      pendingEvents: {},
      error: "",
    };
  }
  if (event.type === "status" || event.type === "done") {
    return { ...state, run: normalizeRun(event.data as RunSummary), lastSequence: event.seq };
  }
  if (event.type === "approval_required") {
    return {
      ...state,
      run: state.run ? { ...state.run, approval: event.data as RunSummary["approval"] } : null,
      lastSequence: event.seq,
    };
  }
  if (event.type === "message") {
    const payload = event.data as AgentMessage;
    const message = payload.message || (payload as unknown as RawMessage);
    return {
      ...state,
      messages: [
        ...state.messages,
        {
          message,
          content: asDisplayString(payload.content) || contentText(message),
        },
      ],
      lastSequence: event.seq,
    };
  }
  if (event.type === "item/created" || event.type === "item/started" || event.type === "item/completed") {
    const envelope = event.data as { item?: RawMessage } & RawMessage;
    const item = (envelope.item || envelope) as RawMessage;
    const id = String(item.id || `${event.type}:${event.seq}`);
    const message = canonicalMessage(item);
    const index = state.messages.findIndex(({ message: current }) => current.id === id);
    const messages = [...state.messages];
    if (event.type === "item/completed" && item.status === "discarded") {
      if (index >= 0) messages.splice(index, 1);
      return { ...state, messages, lastSequence: event.seq };
    }
    if (index >= 0) messages[index] = message;
    else messages.push(message);
    return { ...state, messages, lastSequence: event.seq };
  }
  if (event.type === "item/delta") {
    const data = event.data as { itemId: string; type?: string; field?: string; delta?: string };
    const index = state.messages.findIndex(({ message }) => message.id === data.itemId);
    const messages = [...state.messages];
    const current = index >= 0 ? messages[index] : canonicalMessage({ id: data.itemId, type: data.type || "item" });
    const field = data.field || "content";
    const raw = current.message;
    const next = canonicalMessage({ ...raw, [field]: `${String(raw[field] || "")}${data.delta || ""}` });
    if (index >= 0) messages[index] = next;
    else messages.push(next);
    return { ...state, messages, lastSequence: event.seq };
  }
  if (event.type === "item/tool_started" || event.type === "item/tool_completed") {
    const data = event.data as { itemId?: string; callId: string; name?: string; output?: string; status?: string };
    const id = data.itemId || `tool:${data.callId}`;
    const index = state.messages.findIndex(({ message }) => message.id === id || message.callId === data.callId);
    const message = canonicalMessage({ id, type: "tool", ...data });
    const messages = [...state.messages];
    if (index >= 0) messages[index] = message;
    else messages.push(message);
    return { ...state, messages, lastSequence: event.seq };
  }
  if (event.type === "approval/required" || event.type === "item/approval_requested") {
    const data = event.data as { id?: string; callId?: string; commands?: string[] };
    return {
      ...state,
      run: state.run
        ? { ...state.run, status: "waiting_approval", approval: { id: data.id || data.callId || "", commands: data.commands || [] } }
        : null,
      lastSequence: event.seq,
    };
  }
  if (event.type === "approval/resolved" || event.type === "item/approval_resolved") {
    return { ...state, run: state.run ? { ...state.run, approval: null } : null, lastSequence: event.seq };
  }
  if (event.type.startsWith("turn/")) {
    const status = event.type === "turn/started" ? "running" : event.type.slice("turn/".length);
    const next = {
      ...state,
      run: state.run ? { ...state.run, status: status === "completed" ? "completed" : (status as RunSummary["status"]) } : null,
      lastSequence: event.seq,
    };
    const data = event.data as { error?: string; turnId?: string };
    return data.error
      ? {
          ...next,
          messages: [
            ...next.messages,
            canonicalMessage({ id: `error:${data.turnId || event.turn_id || event.id}`, type: "error", content: data.error }),
          ],
        }
      : next;
  }
  if (event.type === "model/call_failed") {
    const data = event.data as {
      attemptId?: string;
      label?: string;
      reason?: string;
      head?: string;
      tail?: string;
    };
    const content = [
      data.label || "MODEL ATTEMPT REJECTED",
      data.reason ? `reason: ${data.reason}` : "",
      data.head ? `head: ${data.head}` : "",
      data.tail ? `tail: ${data.tail}` : "",
    ].filter(Boolean).join("\n");
    return {
      ...state,
      messages: [
        ...state.messages,
        canonicalMessage({ id: `model-attempt:${data.attemptId || event.id}`, type: "model_attempt", status: "rejected", content }),
      ],
      lastSequence: event.seq,
    };
  }
  if (event.type === "model/call_started" || event.type === "model/call_completed") {
    return { ...state, lastSequence: event.seq };
  }
  if (["agent/checkpoint", "item/model_response", "client/command"].includes(event.type)) {
    return { ...state, lastSequence: event.seq };
  }
  if (event.type.startsWith("thread/") || event.type === "agent/spawned") {
    return { ...state, lastSequence: event.seq };
  }
  const data = event.data as { message?: string };
  return { ...state, error: data.message || "Run failed", lastSequence: event.seq };
}

function canonicalMessage(message: RawMessage): AgentMessage {
  const type = String(message.type || "");
  const role =
    message.role ||
    (type === "assistant_message" || type === "agentMessage"
      ? "assistant"
      : type === "user_message" || type === "userMessage"
        ? "user"
        : type === "reasoning" || type === "reasoning_message"
          ? "reasoning"
          : type === "commandExecution"
            ? "commandExecution"
            : type === "fileChange" || type === "file_change"
              ? "fileChange"
              : type || "unknown");
  const content = contentText({ ...message, content: message.content ?? message.summary ?? message.output ?? "" });
  return { message: { ...message, role }, content };
}

export function asDisplayString(value: unknown): string {
  if (value == null) return "";
  if (typeof value === "string") return value;
  if (typeof value === "number" || typeof value === "boolean") return String(value);
  if (Array.isArray(value)) {
    return value.map((item) => asDisplayString(item)).filter(Boolean).join("\n");
  }
  if (typeof value === "object") {
    const obj = value as Record<string, unknown>;
    if (typeof obj.text === "string") return obj.text;
    if (typeof obj.content === "string") return obj.content;
    if (Array.isArray(obj.content)) return asDisplayString(obj.content);
    if (typeof obj.summary === "string") return obj.summary;
    if (typeof obj.output === "string") return obj.output;
    return "";
  }
  return "";
}

export function contentText(message: RawMessage): string {
  const direct = asDisplayString(message.content);
  if (direct) return direct;
  const text = asDisplayString(message.text);
  if (text) return text;
  const summary = asDisplayString(message.summary);
  if (summary) return summary;
  if (Array.isArray(message.output)) {
    return message.output
      .flatMap((item) => {
        if (!item || typeof item !== "object" || !("content" in item) || !Array.isArray(item.content)) return [];
        return item.content.map((content: unknown) => asDisplayString(content));
      })
      .filter(Boolean)
      .join("\n");
  }
  const output = asDisplayString(message.output);
  if (output) return output;
  const aggregated = asDisplayString(message.aggregatedOutput);
  if (aggregated) return aggregated;
  const command = asDisplayString(message.command);
  if (command) return command;
  return "";
}

export function trajectoryMessages(trajectory: Record<string, unknown>): AgentMessage[] {
  const items = Array.isArray(trajectory.items) ? (trajectory.items as RawMessage[]) : [];
  const messages = Array.isArray(trajectory.messages)
    ? (trajectory.messages as RawMessage[])
    : items.map((item) => {
        const type = String(item.type || "");
        const role =
          type === "assistant_message" || type === "agentMessage"
            ? "assistant"
            : type === "user_message" || type === "userMessage"
              ? "user"
              : type === "commandExecution"
                ? "commandExecution"
                : type === "reasoning"
                  ? "reasoning"
                  : type === "fileChange"
                    ? "fileChange"
                    : type;
        return { ...item, role, content: item.content ?? item.text ?? item.summary ?? item.aggregatedOutput };
      });
  return messages.map((message) => {
    const normalized = { ...message, content: message.content ?? message.text ?? message.summary ?? message.aggregatedOutput };
    return { message: normalized, content: contentText(normalized) };
  });
}

export type Step = { index: number; messages: AgentMessage[] };

export function groupSteps(messages: AgentMessage[]): Step[] {
  const isUser = (role: unknown) => role === "user" || role === "user_message" || role === "userMessage";
  const isAssistant = (role: unknown) =>
    role === "assistant" || role === "assistant_message" || role === "agentMessage";
  const visible = messages.filter(({ message }) => {
    const role = message.role || message.type;
    return role !== "system";
  });
  if (!visible.length) return [];

  const steps: Step[] = [];
  let current: AgentMessage[] = [];
  for (const message of visible) {
    const role = message.message.role || message.message.type;
    // Start a new step on each assistant reply after content already exists,
    // but keep the leading user prompt in step 1.
    if (isAssistant(role) && current.length && !current.every((item) => isUser(item.message.role || item.message.type))) {
      steps.push({ index: steps.length + 1, messages: current });
      current = [message];
    } else {
      current.push(message);
    }
  }
  if (current.length) steps.push({ index: steps.length + 1, messages: current });
  return steps;
}
