import { useEffect, useMemo, useState } from "react";

import { api, type WorkspaceEntry, type WorkspaceRead } from "./api";
import { DiffViewer } from "./diff";
import type { DiffResponse } from "./types";
import { IconButton } from "./ui";

export type RightTab = "files" | "changes" | "review" | "terminals";

type TerminalRow = {
  id: string;
  command?: string;
  running?: boolean;
  returncode?: number | null;
  output?: string;
};

type ReviewFinding = {
  id: string;
  title: string;
  body: string;
  file: string;
  priority?: number;
};

function FileTreeNode({
  entry,
  depth,
  threadId,
  cwd,
  selected,
  onOpen,
  refreshToken,
  dirtyPaths,
}: {
  entry: WorkspaceEntry;
  depth: number;
  threadId?: string;
  cwd: string;
  selected?: string;
  onOpen: (path: string) => void;
  refreshToken: number;
  dirtyPaths: Set<string>;
}) {
  const [open, setOpen] = useState(depth < 1);
  const [children, setChildren] = useState<WorkspaceEntry[] | null>(null);
  const [loading, setLoading] = useState(false);
  const dirty =
    dirtyPaths.has(entry.path) ||
    [...dirtyPaths].some((path) => path === entry.path || path.startsWith(`${entry.path}/`));

  useEffect(() => {
    setChildren(null);
  }, [refreshToken, entry.path]);

  useEffect(() => {
    if (entry.type !== "dir" || !open) return;
    let cancelled = false;
    setLoading(true);
    api
      .workspaceList({ threadId, cwd, path: entry.path })
      .then((result) => {
        if (!cancelled) setChildren(result.entries);
      })
      .catch(() => {
        if (!cancelled) setChildren([]);
      })
      .finally(() => {
        if (!cancelled) setLoading(false);
      });
    return () => {
      cancelled = true;
    };
  }, [entry.path, entry.type, open, threadId, cwd, refreshToken]);

  if (entry.type === "dir") {
    return (
      <div className="tree-node">
        <button
          type="button"
          className={`tree-row ${dirty ? "dirty" : ""}`}
          style={{ paddingLeft: 8 + depth * 12 }}
          onClick={() => setOpen((value) => !value)}
        >
          <span className="tree-caret">{open ? "▾" : "▸"}</span>
          <span className="tree-name">{entry.name}/</span>
          {dirty && <span className="tree-dirty">●</span>}
        </button>
        {open && (
          <div className="tree-children">
            {loading && <div className="tree-muted" style={{ paddingLeft: 20 + depth * 12 }}>加载中…</div>}
            {children?.map((child) => (
              <FileTreeNode
                key={`${child.path}:${refreshToken}`}
                entry={child}
                depth={depth + 1}
                threadId={threadId}
                cwd={cwd}
                selected={selected}
                onOpen={onOpen}
                refreshToken={refreshToken}
                dirtyPaths={dirtyPaths}
              />
            ))}
          </div>
        )}
      </div>
    );
  }

  return (
    <button
      type="button"
      className={`tree-row ${selected === entry.path ? "selected" : ""} ${dirty ? "dirty" : ""}`}
      style={{ paddingLeft: 8 + depth * 12 }}
      onClick={() => onOpen(entry.path)}
    >
      <span className="tree-caret">·</span>
      <span className="tree-name">{entry.name}</span>
      {dirty && <span className="tree-dirty">●</span>}
    </button>
  );
}

export function RightRail({
  tab,
  setTab,
  threadId,
  cwd,
  diff,
  openPath,
  onOpenPath,
  findings,
  onRefreshDiff,
  onGitAction,
  terminals,
  onTerminate,
  onRefreshTerminals,
  onImportFiles,
  refreshToken = 0,
  onWorkspaceMutated,
}: {
  tab: RightTab;
  setTab: (tab: RightTab) => void;
  threadId?: string;
  cwd: string;
  diff: DiffResponse;
  openPath?: string;
  onOpenPath: (path: string) => void;
  findings: ReviewFinding[];
  onRefreshDiff: () => void;
  onGitAction: (action: string, paths?: string[], confirmed?: boolean) => Promise<void>;
  terminals: TerminalRow[];
  onTerminate: (id: string) => void;
  onRefreshTerminals: () => void;
  onImportFiles?: () => void;
  refreshToken?: number;
  onWorkspaceMutated?: () => void;
}) {
  const [rootEntries, setRootEntries] = useState<WorkspaceEntry[]>([]);
  const [preview, setPreview] = useState<WorkspaceRead | null>(null);
  const [draft, setDraft] = useState("");
  const [selected, setSelected] = useState<string[]>([]);
  const [activeChange, setActiveChange] = useState<string | undefined>();
  const [commitMessage, setCommitMessage] = useState("HekGemi changes");
  const [busy, setBusy] = useState(false);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState("");

  const dirty = Boolean(preview && !preview.binary && !preview.truncated && draft !== preview.content);
  const dirtyPaths = useMemo(() => new Set((diff.files || []).map((file) => file.path)), [diff.files]);
  const isGitRepo = diff.source === "git";

  useEffect(() => {
    if (!cwd && !threadId) return;
    api
      .workspaceList({ threadId, cwd })
      .then((result) => setRootEntries(result.entries))
      .catch((err: Error) => setError(err.message));
  }, [cwd, threadId, refreshToken]);

  useEffect(() => {
    if (!openPath) return;
    setTab("files");
    setError("");
    api
      .workspaceRead({ threadId, cwd, path: openPath })
      .then((result) => {
        setPreview(result);
        setDraft(result.binary ? "" : result.content);
      })
      .catch((err: Error) => setError(err.message));
  }, [openPath, threadId, cwd, setTab]);

  useEffect(() => {
    if (!preview?.path) return;
    if (preview && !preview.binary && !preview.truncated && draft !== preview.content) return;
    const path = preview.path;
    api
      .workspaceRead({ threadId, cwd, path })
      .then((result) => {
        setPreview(result);
        setDraft(result.binary ? "" : result.content);
      })
      .catch(() => undefined);
    // Only re-fetch when workspace mutations bump refreshToken.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [refreshToken]);

  useEffect(() => {
    if (!diff.files.length) {
      setActiveChange(undefined);
      return;
    }
    if (activeChange && diff.files.some((file) => file.path === activeChange)) return;
    setActiveChange(diff.files[0]?.path);
  }, [diff.files, activeChange]);

  const openFile = (path: string) => {
    onOpenPath(path);
    setTab("files");
    setError("");
    api
      .workspaceRead({ threadId, cwd, path })
      .then((result) => {
        setPreview(result);
        setDraft(result.binary ? "" : result.content);
      })
      .catch((err: Error) => setError(err.message));
  };

  const saveFile = async () => {
    if (!preview || preview.binary || preview.truncated || !dirty) return;
    setSaving(true);
    setError("");
    try {
      const written = await api.workspaceWrite({
        threadId,
        cwd,
        path: preview.path,
        content: draft,
        expectedMtime: preview.mtime,
      });
      setPreview({ ...preview, content: draft, size: written.size, mtime: written.mtime, truncated: false });
      onWorkspaceMutated?.();
      onRefreshDiff();
    } catch (err) {
      setError(err instanceof Error ? err.message : "保存失败");
    } finally {
      setSaving(false);
    }
  };

  const reloadPreview = () => {
    if (!preview?.path) return;
    setError("");
    api
      .workspaceRead({ threadId, cwd, path: preview.path })
      .then((result) => {
        setPreview(result);
        setDraft(result.binary ? "" : result.content);
      })
      .catch((err: Error) => setError(err.message));
  };

  const togglePath = (path: string) => {
    setSelected((current) => (current.includes(path) ? current.filter((item) => item !== path) : [...current, path]));
  };

  const runGit = async (action: string, confirmed = false) => {
    setBusy(true);
    setError("");
    try {
      const paths = action === "commit" ? [commitMessage] : selected.length ? selected : undefined;
      await onGitAction(action, paths, confirmed);
      onWorkspaceMutated?.();
      onRefreshDiff();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Git action failed");
    } finally {
      setBusy(false);
    }
  };

  const decideChange = async (action: "accept" | "reject", paths: string[]) => {
    if (!paths.length) return;
    if (action === "reject" && !window.confirm(`回退 ${paths.length} 个文件的变更？`)) return;
    setBusy(true);
    setError("");
    try {
      await onGitAction(action, paths, action === "reject");
      if (activeChange && paths.includes(activeChange)) {
        const remaining = diff.files.map((file) => file.path).filter((path) => !paths.includes(path));
        setActiveChange(remaining[0]);
      }
      onWorkspaceMutated?.();
      onRefreshDiff();
    } catch (err) {
      setError(err instanceof Error ? err.message : action === "accept" ? "接受失败" : "回退失败");
    } finally {
      setBusy(false);
    }
  };

  const tabs = useMemo(
    () => [
      { id: "files" as const, label: "Files" },
      { id: "changes" as const, label: "Changes" },
      { id: "review" as const, label: "Review" },
      { id: "terminals" as const, label: "Term" },
    ],
    [],
  );

  return (
    <aside className="right-rail" id="diff-panel">
      <div className="right-tabs">
        {tabs.map((item) => (
          <button
            key={item.id}
            type="button"
            className={tab === item.id ? "active" : ""}
            onClick={() => setTab(item.id)}
          >
            {item.label}
            {item.id === "changes" && diff.files.length > 0 ? (
              <span className="tab-badge">{diff.files.length}</span>
            ) : null}
          </button>
        ))}
      </div>

      {error && <div className="rail-error">{error}</div>}

      {tab === "files" && (
        <div className="files-pane">
          <div className="pane-toolbar">
            <span className="eyebrow">WORKSPACE</span>
            <div className="pane-toolbar-actions">
              <IconButton
                label="导入文件"
                onClick={() => {
                  void onImportFiles?.();
                }}
              >
                ⇩
              </IconButton>
              <IconButton
                label="刷新文件树"
                onClick={() => {
                  onWorkspaceMutated?.();
                  api.workspaceList({ threadId, cwd }).then((r) => setRootEntries(r.entries));
                }}
              >
                ↻
              </IconButton>
            </div>
          </div>
          <div className="file-tree">
            {rootEntries.map((entry) => (
              <FileTreeNode
                key={`${entry.path}:${refreshToken}`}
                entry={entry}
                depth={0}
                threadId={threadId}
                cwd={cwd}
                selected={preview?.path}
                onOpen={(path) => openFile(path)}
                refreshToken={refreshToken}
                dirtyPaths={dirtyPaths}
              />
            ))}
            {!rootEntries.length && <div className="tree-muted">空目录或未设置 CWD</div>}
          </div>
          <div className="file-preview">
            {preview ? (
              <>
                <div className="preview-head">
                  <strong title={preview.path}>{preview.path}</strong>
                  {dirty && <span className="preview-dirty">已修改</span>}
                  {preview.truncated && <span>TRUNCATED</span>}
                  {preview.binary && <span>BINARY</span>}
                  <div className="preview-actions">
                    <button type="button" className="control-btn" disabled={saving} onClick={reloadPreview}>
                      重载
                    </button>
                    <button
                      type="button"
                      className="control-btn primary"
                      disabled={saving || !dirty || preview.binary || preview.truncated}
                      onClick={() => void saveFile()}
                    >
                      {saving ? "保存中…" : "保存"}
                    </button>
                  </div>
                </div>
                {preview.binary ? (
                  <div className="diff-empty">二进制文件，无法编辑</div>
                ) : preview.truncated ? (
                  <div className="diff-empty">文件过大已截断，暂不支持编辑</div>
                ) : (
                  <textarea
                    className="preview-editor"
                    value={draft}
                    spellCheck={false}
                    onChange={(event) => setDraft(event.target.value)}
                    onKeyDown={(event) => {
                      if ((event.ctrlKey || event.metaKey) && event.key.toLowerCase() === "s") {
                        event.preventDefault();
                        void saveFile();
                      }
                    }}
                  />
                )}
              </>
            ) : (
              <div className="diff-empty">选择文件以编辑</div>
            )}
          </div>
        </div>
      )}

      {tab === "changes" && (
        <div className="changes-pane">
          <div className="pane-toolbar">
            <div>
              <div className="eyebrow">{isGitRepo ? "GIT" : "REVIEW"}</div>
              <h2>变更</h2>
            </div>
            <span className="diff-count">{String(diff.files.length).padStart(2, "0")}</span>
          </div>
          <div className="git-actions">
            <button
              type="button"
              className="control-btn primary"
              disabled={busy || !diff.files.length}
              onClick={() => void decideChange("accept", diff.files.map((file) => file.path))}
            >
              全部接受
            </button>
            <button
              type="button"
              className="control-btn danger"
              disabled={busy || !diff.files.length}
              onClick={() => void decideChange("reject", diff.files.map((file) => file.path))}
            >
              全部回退
            </button>
            <button
              type="button"
              className="control-btn"
              disabled={busy}
              onClick={() => {
                onWorkspaceMutated?.();
                onRefreshDiff();
              }}
            >
              Refresh
            </button>
            {isGitRepo && (
              <>
                <button type="button" className="control-btn" disabled={busy || !selected.length} onClick={() => void runGit("stage")}>
                  Stage
                </button>
                <button type="button" className="control-btn" disabled={busy || !selected.length} onClick={() => void runGit("unstage")}>
                  Unstage
                </button>
              </>
            )}
          </div>
          {isGitRepo && (
            <div className="commit-row">
              <input
                className="control"
                value={commitMessage}
                onChange={(event) => setCommitMessage(event.target.value)}
                placeholder="Commit message"
              />
              <button type="button" className="control-btn primary" disabled={busy} onClick={() => void runGit("commit", true)}>
                Commit
              </button>
            </div>
          )}
          <div className="file-list">
            {diff.files.map((file) => (
              <div
                className={`file-row change-item ${activeChange === file.path ? "active-change" : ""}`}
                key={`${file.status}-${file.path}`}
              >
                {isGitRepo && (
                  <input type="checkbox" checked={selected.includes(file.path)} onChange={() => togglePath(file.path)} />
                )}
                <span className={`file-status file-${file.status === "??" ? "new" : file.status[0]?.toLowerCase()}`}>
                  {file.status}
                </span>
                <button
                  type="button"
                  className="file-path-btn"
                  title={file.path}
                  onClick={() => setActiveChange(file.path)}
                >
                  {file.path}
                </button>
              </div>
            ))}
            {!diff.files.length && <div className="diff-empty">工作区干净</div>}
          </div>
          {activeChange && (
            <div className="change-review-head">
              <strong title={activeChange}>{activeChange}</strong>
              <div className="change-review-actions">
                <button
                  type="button"
                  className="control-btn primary"
                  disabled={busy}
                  onClick={() => void decideChange("accept", [activeChange])}
                >
                  接受
                </button>
                <button
                  type="button"
                  className="control-btn danger"
                  disabled={busy}
                  onClick={() => void decideChange("reject", [activeChange])}
                >
                  回退
                </button>
                <button type="button" className="control-btn" onClick={() => openFile(activeChange)}>
                  编辑
                </button>
              </div>
            </div>
          )}
          <DiffViewer diff={diff} focusPath={activeChange} />
        </div>
      )}

      {tab === "review" && (
        <div className="review-pane">
          <div className="pane-toolbar">
            <div>
              <div className="eyebrow">REVIEW</div>
              <h2>Findings</h2>
            </div>
          </div>
          {!findings.length && <div className="diff-empty">运行 /review 后在此查看结果</div>}
          {findings.map((item) => (
            <button key={item.id} type="button" className="finding-card" onClick={() => item.file && openFile(item.file)}>
              <strong>{item.title}</strong>
              <span>{item.file}</span>
              <p>{item.body}</p>
            </button>
          ))}
        </div>
      )}

      {tab === "terminals" && (
        <div className="terminals-pane">
          <div className="pane-toolbar">
            <div>
              <div className="eyebrow">TERMINALS</div>
              <h2>后台进程</h2>
            </div>
            <IconButton label="刷新" onClick={onRefreshTerminals}>↻</IconButton>
          </div>
          {!terminals.length && <div className="diff-empty">暂无后台会话</div>}
          {terminals.map((session) => (
            <div className="terminal-card" key={session.id}>
              <div className="terminal-head">
                <code>{session.command || session.id}</code>
                <span>{session.running ? "RUNNING" : `exit ${session.returncode ?? "?"}`}</span>
                {session.running && (
                  <button type="button" className="control-btn danger" onClick={() => onTerminate(session.id)}>Stop</button>
                )}
              </div>
              {session.output && <pre>{session.output.slice(-1200)}</pre>}
            </div>
          ))}
        </div>
      )}
    </aside>
  );
}
