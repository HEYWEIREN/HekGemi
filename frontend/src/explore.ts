import type { AgentMessage } from "./types";

const EXPLORATION_TOOLS = new Set(["read_file", "list_files", "search_files", "view_image", "list_dir", "grep", "glob"]);

function toolName(message: AgentMessage): string {
  return String(message.message.name || message.message.tool || "");
}

function roleOf(message: AgentMessage): string {
  return String(message.message.role || message.message.type || "");
}

function isFailed(message: AgentMessage): boolean {
  const status = String(message.message.status || "");
  return (
    message.message.isError === true ||
    status === "failed" ||
    status === "rejected" ||
    status === "interrupted" ||
    status === "cancelled" ||
    status === "declined" ||
    (typeof message.message.extra?.returncode === "number" && message.message.extra.returncode !== 0) ||
    (typeof message.message.exitCode === "number" && message.message.exitCode !== 0)
  );
}

function isRunning(message: AgentMessage): boolean {
  const status = String(message.message.status || "");
  return status === "in_progress" || status === "running" || status === "started" || status === "inProgress" || status === "pending";
}

export function isExploration(message: AgentMessage): boolean {
  const role = roleOf(message);
  if (role !== "tool" && role !== "commandExecution" && role !== "function_call") return false;
  const name = toolName(message);
  if (!EXPLORATION_TOOLS.has(name)) {
    if (message.message.metadata && typeof message.message.metadata === "object" && "exploratory" in (message.message.metadata as object)) {
      return !isFailed(message);
    }
    return false;
  }
  return !isFailed(message);
}

export function isShell(message: AgentMessage): boolean {
  if (isExploration(message)) return false;
  const role = roleOf(message);
  if (role === "commandExecution" || role === "user_shell") return true;
  if (role === "tool" || role === "function_call") {
    const name = toolName(message).toLowerCase();
    return name === "shell" || name === "bash" || name === "exec" || name === "run_terminal_cmd" || name === "";
  }
  return false;
}

function explorationSummary(tools: AgentMessage[]): string {
  let files = 0;
  let searches = 0;
  let other = 0;
  for (const tool of tools) {
    const name = toolName(tool).toLowerCase();
    if (name.includes("read") || name.includes("list") || name.includes("view") || name.includes("glob")) files += 1;
    else if (name.includes("search") || name.includes("grep")) searches += 1;
    else other += 1;
  }
  const parts: string[] = [];
  if (files) parts.push(`${files} file${files === 1 ? "" : "s"}`);
  if (searches) parts.push(`${searches} search${searches === 1 ? "" : "es"}`);
  if (other) parts.push(`${other} tool${other === 1 ? "" : "s"}`);
  return parts.join(", ") || `${tools.length} tools`;
}

function shellSummary(tools: AgentMessage[]): string {
  return `${tools.length} command${tools.length === 1 ? "" : "s"}`;
}

/** Collapse consecutive successful exploration tools into one card (TUI `_display_items`). */
export function collapseExploration(messages: AgentMessage[], raw = false): AgentMessage[] {
  if (raw) return messages;
  const result: AgentMessage[] = [];
  let index = 0;
  while (index < messages.length) {
    if (!isExploration(messages[index])) {
      result.push(messages[index]);
      index += 1;
      continue;
    }
    let end = index + 1;
    while (end < messages.length && isExploration(messages[end])) end += 1;
    const tools = messages.slice(index, end);
    if (tools.length === 1) {
      result.push(tools[0]);
    } else {
      const running = tools.some(isRunning);
      const summary = explorationSummary(tools);
      result.push({
        content: summary,
        message: {
          id: `tool-group:${tools[0].message.id || index}`,
          type: "exploration",
          role: "exploration",
          name: running ? "Exploring" : "Explored",
          output: summary,
          status: running ? "running" : "completed",
          metadata: { itemIds: tools.map((tool) => tool.message.id).filter(Boolean), items: tools },
        },
      });
    }
    index = end;
  }
  return result;
}

/**
 * Keep the first shell visible; tuck later consecutive shells into one expandable group
 * so a burst of commands does not flood the timeline.
 */
export function collapseShells(messages: AgentMessage[], raw = false): AgentMessage[] {
  if (raw) return messages;
  const result: AgentMessage[] = [];
  let index = 0;
  while (index < messages.length) {
    if (!isShell(messages[index]) || isFailed(messages[index])) {
      result.push(messages[index]);
      index += 1;
      continue;
    }
    let end = index + 1;
    while (end < messages.length && isShell(messages[end]) && !isFailed(messages[end])) end += 1;
    const shells = messages.slice(index, end);
    if (shells.length === 1) {
      result.push(shells[0]);
    } else {
      result.push(shells[0]);
      const hidden = shells.slice(1);
      const running = hidden.some(isRunning);
      result.push({
        content: shellSummary(hidden),
        message: {
          id: `shell-group:${hidden[0].message.id || index}`,
          type: "shell_group",
          role: "shell_group",
          name: running ? "Running" : "Ran",
          output: shellSummary(hidden),
          status: running ? "running" : "completed",
          metadata: { itemIds: hidden.map((tool) => tool.message.id).filter(Boolean), items: hidden },
        },
      });
    }
    index = end;
  }
  return result;
}

/** Apply exploration then shell collapsing for a compact Codex-like timeline. */
export function collapseActivity(messages: AgentMessage[], raw = false): AgentMessage[] {
  return collapseShells(collapseExploration(messages, raw), raw);
}
