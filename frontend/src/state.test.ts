import { groupSteps, initialState, reducer } from "./state";
import type { AgentMessage, RunEvent, RunSummary } from "./types";
import canonicalEvents from "../../tests/test_data/canonical_events.json";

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

test("snapshot coerces array user content to string", () => {
  const state = reducer(initialState, {
    type: "event",
    event: {
      type: "snapshot",
      seq: 3,
      timestamp: 1,
      data: {
        run,
        messages: [
          {
            message: {
              id: "u1",
              type: "user_message",
              role: "user",
              content: [{ type: "text", text: "hello task" }],
            },
            content: [{ type: "text", text: "hello task" }],
          },
        ],
      },
    },
  });
  expect(typeof state.messages[0].content).toBe("string");
  expect(state.messages[0].content).toBe("hello task");
});

test("snapshot coerces single content object to string", () => {
  const state = reducer(initialState, {
    type: "event",
    event: {
      type: "snapshot",
      seq: 4,
      timestamp: 1,
      data: {
        run,
        messages: [
          {
            message: {
              id: "u2",
              type: "user_message",
              role: "user",
              content: { type: "text", text: "object task", text_elements: [] },
            },
            content: { type: "text", text: "object task", text_elements: [] },
          },
        ],
      },
    },
  });
  expect(state.messages[0].content).toBe("object task");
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
    { index: 1, messages: messages.slice(1, 4) },
    { index: 2, messages: messages.slice(4, 6) },
  ]);
});

test("canonical event fixture merges deltas and tool lifecycle", () => {
  let state = reducer(initialState, { type: "select", run, messages: [] });
  const events = canonicalEvents as RunEvent[];
  for (const item of [events[0], events[1], events[3], events[2], ...events.slice(4), events[6]]) {
    state = reducer(state, { type: "event", event: item });
  }

  expect(state.messages.find(({ message }) => message.id === "assistant1")?.content).toBe("hello world");
  expect(state.messages.filter(({ message }) => message.id === "assistant1")).toHaveLength(1);
  expect(state.messages.find(({ message }) => message.id === "reasoning1")?.content).toBe("checked");
  expect(state.messages.find(({ message }) => message.id === "tool1")?.content).toBe("passed");
  expect(state.messages.find(({ message }) => message.id === "error1")?.content).toBe("recoverable warning");
  expect(state.messages.some(({ message }) => message.type === "model_response")).toBe(false);
  expect(state.run?.approval).toBeNull();
  expect(state.run?.status).toBe("completed");
  expect(state.lastSequence).toBe(18);
});

test("rejected model attempts replace full streamed output with a compact summary", () => {
  let state = reducer(initialState, { type: "select", run, messages: [] });
  const events = [
    event("item/started", { item: { id: "failed", type: "assistant_message" } }, 1),
    event("item/delta", { itemId: "failed", type: "assistant_message", delta: "full failed output" }, 2),
    event("item/completed", { item: { id: "failed", type: "assistant_message", status: "discarded" } }, 3),
    event(
      "model/call_failed",
      { attemptId: "a1", label: "MODEL ATTEMPT #1 REJECTED", reason: "missing tool", head: "first", tail: "last" },
      4,
    ),
  ];
  for (const item of events) state = reducer(state, { type: "event", event: item });

  expect(state.messages).toHaveLength(1);
  expect(state.messages[0].message.type).toBe("model_attempt");
  expect(state.messages[0].content).toContain("head: first");
  expect(state.messages[0].content).toContain("tail: last");
  expect(state.messages[0].content).not.toContain("full failed output");
});
