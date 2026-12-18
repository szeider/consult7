"""OpenRouter provider implementation for Consult7."""

import asyncio
import difflib
import json
import logging
from typing import Optional, Sequence, Tuple
import httpx

from .base import (
    BaseProvider,
    build_messages,
    estimate_input_tokens,
    no_answer_response,
    process_llm_response,
    truncated_marker,
)
from ..file_processor import PdfFile
from ..constants import (
    OPENROUTER_URL,
    MODELS_URL,
    DEFAULT_CONTEXT_LENGTH,
    DEFAULT_OUTPUT_TOKENS,
    SMALL_OUTPUT_TOKENS,
    SMALL_MODEL_THRESHOLD,
    DEFAULT_TEMPERATURE,
    OPENROUTER_TIMEOUT,
    API_FETCH_TIMEOUT,
    FUSION_MODEL,
    FUSION_MAX_TOOL_CALLS,
)
from ..token_utils import (
    TOKEN_SAFETY_FACTOR,
    EFFORT_GEMINI,
    calculate_reasoning_max_tokens,
    untuned_max_tokens,
)

logger = logging.getLogger("consult7")


def strip_account_id(body_text: str) -> str:
    """Drop OpenRouter's account user_id from an error body before it reaches the caller."""
    try:
        body = json.loads(body_text)
    except ValueError:
        return body_text
    if isinstance(body, dict) and "user_id" in body:
        body.pop("user_id")
        return json.dumps(body, ensure_ascii=False)
    return body_text


class OpenRouterProvider(BaseProvider):
    """OpenRouter provider implementation."""

    async def get_model_info(self, model_name: str, api_key: Optional[str]) -> Optional[dict]:
        """Get model information from OpenRouter API."""
        if not api_key:
            return None

        headers = {
            "Authorization": f"Bearer {api_key}",
        }

        try:
            async with httpx.AsyncClient() as client:
                response = await client.get(MODELS_URL, headers=headers, timeout=API_FETCH_TIMEOUT)

                if response.status_code != 200:
                    logger.warning(f"Could not fetch model info: {response.status_code}")
                    return None

                models = response.json().get("data", [])
                by_id = {m.get("id"): m for m in models}
                # Variant IDs (e.g. ":nitro", ":free") are often not listed; fall back
                # to the base model for context size
                model_info = by_id.get(model_name) or by_id.get(model_name.split(":")[0])
                if model_info:
                    # Return in consistent format
                    return {
                        "context_length": model_info.get("context_length", DEFAULT_CONTEXT_LENGTH),
                        # The limit sits under top_provider (None when not reported)
                        "max_output_tokens": (model_info.get("top_provider") or {}).get(
                            "max_completion_tokens"
                        ),
                        "provider": "openrouter",
                        "pricing": model_info.get("pricing"),
                        # "file" here means the model takes PDFs natively (v3.12.0)
                        "input_modalities": (model_info.get("architecture") or {}).get(
                            "input_modalities"
                        ),
                        "raw_info": model_info,  # Keep full info for debugging
                    }

                # Model not found in list: tell the caller (fetch succeeded) and
                # suggest close IDs, instead of the None that means "fetch failed"
                logger.warning(f"Model '{model_name}' not found in OpenRouter models list")
                # "~..." IDs are auto-upgrading aliases without tuned settings: not suggested
                ids = [i for i in by_id if i and not i.startswith("~")]
                return {
                    "found": False,
                    "suggestions": difflib.get_close_matches(model_name, ids, n=3, cutoff=0.6),
                }

        except Exception as e:
            logger.warning(f"Error fetching model info: {e}")
            return None

    async def call_llm(
        self,
        content: str,
        query: str,
        model_name: str,
        api_key: str,
        thinking_mode: bool = False,
        thinking_budget: Optional[int] = None,
        zdr: bool = False,
        mode: str = "fast",
        pdfs: Sequence[PdfFile] = (),
    ) -> Tuple[str, Optional[str], Optional[int], Optional[float]]:
        """Call OpenRouter API with the content and query.

        Returns:
            Tuple of (response, error, reasoning_budget_used, cost_usd).
            cost_usd is the call's cost in USD from OpenRouter's usage accounting,
            or None if unavailable (e.g. on errors before the request completes).
        """
        if not api_key:
            return (
                "",
                "No API key provided for OpenRouter. Start consult7 with your key: "
                "`consult7 sk-or-v1-...` (in an MCP client config, the key is the first entry "
                "of args after consult7).",
                None,
                None,
            )

        # Get model context info
        try:
            model_info = await self.get_model_info(model_name, api_key)
            if not model_info:
                model_info = {"context_length": DEFAULT_CONTEXT_LENGTH}
            context_length = model_info.get("context_length", DEFAULT_CONTEXT_LENGTH)
        except Exception as e:
            return "", str(e), None, None

        # Estimate tokens for the input (PDF pages counted per vendor rate)
        system_msg, user_msg = build_messages(content, query, pdfs)
        estimated_tokens = estimate_input_tokens(content, query, pdfs, model_name)

        # Base output token limit
        base_max_output_tokens = (
            DEFAULT_OUTPUT_TOKENS if context_length > SMALL_MODEL_THRESHOLD else SMALL_OUTPUT_TOKENS
        )

        # Track reasoning type for API call formatting
        uses_effort_reasoning = thinking_budget in ("effort_high", "effort_medium")
        uses_toggle_reasoning = thinking_budget == "toggle_on"
        uses_effort_fable = thinking_budget in ("effort_fable_high", "effort_fable_xhigh")
        uses_effort_gemini = thinking_budget in EFFORT_GEMINI

        # Calculate max_tokens using model-aware reasoning budget calculation
        # (reasoning consumes the max_tokens budget for every tuned model)
        mode_for_calc = "think" if thinking_mode else "fast"
        max_output_tokens = calculate_reasoning_max_tokens(
            model_name, mode_for_calc, thinking_budget, base_max_output_tokens
        )
        # Untuned model: the reported output limit instead of the 8,000 default
        untuned = untuned_max_tokens(model_name, model_info.get("max_output_tokens"))
        if untuned is not None:
            # Shrink it to what the input leaves free, so that the larger budget never
            # rejects an input that the base budget accepts (small-context models)
            fits = context_length - int(estimated_tokens / TOKEN_SAFETY_FACTOR) - 1
            max_output_tokens = max(max_output_tokens, min(untuned, fits))
        # When the model list is unavailable the context falls back to 128K, which a
        # full-ceiling budget (128K) would fill entirely; keep half of it for input
        max_output_tokens = min(max_output_tokens, context_length // 2)

        # Track actual reasoning budget for reporting (0 for effort/enabled/toggle modes)
        if thinking_budget in (
            "effort_high",
            "effort_medium",
            "toggle_on",
            "effort_fable_high",
            "effort_fable_xhigh",
            *EFFORT_GEMINI,
        ):
            reasoning_budget_actual = 0
        elif isinstance(thinking_budget, int):
            reasoning_budget_actual = thinking_budget
        else:
            reasoning_budget_actual = 0

        # Calculate available input space with reasoning reserved upfront
        available_for_input = int((context_length - max_output_tokens) * TOKEN_SAFETY_FACTOR)

        # Check against adjusted limit
        if estimated_tokens > available_for_input:
            if thinking_mode:
                # Check if it would fit without reasoning
                available_without_reasoning = int(
                    (context_length - DEFAULT_OUTPUT_TOKENS) * TOKEN_SAFETY_FACTOR
                )
                if estimated_tokens > available_without_reasoning:
                    # Too large even without reasoning
                    return (
                        "",
                        (
                            f"Content too large for model: ~{estimated_tokens:,} tokens estimated, "
                            f"but model {model_name} has only ~{available_without_reasoning:,} tokens available "
                            f"even without reasoning mode "
                            f"(context: {context_length:,}, output: {DEFAULT_OUTPUT_TOKENS:,}, "
                            f"then a 10% safety margin). "
                            f"Try reducing file count/size or using a model with larger context."
                        ),
                        None,
                        None,
                    )
                else:
                    # Only too large because of reasoning
                    return (
                        "",
                        (
                            f"Content too large for reasoning mode: ~{estimated_tokens:,} tokens estimated, "
                            f"but only ~{available_for_input:,} tokens available with reasoning "
                            f"(~{available_without_reasoning:,} available without reasoning). "
                            f"Context: {context_length:,}, output incl. reasoning: {max_output_tokens:,}, "
                            f"then a 10% safety margin. "
                            f"Try mode='fast'."
                        ),
                        None,
                        None,
                    )
            else:
                return (
                    "",
                    (
                        f"Content too large: ~{estimated_tokens:,} tokens estimated, "
                        f"but model {model_name} has only ~{available_for_input:,} tokens available for input "
                        f"(total limit: {context_length:,}, reserved for output: {max_output_tokens:,}, "
                        f"then a 10% safety margin). "
                        f"Try using a model with larger context or reducing file count/size."
                    ),
                    None,
                    None,
                )

        headers = {
            "Authorization": f"Bearer {api_key}",
            "HTTP-Referer": "https://github.com/consult7",
            "X-Title": "Consult7 MCP Server",
        }

        messages = [
            {"role": "system", "content": system_msg},
            {"role": "user", "content": user_msg},
        ]

        data = {
            "model": model_name,
            "messages": messages,
            "temperature": DEFAULT_TEMPERATURE,
            "max_tokens": max_output_tokens,
            "stream": True,  # Use streaming to prevent timeout truncation
            "usage": {"include": True},  # Ask OpenRouter to report the call cost (USD)
        }

        # Add Zero Data Retention routing if requested
        if zdr:
            data["provider"] = {"zdr": True}

        # OpenRouter Fusion: multi-model deliberation with a judge.
        # Inject the fusion plugin with the default "Quality" panel (analysis_models/model
        # left unset). Fusion runs its own panel + judge, so we never add reasoning params;
        # instead mode maps to max_tool_calls, the per-step web-search/fetch depth budget.
        if model_name == FUSION_MODEL:
            data["plugins"] = [
                {
                    "id": "fusion",
                    "max_tool_calls": FUSION_MAX_TOOL_CALLS.get(mode, 8),
                }
            ]

        # PDFs (v3.12.0): name the native engine explicitly. Without it OpenRouter
        # silently falls back to paid Mistral OCR on a route without native PDF
        # support, even with provider.zdr=true (verified 2026-10-27); with it such
        # a route fails (502) instead. On native routes it changes nothing.
        if pdfs:
            data.setdefault("plugins", []).append(
                {"id": "file-parser", "pdf": {"engine": "native"}}
            )

        # Add reasoning mode if thinking_mode is enabled
        if thinking_mode:
            if uses_effort_reasoning:
                # OpenAI models: use effort level based on mode
                effort_level = "high" if thinking_budget == "effort_high" else "medium"
                data["reasoning"] = {"effort": effort_level}
            elif uses_toggle_reasoning:
                # Claude Opus 4.8 / Grok 4.20: adaptive/automatic reasoning — enable only
                # reasoning.effort and reasoning.max_tokens are ignored/unsupported
                data["reasoning"] = {"enabled": True}
            elif uses_effort_fable:
                # Fable 5.x / Grok 4.6+ / GPT-6 Astra: OpenRouter honors the native effort
                # scale (unlike Opus 4.8 / Grok 4.20, which are toggle-only). Two tiers in the
                # productive band; higher levels reserved (overthinking + extra cost).
                effort_level = "high" if thinking_budget == "effort_fable_high" else "xhigh"
                data["reasoning"] = {"effort": effort_level}
            elif uses_effort_gemini:
                # Gemini 4 Neon / Carbon / Argon / 3.8 Flash / 3.1 Pro: effort in every mode (fast=low, mid=medium,
                # think=high), since the bare call already reasons at medium or more
                data["reasoning"] = {"effort": thinking_budget.removeprefix("effort_gemini_")}
            else:
                # Older Anthropic and others: use max_tokens
                data["reasoning"] = {"max_tokens": reasoning_budget_actual}

        # Reasoning-budget value to report back, computed once so the normal and
        # timeout-partial return paths agree (markers: -1/-2 OpenAI effort high/med,
        # (-3/-4 retired: old Gemini 3 profile), -5 Opus 4.8 / Grok 4.20 adaptive enabled,
        # -6/-7 effort_fable (Fable 5.x / Grok 4.6+ / GPT-6 Astra) effort high/xhigh,
        # -8/-9/-10 effort_gemini (Gemini 4 Neon / Carbon / Argon / 3.8 Flash / 3.1 Pro) effort low/medium/high;
        # an int for token-based reasoning; None when not in thinking mode).
        if thinking_mode and uses_effort_reasoning:
            budget_return = -1 if thinking_budget == "effort_high" else -2
        elif thinking_mode and uses_toggle_reasoning:
            budget_return = -5
        elif thinking_mode and uses_effort_fable:
            budget_return = -6 if thinking_budget == "effort_fable_high" else -7
        elif thinking_mode and uses_effort_gemini:
            budget_return = -8 - EFFORT_GEMINI.index(thinking_budget)
        else:
            budget_return = reasoning_budget_actual if thinking_mode else None

        collected_content = []
        # Streamed reasoning text (delta.reasoning; Fable sends a summary of its thinking).
        # Kept so that a paid call that never reaches its answer returns something.
        collected_reasoning = []
        finish_reason = None
        native_finish_reason = None  # the provider's own reason, e.g. Gemini "RECITATION"
        cost = None  # USD cost, captured from the final usage chunk
        timed_out = False
        # Set when the stream breaks after it started (error chunk or lost connection).
        # What streamed until then is returned under a marker, as for the time cap.
        stream_error = None
        stream_error_hint = ""

        try:
            # Stream to keep the connection alive during long reasoning (prevents
            # proxy/server truncation). asyncio.timeout caps total wall-clock so
            # that on timeout we keep whatever streamed (collected_content) instead
            # of discarding it; the httpx timeout guards a byte-silent connection.
            async with asyncio.timeout(OPENROUTER_TIMEOUT), httpx.AsyncClient() as client:
                async with client.stream(
                    "POST",
                    OPENROUTER_URL,
                    headers=headers,
                    json=data,
                    timeout=OPENROUTER_TIMEOUT,
                ) as response:
                    if response.status_code != 200:
                        # Read error response body
                        error_body = await response.aread()
                        body_text = strip_account_id(error_body.decode())

                        # Friendlier wrapper for ZDR no-endpoint failures
                        if (
                            zdr
                            and response.status_code == 404
                            and "data policy" in body_text.lower()
                        ):
                            return (
                                "",
                                (
                                    f"Zero Data Retention not available for model '{model_name}'. "
                                    "No OpenRouter endpoint for this model meets the ZDR policy. "
                                    "Retry with zdr=false, or pick a ZDR-supported model "
                                    "(e.g. google/gemini-4-neon, anthropic/claude-opus-4.8). "
                                    f"Raw upstream response: {body_text}"
                                ),
                                None,
                                None,
                            )

                        return (
                            "",
                            f"API error: {response.status_code} - {body_text}",
                            None,
                            None,
                        )

                    # Process SSE stream
                    async for line in response.aiter_lines():
                        if not line:
                            continue

                        # SSE format: "data: {...}" or "data: [DONE]"
                        if line.startswith("data: "):
                            data_str = line[6:]  # Remove "data: " prefix

                            if data_str == "[DONE]":
                                break

                            try:
                                chunk = json.loads(data_str)

                                # Capture cost from the usage chunk (sent near the
                                # end of the stream, often with an empty choices list)
                                usage = chunk.get("usage")
                                if usage and isinstance(usage.get("cost"), (int, float)):
                                    cost = usage["cost"]

                                # A mid-stream error arrives as a data chunk with a
                                # top-level "error" key (after the initial 200). Stop
                                # reading (fast fail, no retry) and keep what streamed.
                                # Probe 2026-11-11: OpenRouter ended a Gemini 4 Carbon
                                # stream with 502 "Network connection lost." 300 s after
                                # the provider's last chunk (Carbon goes silent between
                                # its last reasoning chunk and its answer, 170-210 s in
                                # the calls that succeeded). That call was not billed.
                                error_obj = chunk.get("error")
                                if error_obj:
                                    is_dict = isinstance(error_obj, dict)
                                    err_msg = (
                                        error_obj.get("message", str(error_obj))
                                        if is_dict
                                        else str(error_obj)
                                    )
                                    stream_error = f"API error (mid-stream): {err_msg}"
                                    code = error_obj.get("code") if is_dict else None
                                    if code in (502, 503, 504, 524) or "timeout" in err_msg.lower():
                                        advice = (
                                            "send fewer PDFs"
                                            if pdfs
                                            else "narrow the question or lower the mode"
                                        )
                                        stream_error_hint = (
                                            " (nothing was received before the upstream "
                                            "failure; it is usually transient and consult7 "
                                            f"does not retry: rerun the call, or {advice})"
                                        )
                                    break

                                # Extract content from delta
                                if "choices" in chunk and chunk["choices"]:
                                    choice = chunk["choices"][0]
                                    delta = choice.get("delta", {})
                                    chunk_content = delta.get("content", "")
                                    if isinstance(chunk_content, str) and chunk_content:
                                        collected_content.append(chunk_content)
                                    chunk_reasoning = delta.get("reasoning")
                                    if isinstance(chunk_reasoning, str) and chunk_reasoning:
                                        collected_reasoning.append(chunk_reasoning)

                                    # Track finish_reason
                                    if choice.get("finish_reason"):
                                        finish_reason = choice["finish_reason"]
                                    if choice.get("native_finish_reason"):
                                        native_finish_reason = choice["native_finish_reason"]

                            except json.JSONDecodeError:
                                # Skip malformed chunks
                                continue

        except (asyncio.TimeoutError, httpx.TimeoutException):
            # Total budget elapsed, or the connection stalled with no bytes. Keep
            # the partial buffer — fall through to the partial-return path below.
            timed_out = True
        except Exception as e:
            # Includes a connection that drops mid-stream: keep what streamed
            stream_error = f"Error calling API: {e}"

        # Combine all chunks
        full_response = "".join(collected_content)
        reasoning_text = "".join(collected_reasoning)
        # Whitespace alone (e.g. a lone "\n" delta) is no answer; keep the reasoning then
        has_answer = bool(full_response.strip())

        # The stream broke: return what arrived under a marker; a bare error only if
        # nothing arrived
        if stream_error:
            rerun = "rerun the call (consult7 does not retry) or narrow the question."
            if has_answer:
                marker = truncated_marker(
                    f"The stream broke before the answer was complete ({stream_error}); "
                    f"the text above is what streamed before that",
                    rerun.capitalize(),
                )
                return (process_llm_response(full_response) + marker, None, budget_return, cost)
            if reasoning_text:
                cause = f"the stream broke before the model wrote an answer ({stream_error})"
                return (
                    no_answer_response(cause, reasoning_text, billed=False, advice=rerun),
                    None,
                    budget_return,
                    cost,
                )
            return "", f"{stream_error}{stream_error_hint}", None, cost

        # Timed out: return the partial stream with a clear marker instead of a
        # bare error (usually still useful, and already billed upstream). cost is
        # normally None here because the usage chunk arrives at stream end.
        if timed_out:
            budget_mins = OPENROUTER_TIMEOUT / 60
            if has_answer:
                marker = truncated_marker(
                    f"Exceeded the {OPENROUTER_TIMEOUT:.0f}s (~{budget_mins:.0f} min) wall-clock "
                    f"cap; the text above is what streamed before the cap",
                    "For FUSION, retry with a single model (e.g. openai/gpt-6.3-astra, "
                    "google/gemini-4-neon) or split the question.",
                )
                return (process_llm_response(full_response) + marker, None, budget_return, cost)
            if reasoning_text:
                cause = (
                    f"the call hit the {OPENROUTER_TIMEOUT:.0f}s (~{budget_mins:.0f} min) "
                    f"wall-clock cap while the model was still reasoning"
                )
                return (no_answer_response(cause, reasoning_text), None, budget_return, cost)
            return (
                "",
                (
                    f"Request timed out after {OPENROUTER_TIMEOUT:.0f} seconds "
                    f"(~{budget_mins:.0f} minutes) with no content received. The model may be "
                    f"overloaded. For FUSION, retry with a single model or split the question."
                ),
                None,
                cost,
            )

        # finish_reason "length": the output budget ran out. Reasoning counts toward
        # max_tokens and cannot be capped next to an effort level (OpenRouter 400: only
        # one of reasoning.effort and reasoning.max_tokens), so on a hard task the model
        # can spend the whole budget thinking and never start its answer (2026-10-31:
        # two Fable 5.1 calls billed $4+ each and returned an empty response).
        budget = f"max_tokens = {max_output_tokens:,}, reasoning included"
        if finish_reason == "length":
            if has_answer:
                marker = truncated_marker(
                    f"The model reached its output budget ({budget}) before finishing",
                    "Ask for a shorter answer or split the task.",
                )
                return (process_llm_response(full_response) + marker, None, budget_return, cost)
            cause = (
                f"the model spent its whole output budget ({budget}) on reasoning and "
                f"stopped before writing an answer"
            )
            if reasoning_text:
                return (no_answer_response(cause, reasoning_text), None, budget_return, cost)
            return (
                "",
                (
                    f"No answer: {cause}, and no reasoning text was streamed. The call is "
                    f"billed. Split the task into smaller steps."
                ),
                None,
                cost,
            )

        stop_detail = f"finish_reason={finish_reason}"
        if native_finish_reason and native_finish_reason != finish_reason:
            stop_detail += f", provider reason {native_finish_reason}"

        if not has_answer:
            if reasoning_text:
                cause = f"the stream ended ({stop_detail}) without answer text"
                no_answer = no_answer_response(cause, reasoning_text, billed=bool(cost))
                return (no_answer, None, budget_return, cost)
            reason = f", {stop_detail}" if finish_reason else ""
            return "", f"No content received from API (empty response{reason})", None, cost

        llm_response = process_llm_response(full_response)

        # Any end other than a normal stop means the provider cut the answer off, e.g.
        # finish_reason "error" with Gemini's RECITATION filter, which stopped a Flash answer
        # in the middle of a line (2026-11-11), or "content_filter". Mark it like the other
        # partial answers instead of returning it as complete.
        if finish_reason not in (None, "stop", "tool_calls"):
            logger.warning(f"Response ended early: {stop_detail}")
            llm_response += truncated_marker(
                f"The provider ended the answer early ({stop_detail}); the text above is "
                f"what streamed before that",
                "Rephrase the request or split the task.",
            )

        return (llm_response, None, budget_return, cost)
