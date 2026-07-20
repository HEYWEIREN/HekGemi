import type { AgentMessage, RawMessage, RunEvent, RunSummary } from "./types";

export type WorkbenchState = {
  run: RunSummary | null;
  messages: AgentMessage[];
  connected: boolean;
  lastSequence: number;
  error: string;
};

export type StateAction =
  | { type: "select"; run: RunSummary; messages: AgentMessage[] }
  | { type: "event"; event: RunEvent }
  | { type: "connection"; connected: boolean }
  | { type: "error"; error: string }
  | { type: "clear" };

export const initialState: WorkbenchState = {
  run: null,
  messages: [],
  connected: false,
  lastSequence: 0,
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
  if (event.type !== "snapshot" && event.seq <= state.lastSequence) return state;
  if (event.type === "snapshot") {
    const data = event.data as { run: RunSummary; messages: AgentMessage[] };
    return {
      ...state,
      run: data.run,
      messages: data.messages,
      lastSequence: event.seq,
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
  const data = event.data as { message?: string };
  return { ...state, error: data.message || "Run failed", lastSequence: event.seq };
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
        return item.content.map((content) =>
          content && typeof content === "object" && "text" in content ? String(content.text) : "",
        );
      })
      .join("\n");
  }
  return "";
}

export function trajectoryMessages(trajectory: Record<string, unknown>): AgentMessage[] {
  const messages = Array.isArray(trajectory.messages) ? (trajectory.messages as RawMessage[]) : [];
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
