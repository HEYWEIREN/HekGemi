import { useMemo } from "react";

import type { RunStatus, RunSummary } from "./types";
import { IconButton } from "./ui";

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

function summarizeTask(task: string, max = 32): string {
  const one = String(task || "").replace(/\s+/g, " ").trim();
  if (!one) return "Untitled task";
  if (one.length <= max) return one;
  return `${one.slice(0, Math.max(1, max - 1))}…`;
}

export function Sidebar({
  runs,
  archivedRuns,
  selected,
  showRail,
  rawMode,
  connected,
  onHome,
  onNewTask,
  onSelect,
  onArchive,
  onUnarchive,
  onRename,
  onFork,
  onOpenSettings,
  search,
  setSearch,
  archiveTab,
  setArchiveTab,
}: {
  runs: RunSummary[];
  archivedRuns: RunSummary[];
  selected?: string;
  showRail: boolean;
  rawMode: boolean;
  connected: boolean;
  onHome: boolean;
  onNewTask: () => void;
  onSelect: (run: RunSummary) => void;
  onArchive: (run: RunSummary) => void;
  onUnarchive: (run: RunSummary) => void;
  onRename: (run: RunSummary) => void;
  onFork: (run: RunSummary) => void;
  onOpenSettings: () => void;
  search: string;
  setSearch: (value: string) => void;
  archiveTab: "active" | "archived";
  setArchiveTab: (tab: "active" | "archived") => void;
}) {
  const list = archiveTab === "active" ? runs : archivedRuns;
  const filtered = useMemo(() => {
    const q = search.trim().toLowerCase();
    if (!q) return list;
    return list.filter((run) => run.task.toLowerCase().includes(q) || run.id.toLowerCase().includes(q));
  }, [list, search]);

  return (
    <aside className={`left-rail ${showRail ? "drawer-open" : ""}`}>
      <div className="brand">
        <div className="brand-mark">鹤</div>
        <div>
          <strong>HekGemi</strong>
          <small>LOCAL CODEX</small>
        </div>
      </div>
      <button className="new-task-btn" type="button" onClick={onNewTask}>
        新建任务
      </button>
      <div className="sidebar-tools">
        <input
          className="control search-input"
          value={search}
          onChange={(event) => setSearch(event.target.value)}
          placeholder="搜索会话…"
          aria-label="搜索会话"
        />
        <IconButton label="设置" onClick={onOpenSettings}>⚙</IconButton>
      </div>
      <div className="sidebar-tabs">
        <button type="button" className={archiveTab === "active" ? "active" : ""} onClick={() => setArchiveTab("active")}>
          Active
        </button>
        <button type="button" className={archiveTab === "archived" ? "active" : ""} onClick={() => setArchiveTab("archived")}>
          Archived
        </button>
      </div>
      <div className="history-list">
        <div className="rail-heading">
          <span>{archiveTab === "active" ? "会话" : "归档"}</span>
          <span>{String(filtered.length).padStart(2, "0")}</span>
        </div>
        {filtered.length === 0 && <div className="history-empty">尚无任务记录</div>}
        {filtered.map((run) => (
          <div className={`history-row ${selected === run.id ? "selected" : ""}`} key={run.id}>
            <button className="history-item" type="button" onClick={() => onSelect(run)} title={run.task || statusLabel(run.status)}>
              <span className={`history-led status-${run.status}`} />
              <span className="history-main">
                <strong>{summarizeTask(run.task)}</strong>
                <small>{new Date(run.started_at * 1000).toLocaleString()}</small>
              </span>
            </button>
            <div className="history-actions">
              <IconButton label="重命名" onClick={() => onRename(run)}>✎</IconButton>
              <IconButton label="派生" onClick={() => onFork(run)}>⎇</IconButton>
              {archiveTab === "active" ? (
                <IconButton label="归档" onClick={() => onArchive(run)}>▤</IconButton>
              ) : (
                <IconButton label="取消归档" onClick={() => onUnarchive(run)}>↩</IconButton>
              )}
            </div>
          </div>
        ))}
      </div>
      <div className="rail-footer">
        <span>{rawMode ? "RAW" : "LOCALHOST"}</span>
        <span className={`connection-led ${connected || onHome ? "on" : ""}`} />
      </div>
    </aside>
  );
}
