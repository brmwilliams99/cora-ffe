"""Claude backend: the Foundry /anthropic Messages API via the Anthropic SDK.

Tool calls arrive as Anthropic `tool_use` blocks; results go back as
`tool_result` blocks. The backend owns the running message list so all of the
Anthropic-specific shaping stays here.
"""
from __future__ import annotations

import base64
import mimetypes
import os
from pathlib import Path

from base import AssistantTurn, ToolCall, ToolDef, ToolResult, Usage

# Entra scope for the Foundry /anthropic Messages endpoint.
_ANTHROPIC_ENTRA_SCOPE = os.environ.get(
    "FOUNDRY_ENTRA_SCOPE", "https://ai.azure.com/.default"
).strip()


def _encode_image(image_path: str) -> tuple[str, str]:
    data = base64.standard_b64encode(Path(image_path).read_bytes()).decode("ascii")
    media = mimetypes.guess_type(image_path)[0] or "image/png"
    return media, data


class AnthropicBackend:
    def __init__(self, *, resource: str, model: str, max_tokens: int,
                 api_key: str | None = None, use_entra: bool = False,
                 base_url: str | None = None):
        from anthropic import AnthropicFoundry

        # Match the form Foundry's own sample uses: an explicit base_url ending
        # in /anthropic. The SDK appends /v1/messages.
        base = base_url or (
            f"https://{resource}.services.ai.azure.com/anthropic" if resource else None
        )

        if use_entra or not api_key:
            from azure.identity import (
                DefaultAzureCredential,
                get_bearer_token_provider,
            )

            provider = get_bearer_token_provider(
                DefaultAzureCredential(), _ANTHROPIC_ENTRA_SCOPE
            )
            self._client = AnthropicFoundry(
                base_url=base, azure_ad_token_provider=provider
            )
        else:
            self._client = AnthropicFoundry(base_url=base, api_key=api_key)

        self._model = model
        self._max_tokens = max_tokens
        self._system = ""
        self._messages: list[dict] = []

    def set_system(self, system: str) -> None:
        self._system = system

    def add_user_message(self, text: str, image_path: str | None = None) -> None:
        content: list[dict] = []
        if image_path:
            media, data = _encode_image(image_path)
            content.append({
                "type": "image",
                "source": {"type": "base64", "media_type": media, "data": data},
            })
        content.append({"type": "text", "text": text})
        self._messages.append({"role": "user", "content": content})

    def add_tool_results(self, results: list[ToolResult]) -> None:
        content = [
            {
                "type": "tool_result",
                "tool_use_id": r.call_id,
                "content": r.content,
                "is_error": r.is_error,
            }
            for r in results
        ]
        self._messages.append({"role": "user", "content": content})

    def complete(self, tools: list[ToolDef]) -> AssistantTurn:
        tool_specs = [
            {"name": t.name, "description": t.description, "input_schema": t.parameters}
            for t in tools
        ]
        resp = self._client.messages.create(
            model=self._model,
            max_tokens=self._max_tokens,
            system=self._system,
            messages=self._messages,
            tools=tool_specs,
        )
        # Append the assistant turn verbatim so tool_use ids line up with results.
        self._messages.append({"role": "assistant", "content": resp.content})

        text = "".join(b.text for b in resp.content if b.type == "text")
        calls = [
            ToolCall(id=b.id, name=b.name, arguments=dict(b.input or {}))
            for b in resp.content
            if b.type == "tool_use"
        ]
        return AssistantTurn(text=text, tool_calls=calls, usage=_usage(resp))


def _usage(resp: object) -> Usage:
    """Read token counts off an Anthropic response. Cache-creation/read tokens are
    billed as input, so fold them in; all fields are read defensively in case a
    Foundry deployment omits some."""
    u = getattr(resp, "usage", None)
    if u is None:
        return Usage(calls=1)
    _get = lambda name: getattr(u, name, 0) or 0
    return Usage(
        input_tokens=_get("input_tokens")
        + _get("cache_creation_input_tokens")
        + _get("cache_read_input_tokens"),
        output_tokens=_get("output_tokens"),
        calls=1,
    )
