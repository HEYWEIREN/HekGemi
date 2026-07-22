import * as vscode from "vscode";

let threadId = "";
let requestId = 0;

async function rpc<T>(method: string, params: Record<string, unknown> = {}): Promise<T> {
  const url = vscode.workspace.getConfiguration("hekgemi").get<string>("rpcUrl")!;
  const response = await fetch(url, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ jsonrpc: "2.0", id: ++requestId, method, params }),
  });
  const body = await response.json() as { result?: T; error?: { message: string } };
  if (body.error) throw new Error(body.error.message);
  return body.result!;
}

function workspacePath(): string {
  const folder = vscode.workspace.workspaceFolders?.[0];
  if (!folder) throw new Error("Open a workspace before starting HekGemi");
  return folder.uri.fsPath;
}

async function ensureThread(): Promise<string> {
  if (threadId) return threadId;
  const result = await rpc<{ thread: { id: string } }>("thread/start", { cwd: workspacePath() });
  threadId = result.thread.id;
  return threadId;
}

function ideContext(): string {
  const editor = vscode.window.activeTextEditor;
  if (!editor) return "";
  const selection = editor.document.getText(editor.selection);
  const diagnostics = vscode.languages.getDiagnostics(editor.document.uri)
    .map((item) => `${item.range.start.line + 1}: ${item.message}`)
    .join("\n");
  return [
    `Active file: ${vscode.workspace.asRelativePath(editor.document.uri)}`,
    selection && `Selected text:\n${selection}`,
    diagnostics && `Diagnostics:\n${diagnostics}`,
  ].filter(Boolean).join("\n\n");
}

export function activate(context: vscode.ExtensionContext): void {
  context.subscriptions.push(
    vscode.commands.registerCommand("hekgemi.newThread", async () => {
      threadId = "";
      await ensureThread();
      void vscode.window.showInformationMessage(`HekGemi task ${threadId} created`);
    }),
    vscode.commands.registerCommand("hekgemi.ask", async () => {
      const prompt = await vscode.window.showInputBox({ prompt: "Ask HekGemi" });
      if (!prompt) return;
      const id = await ensureThread();
      await rpc("turn/start", { threadId: id, input: `${prompt}\n\n${ideContext()}` });
      void vscode.window.showInformationMessage("HekGemi turn started; continue it from any connected client.");
    }),
    vscode.commands.registerCommand("hekgemi.review", async () => {
      await rpc("review/start", { threadId: await ensureThread(), target: "working-tree" });
    }),
    vscode.commands.registerCommand("hekgemi.permissions", async () => {
      const profile = await vscode.window.showQuickPick(["read-only", "workspace-write", "danger-full-access"]);
      if (!profile) return;
      await rpc("thread/permissions/set", {
        threadId: await ensureThread(),
        permissionProfile: profile,
        confirmed: profile === "danger-full-access",
      });
    }),
    vscode.commands.registerCommand("hekgemi.interrupt", async () => {
      if (threadId) await rpc("turn/interrupt", { threadId });
    }),
  );
}

export function deactivate(): void {}

