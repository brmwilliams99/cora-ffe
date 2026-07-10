"""Generic Foundry backend: the /models inference API via azure-ai-inference.

Works for any chat model deployed in the Foundry project that speaks the
OpenAI-style chat-completions surface (GPT, Phi, Llama, Mistral, ...). Tool calls
arrive as OpenAI-style `tool_calls`; results go back as tool-role messages.
"""
from __future__ import annotations

import base64
import json
import mimetypes
import os
from pathlib import Path

from base import AssistantTurn, ToolCall, ToolDef, ToolResult, Usage

# Entra scope for the /models inference data plane (AI Services). Override with
# FOUNDRY_ENTRA_SCOPE if your resource expects a different audience.
_AZURE_ENTRA_SCOPE = os.environ.get(
    "FOUNDRY_ENTRA_SCOPE", "https://cognitiveservices.azure.com/.default"
).strip()


def _data_url(image_path: str) -> str:
    data = base64.standard_b64encode(Path(image_path).read_bytes()).decode("ascii")
    media = mimetypes.guess_type(image_path)[0] or "image/png"
    return f"data:{media};base64,{data}"


class AzureInferenceBackend:
    def __init__(self, *, endpoint: str, model: str, max_tokens: int,
                 api_key: str | None = None, use_entra: bool = False):
        from azure.ai.inference import ChatCompletionsClient

        if use_entra or not api_key:
            from azure.identity import DefaultAzureCredential

            credential = DefaultAzureCredential()
            # credential_scopes is passed through kwargs to the auth policy.
            self._client = ChatCompletionsClient(
                endpoint=endpoint,
                credential=credential,
                credential_scopes=[_AZURE_ENTRA_SCOPE],
            )
        else:
            from azure.core.credentials import AzureKeyCredential

            self._client = ChatCompletionsClient(
                endpoint=endpoint, credential=AzureKeyCredential(api_key)
            )

        self._model = model
        self._max_tokens = max_tokens
        self._messages: list = []

    def set_system(self, system: str) -> None:
        from azure.ai.inference.models import SystemMessage

        self._messages = [SystemMessage(content=system)] + [
            m for m in self._messages
            if type(m).__name__ != "SystemMessage"
        ]

    def add_user_message(self, text: str, image_path: str | None = None) -> None:
        from azure.ai.inference.models import (
            ImageContentItem,
            ImageUrl,
            TextContentItem,
            UserMessage,
        )

        if image_path:
            self._messages.append(
                UserMessage(content=[
                    TextContentItem(text=text),
                    ImageContentItem(image_url=ImageUrl(url=_data_url(image_path))),
                ])
            )
        else:
            self._messages.append(UserMessage(content=text))

    def add_tool_results(self, results: list[ToolResult]) -> None:
        from azure.ai.inference.models import ToolMessage

        for r in results:
            self._messages.append(
                ToolMessage(content=r.content, tool_call_id=r.call_id)
            )

    def complete(self, tools: list[ToolDef]) -> AssistantTurn:
        from azure.ai.inference.models import (
            AssistantMessage,
            ChatCompletionsToolDefinition,
            FunctionDefinition,
        )

        tool_specs = [
            ChatCompletionsToolDefinition(
                function=FunctionDefinition(
                    name=t.name, description=t.description, parameters=t.parameters
                )
            )
            for t in tools
        ]
        resp = self._client.complete(
            messages=self._messages,
            tools=tool_specs,
            model=self._model,
            max_tokens=self._max_tokens,
        )
        msg = resp.choices[0].message
        # Preserve the assistant turn (with tool_calls) so the following tool
        # messages match by id.
        self._messages.append(
            AssistantMessage(content=msg.content or "", tool_calls=msg.tool_calls)
        )

        calls: list[ToolCall] = []
        for tc in (msg.tool_calls or []):
            args = tc.function.arguments
            if isinstance(args, str):
                args = json.loads(args or "{}")
            calls.append(ToolCall(id=tc.id, name=tc.function.name, arguments=args))
        return AssistantTurn(text=msg.content or "", tool_calls=calls,
                             usage=_usage(resp))


def _usage(resp: object) -> Usage:
    """Read token counts off an OpenAI-style completion response."""
    u = getattr(resp, "usage", None)
    if u is None:
        return Usage(calls=1)
    _get = lambda name: getattr(u, name, 0) or 0
    return Usage(
        input_tokens=_get("prompt_tokens"),
        output_tokens=_get("completion_tokens"),
        calls=1,
    )
