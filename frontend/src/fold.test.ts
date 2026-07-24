import { foldOutput, firstLine } from "./fold";
import { collapseActivity, collapseExploration, collapseShells } from "./explore";
import { matchSlashCommands, parseComposerInput } from "./commands";
import type { AgentMessage } from "./types";

test("foldOutput keeps short output intact", () => {
  const value = Array.from({ length: 5 }, (_, index) => `line ${index}`).join("\n");
  expect(foldOutput(value)).toEqual({ text: value, folded: false, totalLines: 5 });
});

test("foldOutput hides middle lines like TUI", () => {
  const value = Array.from({ length: 20 }, (_, index) => `line ${index}`).join("\n");
  const folded = foldOutput(value);
  expect(folded.folded).toBe(true);
  expect(folded.totalLines).toBe(20);
  expect(folded.text).toContain("line 0");
  expect(folded.text).toContain("… 10 lines hidden");
  expect(folded.text).toContain("line 18");
  expect(folded.text).not.toContain("line 10");
});

test("firstLine returns first non-empty line", () => {
  expect(firstLine("\n\nhello\nworld")).toBe("hello");
});

test("collapseExploration merges consecutive explore tools", () => {
  const messages: AgentMessage[] = [
    { content: "a", message: { id: "1", type: "tool", name: "read_file", status: "completed" } },
    { content: "b", message: { id: "2", type: "tool", name: "list_files", status: "completed" } },
    { content: "c", message: { id: "3", type: "assistant", role: "assistant" } },
  ];
  const collapsed = collapseExploration(messages);
  expect(collapsed).toHaveLength(2);
  expect(collapsed[0].message.name).toBe("Explored");
  expect(collapsed[0].content).toContain("file");
});

test("collapseShells keeps first shell and hides the rest", () => {
  const messages: AgentMessage[] = [
    { content: "out1", message: { id: "s1", type: "commandExecution", role: "commandExecution", command: "ls", status: "completed" } },
    { content: "out2", message: { id: "s2", type: "commandExecution", role: "commandExecution", command: "pwd", status: "completed" } },
    { content: "out3", message: { id: "s3", type: "commandExecution", role: "commandExecution", command: "echo hi", status: "completed" } },
    { content: "done", message: { id: "a1", type: "assistant", role: "assistant" } },
  ];
  const collapsed = collapseShells(messages);
  expect(collapsed).toHaveLength(3);
  expect(collapsed[0].message.id).toBe("s1");
  expect(collapsed[1].message.role).toBe("shell_group");
  expect(collapsed[1].content).toContain("2 command");
  expect((collapsed[1].message.metadata as { items: AgentMessage[] }).items).toHaveLength(2);
  expect(collapsed[2].message.role).toBe("assistant");
});

test("collapseActivity applies exploration then shells", () => {
  const messages: AgentMessage[] = [
    { content: "a", message: { id: "1", type: "tool", name: "read_file", status: "completed" } },
    { content: "b", message: { id: "2", type: "tool", name: "search_files", status: "completed" } },
    { content: "c", message: { id: "s1", type: "commandExecution", role: "commandExecution", command: "ls", status: "completed" } },
    { content: "d", message: { id: "s2", type: "commandExecution", role: "commandExecution", command: "pwd", status: "completed" } },
  ];
  const collapsed = collapseActivity(messages);
  expect(collapsed[0].message.name).toBe("Explored");
  expect(collapsed[1].message.id).toBe("s1");
  expect(collapsed[2].message.role).toBe("shell_group");
});

test("slash parsing and hints", () => {
  expect(parseComposerInput("/status")).toEqual({ kind: "slash", command: "/status", argument: "" });
  expect(parseComposerInput("!ls -la")).toEqual({ kind: "shell", command: "ls -la" });
  expect(matchSlashCommands("/st").map((item) => item.name)).toContain("/status");
});
