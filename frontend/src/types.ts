import type { EventType, ProtocolEvent } from "./protocol/v2";

export type { DiffFile, GitDiffResponse as DiffResponse } from "./protocol/v2";

export type RunStatus =
  | "running"
  | "waiting_approval"
  | "stopping"
  | "completed"
  | "failed"
  | "cancelled"
  | "interrupted"
  | "limited"
  | "idle";

export type ApprovalRequest = {
  id: string;
  commands: string[];
};

export type RunSummary = {
  id: string;
  task: string;
  cwd: string;
  model_name: string;
  mode: "confirm" | "yolo";
  agent_profile?: "default" | "codex";
  status: RunStatus;
  started_at: number;
  ended_at: number | null;
  steps: number;
  cost: number;
  error: string;
  initial_dirty: boolean;
  approval: ApprovalRequest | null;
  last_event_id: number;
};

export type RawMessage = {
  id?: string;
  role?: string;
  type?: string;
  name?: string;
  tool?: string;
  command?: string;
  status?: string;
  text?: string;
  summary?: unknown;
  content?: unknown;
  output?: unknown;
  aggregatedOutput?: unknown;
  exitCode?: number;
  durationMs?: number;
  changes?: unknown[];
  arguments?: Record<string, unknown>;
  isError?: boolean;
  metadata?: Record<string, unknown>;
  reasoning_content?: string;
  extra?: {
    actions?: { command?: string; tool_name?: string; arguments?: Record<string, unknown>; tool_call_id?: string }[];
    returncode?: number;
    raw_output?: string;
    exit_status?: string;
    [key: string]: unknown;
  };
  [key: string]: unknown;
};

export type AgentMessage = {
  message: RawMessage;
  content: string;
};

type LegacyRunEventType =
  | "snapshot"
  | "status"
  | "done"
  | "approval_required"
  | "message"
  | "item/approval_requested"
  | "item/approval_resolved";

export type RunEvent = Omit<ProtocolEvent, "id" | "thread_id" | "turn_id" | "type" | "data"> & {
  id?: string;
  thread_id?: string;
  turn_id?: string | null;
  type: EventType | LegacyRunEventType;
  data: unknown;
};

export type WebConfig = {
  cwd: string;
  model_name: string;
  mode: "confirm" | "yolo";
  agent_profile: "default" | "codex";
  cost_limit: number;
  config_specs: string[];
};
