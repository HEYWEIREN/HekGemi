import { useState } from "react";
import ReactMarkdown from "react-markdown";
import remarkGfm from "remark-gfm";

import { firstLine, foldOutput } from "./fold";
import { asDisplayString, contentText } from "./state";
import type { AgentMessage, RawMessage } from "./types";

function Glyph({ children }: { children: string }) {
  return <span className="glyph" aria-hidden="true">{children}</span>;
}

function safeText(value: unknown): string {
  return asDisplayString(value);
}

function commandFromMessage(message: RawMessage): string {
  if (typeof message.command === "string" && message.command.trim()) return message.command;
  const args = message.arguments || message.extra?.actions?.[0]?.arguments;
  if (args && typeof args === "object" && "command" in args && typeof (args as { command: unknown }).command === "string") {
    return (args as { command: string }).command;
  }
  if (typeof message.name === "string" && message.name !== "shell") return message.name;
  const content = contentText(message);
  if (content && !content.includes("\n") && content.length < 200) return content;
  return String(message.name || "shell");
}

function outputFromMessage(message: RawMessage, content: string): string {
  if (typeof message.aggregatedOutput === "string" && message.aggregatedOutput) return message.aggregatedOutput;
  if (typeof message.extra?.raw_output === "string" && message.extra.raw_output) return message.extra.raw_output;
  if (typeof message.output === "string" && message.output) return message.output;
  const command = commandFromMessage(message);
  if (content && content !== command) return content;
  return "";
}

function thoughtLabel(content: string, durationMs?: number): string {
  if (typeof durationMs === "number" && durationMs >= 1500) {
    const seconds = Math.max(1, Math.round(durationMs / 1000));
    return `Thought for ${seconds}s`;
  }
  if (!content.trim() || content.trim().length < 120) return "Thought briefly";
  return "Thought";
}

function groupedItems(message: RawMessage): AgentMessage[] {
  const meta = message.metadata;
  if (!meta || typeof meta !== "object" || !("items" in meta) || !Array.isArray(meta.items)) return [];
  return meta.items as AgentMessage[];
}

export function FoldedPre({ value, className = "" }: { value: string; className?: string }) {
  const [expanded, setExpanded] = useState(false);
  if (!value) return null;
  const { text, folded, totalLines } = foldOutput(value, 12, expanded);
  return (
    <div className={`folded-pre ${className}`}>
      <pre>{text}</pre>
      {folded && !expanded && (
        <button type="button" className="fold-toggle" onClick={() => setExpanded(true)}>
          展开全部（{totalLines} 行）
        </button>
      )}
      {expanded && totalLines > 12 && (
        <button type="button" className="fold-toggle" onClick={() => setExpanded(false)}>
          收起
        </button>
      )}
    </div>
  );
}

export function CommandCard({ message, content }: { message: RawMessage; content: string }) {
  const command = commandFromMessage(message);
  const output = outputFromMessage(message, content);
  const exitCode = message.exitCode ?? message.extra?.returncode;
  const failed =
    message.status === "failed" ||
    message.status === "declined" ||
    (typeof exitCode === "number" && exitCode !== 0);
  const duration = message.durationMs;
  const facts = [
    typeof message.status === "string" ? String(message.status) : "",
    typeof exitCode === "number" ? `exit ${exitCode}` : "",
    typeof duration === "number" ? `${duration >= 1000 ? `${(duration / 1000).toFixed(1)}s` : `${duration}ms`}` : "",
  ].filter(Boolean);
  const preview = firstLine(command, "shell");

  return (
    <details className={`command-card activity-row ${failed ? "observation-failed" : ""}`}>
      <summary className="activity-summary">
        <Glyph>{failed ? "!" : "$"}</Glyph>
        <code className="command-text">{preview}</code>
        {facts.length > 0 && <span className="command-meta-inline">{facts.join(" · ")}</span>}
      </summary>
      {command !== preview && <pre className="command-full">{command}</pre>}
      <FoldedPre value={output} />
    </details>
  );
}

export function FileChangeCard({
  message,
  content,
  onOpenPath,
}: {
  message: RawMessage;
  content: string;
  onOpenPath?: (path: string) => void;
}) {
  const changes = Array.isArray(message.changes) ? message.changes : [];
  const paths = changes
    .map((change) => {
      if (change && typeof change === "object" && "path" in change) return String((change as { path: string }).path);
      return "";
    })
    .filter(Boolean);
  const summary =
    paths.length > 0
      ? `${paths.length} file${paths.length === 1 ? "" : "s"}: ${paths.slice(0, 4).join(", ")}${paths.length > 4 ? "…" : ""}`
      : firstLine(content, "文件变更");

  return (
    <details className="file-change-card activity-row" open>
      <summary className="activity-summary">
        <Glyph>△</Glyph>
        <span>{summary}</span>
      </summary>
      {paths.length > 0 && (
        <ul className="file-change-list">
          {paths.slice(0, 8).map((path) => (
            <li key={path}>
              {onOpenPath ? (
                <button type="button" className="file-change-link" onClick={() => onOpenPath(path)}>
                  {path}
                </button>
              ) : (
                path
              )}
            </li>
          ))}
        </ul>
      )}
      <p className="file-change-hint">完整 diff 见右侧 Changes</p>
      {content && content.length > 0 && paths.length === 0 && <FoldedPre value={content} />}
    </details>
  );
}

export function ReasoningCard({ content, durationMs }: { content: string; durationMs?: number }) {
  const label = thoughtLabel(content, durationMs);
  return (
    <details className="reasoning-card activity-row">
      <summary className="activity-summary">
        <Glyph>…</Glyph>
        <span>{label}</span>
      </summary>
      <div className="markdown"><ReactMarkdown remarkPlugins={[remarkGfm]}>{content}</ReactMarkdown></div>
    </details>
  );
}

export function ActivityGroup({
  label,
  summary,
  items,
  onOpenPath,
}: {
  label: string;
  summary: string;
  items: AgentMessage[];
  onOpenPath?: (path: string) => void;
}) {
  return (
    <details className="exploration-card activity-row activity-group">
      <summary className="activity-summary">
        <Glyph>○</Glyph>
        <span>
          {label} {summary}
        </span>
      </summary>
      <div className="activity-group-body">
        {items.map((item, index) => (
          <MessageBlock item={item} key={String(item.message.id || index)} nested onOpenPath={onOpenPath} />
        ))}
      </div>
    </details>
  );
}

export function MessageBlock({
  item,
  nested = false,
  onOpenPath,
}: {
  item: AgentMessage;
  nested?: boolean;
  onOpenPath?: (path: string) => void;
}) {
  const { message } = item;
  const role = String(message.role || message.type || "unknown");
  const content = safeText(item.content) || contentText(message);

  if (message.name === "Explored" || message.name === "Exploring" || role === "exploration") {
    return (
      <ActivityGroup
        label={String(message.name || "Explored")}
        summary={content || String(message.output || "")}
        items={groupedItems(message)}
        onOpenPath={onOpenPath}
      />
    );
  }

  if (role === "shell_group") {
    return (
      <ActivityGroup
        label={String(message.name || "Ran")}
        summary={content || String(message.output || "")}
        items={groupedItems(message)}
        onOpenPath={onOpenPath}
      />
    );
  }

  if (role === "assistant" || role === "assistant_message" || role === "agentMessage") {
    return (
      <div className={`assistant-block ${nested ? "" : "cell-block"}`}>
        {!nested && <div className="message-kicker"><Glyph>◆</Glyph> 回复</div>}
        {content && <div className="markdown"><ReactMarkdown remarkPlugins={[remarkGfm]}>{safeText(content)}</ReactMarkdown></div>}
        {Boolean(message.reasoning_content || message.summary) && (
          <ReasoningCard
            content={safeText(message.reasoning_content || message.summary || "")}
            durationMs={typeof message.durationMs === "number" ? message.durationMs : undefined}
          />
        )}
      </div>
    );
  }
  if (role === "reasoning" || role === "reasoning_message") {
    return (
      <ReasoningCard
        content={content}
        durationMs={typeof message.durationMs === "number" ? message.durationMs : undefined}
      />
    );
  }
  if (role === "commandExecution" || role === "tool" || role === "function_call" || role === "user_shell") {
    return <CommandCard message={message} content={content} />;
  }
  if (role === "fileChange" || role === "file_change") {
    return <FileChangeCard message={message} content={content} onOpenPath={onOpenPath} />;
  }
  if (role === "exit" || role === "error" || role === "model_attempt") {
    return (
      <div className="exit-block cell-block">
        <div className="message-kicker"><Glyph>■</Glyph> {role === "error" || role === "model_attempt" ? "异常" : "完成"}</div>
        <FoldedPre value={content || String(message.extra?.exit_status || "Run finished")} />
      </div>
    );
  }
  if (role === "user" || role === "user_message" || role === "userMessage") {
    return (
      <div className="user-block cell-block">
        <div className="message-kicker"><Glyph>↳</Glyph> 用户</div>
        <div className="user-text">{safeText(content)}</div>
      </div>
    );
  }
  return (
    <div className="observation-block cell-block">
      <div className="message-kicker"><Glyph>↳</Glyph> {role.toUpperCase()}</div>
      <FoldedPre value={String(message.extra?.raw_output ?? content)} />
    </div>
  );
}
