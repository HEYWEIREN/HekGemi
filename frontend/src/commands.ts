export type SlashCommand = {
  name: string;
  description: string;
  needsThread?: boolean;
};

export const SLASH_COMMANDS: SlashCommand[] = [
  { name: "/help", description: "显示可用命令" },
  { name: "/status", description: "线程 / 模型 / 沙箱 / Git / 用量", needsThread: true },
  { name: "/diff", description: "打开并刷新工作区 Diff", needsThread: true },
  { name: "/compact", description: "压缩当前会话上下文", needsThread: true },
  { name: "/new", description: "新建任务（回首页）" },
  { name: "/interrupt", description: "中断当前回合", needsThread: true },
  { name: "/rename", description: "重命名当前会话 /rename NAME", needsThread: true },
  { name: "/archive", description: "归档当前会话", needsThread: true },
  { name: "/fork", description: "派生当前会话", needsThread: true },
  { name: "/raw", description: "切换诊断/原始输出模式" },
  { name: "/plan", description: "切换到 Plan 协作模式", needsThread: true },
  { name: "/work", description: "切回 Work 模式", needsThread: true },
  { name: "/model", description: "设置模型 /model NAME", needsThread: true },
  { name: "/permissions", description: "设置权限 read-only|workspace-write|danger-full-access", needsThread: true },
  { name: "/review", description: "审查未提交改动", needsThread: true },
  { name: "/copy", description: "复制最近一条助手回复" },
  { name: "/ps", description: "列出后台终端会话", needsThread: true },
];

export function matchSlashCommands(input: string): SlashCommand[] {
  const trimmed = input.trim();
  if (!trimmed.startsWith("/")) return [];
  const token = trimmed.split(/\s+/)[0].toLowerCase();
  return SLASH_COMMANDS.filter((command) => command.name.startsWith(token)).slice(0, 8);
}

export function parseComposerInput(input: string):
  | { kind: "slash"; command: string; argument: string }
  | { kind: "shell"; command: string }
  | { kind: "prompt"; text: string } {
  const text = input.trim();
  if (text.startsWith("!")) {
    return { kind: "shell", command: text.slice(1).trim() };
  }
  if (text.startsWith("/")) {
    const [command, ...rest] = text.split(/\s+/);
    return { kind: "slash", command: command.toLowerCase(), argument: rest.join(" ").trim() };
  }
  return { kind: "prompt", text };
}
