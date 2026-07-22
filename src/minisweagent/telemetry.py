"""Optional OpenTelemetry bridge that never records prompts by default."""

from contextlib import contextmanager
from typing import Any

try:
    from opentelemetry import trace
except ImportError:
    trace = None


@contextmanager
def span(name: str, **attributes: Any):
    if trace is None:
        yield None
        return
    with trace.get_tracer("hekgemi").start_as_current_span(name, attributes=attributes) as current:
        yield current

