import type { DiffResponse } from "./types";

function Glyph({ children }: { children: string }) {
  return <span className="glyph" aria-hidden="true">{children}</span>;
}

function normalizePath(path: string): string {
  return path.replace(/\\/g, "/").replace(/^\.\//, "");
}

/** Extract a single file's unified-diff section from a multi-file patch. */
export function extractFilePatch(patch: string, filePath: string): string {
  const target = normalizePath(filePath);
  const lines = patch.split("\n");
  const chunks: string[] = [];
  let capturing = false;

  for (const line of lines) {
    if (line.startsWith("diff --git ")) {
      if (capturing) break;
      const match = line.match(/^diff --git a\/(.+?) b\/(.+)$/);
      const left = normalizePath(match?.[1] || "");
      const right = normalizePath(match?.[2] || "");
      capturing = left === target || right === target || left.endsWith(`/${target}`) || right.endsWith(`/${target}`);
      if (capturing) chunks.push(line);
      continue;
    }
    if (!capturing) {
      // Untracked synthetic patches may use "--- /dev/null" / "+++ b/path" without diff --git
      if (line.startsWith("+++ ") || line.startsWith("--- ")) {
        const pathPart = line.slice(4).trim().replace(/^[ab]\//, "");
        if (normalizePath(pathPart) === target || normalizePath(pathPart).endsWith(`/${target}`)) {
          capturing = true;
          chunks.push(line);
        }
      }
      continue;
    }
    if (line.startsWith("diff --git ")) break;
    chunks.push(line);
  }
  return chunks.join("\n").trimEnd();
}

export function DiffViewer({ diff, focusPath }: { diff: DiffResponse; focusPath?: string }) {
  if (!diff.available) {
    return <div className="diff-empty"><Glyph>∅</Glyph><span>无法读取工作区变更</span></div>;
  }
  if (!diff.patch && !diff.files?.length) {
    return <div className="diff-empty"><Glyph>✓</Glyph><span>工作区干净</span></div>;
  }
  const source = focusPath ? extractFilePatch(diff.patch, focusPath) : diff.patch;
  if (focusPath && !source) {
    const listed = diff.files?.some((file) => file.path === focusPath);
    return (
      <div className="diff-empty">
        <Glyph>△</Glyph>
        <span>{listed ? `${focusPath} 已变更（无文本 diff）` : `未找到 ${focusPath} 的 diff 片段`}</span>
      </div>
    );
  }
  if (!source) {
    return <div className="diff-empty"><Glyph>△</Glyph><span>有文件变更，选择左侧文件查看</span></div>;
  }
  const allLines = source.split("\n");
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
