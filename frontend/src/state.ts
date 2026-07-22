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

export function reducer(state: WorkbenchState, action: StateAction): WorkbenchState {
  if (action.type === "clear") return initialState;
  if (action.type === "connection") return { ...state, connected: action.connected };
  if (action.type === "error") return { ...state, error: action.error };
  if (action.type === "select") {
    return { ...initialState, run: action.run, messages: action.messages };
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
    return {
      ...state,
      run: data.run,
      messages: data.messages,
      lastSequence: event.seq,
      pendingEvents: {},
      error: "",
    };
  }
  if (event.type === "status" || event.type === "done") {
    return { ...state, run: event.data as RunSummary, lastSequence: event.seq };
  }
  if (event.type === "approval_required") {
    return {
      ...state,
      run: state.run ? { ...state.run, approval: event.data as RunSummary["approval"] } : null,
      lastSequence: event.seq,
    };
  }
  if (event.type === "message") {
    return {
      ...state,
      messages: [...state.messages, event.data as AgentMessage],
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
  const role = message.role || (message.type === "assistant_message" ? "assistant" : message.type === "user_message" ? "user" : message.type);
  const content = String(message.content || message.summary || message.output || "");
  return { message: { ...message, role }, content };
}

export function contentText(message: RawMessage): string {
  if (typeof message.content === "string") return message.content;
  if (Array.isArray(message.content)) {
    return message.content
      .map((item) => {
        if (typeof item === "string") return item;
        if (item && typeof item === "object" && "text" in item) return String(item.text);
        return "";
      })
      .join("\n");
  }
  if (Array.isArray(message.output)) {
    return message.output
      .flatMap((item) => {
        if (!item || typeof item !== "object" || !("content" in item) || !Array.isArray(item.content)) return [];
        return item.content.map((content: unknown) =>
          content && typeof content === "object" && "text" in content ? String(content.text) : "",
        );
      })
      .join("\n");
  }
  return "";
}

export function trajectoryMessages(trajectory: Record<string, unknown>): AgentMessage[] {
  const items = Array.isArray(trajectory.items) ? (trajectory.items as RawMessage[]) : [];
  const messages = Array.isArray(trajectory.messages)
    ? (trajectory.messages as RawMessage[])
    : items.map((item) => ({
        ...item,
        role: item.type === "assistant_message" ? "assistant" : item.type === "user_message" ? "user" : item.type,
      }));
  return messages.map((message) => ({ message, content: contentText(message) }));
}

export type Step = { index: number; messages: AgentMessage[] };

export function groupSteps(messages: AgentMessage[]): Step[] {
  const firstAssistant = messages.findIndex(({ message }) => (message.role || message.type) === "assistant");
  const visible = (firstAssistant >= 0 ? messages.slice(firstAssistant) : messages).filter(
    ({ message }) => message.role !== "system",
  );
  const steps: Step[] = [];
  let current: AgentMessage[] = [];
  for (const message of visible) {
    const role = message.message.role || message.message.type;
    if (role === "assistant" && current.length) {
      steps.push({ index: steps.length + 1, messages: current });
      current = [message];
    } else {
      current.push(message);
    }
  }
  if (current.length) steps.push({ index: steps.length + 1, messages: current });
  return steps;
}
