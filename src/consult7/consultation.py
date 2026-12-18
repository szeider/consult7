"""Main consultation orchestration logic for Consult7."""

import asyncio
import logging
import time
from typing import Optional

from .constants import (
    DEFAULT_CONTEXT_LENGTH,
    LLM_CALL_TIMEOUT,
    FUSION_MODEL,
    FUSION_MAX_TOOL_CALLS,
    PDF_PAGE_LIMIT_ANTHROPIC,
)
from .file_processor import (
    expand_file_patterns,
    format_content,
    save_output_to_file,
    validate_output_path,
)
from .token_utils import (
    THINKING_LIMITS,
    get_thinking_budget,
    calculate_max_file_size,
)
from .providers import PROVIDERS
from .providers.base import NO_ANSWER_TAG, estimate_input_tokens, is_truncated, pdf_page_count

logger = logging.getLogger("consult7")

NOTHING_SENT = "nothing was sent, no cost"


class ConsultationError(Exception):
    """A failed consultation. The server returns the message with isError=true."""


def plural_files(count: int) -> str:
    """Return "1 file" or "N files"."""
    return f"{count} file" if count == 1 else f"{count} files"


def pdf_summary(pdfs: list) -> str:
    """ ", 2 PDFs (31 pages)" for the size line and footer; empty without PDFs."""
    if not pdfs:
        return ""
    n, pages = len(pdfs), pdf_page_count(pdfs)
    return f", {n} PDF{'s' if n != 1 else ''} ({pages} page{'s' if pages != 1 else ''})"


def pdf_support_error(model: str, model_info: dict, pdfs: list) -> str:
    """Why these PDFs cannot go to this model, or "" if they can (fail fast).

    OpenRouter's model list says which models take files natively; others would be
    routed through paid OCR, which the explicit native engine turns into an API
    error, but the check here saves the round trip. Fusion lists only text yet
    accepts PDFs (verified 2026-10-27). Unlisted models pass; the API decides.
    """
    modalities = model_info.get("input_modalities")
    if modalities is not None and "file" not in modalities and model != FUSION_MODEL:
        listed = ", ".join(modalities) or "none"
        return (
            f"{model} does not accept PDF input (OpenRouter input modalities: {listed}). "
            f"Convert the PDF to text first (e.g. pdftotext) and send the .txt, "
            f"or use a model that lists 'file' input"
        )
    pages = pdf_page_count(pdfs)
    if model.startswith("anthropic/") and pages > PDF_PAGE_LIMIT_ANTHROPIC:
        return (
            f"{pages} PDF pages exceed Anthropic's {PDF_PAGE_LIMIT_ANTHROPIC}-page limit per "
            f"request for {model}; split the PDFs or convert them to text first"
        )
    return ""


def unlisted_model_note(model: str, model_info: dict) -> str:
    """Explain an error for a model that OpenRouter's model list does not contain."""
    if not model_info.get("unlisted"):
        return ""
    suggestions = model_info.get("suggestions") or []
    hint = f" Closest listed IDs: {', '.join(suggestions)}." if suggestions else ""
    return (
        f"\nNote: {model} is not in OpenRouter's model list, so its context size is unknown "
        f"({DEFAULT_CONTEXT_LENGTH:,} tokens assumed). Check the ID at "
        f"https://openrouter.ai/models.{hint}"
    )


def format_cost(cost: Optional[float]) -> Optional[str]:
    """Format a USD cost for the metadata footer.

    Returns a string like "$0.2745" (or more decimals for sub-cent calls),
    or None when no cost is available so the footer can omit it.
    """
    if cost is None:
        return None
    if cost <= 0:
        return "$0.00"
    if cost < 0.0001:
        return f"${cost:.6f}"  # tiny calls: keep a couple significant digits
    return f"${cost:.4f}"


async def get_model_context_info(model_name: str, provider: str, api_key: Optional[str]) -> dict:
    """Get model context information from OpenRouter API."""
    try:
        # Get provider instance (always openrouter)
        if not (provider_instance := PROVIDERS.get(provider)):
            logger.warning(f"Unknown provider '{provider}'")
            return {"context_length": DEFAULT_CONTEXT_LENGTH, "provider": provider}

        # Get model info from provider API
        info = await provider_instance.get_model_info(model_name, api_key)

        if info and "context_length" in info:
            return info

        if info and info.get("found") is False:
            return {
                "context_length": DEFAULT_CONTEXT_LENGTH,
                "provider": provider,
                "unlisted": True,
                "suggestions": info.get("suggestions", []),
            }

        # Fallback to default if no info available
        logger.warning(
            f"Could not determine context length for {model_name}, using default of 128k tokens"
        )
        return {"context_length": DEFAULT_CONTEXT_LENGTH, "provider": provider}

    except Exception as e:
        logger.error(f"Error getting model info: {e}")
        return {"context_length": DEFAULT_CONTEXT_LENGTH, "provider": provider}


async def consultation_impl(
    files: list[str],
    query: str,
    model: str,
    mode: str,
    provider: str = "openrouter",
    api_key: Optional[str] = None,
    output_file: Optional[str] = None,
    zdr: bool = False,
) -> str:
    """Implementation of the consultation tool logic.

    Internal: the MCP `consultation` tool calls this. Not a public API; the
    signature and return format change between releases without notice. Scripts
    should not import it. Batch work belongs to the calling agent: one tool call
    per item, several in parallel, with `output_file` so only the footer returns.

    Returns the response text; raises ConsultationError on failure. Every input
    problem is detected before the paid LLM call (fast fail, no partial bundles).
    """
    if output_file and (path_error := validate_output_path(output_file)):
        raise ConsultationError(f"Error: invalid output_file ({NOTHING_SENT}): {path_error}")

    # Expand file patterns; any bad, missing, ignored or unmatched entry fails the call
    file_paths, errors = expand_file_patterns(files)

    if errors:
        raise ConsultationError(
            f"Error: invalid file list ({NOTHING_SENT}):\n- " + "\n- ".join(errors)
        )

    # Get model info to calculate dynamic limits
    model_info = await get_model_context_info(model, provider, api_key)
    model_context_length = model_info.get("context_length", DEFAULT_CONTEXT_LENGTH)

    # Determine thinking mode based on mode parameter
    thinking_budget_value = get_thinking_budget(model, mode)
    thinking_mode = thinking_budget_value is not None

    if file_paths:
        # Calculate dynamic file size limits based on model's context window
        max_total_size = calculate_max_file_size(model_context_length, mode, model)

        # Format content with model-specific limits; PDFs come back separately
        content, total_size, pdfs = format_content(file_paths, errors, max_total_size)

        if pdfs and not errors and (pdf_error := pdf_support_error(model, model_info, pdfs)):
            errors.append(pdf_error)

        if errors:
            raise ConsultationError(
                f"Error: cannot send these files to {model} in {mode} mode ({NOTHING_SENT}):\n- "
                + "\n- ".join(errors)
                + unlisted_model_note(model, model_info)
            )

        # Add size info that will be part of the query
        size_info = (
            f"\n\n---\nTotal content size: {total_size:,} bytes from "
            f"{plural_files(len(file_paths))}{pdf_summary(pdfs)}"
        )

    else:
        # No files: query-only mode
        content = ""
        total_size = 0
        pdfs = []
        size_info = ""

    # Same estimate the provider makes, so both agree
    estimated_tokens = estimate_input_tokens(content + size_info, query, pdfs, model)
    token_info = f"\nEstimated tokens: ~{estimated_tokens:,}"
    if model_context_length:
        token_info += f" (Model limit: {model_context_length:,} tokens)"

    # Call appropriate LLM based on provider
    thinking_budget = None
    provider_instance = PROVIDERS.get(provider)
    if not provider_instance:
        raise ConsultationError(f"Error: Unknown provider '{provider}'")

    # Call the provider. The provider owns the real streaming budget
    # (OPENROUTER_TIMEOUT) and returns partial output on timeout; this outer
    # asyncio.timeout is only a backstop for a hang *outside* the stream loop,
    # set strictly above the provider budget so the graceful path always wins.
    start = time.monotonic()
    try:
        async with asyncio.timeout(LLM_CALL_TIMEOUT):
            response, error, thinking_budget, cost = await provider_instance.call_llm(
                content + size_info,
                query,
                model,
                api_key,
                thinking_mode,
                thinking_budget_value,
                zdr,
                mode,
                pdfs=pdfs,
            )
    except asyncio.TimeoutError:
        backstop_mins = LLM_CALL_TIMEOUT / 60
        raise ConsultationError(
            f"Error: Request timed out after {LLM_CALL_TIMEOUT:.0f} seconds "
            f"(~{backstop_mins:.0f} minutes) at the outer backstop - "
            f"the model or API may be hanging.\n\n"
            f"Collected {plural_files(len(file_paths))} ({total_size:,} bytes){token_info}"
        )

    # Add reasoning budget info if applicable (even for errors)
    if thinking_budget is None and mode == "fast" and THINKING_LIMITS.get(model) == "effort_fable":
        # No reasoning param is sent, but these models reason by default (GPT-6 Astra
        # medium, Grok 4.7 about high, Fable adaptive), and the reasoning tokens are billed
        token_info += ", reasoning: model default (fast sends no effort; cannot be disabled)"
    elif thinking_budget is not None:
        if thinking_budget == -1:
            # OpenAI effort=high
            token_info += ", reasoning: effort=high"
        elif thinking_budget == -2:
            # OpenAI effort=medium
            token_info += ", reasoning: effort=medium"
        elif thinking_budget == -5:
            # Opus 4.8 / Grok 4.20: adaptive reasoning, enabled only.
            # Model ignores effort/max_tokens, so mid and think produce identical API calls.
            if mode == "mid":
                token_info += ", reasoning: adaptive (model ignores effort; mid ≡ think)"
            else:
                token_info += ", reasoning: adaptive (model ignores effort/budget)"
        elif thinking_budget == -6:
            # effort_fable (Fable 5.x / Grok 4.6+ / GPT-6 Astra) effort=high (mid tier)
            token_info += ", reasoning: effort=high"
        elif thinking_budget == -7:
            # effort_fable effort=xhigh (think tier; higher levels reserved)
            token_info += ", reasoning: effort=xhigh"
        elif thinking_budget in (-8, -9, -10):
            # effort_gemini (Gemini 4 Neon / Carbon / Argon / 3.8 Flash / 3.1 Pro): fast/mid/think = low/medium/high
            token_info += f", reasoning: effort={('low', 'medium', 'high')[-8 - thinking_budget]}"
        elif thinking_budget > 0:
            # Calculate percentage of maximum possible reasoning tokens
            from .token_utils import MAX_REASONING_TOKENS

            # Determine max reasoning based on model's limit in THINKING_LIMITS
            model_limit = THINKING_LIMITS.get(model)
            if isinstance(model_limit, int):
                max_reasoning = model_limit
            else:
                max_reasoning = MAX_REASONING_TOKENS  # Default fallback

            percentage = (thinking_budget / max_reasoning) * 100
            token_info += (
                f", reasoning budget: {thinking_budget:,} tokens ({percentage:.1f}% of max)"
            )
        else:
            token_info += ", reasoning disabled (insufficient context)"

    # Fusion runs a multi-model panel + judge instead of single-model reasoning;
    # report the panel and the mode-derived research-depth budget.
    if model == FUSION_MODEL:
        tool_calls = FUSION_MAX_TOOL_CALLS.get(mode, 8)
        token_info += (
            f", fusion: Quality panel (opus+gpt+gemini-pro) + judge, max_tool_calls={tool_calls}"
        )

    # Report the call's USD cost (from OpenRouter usage accounting) when available
    if (cost_str := format_cost(cost)) is not None:
        token_info += f", cost: {cost_str}"
    token_info += f", time: {time.monotonic() - start:.1f}s"

    if error:
        raise ConsultationError(
            f"Error calling {provider} LLM: {error}"
            f"{unlisted_model_note(model, model_info)}\n\n"
            f"Collected {plural_files(len(file_paths))} ({total_size:,} bytes){token_info}"
        )

    mode_str = f" [{mode}, zdr]" if zdr else f" [{mode}]"
    metadata_footer = (
        f"Processed {plural_files(len(file_paths))} ({total_size:,} bytes{pdf_summary(pdfs)}) "
        f"with {model}{mode_str} ({provider}){token_info}"
    )

    # Handle output file if specified
    if output_file:
        # Save just the LLM response (without the metadata)
        save_path, save_error = save_output_to_file(response, output_file)

        if save_error:
            # The path was checked before the call, so this is rare (e.g. the
            # directory changed meanwhile). Keep the paid-for answer.
            raise ConsultationError(
                f"Error saving output: {save_error}\n"
                f"The response is returned below instead.\n\n"
                f"{response}\n\n---\n{metadata_footer}"
            )

        # The caller sees only this confirmation, so say when the file holds no
        # complete answer (the marker itself is in the file)
        if response.startswith(NO_ANSWER_TAG):
            warning = (
                "\nWarning: no answer was produced. The file holds only the model's "
                "reasoning; the marker at its top says why."
            )
        elif is_truncated(response):
            warning = "\nWarning: the answer is incomplete; the marker at its end says why."
        else:
            warning = ""

        # Confirmation + metadata footer so the caller can see what actually ran
        return f"Result has been saved to {save_path}{warning}\n\n---\n{metadata_footer}"

    # Normal mode: return full response with metadata
    return f"{response}\n\n---\n{metadata_footer}"
