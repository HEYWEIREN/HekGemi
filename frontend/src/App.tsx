import { useCallback, useEffect, useMemo, useReducer, useState } from "react";
import ReactMarkdown from "react-markdown";
import remarkGfm from "remark-gfm";

import { api } from "./api";
import { groupSteps, initialState, reducer, trajectoryMessages } from "./state";
import type { AgentMessage, ApprovalRequest, DiffResponse, RawMessage, RunEvent, RunStatus, RunSummary } from "./types";

const activeStatuses: RunStatus[] = ["running", "waiting_approval", "stopping"];
const emptyDiff: DiffResponse = { available: false, patch: "", files: [], dirty: false, truncated: false };

function statusLabel(status: RunStatus): string {
  return {
    running: "RUNNING",
    waiting_approval: "ACTION REQUIRED",
    stopping: "STOPPING",
    completed: "COMPLETE",
    failed: "FAILED",
    cancelled: "CANCELLED",
    interrupted: "INTERRUPTED",
    limited: "LIMIT REACHED",
    idle: "IDLE",
  }[status];
}

function formatDuration(seconds: number): string {
  const minutes = Math.floor(seconds / 60);
  const remainder = Math.max(0, Math.floor(seconds % 60));
  return `${String(minutes).padStart(2, "0")}:${String(remainder).padStart(2, "0")}`;
}

function StatusMark({ status }: { status: RunStatus }) {
  return (
    <span className={`status-mark status-${status}`}>
      <span className="status-dot" />
      {statusLabel(status)}
    </span>
  );
}

function Glyph({ children }: { children: string }) {
  return <span className="glyph" aria-hidden="true">{children}</span>;
}

export function ErrorBanner({ error, onDismiss }: { error: string; onDismiss: () => void }) {
  if (!error) return null;
  return <div className="error-banner" role="alert"><strong>CONTROL ERROR</strong><span>{error}</span><button onClick={onDismiss} aria-label="Dismiss error">×</button></div>;
}

function ActionBlock({ message }: { message: RawMessage }) {
  const actions = message.extra?.actions || [];
  if (!actions.length) return null;
  return (
    <div className="action-stack">
      {actions.map((action, index) => (
        <div className="action-block" key={`${action.tool_call_id || action.command}-${index}`}>
          <div className="action-label"><span>$</span> {(action.tool_name || "bash").toUpperCase()} / {String(index + 1).padStart(2, "0")}</div>
          <pre>{action.command || JSON.stringify(action.arguments, null, 2)}</pre>
        </div>
      ))}
    </div>
  );
}

function MessageBlock({ item }: { item: AgentMessage }) {
  const { message, content } = item;
  const role = message.role || message.type || "unknown";
  if (role === "assistant") {
    return (
      <div className="assistant-block">
        <div className="message-kicker"><Glyph>◆</Glyph> AGENT RESPONSE</div>
        {content && <div className="markdown"><ReactMarkdown remarkPlugins={[remarkGfm]}>{content}</ReactMarkdown></div>}
        {message.reasoning_content && (
          <details className="reasoning">
            <summary>Reasoning trace</summary>
            <div className="markdown"><ReactMarkdown>{message.reasoning_content}</ReactMarkdown></div>
          </details>
        )}
        <ActionBlock message={message} />
      </div>
    );
  }
  if (role === "exit") {
    return (
      <div className="exit-block">
        <div className="message-kicker"><Glyph>■</Glyph> FINAL OUTPUT</div>
        <pre>{content || String(message.extra?.exit_status || "Run finished")}</pre>
      </div>
    );
  }
  const failed = typeof message.extra?.returncode === "number" && message.extra.returncode !== 0;
  return (
    <div className={`observation-block ${failed ? "observation-failed" : ""}`}>
      <div className="message-kicker">
        <Glyph>{failed ? "!" : "↳"}</Glyph> {role === "tool" ? "COMMAND OUTPUT" : "USER / OBSERVATION"}
        {typeof message.extra?.returncode === "number" && <span>RC {message.extra.returncode}</span>}
      </div>
      <pre>{String(message.extra?.raw_output ?? content)}</pre>
    </div>
  );
}

export function ApprovalPanel({
  approval,
  busy,
  onApprove,
  onReject,
}: {
  approval: ApprovalRequest;
  busy: boolean;
  onApprove: (scope: "once" | "turn" | "thread") => void;
  onReject: (comment: string) => void;
}) {
  const [comment, setComment] = useState("");
  const [scope, setScope] = useState<"once" | "turn" | "thread">("once");
  return (
    <section id="approval-panel" className="approval-panel" aria-label="Command approval" aria-live="assertive" tabIndex={-1}>
      <div className="approval-signal"><span>!</span></div>
      <div className="approval-copy">
        <div className="eyebrow">HUMAN CHECKPOINT</div>
        <h2>Execution clearance required</h2>
        <div className="approval-commands">
          {approval.commands.map((command, index) => <pre key={`${command}-${index}`}>{command}</pre>)}
        </div>
        <label className="reject-field">
          <span>Rejection note <em>optional</em></span>
          <input value={comment} onChange={(event) => setComment(event.target.value)} placeholder="Tell the agent what to change…" />
        </label>
        <div className="approval-actions">
          <select value={scope} onChange={(event) => setScope(event.target.value as "once" | "turn" | "thread")}>
            <option value="once">This action</option>
            <option value="turn">This turn</option>
            <option value="thread">This task</option>
          </select>
          <button className="button button-approve" disabled={busy} onClick={() => onApprove(scope)}>Approve execution</button>
          <button className="button button-reject" disabled={busy} onClick={() => onReject(comment)}>Reject</button>
        </div>
      </div>
    </section>
  );
}

export function DiffViewer({ diff }: { diff: DiffResponse }) {
  if (!diff.available) {
    return <div className="diff-empty"><Glyph>∅</Glyph><span>No Git workspace diff available</span></div>;
  }
  if (!diff.patch) {
    return <div className="diff-empty"><Glyph>✓</Glyph><span>Working tree is clean</span></div>;
  }
  const allLines = diff.patch.split("\n");
  const lines = allLines.slice(0, 5000);
  return (
    <div className="diff-code" role="region" aria-label="Workspace diff">
      {lines.map((line, index) => {
        const kind = line.startsWith("+++") || line.startsWith("---") || line.startsWith("diff ")
          ? "file"
          : line.startsWith("@@")
            ? "hunk"
            : line.startsWith("+")
              ? "add"
              : line.startsWith("-")
                ? "delete"
                : "context";
        return <div className={`diff-line diff-${kind}`} key={`${index}-${line}`}><span>{index + 1}</span><code>{line || " "}</code></div>;
      })}
      {(diff.truncated || allLines.length > lines.length) && <div className="diff-limit">Diff truncated to protect browser performance.</div>}
    </div>
  );
}

function RunForm({
  defaults,
  busy,
  onStart,
}: {
  defaults: { cwd: string; model: string; mode: "confirm" | "yolo"; profile: "default" | "codex"; cost: number };
  busy: boolean;
  onStart: (form: { task: string; cwd: string; model: string; mode: "confirm" | "yolo"; profile: "default" | "codex"; cost: number; specs: string[] }) => void;
}) {
  const [task, setTask] = useState("");
  const [cwd, setCwd] = useState(defaults.cwd);
  const [model, setModel] = useState(defaults.model);
  const [mode, setMode] = useState(defaults.mode);
  const [profile, setProfile] = useState(defaults.profile);
  const [cost, setCost] = useState(defaults.cost);
  const [specs, setSpecs] = useState("");
  useEffect(() => {
    setCwd(defaults.cwd);
    setModel(defaults.model);
    setMode(defaults.mode);
    setProfile(defaults.profile);
    setCost(defaults.cost);
  }, [defaults]);
  return (
    <form className="run-form" onSubmit={(event) => {
      event.preventDefault();
      onStart({ task, cwd, model, mode, profile, cost, specs: specs.split("\n").map((spec) => spec.trim()).filter(Boolean) });
    }}>
      <div className="eyebrow">NEW OPERATION</div>
      <label><span>Task</span><textarea required value={task} onChange={(event) => setTask(event.target.value)} placeholder="Describe the change to make…" rows={5} /></label>
      <label><span>Repository path</span><input required value={cwd} onChange={(event) => setCwd(event.target.value)} /></label>
      <label><span>Model</span><input value={model} onChange={(event) => setModel(event.target.value)} placeholder="Uses MSWEA_MODEL_NAME when empty" /></label>
      <div className="form-row">
        <label><span>Agent</span><select value={profile} onChange={(event) => setProfile(event.target.value as "default" | "codex")}><option value="default">Default</option><option value="codex">Codex / Responses</option></select></label>
        <label><span>Mode</span><select value={mode} onChange={(event) => setMode(event.target.value as "confirm" | "yolo")}><option value="confirm">Confirm</option><option value="yolo">Yolo</option></select></label>
        <label><span>Cost limit</span><input min="0" step="0.5" type="number" value={cost} onChange={(event) => setCost(Number(event.target.value))} /></label>
      </div>
      <details className="advanced-fields">
        <summary>Advanced config specs</summary>
        <label><span>One spec per line</span><textarea value={specs} onChange={(event) => setSpecs(event.target.value)} placeholder="model.model_kwargs.temperature=0" rows={3} /></label>
      </details>
      <button className="button button-launch" disabled={busy}>{busy ? "Initializing…" : "Launch agent"}<span>↗</span></button>
    </form>
  );
}

function HistoryList({ runs, selected, onSelect }: { runs: RunSummary[]; selected?: string; onSelect: (run: RunSummary) => void }) {
  return (
    <div className="history-list">
      <div className="rail-heading"><span>RUN ARCHIVE</span><span>{String(runs.length).padStart(2, "0")}</span></div>
      {runs.length === 0 && <div className="history-empty">No local runs recorded.</div>}
      {runs.map((run) => (
        <button className={`history-item ${selected === run.id ? "selected" : ""}`} key={run.id} onClick={() => onSelect(run)}>
          <span className={`history-led status-${run.status}`} />
          <span className="history-main"><strong>{run.task}</strong><small>{new Date(run.started_at * 1000).toLocaleString()}</small></span>
          <span className="history-meta">{run.steps}·${run.cost.toFixed(2)}</span>
        </button>
      ))}
    </div>
  );
}

export default function App() {
  const [state, dispatch] = useReducer(reducer, initialState);
  const [history, setHistory] = useState<RunSummary[]>([]);
  const [diff, setDiff] = useState<DiffResponse>(emptyDiff);
  const [defaults, setDefaults] = useState<{
    cwd: string;
    model: string;
    mode: "confirm" | "yolo";
    profile: "default" | "codex";
    cost: number;
  }>({ cwd: "", model: "", mode: "confirm", profile: "default", cost: 3 });
  const [busy, setBusy] = useState(false);
  const [decisionBusy, setDecisionBusy] = useState(false);
  const [now, setNow] = useState(Date.now());
  const [showRail, setShowRail] = useState(false);
  const [showDiff, setShowDiff] = useState(false);

  const refreshHistory = useCallback(() => api.runs().then(setHistory).catch((error: Error) => dispatch({ type: "error", error: error.message })), []);
  const refreshDiff = useCallback((id: string) => api.diff(id).then(setDiff).catch(() => setDiff(emptyDiff)), []);
  const revealApproval = useCallback((behavior: ScrollBehavior = "smooth") => {
    const panel = document.getElementById("approval-panel");
    panel?.scrollIntoView?.({ behavior, block: "center" });
    panel?.focus({ preventScroll: true });
  }, []);

  useEffect(() => {
    api.config().then((config) => setDefaults({ cwd: config.cwd, model: config.model_name, mode: config.mode, profile: config.agent_profile, cost: config.cost_limit })).catch((error: Error) => dispatch({ type: "error", error: error.message }));
    api.runs().then(async (runs) => {
      setHistory(runs);
      const activeRun = runs.find((run) => activeStatuses.includes(run.status));
      if (!activeRun) return;
      dispatch({ type: "select", run: activeRun, messages: trajectoryMessages(await api.run(activeRun.id)) });
      await refreshDiff(activeRun.id);
    }).catch((error: Error) => dispatch({ type: "error", error: error.message }));
  }, [refreshDiff]);

  useEffect(() => {
    const timer = window.setInterval(() => setNow(Date.now()), 1000);
    return () => window.clearInterval(timer);
  }, []);

  useEffect(() => {
    const run = state.run;
    if (!run || !activeStatuses.includes(run.status)) return;
    const source = new EventSource(`/api/runs/${run.id}/events`);
    const handle = (event: MessageEvent<string>) => {
      const runEvent = JSON.parse(event.data) as RunEvent;
      dispatch({ type: "event", event: runEvent });
      if (["message", "done", "item/created", "item/completed", "turn/completed"].includes(runEvent.type)) void refreshDiff(run.id);
      if (["done", "turn/completed", "turn/failed", "turn/interrupted"].includes(runEvent.type)) void refreshHistory();
    };
    [
      "snapshot", "status", "message", "approval_required", "error", "done",
      "item/created", "item/started", "item/delta", "item/completed",
      "item/tool_started", "item/tool_completed", "item/approval_requested", "item/approval_resolved",
      "approval/required", "approval/resolved", "turn/started", "turn/completed", "turn/failed", "turn/interrupted", "turn/limited",
      "thread/started", "thread/name/updated", "thread/goal/updated", "thread/goal/cleared", "thread/model/updated",
      "thread/permissions/updated", "thread/archived", "thread/unarchived",
      "agent/checkpoint", "agent/spawned", "item/model_response", "client/command",
      "model/call_started", "model/call_completed", "model/call_failed",
    ].forEach((type) => source.addEventListener(type, handle as EventListener));
    source.onopen = () => dispatch({ type: "connection", connected: true });
    source.onerror = () => dispatch({ type: "connection", connected: false });
    return () => source.close();
  }, [state.run?.id, state.run?.status, refreshDiff, refreshHistory]);

  useEffect(() => {
    if (!state.run?.approval) return;
    const frame = window.requestAnimationFrame(() => revealApproval("auto"));
    return () => window.cancelAnimationFrame(frame);
  }, [state.run?.approval?.id, revealApproval]);

  const startRun = async (form: { task: string; cwd: string; model: string; mode: "confirm" | "yolo"; profile: "default" | "codex"; cost: number; specs: string[] }) => {
    setBusy(true);
    try {
      const run = await api.start({ task: form.task, cwd: form.cwd, model_name: form.model || undefined, mode: form.mode, agent_profile: form.profile, cost_limit: form.cost, config_specs: form.specs });
      dispatch({ type: "select", run, messages: [] });
      setDiff(emptyDiff);
      setShowRail(false);
      void refreshHistory();
    } catch (error) {
      dispatch({ type: "error", error: error instanceof Error ? error.message : "Unable to start run" });
    } finally {
      setBusy(false);
    }
  };

  const selectRun = async (run: RunSummary) => {
    setBusy(true);
    try {
      const trajectory = await api.run(run.id);
      dispatch({ type: "select", run, messages: trajectoryMessages(trajectory) });
      await refreshDiff(run.id);
      setShowRail(false);
    } catch (error) {
      dispatch({ type: "error", error: error instanceof Error ? error.message : "Unable to load run" });
    } finally {
      setBusy(false);
    }
  };

  const decide = async (decision: "approve" | "reject", comment = "", scope: "once" | "turn" | "thread" = "once") => {
    if (!state.run?.approval) return;
    setDecisionBusy(true);
    try {
      await api.decide(state.run.id, state.run.approval.id, decision, comment, scope);
    } catch (error) {
      dispatch({ type: "error", error: error instanceof Error ? error.message : "Decision failed" });
    } finally {
      setDecisionBusy(false);
    }
  };

  const stop = async () => {
    if (!state.run) return;
    try {
      await api.stop(state.run.id);
    } catch (error) {
      dispatch({ type: "error", error: error instanceof Error ? error.message : "Stop failed" });
    }
  };

  const steps = useMemo(() => groupSteps(state.messages), [state.messages]);
  const elapsed = state.run ? (state.run.ended_at ? state.run.ended_at * 1000 : now) / 1000 - state.run.started_at : 0;
  const debugMessages = state.messages.filter(({ message }) => message.role === "system" || message.role === "user");

  return (
    <div className="app-shell">
      <button className="mobile-toggle mobile-rail" onClick={() => setShowRail(!showRail)} aria-label="Toggle run panel">☰</button>
      <button className="mobile-toggle mobile-diff" onClick={() => setShowDiff(!showDiff)} aria-label="Toggle diff panel">Δ</button>
      <aside className={`left-rail ${showRail ? "drawer-open" : ""}`}>
        <div className="brand"><div className="brand-mark">m<span>/</span></div><div><strong>mini</strong><small>SWE WORKBENCH</small></div></div>
        <RunForm defaults={defaults} busy={busy || Boolean(history.find((run) => activeStatuses.includes(run.status)))} onStart={startRun} />
        <HistoryList runs={history} selected={state.run?.id} onSelect={selectRun} />
        <div className="rail-footer"><span>LOCALHOST</span><span className="connection-led" /> NO AUTH</div>
      </aside>

      <main className="workspace">
        {state.run ? (
          <>
            <header className="run-header">
              <div className="run-title"><div className="eyebrow">ACTIVE CONTEXT / {state.run.id.slice(0, 8)}</div><h1>{state.run.task}</h1><div className="run-path">{state.run.cwd}</div></div>
              <div className="header-actions">
                <StatusMark status={state.run.status} />
                {state.run.approval && <button className="approval-jump" onClick={() => revealApproval()}>Review commands</button>}
                {activeStatuses.includes(state.run.status) && <button className="stop-button" onClick={stop} disabled={state.run.status === "stopping"}>Stop</button>}
              </div>
            </header>
            <div className="telemetry-strip">
              <div><span>MODEL</span><strong>{state.run.model_name || "DEFAULT"}</strong></div>
              <div><span>MODE</span><strong>{state.run.mode.toUpperCase()}</strong></div>
              <div><span>CALLS</span><strong>{String(state.run.steps).padStart(2, "0")}</strong></div>
              <div><span>COST</span><strong>${state.run.cost.toFixed(3)}</strong></div>
              <div><span>ELAPSED</span><strong>{formatDuration(elapsed)}</strong></div>
              <div><span>STREAM</span><strong className={state.connected ? "online" : "offline"}>{state.connected ? "LIVE" : activeStatuses.includes(state.run.status) ? "RECONNECTING" : "CLOSED"}</strong></div>
            </div>
            <div className="message-scroll" tabIndex={0} aria-label="Agent message timeline">
            {state.run.initial_dirty && <div className="dirty-warning"><Glyph>△</Glyph><span>Workspace contained changes before this run. Diff is not exclusively attributable to the agent.</span></div>}
            <ErrorBanner error={state.error} onDismiss={() => dispatch({ type: "error", error: "" })} />
            <div className="timeline" aria-live="polite">
              {steps.length === 0 && <div className="waiting-state"><span className="radar" /><div className="eyebrow">AGENT CHANNEL OPEN</div><h2>Waiting for the first model response</h2><p>Events will assemble here as a linear execution trace.</p></div>}
              {steps.map((step) => (
                <section className="step" key={step.index}>
                  <div className="step-index"><span>{String(step.index).padStart(2, "0")}</span><i /></div>
                  <div className="step-body">{step.messages.map((message, index) => <MessageBlock item={message} key={`${step.index}-${index}`} />)}</div>
                </section>
              ))}
              {state.run.approval && <ApprovalPanel approval={state.run.approval} busy={decisionBusy} onApprove={(scope) => decide("approve", "", scope)} onReject={(comment) => decide("reject", comment)} />}
              <details className="debug-drawer"><summary>Debug payloads <span>{debugMessages.length}</span></summary><pre>{JSON.stringify(state.messages.map(({ message }) => message), null, 2)}</pre></details>
            </div>
            </div>
          </>
        ) : (
          <div className="empty-workspace-shell">
            <ErrorBanner error={state.error} onDismiss={() => dispatch({ type: "error", error: "" })} />
            <div className="empty-workspace">
              <div className="empty-orbit"><span>m/</span><i /><i /><i /></div>
              <div className="eyebrow">LOCAL AGENT CONTROL SURFACE</div>
              <h1>Small harness.<br />Clear signal.</h1>
              <p>Launch a task from the left rail. Every model response, shell action, observation, cost increment, and workspace change stays visible.</p>
              <div className="empty-sequence"><span>01 TASK</span><b>→</b><span>02 REASON</span><b>→</b><span>03 EXECUTE</span><b>→</b><span>04 VERIFY</span></div>
            </div>
          </div>
        )}
      </main>

      <aside className={`diff-panel ${showDiff ? "drawer-open" : ""}`}>
        <div className="diff-header"><div><div className="eyebrow">WORKSPACE DELTA</div><h2>Git diff</h2></div><span className="diff-count">{String(diff.files.length).padStart(2, "0")}</span></div>
        <div className="file-list">
          {diff.files.map((file) => <div className="file-row" key={`${file.status}-${file.path}`}><span className={`file-status file-${file.status === "??" ? "new" : file.status[0]?.toLowerCase()}`}>{file.status}</span><span title={file.path}>{file.path}</span></div>)}
        </div>
        <DiffViewer diff={diff} />
        <div className="diff-footer"><span>WORKSPACE RELATIVE TO HEAD</span>{diff.truncated && <strong>TRUNCATED</strong>}</div>
      </aside>
      {(showRail || showDiff) && <button className="drawer-scrim" aria-label="Close panels" onClick={() => { setShowRail(false); setShowDiff(false); }} />}
    </div>
  );
}
