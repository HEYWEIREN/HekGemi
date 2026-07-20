import { groupSteps, initialState, reducer } from "./state";
import type { AgentMessage, RunEvent, RunSummary } from "./types";

const run: RunSummary = {
  id: "run-1",
  task: "Fix it",
  cwd: "/repo",
  model_name: "test",
  mode: "confirm",
  status: "running",
  started_at: 1,
  ended_at: null,
  steps: 0,
  cost: 0,
  error: "",
  initial_dirty: false,
  approval: null,
  last_event_id: 1,
};

function event(type: RunEvent["type"], data: unknown, seq: number): RunEvent {
  return { type, data, seq, timestamp: seq };
}

test("snapshot establishes state and later events update it once", () => {
  const snapshot = reducer(initialState, { type: "event", event: event("snapshot", { run, messages: [] }, 3) });
  const message = { message: { role: "assistant", content: "Working" }, content: "Working" };
  const updated = reducer(snapshot, { type: "event", event: event("message", message, 4) });
  const duplicate = reducer(updated, { type: "event", event: event("message", message, 4) });

  expect(updated.run?.id).toBe("run-1");
  expect(updated.messages).toEqual([message]);
  expect(duplicate.messages).toHaveLength(1);
});

test("status and approval events drive explicit run state", () => {
  const selected = reducer(initialState, { type: "select", run, messages: [] });
  const waiting = { ...run, status: "waiting_approval" as const };
  const withStatus = reducer(selected, { type: "event", event: event("status", waiting, 1) });
  const withApproval = reducer(withStatus, {
    type: "event",
    event: event("approval_required", { id: "approval-1", commands: ["pytest"] }, 2),
  });

  expect(withApproval.run?.status).toBe("waiting_approval");
  expect(withApproval.run?.approval?.commands).toEqual(["pytest"]);
});

test("messages are grouped from the first assistant response", () => {
  const messages: AgentMessage[] = [
    { message: { role: "system", content: "hidden" }, content: "hidden" },
    { message: { role: "user", content: "task prompt" }, content: "task prompt" },
    { message: { role: "assistant", content: "step one" }, content: "step one" },
    { message: { role: "tool", content: "output" }, content: "output" },
    { message: { role: "assistant", content: "step two" }, content: "step two" },
    { message: { role: "exit", content: "done" }, content: "done" },
  ];

  expect(groupSteps(messages)).toEqual([
    { index: 1, messages: messages.slice(2, 4) },
    { index: 2, messages: messages.slice(4, 6) },
  ]);
});
