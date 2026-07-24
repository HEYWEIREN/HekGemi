import { useCallback, useEffect, useMemo, useReducer, useRef, useState } from "react";

import { api, fileToBase64, filesToAttachments, type PendingAttachment } from "./api";
import { MessageBlock } from "./cells";
import { matchSlashCommands, parseComposerInput, SLASH_COMMANDS } from "./commands";
import { collapseActivity } from "./explore";
import { RightRail, type RightTab } from "./RightRail";
import { SettingsDrawer } from "./SettingsDrawer";
import { Sidebar } from "./Sidebar";
import { groupSteps, initialState, reducer, trajectoryMessages } from "./state";
import type { ApprovalRequest, DiffResponse, RunEvent, RunStatus, RunSummary } from "./types";
import { Select } from "./ui";

export { DiffViewer } from "./diff";

const activeStatuses: RunStatus[] = ["running", "waiting_approval", "stopping"];
const emptyDiff: DiffResponse = { available: false, patch: "", files: [], dirty: false, truncated: false, source: "git" };

const SUGGESTIONS = [
  { title: "梳理仓库结构", prompt: "浏览当前工作区，用简洁中文总结项目结构和关键入口文件。" },
  { title: "定位并修复", prompt: "找出当前最可疑的问题并给出最小修复方案，必要时直接改代码。" },
  { title: "补测试兜底", prompt: "为最近改动补充聚焦的单元测试，并说明如何运行验证。" },
];

const LAST_CWD_KEY = "hekgemi.lastCwd";

function readLastCwd(): string {
  try {
    return window.localStorage.getItem(LAST_CWD_KEY)?.trim() || "";
  } catch {
    return "";
  }
}

function writeLastCwd(cwd: string) {
  const value = cwd.trim();
  if (!value) return;
  try {
    window.localStorage.setItem(LAST_CWD_KEY, value);
  } catch {
    /* ignore quota / private mode */
  }
}

function statusLabel(status: RunStatus): string {
  return {
    running: "运行中",
    waiting_approval: "待审批",
    stopping: "停止中",
    completed: "已完成",
    failed: "失败",
    cancelled: "已取消",
    interrupted: "已中断",
    limited: "达上限",
    idle: "空闲",
  }[status];
}

function formatDuration(seconds: number): string {
  const minutes = Math.floor(seconds / 60);
  const remainder = Math.max(0, Math.floor(seconds % 60));
  return `${String(minutes).padStart(2, "0")}:${String(remainder).padStart(2, "0")}`;
}

function formatStatusCard(status: Record<string, unknown>): string {
  const model = (status.model || {}) as Record<string, unknown>;
  const sandbox = (status.sandbox || {}) as Record<string, unknown>;
  const git = (status.git || {}) as Record<string, unknown>;
  const calls = (status.calls || {}) as Record<string, unknown>;
  const activity = (status.activity || {}) as Record<string, unknown>;
  return [
    `mode: ${String(status.mode || "")}`,
    `model: ${String(model.name || model.model || "")}`,
    `permission: ${String(status.permissionProfile || "")}`,
    `sandbox: ${String(sandbox.sandboxMode || sandbox.sandboxBackend || "")}`,
    `git branch: ${String(git.branch || "")}`,
    `calls: ${JSON.stringify(calls)}`,
    `activity: ${JSON.stringify(activity)}`,
  ].join("\n");
}

function StatusMark({ status }: { status: RunStatus }) {
  return (
    <span className={`status-mark status-${status}`}>
      <span className="status-dot" />
      {statusLabel(status)}
    </span>
  );
}

export function ErrorBanner({ error, onDismiss }: { error: string; onDismiss: () => void }) {
  if (!error) return null;
  return (
    <div className="error-banner" role="alert">
      <strong>CONTROL ERROR</strong>
      <span>{error}</span>
      <button onClick={onDismiss} aria-label="Dismiss error">×</button>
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
    <section id="approval-panel" className="approval-panel" aria-label="Command approval" aria-live="assertive" tabIndex={-1} role="region">
      <div className="approval-signal"><span>!</span></div>
      <div className="approval-copy">
        <div className="eyebrow">HUMAN CHECKPOINT</div>
        <h2>需要确认执行</h2>
        <div className="approval-commands">
          {approval.commands.map((command, index) => <pre key={`${command}-${index}`}>{command}</pre>)}
        </div>
        <label className="reject-field">
          <span>拒绝说明 <em>可选</em></span>
          <input className="control" value={comment} onChange={(event) => setComment(event.target.value)} placeholder="Tell the agent what to change…" />
        </label>
        <div className="approval-actions">
          <Select
            value={scope}
            ariaLabel="Approval scope"
            options={[
              { value: "once", label: "accept · 仅此次" },
              { value: "turn", label: "accept · 本回合" },
              { value: "thread", label: "acceptForSession · 本会话" },
            ]}
            onChange={(value) => setScope(value as "once" | "turn" | "thread")}
          />
          <button className="button button-approve" disabled={busy} onClick={() => onApprove(scope)}>Accept</button>
          <button className="button button-reject" disabled={busy} onClick={() => onReject(comment)}>Decline</button>
        </div>
      </div>
    </section>
  );
}

function StatusOverlay({ text, onClose }: { text: string; onClose: () => void }) {
  return (
    <div className="status-overlay" role="dialog" aria-label="Status">
      <div className="status-card">
        <div className="status-card-head">
          <strong>Status</strong>
          <button type="button" onClick={onClose} aria-label="Close">×</button>
        </div>
        <pre>{text}</pre>
      </div>
    </div>
  );
}

function Composer({
  task,
  setTask,
  defaults,
  setDefaults,
  busy,
  onSend,
  showMeta,
  cwdLocked = false,
  onAttachFiles,
  attachments,
  onRemoveAttachment,
  onPickCwd,
  onImportToWorkspace,
  hintIndex,
  setHintIndex,
  queueLength,
  dockClassName = "",
}: {
  task: string;
  setTask: (value: string) => void;
  defaults: { cwd: string; model: string; mode: "confirm" | "yolo" };
  setDefaults: (next: { cwd: string; model: string; mode: "confirm" | "yolo" }) => void;
  busy: boolean;
  onSend: () => void;
  showMeta: boolean;
  cwdLocked?: boolean;
  onAttachFiles: (files: File[]) => void;
  attachments: PendingAttachment[];
  onRemoveAttachment: (id: string) => void;
  onPickCwd: () => void;
  onImportToWorkspace: () => void;
  hintIndex: number;
  setHintIndex: (value: number | ((current: number) => number)) => void;
  queueLength: number;
  dockClassName?: string;
}) {
  const hints = matchSlashCommands(task);
  const attachRef = useRef<HTMLInputElement>(null);
  return (
    <div className={`composer-dock ${dockClassName}`.trim()}>
      <div className="ruyi-ornament" aria-hidden="true" />
      {queueLength > 0 && (
        <div className="queue-banner">已排队 {queueLength} 条，当前回合结束后发送</div>
      )}
      {attachments.length > 0 && (
        <div className="attachment-chips">
          {attachments.map((item) => (
            <span className="attachment-chip" key={item.id}>
              {item.kind === "image" ? "🖼" : "📄"} {item.name}
              <button type="button" aria-label={`移除 ${item.name}`} onClick={() => onRemoveAttachment(item.id)}>×</button>
            </span>
          ))}
        </div>
      )}
      {hints.length > 0 && (
        <div className="command-hint" role="listbox" aria-label="Slash commands">
          {hints.map((hint, index) => (
            <button
              key={hint.name}
              type="button"
              role="option"
              aria-selected={index === hintIndex}
              className={index === hintIndex ? "active" : ""}
              onMouseEnter={() => setHintIndex(index)}
              onClick={() => setTask(`${hint.name} `)}
            >
              <strong>{hint.name}</strong>
              <span>{hint.description}</span>
            </button>
          ))}
        </div>
      )}
      <form
        className="composer"
        onSubmit={(event) => {
          event.preventDefault();
          onSend();
        }}
      >
        <textarea
          className="control"
          required={!task.startsWith("/") && !task.startsWith("!") && attachments.length === 0}
          value={task}
          onChange={(event) => {
            setTask(event.target.value);
            setHintIndex(0);
          }}
          placeholder="下达任务，/ 命令，或 !shell… 也可点选附件"
          rows={3}
          onPaste={(event) => {
            const files = [...event.clipboardData.items]
              .map((entry) => (entry.kind === "file" ? entry.getAsFile() : null))
              .filter((file): file is File => Boolean(file));
            if (!files.length) return;
            event.preventDefault();
            onAttachFiles(files);
          }}
          onKeyDown={(event) => {
            if (hints.length && (event.key === "ArrowDown" || event.key === "ArrowUp")) {
              event.preventDefault();
              setHintIndex((current) => {
                if (event.key === "ArrowDown") return (current + 1) % hints.length;
                return (current - 1 + hints.length) % hints.length;
              });
              return;
            }
            if (hints.length && event.key === "Tab") {
              event.preventDefault();
              const hint = hints[Math.max(0, Math.min(hintIndex, hints.length - 1))];
              if (hint) setTask(`${hint.name} `);
              return;
            }
            if (event.key === "Enter" && !event.shiftKey) {
              event.preventDefault();
              if (hints.length && hintIndex >= 0 && task.trim().split(/\s+/).length === 1) {
                const hint = hints[hintIndex];
                if (hint) {
                  setTask(`${hint.name} `);
                  return;
                }
              }
              onSend();
            }
          }}
        />
        <div className="composer-actions">
          <input
            ref={attachRef}
            type="file"
            multiple
            hidden
            onChange={(event) => {
              const files = [...(event.target.files || [])];
              event.target.value = "";
              if (files.length) onAttachFiles(files);
            }}
          />
          <button type="button" className="control-btn" disabled={busy} onClick={() => attachRef.current?.click()} title="选择文件作为附件">
            附件
          </button>
          <button type="button" className="control-btn" disabled={busy} onClick={onImportToWorkspace} title="系统对话框选择文件并导入工作区">
            导入
          </button>
          <button className="composer-send" disabled={busy || (!task.trim() && !attachments.length)} type="submit">
            {busy ? "…" : "发送"}
          </button>
        </div>
        {showMeta && (
          <div className="composer-meta">
            <span>CWD</span>
            <input
              className="control"
              value={defaults.cwd}
              readOnly={cwdLocked}
              title={cwdLocked ? "已绑定当前会话工作区" : "工作目录"}
              onChange={(event) => {
                if (cwdLocked) return;
                setDefaults({ ...defaults, cwd: event.target.value });
              }}
            />
            <button
              type="button"
              className="control-btn"
              disabled={cwdLocked}
              onClick={onPickCwd}
              title={cwdLocked ? "当前会话工作区已锁定" : "浏览选择工作目录"}
            >
              浏览…
            </button>
            <span>MODEL</span>
            <input className="control" value={defaults.model} onChange={(event) => setDefaults({ ...defaults, model: event.target.value })} placeholder="默认模型" />
            <span>MODE</span>
            <Select
              value={defaults.mode}
              ariaLabel="Mode"
              options={[
                { value: "confirm", label: "确认" },
                { value: "yolo", label: "Yolo" },
              ]}
              onChange={(value) => setDefaults({ ...defaults, mode: value as "confirm" | "yolo" })}
            />
          </div>
        )}
      </form>
    </div>
  );
}

export default function App() {
  const [state, dispatch] = useReducer(reducer, initialState);
  const [history, setHistory] = useState<RunSummary[]>([]);
  const [archivedHistory, setArchivedHistory] = useState<RunSummary[]>([]);
  const [diff, setDiff] = useState<DiffResponse>(emptyDiff);
  const [defaults, setDefaults] = useState<{ cwd: string; model: string; mode: "confirm" | "yolo" }>({
    cwd: "",
    model: "",
    mode: "confirm",
  });
  const [task, setTask] = useState("");
  const [busy, setBusy] = useState(false);
  const [decisionBusy, setDecisionBusy] = useState(false);
  const [now, setNow] = useState(Date.now());
  const [showRail, setShowRail] = useState(false);
  const [showDiff, setShowDiff] = useState(false);
  const [rawMode, setRawMode] = useState(false);
  const [statusText, setStatusText] = useState("");
  const [attachments, setAttachments] = useState<PendingAttachment[]>([]);
  const [hintIndex, setHintIndex] = useState(0);
  const [queue, setQueue] = useState<string[]>([]);
  const [rightTab, setRightTab] = useState<RightTab>("changes");
  const [openPath, setOpenPath] = useState<string | undefined>();
  const [findings, setFindings] = useState<{ id: string; title: string; body: string; file: string; priority?: number }[]>([]);
  const [terminals, setTerminals] = useState<{ id: string; command?: string; running?: boolean; returncode?: number | null; output?: string }[]>([]);
  const [settingsOpen, setSettingsOpen] = useState(false);
  const [search, setSearch] = useState("");
  const [archiveTab, setArchiveTab] = useState<"active" | "archived">("active");
  const [treeNonce, setTreeNonce] = useState(0);
  const scrollRef = useRef<HTMLDivElement>(null);

  const refreshHistory = useCallback(async () => {
    try {
      const [active, archived] = await Promise.all([api.runs(false, search), api.runs(true, search)]);
      setHistory(active);
      setArchivedHistory(archived);
    } catch (error) {
      dispatch({ type: "error", error: error instanceof Error ? error.message : "Unable to load threads" });
    }
  }, [search]);

  const refreshDiff = useCallback((id: string) => api.diff(id).then(setDiff).catch(() => setDiff(emptyDiff)), []);
  const bumpWorkspace = useCallback((id?: string) => {
    setTreeNonce((value) => value + 1);
    if (id) void refreshDiff(id);
  }, [refreshDiff]);
  const refreshTerminals = useCallback(() => {
    api
      .commandList()
      .then((result) => setTerminals((result.data || []) as typeof terminals))
      .catch(() => setTerminals([]));
  }, []);

  const revealApproval = useCallback((behavior: ScrollBehavior = "smooth") => {
    const panel = document.getElementById("approval-panel");
    panel?.scrollIntoView?.({ behavior, block: "center" });
    panel?.focus({ preventScroll: true });
  }, []);

  useEffect(() => {
    let cancelled = false;
    api.config()
      .then((config) => {
        if (cancelled) return;
        const remembered = readLastCwd();
        setDefaults({
          cwd: remembered || config.cwd,
          model: config.model_name,
          mode: config.mode,
        });
      })
      .catch((error: Error) => dispatch({ type: "error", error: error.message }));
    void (async () => {
      try {
        const runs = await api.runs(false);
        if (cancelled) return;
        setHistory(runs);
        const archived = await api.runs(true);
        if (cancelled) return;
        setArchivedHistory(archived);
        const activeRun = runs.find((run) => activeStatuses.includes(run.status));
        if (!activeRun) return;
        dispatch({ type: "select", run: activeRun, messages: trajectoryMessages(await api.run(activeRun.id)) });
        await refreshDiff(activeRun.id);
      } catch (error) {
        if (!cancelled) dispatch({ type: "error", error: error instanceof Error ? error.message : "Unable to load" });
      }
    })();
    return () => {
      cancelled = true;
    };
  }, [refreshDiff]);

  useEffect(() => {
    const cwd = state.run?.cwd?.trim();
    if (!cwd) return;
    setDefaults((current) => (current.cwd === cwd ? current : { ...current, cwd }));
    writeLastCwd(cwd);
  }, [state.run?.cwd]);

  useEffect(() => {
    const cwd = defaults.cwd.trim();
    if (cwd && !state.run) writeLastCwd(cwd);
  }, [defaults.cwd, state.run]);

  useEffect(() => {
    const timer = window.setInterval(() => setNow(Date.now()), 1000);
    return () => window.clearInterval(timer);
  }, []);

  useEffect(() => {
    void refreshHistory();
  }, [archiveTab, search, refreshHistory]);

  const runIsActive = Boolean(state.run && activeStatuses.includes(state.run.status));

  useEffect(() => {
    const run = state.run;
    if (!run || !runIsActive) return;
    const source = new EventSource(`/api/runs/${run.id}/events`);
    const handle = (event: MessageEvent<string>) => {
      if (!event.data || event.data === "undefined") return;
      let runEvent: RunEvent;
      try {
        runEvent = JSON.parse(event.data) as RunEvent;
      } catch {
        return;
      }
      if (!runEvent || typeof runEvent !== "object" || !runEvent.type) return;
      dispatch({ type: "event", event: runEvent });
      if (runEvent.type === "item/completed") {
        const item = (runEvent.data as { item?: { type?: string; title?: string; body?: string; file?: string; id?: string; priority?: number } }).item;
        if (item?.type === "reviewFinding" || item?.type === "review_finding") {
          setFindings((current) => [
            ...current,
            {
              id: item.id || `finding-${current.length}`,
              title: item.title || "Finding",
              body: item.body || "",
              file: item.file || "",
              priority: item.priority,
            },
          ]);
        }
        if (item?.type === "fileChange" || item?.type === "file_change") {
          bumpWorkspace(run.id);
          setRightTab("changes");
          setShowDiff(true);
        }
      }
      const toolEvent =
        runEvent.type === "item/tool_completed" ||
        runEvent.type === "item/tool_started" ||
        runEvent.type === "item/completed";
      if (toolEvent) {
        const data = runEvent.data as {
          item?: { type?: string; name?: string; tool?: string; sideEffecting?: boolean };
          tool?: string;
          name?: string;
          sideEffecting?: boolean;
        };
        const toolName = String(data.item?.name || data.item?.tool || data.tool || data.name || "").toLowerCase();
        const itemType = String(data.item?.type || "").toLowerCase();
        const sideEffecting = Boolean(data.sideEffecting ?? data.item?.sideEffecting);
        if (
          sideEffecting ||
          itemType.includes("file") ||
          toolName.includes("apply_patch") ||
          toolName.includes("write") ||
          toolName === "shell" ||
          toolName === "bash" ||
          toolName === "exec_command"
        ) {
          bumpWorkspace(run.id);
          if (toolName.includes("apply_patch") || itemType.includes("file")) {
            setRightTab("changes");
            setShowDiff(true);
          }
        }
      }
      if (
        [
          "message",
          "done",
          "item/created",
          "item/completed",
          "item/tool_completed",
          "item/tool_started",
          "turn/completed",
          "approval/required",
        ].includes(runEvent.type)
      ) {
        void refreshDiff(run.id);
      }
      if (["done", "turn/completed", "turn/failed", "turn/interrupted"].includes(runEvent.type)) {
        bumpWorkspace(run.id);
        void refreshHistory();
        void refreshTerminals();
      }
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
  }, [state.run?.id, runIsActive, refreshDiff, refreshHistory, refreshTerminals, bumpWorkspace]);

  // Safety net: poll workspace while a turn is active (covers missed SSE side effects / non-git).
  useEffect(() => {
    const run = state.run;
    if (!run || !runIsActive) return;
    const tick = () => bumpWorkspace(run.id);
    tick();
    const timer = window.setInterval(tick, 2500);
    return () => window.clearInterval(timer);
  }, [state.run?.id, runIsActive, bumpWorkspace]);

  // When the timeline gains file-change / shell rows, refresh even if EventSource already closed.
  useEffect(() => {
    const run = state.run;
    if (!run) return;
    const last = state.messages[state.messages.length - 1]?.message;
    if (!last) return;
    const role = String(last.role || last.type || "");
    const name = String(last.name || last.tool || "").toLowerCase();
    if (
      role === "fileChange" ||
      role === "file_change" ||
      name === "shell" ||
      name === "bash" ||
      name.includes("apply_patch") ||
      name.includes("write_file")
    ) {
      bumpWorkspace(run.id);
    }
  }, [state.messages.length, state.run?.id, bumpWorkspace]);

  useEffect(() => {
    if (!state.run?.approval) return;
    const frame = window.requestAnimationFrame(() => revealApproval("auto"));
    return () => window.cancelAnimationFrame(frame);
  }, [state.run?.approval?.id, revealApproval]);

  useEffect(() => {
    scrollRef.current?.scrollTo({ top: scrollRef.current.scrollHeight });
  }, [state.messages.length, state.run?.status]);

  useEffect(() => {
    if (!state.run || runIsActive || !queue.length || busy) return;
    const next = queue[0];
    setQueue((items) => items.slice(1));
    setTask(next);
    void (async () => {
      setBusy(true);
      try {
        const run = await api.continueTurn(state.run!.id, next, attachments);
        dispatch({ type: "select", run: { ...run, status: "running" }, messages: state.messages });
        setAttachments([]);
        void refreshHistory();
      } catch (error) {
        dispatch({ type: "error", error: error instanceof Error ? error.message : "Queue flush failed" });
      } finally {
        setBusy(false);
      }
    })();
  }, [state.run, runIsActive, queue, busy, attachments, state.messages, refreshHistory]);

  const startRun = async (prompt = task) => {
    const text = prompt.trim();
    if ((!text && !attachments.length) || busy) return;
    setBusy(true);
    try {
      const run = await api.start({
        task: text || "请查看附件并说明要点",
        cwd: defaults.cwd,
        model_name: defaults.model || undefined,
        mode: defaults.mode,
        agent_profile: "codex",
        config_specs: [],
        attachments,
      });
      const detail = await api.run(run.id);
      dispatch({
        type: "select",
        run: { ...run, status: "running", task: text },
        messages: trajectoryMessages(detail),
      });
      setDiff(emptyDiff);
      setFindings([]);
      setTask("");
      setAttachments([]);
      setShowRail(false);
      setRightTab("files");
      void refreshHistory();
      void refreshDiff(run.id);
    } catch (error) {
      dispatch({ type: "error", error: error instanceof Error ? error.message : "Unable to start run" });
    } finally {
      setBusy(false);
    }
  };

  const continueTurn = async () => {
    if (!state.run || (!task.trim() && !attachments.length) || busy) return;
    if (activeStatuses.includes(state.run.status)) {
      const turnId = await api.activeTurnId(state.run.id);
      if (turnId) {
        setBusy(true);
        try {
          await api.steer(state.run.id, task.trim(), turnId, attachments);
          setTask("");
          setAttachments([]);
        } catch {
          setQueue((items) => [...items, task.trim()]);
          setTask("");
        } finally {
          setBusy(false);
        }
        return;
      }
      setQueue((items) => [...items, task.trim()]);
      setTask("");
      return;
    }
    setBusy(true);
    try {
      const run = await api.continueTurn(state.run.id, task.trim(), attachments);
      dispatch({ type: "select", run, messages: state.messages });
      setTask("");
      setAttachments([]);
      void refreshHistory();
    } catch (error) {
      dispatch({ type: "error", error: error instanceof Error ? error.message : "Unable to continue" });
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
      setFindings([]);
      setShowRail(false);
      setRightTab("changes");
      void refreshTerminals();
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

  const importToWorkspace = useCallback(() => {
    const cwd = state.run?.cwd || defaults.cwd;
    if (!cwd.trim()) {
      dispatch({ type: "error", error: "请先设置 CWD 再导入文件" });
      return;
    }
    void (async () => {
      try {
        const result = await api.importFromDialog({
          threadId: state.run?.id,
          cwd,
          initial: cwd,
        });
        if (result.cancelled) return;
        const names = (result.written || []).map((item) => String((item as { path?: string }).path || "")).filter(Boolean);
        setStatusText(names.length ? `已导入:\n${names.join("\n")}` : "未导入文件");
        if (names[0]) setOpenPath(names[0]);
        setTreeNonce((value) => value + 1);
        setRightTab("files");
        setShowDiff(true);
      } catch (nativeError) {
        const input = document.createElement("input");
        input.type = "file";
        input.multiple = true;
        input.onchange = () => {
          void (async () => {
            try {
              const files = [...(input.files || [])];
              if (!files.length) return;
              const payload = await Promise.all(
                files.map(async (file) => ({
                  name: file.name,
                  contentBase64: await fileToBase64(file),
                })),
              );
              const imported = await api.importFiles({
                threadId: state.run?.id,
                cwd,
                files: payload,
              });
              const names = (imported.written || []).map((item) => String((item as { path?: string }).path || ""));
              setStatusText(`已导入:\n${names.join("\n")}`);
              if (names[0]) setOpenPath(names[0]);
              setTreeNonce((value) => value + 1);
              setRightTab("files");
              setShowDiff(true);
            } catch (error) {
              dispatch({
                type: "error",
                error: error instanceof Error ? error.message : String(nativeError),
              });
            }
          })();
        };
        input.click();
      }
    })();
  }, [state.run?.cwd, state.run?.id, defaults.cwd]);

  const copyLastAssistant = () => {
    const last = [...state.messages].reverse().find(({ message }) => {
      const role = message.role || message.type;
      return role === "assistant" || role === "assistant_message" || role === "agentMessage";
    });
    const text = last?.content || "";
    if (!text) throw new Error("没有可复制的助手回复");
    void navigator.clipboard.writeText(text);
    setStatusText("已复制最近助手回复");
  };

  const handleComposer = async () => {
    const parsed = parseComposerInput(task);
    if (parsed.kind === "slash") {
      setBusy(true);
      try {
        if (parsed.command === "/help") {
          setStatusText(SLASH_COMMANDS.map((item) => `${item.name}  ${item.description}`).join("\n"));
          setTask("");
          return;
        }
        if (parsed.command === "/raw") {
          setRawMode((value) => !value);
          setTask("");
          setStatusText(rawMode ? "raw mode off" : "raw mode on");
          return;
        }
        if (parsed.command === "/new") {
          dispatch({ type: "clear" });
          setDiff(emptyDiff);
          setFindings([]);
          setTask("");
          return;
        }
        if (parsed.command === "/copy") {
          copyLastAssistant();
          setTask("");
          return;
        }
        if (parsed.command === "/diff") {
          if (!state.run) throw new Error("需要先打开一个会话");
          await refreshDiff(state.run.id);
          setRightTab("changes");
          setShowDiff(true);
          setTask("");
          return;
        }
        if (parsed.command === "/interrupt") {
          await stop();
          setTask("");
          return;
        }
        if (!state.run) throw new Error("需要先打开一个会话");
        if (parsed.command === "/status") {
          const status = await api.status(state.run.id);
          setStatusText(formatStatusCard(status as Record<string, unknown>));
          setTask("");
          return;
        }
        if (parsed.command === "/compact") {
          await api.compact(state.run.id);
          setTask("");
          return;
        }
        if (parsed.command === "/rename") {
          if (!parsed.argument) throw new Error("用法: /rename NAME");
          await api.rename(state.run.id, parsed.argument);
          void refreshHistory();
          setTask("");
          return;
        }
        if (parsed.command === "/archive") {
          await api.archive(state.run.id);
          dispatch({ type: "clear" });
          void refreshHistory();
          setTask("");
          return;
        }
        if (parsed.command === "/fork") {
          const forked = await api.fork(state.run.id);
          const detail = await api.run(forked.thread.id);
          dispatch({
            type: "select",
            run: { ...state.run, id: forked.thread.id, status: "idle" },
            messages: trajectoryMessages(detail),
          });
          void refreshHistory();
          setTask("");
          return;
        }
        if (parsed.command === "/plan" || parsed.command === "/work") {
          await api.clientCommand(state.run.id, parsed.command, parsed.argument);
          setStatusText(`${parsed.command} accepted`);
          setTask("");
          return;
        }
        if (parsed.command === "/model") {
          if (!parsed.argument) throw new Error("用法: /model NAME");
          await api.setModel(state.run.id, parsed.argument);
          dispatch({
            type: "select",
            run: { ...state.run, model_name: parsed.argument },
            messages: state.messages,
          });
          setTask("");
          return;
        }
        if (parsed.command === "/permissions") {
          const profile = parsed.argument as "read-only" | "workspace-write" | "danger-full-access";
          if (!["read-only", "workspace-write", "danger-full-access"].includes(profile)) {
            throw new Error("用法: /permissions read-only|workspace-write|danger-full-access");
          }
          await api.setPermissions(state.run.id, profile, profile === "danger-full-access");
          dispatch({
            type: "select",
            run: { ...state.run, mode: profile === "danger-full-access" ? "yolo" : "confirm" },
            messages: state.messages,
          });
          setTask("");
          return;
        }
        if (parsed.command === "/review") {
          await api.review(state.run.id);
          setRightTab("review");
          setShowDiff(true);
          setStatusText("Review started");
          setTask("");
          return;
        }
        if (parsed.command === "/ps") {
          await refreshTerminals();
          setRightTab("terminals");
          setShowDiff(true);
          setTask("");
          return;
        }
        throw new Error(`未知命令 ${parsed.command}`);
      } catch (error) {
        dispatch({ type: "error", error: error instanceof Error ? error.message : "Command failed" });
      } finally {
        setBusy(false);
      }
      return;
    }
    if (parsed.kind === "shell") {
      if (!state.run) {
        dispatch({ type: "error", error: "先打开会话再使用 !shell" });
        return;
      }
      if (!parsed.command) {
        dispatch({ type: "error", error: "用法: !command" });
        return;
      }
      setBusy(true);
      try {
        const result = await api.exec(state.run.id, parsed.command, state.run.cwd);
        const session = result.session;
        dispatch({
          type: "event",
          event: {
            seq: state.lastSequence + 1,
            type: "item/completed",
            timestamp: Date.now() / 1000,
            data: {
              item: {
                id: `local-shell:${session.id}`,
                type: "user_shell",
                role: "user_shell",
                name: "shell",
                command: parsed.command,
                status: session.running ? "running" : "completed",
                exitCode: session.returncode ?? undefined,
                output: session.output,
                content: parsed.command,
              },
            },
          },
        });
        setTask("");
        void refreshDiff(state.run.id);
        setTreeNonce((value) => value + 1);
        void refreshTerminals();
      } catch (error) {
        dispatch({ type: "error", error: error instanceof Error ? error.message : "Shell failed" });
      } finally {
        setBusy(false);
      }
      return;
    }
    if (state.run) await continueTurn();
    else await startRun();
  };

  const displayMessages = useMemo(
    () => collapseActivity(state.messages, rawMode),
    [state.messages, rawMode],
  );
  const steps = useMemo(() => groupSteps(displayMessages), [displayMessages]);
  const elapsed = state.run ? (state.run.ended_at ? state.run.ended_at * 1000 : now) / 1000 - state.run.started_at : 0;
  const onHome = !state.run;

  return (
    <div className={`app-shell ${onHome ? "home-mode" : "task-mode"}`}>
      <button className="mobile-toggle mobile-rail" onClick={() => setShowRail(!showRail)} aria-label="Toggle run panel">☰</button>
      <button className="mobile-toggle mobile-diff" onClick={() => { setShowDiff(!showDiff); }} aria-label="Toggle workspace panel">Δ</button>

      <Sidebar
        runs={history}
        archivedRuns={archivedHistory}
        selected={state.run?.id}
        showRail={showRail}
        rawMode={rawMode}
        connected={state.connected}
        onHome={onHome}
        search={search}
        setSearch={setSearch}
        archiveTab={archiveTab}
        setArchiveTab={setArchiveTab}
        onOpenSettings={() => setSettingsOpen(true)}
        onNewTask={() => {
          dispatch({ type: "clear" });
          setDiff(emptyDiff);
          setFindings([]);
          setShowRail(false);
        }}
        onSelect={selectRun}
        onArchive={async (run) => {
          try {
            await api.archive(run.id);
            if (state.run?.id === run.id) dispatch({ type: "clear" });
            void refreshHistory();
          } catch (error) {
            dispatch({ type: "error", error: error instanceof Error ? error.message : "Archive failed" });
          }
        }}
        onUnarchive={async (run) => {
          try {
            await api.unarchive(run.id);
            void refreshHistory();
          } catch (error) {
            dispatch({ type: "error", error: error instanceof Error ? error.message : "Unarchive failed" });
          }
        }}
        onRename={async (run) => {
          const name = window.prompt("新会话名", run.task.slice(0, 40));
          if (!name?.trim()) return;
          try {
            await api.rename(run.id, name.trim());
            void refreshHistory();
          } catch (error) {
            dispatch({ type: "error", error: error instanceof Error ? error.message : "Rename failed" });
          }
        }}
        onFork={async (run) => {
          try {
            const forked = await api.fork(run.id);
            const detail = await api.run(forked.thread.id);
            dispatch({
              type: "select",
              run: { ...run, id: forked.thread.id, status: "idle" },
              messages: trajectoryMessages(detail),
            });
            void refreshHistory();
          } catch (error) {
            dispatch({ type: "error", error: error instanceof Error ? error.message : "Fork failed" });
          }
        }}
      />

      <main className="workspace">
        {state.run ? (
          <div className="task-layout">
            <div className="task-main">
              <header className="run-header">
                <div className="run-title">
                  <div className="eyebrow">THREAD / {state.run.id.slice(0, 8)}</div>
                  <h1>{String(state.run.task || "")}</h1>
                  <div className="run-path">{state.run.cwd}</div>
                </div>
                <div className="header-actions">
                  <StatusMark status={state.run.status} />
                  {state.run.approval && <button className="approval-jump" onClick={() => revealApproval()}>审批</button>}
                  {activeStatuses.includes(state.run.status) && (
                    <button className="stop-button" onClick={stop} disabled={state.run.status === "stopping"}>停止</button>
                  )}
                </div>
              </header>
              <div className="telemetry-strip compact">
                <div><span>MODEL</span><strong>{state.run.model_name || "DEFAULT"}</strong></div>
                <div><span>MODE</span><strong>{state.run.mode.toUpperCase()}</strong></div>
                <div><span>ELAPSED</span><strong>{formatDuration(elapsed)}</strong></div>
                <div>
                  <span>STREAM</span>
                  <strong className={state.connected ? "online" : "offline"}>
                    {state.connected ? "LIVE" : activeStatuses.includes(state.run.status) ? "…" : "CLOSED"}
                  </strong>
                </div>
              </div>
              <div className="message-scroll" ref={scrollRef} tabIndex={0} aria-label="Agent message timeline">
                {state.run.initial_dirty && (
                  <div className="error-banner" role="status">
                    <strong>NOTE</strong>
                    <span>工作区在任务开始前已有改动，diff 不完全归属本回合。</span>
                    <span />
                  </div>
                )}
                <ErrorBanner error={state.error} onDismiss={() => dispatch({ type: "error", error: "" })} />
                {attachments.length > 0 && (
                  <div className="pending-images">已附 {attachments.length} 个文件（下条消息一并发送）</div>
                )}
                <div className="timeline" aria-live="polite">
                  {steps.length === 0 && (
                    <div className="waiting-state">
                      <span className="radar" />
                      <div className="eyebrow">信道已开</div>
                      <h2>静候首响</h2>
                      <p>
                        {activeStatuses.includes(state.run.status)
                          ? state.connected
                            ? "模型调用进行中，请稍候…"
                            : "正在连接事件流…"
                          : "模型回复与工具轨迹会在此展开。"}
                      </p>
                    </div>
                  )}
                  {steps.map((step) => (
                    <section className="step" key={step.index}>
                      <div className="step-index"><span>{String(step.index).padStart(2, "0")}</span><i /></div>
                      <div className="step-body">
                        {step.messages.map((message, index) => {
                          const role = message.message.role || message.message.type;
                          const isUser = role === "user" || role === "user_message" || role === "userMessage";
                          return (
                            <div className="message-wrap" key={`${step.index}-${message.message.id || index}`}>
                              <MessageBlock
                                item={message}
                                onOpenPath={(path) => {
                                  setOpenPath(path);
                                  setRightTab("files");
                                  setShowDiff(true);
                                  setTreeNonce((value) => value + 1);
                                }}
                              />
                              {isUser && (
                                <button
                                  type="button"
                                  className="backtrack-btn"
                                  title="从此消息分叉"
                                  onClick={() => {
                                    void (async () => {
                                      try {
                                        const forked = await api.fork(state.run!.id);
                                        const detail = await api.run(forked.thread.id);
                                        dispatch({
                                          type: "select",
                                          run: { ...state.run!, id: forked.thread.id, status: "idle" },
                                          messages: trajectoryMessages(detail),
                                        });
                                        void refreshHistory();
                                      } catch (error) {
                                        dispatch({
                                          type: "error",
                                          error: error instanceof Error ? error.message : "Fork failed",
                                        });
                                      }
                                    })();
                                  }}
                                >
                                  分叉
                                </button>
                              )}
                            </div>
                          );
                        })}
                      </div>
                    </section>
                  ))}
                  {state.run.approval && (
                    <ApprovalPanel
                      approval={state.run.approval}
                      busy={decisionBusy}
                      onApprove={(scope) => decide("approve", "", scope)}
                      onReject={(comment) => decide("reject", comment)}
                    />
                  )}
                  {rawMode && (
                    <details className="debug-drawer" open>
                      <summary>调试载荷 <span>{state.messages.length}</span></summary>
                      <pre>{JSON.stringify(state.messages.map(({ message }) => message), null, 2)}</pre>
                    </details>
                  )}
                </div>
              </div>
              <Composer
                dockClassName="composer-dock-inline"
                task={task}
                setTask={setTask}
                defaults={defaults}
                setDefaults={setDefaults}
                busy={busy}
                onSend={() => void handleComposer()}
                showMeta
                cwdLocked
                hintIndex={hintIndex}
                setHintIndex={setHintIndex}
                queueLength={queue.length}
                attachments={attachments}
                onRemoveAttachment={(id) => setAttachments((items) => items.filter((item) => item.id !== id))}
                onAttachFiles={(files) => {
                  void filesToAttachments(files)
                    .then((next) => {
                      setAttachments((items) => [...items, ...next]);
                      setTask((value) => (value.trim() ? value : "请查看附件并说明要点"));
                    })
                    .catch((error: Error) => dispatch({ type: "error", error: error.message }));
                }}
                onPickCwd={() => {
                  void api
                    .pickDirectory(defaults.cwd)
                    .then((result) => {
                      if (result.path) {
                        setDefaults({ ...defaults, cwd: result.path });
                        writeLastCwd(result.path);
                      }
                    })
                    .catch((error: Error) => dispatch({ type: "error", error: error.message }));
                }}
                onImportToWorkspace={importToWorkspace}
              />
            </div>
            <div className={`right-rail-shell ${showDiff ? "drawer-open" : ""}`}>
              <RightRail
                tab={rightTab}
                setTab={setRightTab}
                threadId={state.run.id}
                cwd={state.run.cwd || defaults.cwd}
                diff={diff}
                openPath={openPath}
                onOpenPath={setOpenPath}
                findings={findings}
                onRefreshDiff={() => void refreshDiff(state.run!.id)}
                onGitAction={async (action, paths = [], confirmed = false) => {
                  await api.gitAction(state.run!.id, action, paths, confirmed);
                  setTreeNonce((value) => value + 1);
                }}
                terminals={terminals}
                onTerminate={(id) => {
                  void api.commandTerminate(id).then(() => refreshTerminals());
                }}
                onRefreshTerminals={refreshTerminals}
                onImportFiles={importToWorkspace}
                refreshToken={treeNonce}
                onWorkspaceMutated={() => setTreeNonce((value) => value + 1)}
              />
            </div>
          </div>
        ) : (
          <div className="home-stage">
            <ErrorBanner error={state.error} onDismiss={() => dispatch({ type: "error", error: "" })} />
            <div className="home-kicker">HEKGEMI · LOCAL AGENT</div>
            <h1 className="home-title">鹤归迷</h1>
            <p className="home-sub">本地 Codex 对齐工作台。墨金一脉，任务自侧栏启，轨迹与审批同屏可见。</p>
            <p className="home-greet">今日想先做哪一件？</p>
            <div className="suggest-row">
              {SUGGESTIONS.map((item) => (
                <button key={item.title} className="suggest-card" type="button" onClick={() => setTask(item.prompt)}>
                  <strong>{item.title}</strong>
                  <span>{item.prompt}</span>
                </button>
              ))}
            </div>
            <Composer
              task={task}
              setTask={setTask}
              defaults={defaults}
              setDefaults={setDefaults}
              busy={busy}
              onSend={() => void handleComposer()}
              showMeta
              hintIndex={hintIndex}
              setHintIndex={setHintIndex}
              queueLength={queue.length}
              attachments={attachments}
              onRemoveAttachment={(id) => setAttachments((items) => items.filter((item) => item.id !== id))}
              onAttachFiles={(files) => {
                void filesToAttachments(files)
                  .then((next) => {
                    setAttachments((items) => [...items, ...next]);
                    setTask((value) => (value.trim() ? value : "请查看附件并说明要点"));
                  })
                  .catch((error: Error) => dispatch({ type: "error", error: error.message }));
              }}
              onPickCwd={() => {
                void api
                  .pickDirectory(defaults.cwd)
                  .then((result) => {
                    if (result.path) {
                      setDefaults({ ...defaults, cwd: result.path });
                      writeLastCwd(result.path);
                    }
                  })
                  .catch((error: Error) => dispatch({ type: "error", error: error.message }));
              }}
              onImportToWorkspace={importToWorkspace}
            />
          </div>
        )}
      </main>

      {statusText && <StatusOverlay text={statusText} onClose={() => setStatusText("")} />}
      <SettingsDrawer
        open={settingsOpen}
        onClose={() => setSettingsOpen(false)}
        defaults={defaults}
        setDefaults={setDefaults}
      />

      {(showRail || showDiff) && (
        <button
          className="drawer-scrim"
          aria-label="Close drawer"
          onClick={() => {
            setShowRail(false);
            setShowDiff(false);
          }}
        />
      )}
    </div>
  );
}
