import { Component, type ErrorInfo, type ReactNode } from "react";

type Props = { children: ReactNode; onReset?: () => void };
type State = { error: string };

export class ErrorBoundary extends Component<Props, State> {
  state: State = { error: "" };

  static getDerivedStateFromError(error: Error): State {
    return { error: error.message || String(error) };
  }

  componentDidCatch(error: Error, info: ErrorInfo) {
    console.error("UI crash", error, info.componentStack);
  }

  render() {
    if (!this.state.error) return this.props.children;
    return (
      <div className="error-banner" role="alert" style={{ margin: 16 }}>
        <strong>UI ERROR</strong>
        <span>{this.state.error}</span>
        <button
          type="button"
          onClick={() => {
            this.setState({ error: "" });
            this.props.onReset?.();
          }}
        >
          重试
        </button>
      </div>
    );
  }
}
