"""The tool loop. Backend-agnostic.

Shape A: the model is given find_products + annotate_image. We execute both for
real. When it calls annotate_image we run the real pin pipeline on the path the
UI owns (ignoring any path the model might invent) and harvest the annotations it
sent, which become the on-page catalog-match table.
"""
from __future__ import annotations

import json
from pathlib import Path

import config
import tools as tools_mod
from base import LLMClient, ToolResult, Usage


def make_client() -> LLMClient:
    if config.BACKEND == "anthropic":
        from llm_anthropic import AnthropicBackend

        if not config.FOUNDRY_RESOURCE:
            raise RuntimeError("FOUNDRY_RESOURCE is not set (e.g. 'cora-ffe').")
        return AnthropicBackend(
            resource=config.FOUNDRY_RESOURCE,
            model=config.MODEL,
            max_tokens=config.MAX_TOKENS,
            api_key=config.FOUNDRY_API_KEY or None,
            use_entra=config.USE_ENTRA,
        )

    if config.BACKEND == "azure":
        from llm_azure import AzureInferenceBackend

        endpoint = config.FOUNDRY_ENDPOINT
        if not endpoint:
            if not config.FOUNDRY_RESOURCE:
                raise RuntimeError(
                    "Set FOUNDRY_ENDPOINT or FOUNDRY_RESOURCE for the azure backend."
                )
            endpoint = f"https://{config.FOUNDRY_RESOURCE}.services.ai.azure.com/models"
        return AzureInferenceBackend(
            endpoint=endpoint,
            model=config.MODEL,
            max_tokens=config.MAX_TOKENS,
            api_key=config.FOUNDRY_API_KEY or None,
            use_entra=config.USE_ENTRA,
        )

    raise RuntimeError(f"Unknown LLM_BACKEND '{config.BACKEND}' (use anthropic | azure).")


def run_pipeline(client: LLMClient, image_path: str, user_prompt: str,
                 system_prompt: str, max_iters: int = 8,
                 ground_path: str | None = None) -> dict:
    """Drive the model to identify, match, and annotate. Returns a result dict.

    image_path is what the model sees (a downscaled copy is fine, cuts latency).
    ground_path is what Florence grounds against for pin placement; default to
    image_path, but pass the full-res original for the most accurate pins.
    """
    ground_path = ground_path or image_path
    client.set_system(system_prompt)
    client.add_user_message(user_prompt, image_path=image_path)

    pins: list[dict] | None = None
    width = height = 0
    find_rows: list[dict] = []
    final_text = ""
    usage = Usage()

    for _ in range(max_iters):
        turn = client.complete(tools_mod.TOOLS)
        usage += turn.usage
        final_text = turn.text or final_text

        if not turn.tool_calls:
            break

        results: list[ToolResult] = []
        for call in turn.tool_calls:
            if call.name == "find_products":
                try:
                    rows = tools_mod.run_find_products(call.arguments)
                    find_rows.extend(rows)
                    results.append(ToolResult(call.id, json.dumps(rows, default=str)))
                except Exception as exc:  # surface the error to the model, keep going
                    results.append(ToolResult(call.id, f"find_products error: {exc}",
                                              is_error=True))

            elif call.name == "annotate_image":
                anns = call.arguments.get("annotations") or []
                try:
                    data = tools_mod.run_compute_pins(ground_path, anns)
                    pins = data["pins"]
                    width, height = data["width"], data["height"]
                    results.append(ToolResult(call.id, f"Annotated {len(pins)} item(s)."))
                except Exception as exc:
                    results.append(ToolResult(call.id, f"annotate_image error: {exc}",
                                              is_error=True))

            else:
                results.append(ToolResult(call.id, f"Unknown tool '{call.name}'.",
                                          is_error=True))

        client.add_tool_results(results)

    cost = config.estimate_cost(usage.input_tokens, usage.output_tokens)
    # One line per run in the container log stream: real tokens + priced cost.
    print(
        f"[cost] model={config.MODEL} calls={usage.calls} "
        f"input_tokens={usage.input_tokens} output_tokens={usage.output_tokens} "
        f"est_usd={cost:.4f}",
        flush=True,
    )

    return {
        "text": final_text,
        "pins": pins,
        "width": width,
        "height": height,
        "find_rows": find_rows,
        "usage": usage,
        "cost": cost,
    }
