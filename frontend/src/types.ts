export type RunStatus =
  | "running"
  | "waiting_approval"
  | "stopping"
  | "completed"
  | "failed"
  | "cancelled"
  | "interrupted";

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
  role?: string;
  type?: string;
  content?: unknown;
  output?: unknown[];
  reasoning_content?: string;
  extra?: {
    actions?: { command: string; tool_call_id?: string }[];
    returncode?: number;
    raw_output?: string;
    [key: string]: unknown;
  };
  [key: string]: unknown;
};

export type AgentMessage = {
  message: RawMessage;
  content: string;
};

export type RunEvent = {
  seq: number;
  type: "snapshot" | "status" | "message" | "approval_required" | "error" | "done";
  timestamp: number;
  data: unknown;
};

export type DiffFile = { status: string; path: string };

export type DiffResponse = {
  available: boolean;
  patch: string;
  files: DiffFile[];
  dirty: boolean;
  truncated: boolean;
};

export type WebConfig = {
  cwd: string;
  model_name: string;
  mode: "confirm" | "yolo";
  cost_limit: number;
  config_specs: string[];
};
