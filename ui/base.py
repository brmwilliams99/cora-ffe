"""Neutral LLM types shared by every backend.

The orchestrator talks only to these types and the LLMClient interface, so the
identify -> match -> annotate pipeline is identical no matter which Foundry model
is driving it. Each backend (Anthropic Messages API for Claude, Azure inference
for everything else) translates these to and from its own SDK shapes.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Protocol


@dataclass
class ToolDef:
    """A tool offered to the model, in a backend-neutral form."""
    name: str
    description: str
    parameters: dict[str, Any]  # JSON Schema for the tool's input object


@dataclass
class ToolCall:
    """A single tool invocation the model asked for."""
    id: str
    name: str
    arguments: dict[str, Any]


@dataclass
class ToolResult:
    """The result we feed back for one ToolCall."""
    call_id: str
    content: str
    is_error: bool = False


@dataclass
class Usage:
    """Token counts for accounting. Every backend fills this from its own SDK's
    usage object so the orchestrator can price a run without knowing the model."""
    input_tokens: int = 0
    output_tokens: int = 0
    calls: int = 0  # number of model round-trips this covers

    def __iadd__(self, other: "Usage") -> "Usage":
        self.input_tokens += other.input_tokens
        self.output_tokens += other.output_tokens
        self.calls += other.calls
        return self


@dataclass
class AssistantTurn:
    """One model response: free text plus any tool calls it requested."""
    text: str
    tool_calls: list[ToolCall] = field(default_factory=list)
    usage: Usage = field(default_factory=Usage)


class LLMClient(Protocol):
    """A stateful chat client. The backend owns the native conversation; the
    orchestrator drives it with these four calls."""

    def set_system(self, system: str) -> None:
        ...

    def add_user_message(self, text: str, image_path: str | None = None) -> None:
        ...

    def add_tool_results(self, results: list[ToolResult]) -> None:
        ...

    def complete(self, tools: list[ToolDef]) -> AssistantTurn:
        ...
