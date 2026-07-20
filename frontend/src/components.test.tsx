import { fireEvent, render, screen } from "@testing-library/react";

import { ApprovalPanel, DiffViewer, ErrorBanner } from "./App";

test("error banner reports launch failures before a run exists", () => {
  const dismiss = vi.fn();
  render(<ErrorBanner error="Model is not configured" onDismiss={dismiss} />);

  expect(screen.getByRole("alert")).toHaveTextContent("Model is not configured");
  fireEvent.click(screen.getByRole("button", { name: "Dismiss error" }));
  expect(dismiss).toHaveBeenCalledOnce();
});

test("approval panel exposes commands and both decisions", () => {
  const approve = vi.fn();
  const reject = vi.fn();
  render(
    <ApprovalPanel
      approval={{ id: "a1", commands: ["pytest -q", "git diff"] }}
      busy={false}
      onApprove={approve}
      onReject={reject}
    />,
  );

  expect(screen.getByText("pytest -q")).toBeInTheDocument();
  expect(screen.getByRole("region")).toHaveAttribute("id", "approval-panel");
  fireEvent.click(screen.getByRole("button", { name: "Approve execution" }));
  fireEvent.change(screen.getByPlaceholderText("Tell the agent what to change…"), { target: { value: "run a smaller test" } });
  fireEvent.click(screen.getByRole("button", { name: "Reject" }));

  expect(approve).toHaveBeenCalledOnce();
  expect(reject).toHaveBeenCalledWith("run a smaller test");
});

test("diff viewer classifies additions, deletions and truncation", () => {
  const { container } = render(
    <DiffViewer
      diff={{
        available: true,
        dirty: true,
        files: [{ status: "M", path: "file.py" }],
        patch: "--- a/file.py\n+++ b/file.py\n@@ -1 +1 @@\n-old\n+new",
        truncated: true,
      }}
    />,
  );

  expect(container.querySelectorAll(".diff-add")).toHaveLength(1);
  expect(container.querySelectorAll(".diff-delete")).toHaveLength(1);
  expect(screen.getByText("Diff truncated to protect browser performance.")).toBeInTheDocument();
});
