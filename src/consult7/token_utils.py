"""Token estimation and thinking budget utilities for Consult7."""

from typing import Optional
from .constants import DEFAULT_OUTPUT_TOKENS, FUSION_MODEL

# Token and model constants
TOKEN_SAFETY_FACTOR = 0.9  # Safety buffer for token calculations

# Thinking/reasoning constants
MAX_REASONING_TOKENS = 31_999  # OpenRouter maximum reasoning cap (actual limit for Anthropic)

# Reasoning headroom: share of the model max output given to adaptive/effort reasoning
DYNAMIC_REASONING_RATIO = 0.50  # Use 50% of model max for dynamic reasoning

# Token estimation constants
CHARS_PER_TOKEN_REGULAR = 3.2  # Characters per token for regular text/code
CHARS_PER_TOKEN_HTML = 2.5  # Characters per token for HTML/XML
TOKEN_ESTIMATION_BUFFER = 1.1  # 10% buffer for token estimation

# Reasoning budget behavior: reasoning tokens consume the max_tokens budget
REASONING_FROM_OUTPUT = "from_output"

# OpenRouter effort level ratios (documented at openrouter.ai/docs/use-cases/reasoning-tokens)
# These represent approximate fraction of max_tokens used for reasoning
EFFORT_RATIOS = {
    "high": 0.80,  # ~80% of max_tokens for reasoning
    "medium": 0.50,  # ~50% of max_tokens for reasoning
    "low": 0.20,  # ~20% of max_tokens for reasoning
}

# Minimum recommended tokens for reasoning models (OpenAI guidance)
MIN_REASONING_BUDGET = 25_000

# Thinking/Reasoning Token Limits by Model - Officially Supported Models Only
THINKING_LIMITS = {
    # OpenAI models - use effort-based reasoning (not token counts)
    # GPT-6.3 Astra (GPTT since v3.17.0, $8/$40, 1.05M context): reasoning mandatory (`none`
    # → 400), bare ≈ medium, effort honored and monotone (84/102/220/303/813 reasoning
    # tokens low/medium/high/xhigh/max on a lattice prompt, probe 2026-12-18) — same shape
    # as GPT-6 Astra, so effort_fable: fast = bare, mid = high, think = xhigh. ZDR 200.
    "openai/gpt-6.3-astra": "effort_fable",
    # GPT-6 Astra (legacy since v3.17.0): reasoning is MANDATORY (default effort medium;
    # bare ≈ medium in probes), so the GPT "effort" profile would make mid ≡ fast. Effort honored and monotone
    # (verified low/medium/high/xhigh/max all 200; 33/45/72/105/160 reasoning tokens on a
    # moderate prompt) — reuse the effort_fable profile: fast=default, mid=high, think=xhigh.
    "openai/gpt-6-astra": "effort_fable",  # legacy
    # GPT-6.1 Terra (v3.12.0, cheap GPT, $1/$5): reasoning optional (`none` → 200 but
    # wrong answers), bare ≈ medium, effort honored (probe 2026-10-27, local/probe-terra.md)
    # — same shape as Astra, so effort_fable: fast = bare, mid = high, think = xhigh. ZDR 404.
    "openai/gpt-6.1-terra": "effort_fable",
    # Meta Muse Wonder ($4/$20, 1M context): reasoning mandatory (`none` → 400), bare ≈
    # medium, effort honored low < medium < high < xhigh ≈ max (probe 2026-11-17,
    # local/probe-muse-raw.jsonl) — effort_fable: fast = bare, mid = high, think = xhigh.
    # ZDR 200 (Google Vertex route only, which streams no reasoning text).
    "meta/muse-wonder": "effort_fable",
    # GPT-5.6 Sol: OpenRouter honors the effort scale (verified low/med/high/xhigh all 200,
    # reasoning tokens scale 457/516/942 on a hard prompt) — same shape as gpt-5.5.
    "openai/gpt-5.6-sol": "effort",  # legacy
    "openai/gpt-5.5": "effort",  # legacy
    "openai/gpt-5.4": "effort",  # legacy
    "openai/gpt-5.2": "effort",  # legacy
    # Gemini 4 Argon / 3.8 Flash / 3.1 Pro: reasoning mandatory and the bare call already
    # reasons (Argon and 3.8 Flash ≈ medium, 3.1 Pro ≈ high), so leaving fast bare and
    # sending low in mid made mid weaker than fast. effort_gemini sends an effort in every
    # mode: fast=low, mid=medium, think=high. Probed reasoning tokens low/medium/high:
    # Argon 0/450/1.2K (low skips thinking), 3.8 Flash 420/1.1K/2.7K, 3.1 Pro
    # 1.2K/1.7K/4.5K. xhigh is accepted but not above high.
    # Gemini 4 Carbon (flagship since 2026-11-10): same shape as Argon (low skips thinking,
    # bare ≈ medium, xhigh/max ≈ high, `none` → 400) but high thinks about 5x as much as
    # Argon's: 18-28K reasoning tokens on a counting question where Argon used 4.8K
    # (probe 2026-11-11). See FULL_OUTPUT_REASONING.
    "google/gemini-4-carbon": "effort_gemini",
    # Gemini 4 Neon (GEMT since v3.16.0, $3/$15, 1M context): reasoning mandatory (`none` →
    # 400), bare ≈ medium; `low` still thinks (~700 reasoning tokens) and xhigh is about 3x
    # high (probe 2026-11-20, local/probe-neon.md). v3.16.0 used effort_fable (think =
    # xhigh), but the provider stops at 65,536 completion tokens, and xhigh on a 40K-token
    # five-part review spent all of them on reasoning (finish_reason length, 65,533
    # reasoning tokens, no answer, $1.08; 2026-11-21). effort_gemini since v3.16.1:
    # fast = low, mid = medium, think = high. ZDR 200 (Google Vertex global, the only route).
    "google/gemini-4-neon": "effort_gemini",
    "google/gemini-4-argon": "effort_gemini",
    "google/gemini-3.8-flash": "effort_gemini",
    "google/gemini-3.1-pro-preview": "effort_gemini",  # legacy
    # Anthropic Claude models
    # Fable 5.1: all five native efforts accepted; honored and monotone from high up
    # (high/xhigh/max = 170/264/431 reasoning tokens); at low/medium/bare it usually skips
    # thinking. Same effort_fable profile as Fable 5 (mid=high, think=xhigh, max unexposed).
    "anthropic/claude-fable-5.1": "effort_fable",
    # Fable 5: OpenRouter DOES honor the native effort scale (verified: low/medium/high/
    # xhigh/max all accepted, unlike Opus 4.8 which is toggle-only). Two productive tiers —
    # max reserved (Anthropic + our token data: overthinking + ~2x reasoning tokens).
    "anthropic/claude-fable-5": "effort_fable",  # legacy
    # Opus 5.5 (OPUT/OPUF since v3.18.0, $4/$20, 1M context): reasoning mandatory (`none` →
    # 400), default effort high, bare ≈ high; all five efforts accepted. Honored coarsely,
    # as on Fable 5: lattice prompt low/medium/high/xhigh/max = 70/73/108/124/497 reasoning
    # tokens (repeat 77/95/77/110); counting question low 1,153, medium 931, high
    # 6,782/1,342, xhigh 2,808/1,525/2,448, bare 5,444 (probe 2026-12-18). effort_fable:
    # fast = bare, mid = high, think = xhigh. ZDR 200 (Amazon Bedrock).
    "anthropic/claude-opus-5.5": "effort_fable",
    # Opus 4.8 (legacy since v3.18.0): adaptive thinking only, reasoning.max_tokens/effort
    # ignored — use "toggle"
    "anthropic/claude-opus-4.8": "toggle",  # legacy
    "anthropic/claude-opus-4.7": "toggle",  # legacy
    "anthropic/claude-opus-4.6": 31_999,  # legacy
    "anthropic/claude-sonnet-4.6": 31_999,
    "anthropic/claude-haiku-4.5": 31_999,
    # Anthropic Claude models (legacy, still valid)
    "anthropic/claude-sonnet-4.5": 31_999,
    "anthropic/claude-opus-4.5": 31_999,
    # X-AI Grok models
    # Grok 4.7: same shape as 4.6 — effort honored low→high (3.3K/4.8K/8.0K reasoning tokens
    # on a moderate prompt), plateau at high/xhigh/max, mandatory reasoning (bare ≈ high).
    "x-ai/grok-4.7": "effort_fable",
    # Grok 4.6: effort honored coarsely (verified low/med/high/xhigh all 200; reasoning
    # tokens 350/412/612/611 on a light prompt, flat on hard ones — adaptive baseline
    # like Fable) — reuse the effort_fable profile (mid=high, think=xhigh, from_output).
    "x-ai/grok-4.6": "effort_fable",  # legacy
    # Grok 4.20: base model accepts reasoning.enabled only, no effort/max_tokens — use "toggle"
    "x-ai/grok-4.20": "toggle",  # legacy (kept: 2M context vs 4.6's 500K)
    "x-ai/grok-4": 32_000,  # legacy
    "x-ai/grok-4.1-fast": 32_000,
    "x-ai/grok-4-fast": 32_000,  # legacy
}

# How each model handles reasoning token allocation
MODEL_REASONING_BEHAVIOR = {
    # OpenAI: reasoning consumes max_tokens, effort-based (can use 50k+ tokens)
    "openai/gpt-6.3-astra": REASONING_FROM_OUTPUT,
    "openai/gpt-6-astra": REASONING_FROM_OUTPUT,  # legacy
    "openai/gpt-6.1-terra": REASONING_FROM_OUTPUT,
    "meta/muse-wonder": REASONING_FROM_OUTPUT,
    "google/gemini-4-neon": REASONING_FROM_OUTPUT,
    "openai/gpt-5.6-sol": REASONING_FROM_OUTPUT,  # legacy
    "openai/gpt-5.5": REASONING_FROM_OUTPUT,  # legacy
    "openai/gpt-5.4": REASONING_FROM_OUTPUT,  # legacy
    "openai/gpt-5.2": REASONING_FROM_OUTPUT,  # legacy
    # Anthropic: reasoning consumes max_tokens
    "anthropic/claude-fable-5.1": REASONING_FROM_OUTPUT,
    "anthropic/claude-fable-5": REASONING_FROM_OUTPUT,  # legacy
    "anthropic/claude-opus-5.5": REASONING_FROM_OUTPUT,
    "anthropic/claude-opus-4.8": REASONING_FROM_OUTPUT,  # legacy
    "anthropic/claude-opus-4.7": REASONING_FROM_OUTPUT,  # legacy
    "anthropic/claude-opus-4.6": REASONING_FROM_OUTPUT,  # legacy
    "anthropic/claude-sonnet-4.6": REASONING_FROM_OUTPUT,
    "anthropic/claude-haiku-4.5": REASONING_FROM_OUTPUT,
    "anthropic/claude-sonnet-4.5": REASONING_FROM_OUTPUT,  # legacy
    "anthropic/claude-opus-4.5": REASONING_FROM_OUTPUT,  # legacy
    # Gemini effort_gemini models: completion_tokens include reasoning
    "google/gemini-4-carbon": REASONING_FROM_OUTPUT,
    "google/gemini-4-argon": REASONING_FROM_OUTPUT,
    "google/gemini-3.8-flash": REASONING_FROM_OUTPUT,
    "google/gemini-3.1-pro-preview": REASONING_FROM_OUTPUT,  # legacy
    # Grok: reasoning from output
    "x-ai/grok-4.7": REASONING_FROM_OUTPUT,
    "x-ai/grok-4.6": REASONING_FROM_OUTPUT,  # legacy
    "x-ai/grok-4.20": REASONING_FROM_OUTPUT,  # legacy
    "x-ai/grok-4": REASONING_FROM_OUTPUT,  # legacy
    "x-ai/grok-4.1-fast": REASONING_FROM_OUTPUT,
    "x-ai/grok-4-fast": REASONING_FROM_OUTPUT,  # legacy
}

# Max output tokens by model (from OpenRouter API)
MODEL_MAX_OUTPUT = {
    "anthropic/claude-fable-5.1": 128_000,
    "anthropic/claude-fable-5": 128_000,  # legacy
    "openai/gpt-6.3-astra": 128_000,
    "openai/gpt-6-astra": 128_000,  # legacy
    "openai/gpt-6.1-terra": 128_000,
    "meta/muse-wonder": 128_000,  # /models reports 943,718; max_tokens reserves context
    # Gemini 4 Neon: /models reports 943,718 and max_tokens 128,000 is accepted, but the
    # provider stops at 65,536 completion tokens (finish_reason length, native
    # CONTINUATION, 2026-11-21).
    "google/gemini-4-neon": 65_536,
    "openai/gpt-5.6-sol": 128_000,  # legacy
    "openai/gpt-5.5": 128_000,  # legacy
    "openai/gpt-5.4": 128_000,  # legacy
    "openai/gpt-5.2": 128_000,  # legacy
    "anthropic/claude-opus-5.5": 128_000,
    "anthropic/claude-opus-4.8": 128_000,  # legacy
    "anthropic/claude-opus-4.7": 128_000,  # legacy
    "anthropic/claude-opus-4.6": 128_000,  # legacy
    "anthropic/claude-sonnet-4.6": 64_000,
    "anthropic/claude-haiku-4.5": 64_000,
    "anthropic/claude-sonnet-4.5": 64_000,  # legacy
    "anthropic/claude-opus-4.5": 64_000,  # legacy
    # Gemini 4 Carbon / Argon: OpenRouter lists 943K max output, but only the Vertex global
    # endpoint offers it; 65,536 keeps the Vertex regional endpoints eligible too.
    "google/gemini-4-carbon": 65_536,
    "google/gemini-4-argon": 65_536,
    "google/gemini-3.8-flash": 65_536,
    "google/gemini-3.1-pro-preview": 65_536,  # legacy
    # Grok 4.7 / 4.6: OpenRouter lists 450k max output, but max_tokens also reserves context
    # (openrouter.py: input room = context − max_tokens). 128k keeps the 50% reasoning
    # headroom at 64k, leaving most of the 500k context for input.
    "x-ai/grok-4.7": 128_000,
    "x-ai/grok-4.6": 128_000,  # legacy
    "x-ai/grok-4.20": 128_000,  # OpenRouter API reports null; 128k is a safe practical ceiling
    "x-ai/grok-4": 131_072,  # legacy
    "x-ai/grok-4.1-fast": 131_072,
    "x-ai/grok-4-fast": 131_072,  # legacy
}

# Models that get the full MODEL_MAX_OUTPUT as max_tokens instead of DYNAMIC_REASONING_RATIO
# of it (effort_fable: in mid/think; effort_gemini: in every mode).
# At 64K, Fable 5.1 spent the whole budget reasoning on hard proofs and wrote no answer
# (2026-10-31, $4+ per call). With 1M context, reserving 128K costs little input room. Grok 4.6/4.7 stay at 64K: 500K context, where the
# reservation would cut the input room (and the ULTRA bundle size) by 64K tokens.
# Gemini 4 Carbon: think (effort high) wrote up to 29.4K completion tokens on a counting
# question (2026-11-11), which leaves no margin under the 32,768 that Argon and Flash get.
# At 65,536 OpenRouter routes to Vertex instead of AI Studio (endpoint cap 32,768), same
# price, ZDR still available.
FULL_OUTPUT_REASONING = frozenset(
    {
        "anthropic/claude-fable-5.1",
        "anthropic/claude-fable-5",  # legacy
        "anthropic/claude-opus-5.5",
        "openai/gpt-6.3-astra",
        "openai/gpt-6-astra",  # legacy
        "openai/gpt-6.1-terra",
        "google/gemini-4-carbon",
        # Muse Wonder: think (xhigh) spent 57.9K reasoning tokens on a 45K-token referee
        # task (2026-11-17), which leaves no margin at 64K
        "meta/muse-wonder",
        # Gemini 4 Neon: the full 65,536 in every mode, as Carbon
        "google/gemini-4-neon",
    }
)

# max_tokens in fast mode for models that reason by default although fast sends no
# reasoning parameter. Muse Wonder reasons at about effort medium then; with the base
# 8,000 it spent the whole budget on reasoning (field report 2026-11-17).
FAST_MAX_TOKENS = {
    "meta/muse-wonder": 64_000,
    # Opus 5.5 reasons at about effort high in fast (5,444 reasoning tokens on one short prompt)
    "anthropic/claude-opus-5.5": 64_000,
}

# effort_gemini markers (Gemini 4 Neon / Carbon / Argon / 3.8 Flash / 3.1 Pro), sent in fast/mid/think
EFFORT_GEMINI = ("effort_gemini_low", "effort_gemini_medium", "effort_gemini_high")

# Default max output when model not in table
DEFAULT_MAX_OUTPUT = 32_000

# Untuned models (not in THINKING_LIMITS) get no reasoning parameters, but many reason
# by default. At the old 8,000-token budget such a model spent everything on reasoning
# and wrote no answer (field report 2026-11-17, meta/muse-wonder, 68K input tokens).
# They now get the output limit that OpenRouter's model list reports, capped here;
# DEFAULT_MAX_OUTPUT when the list gives none.
UNTUNED_MAX_OUTPUT = 64_000


def untuned_max_tokens(model_name: str, reported_max_output: Optional[int]) -> Optional[int]:
    """max_tokens for a model outside the tuned tables, or None for a tuned model."""
    if model_name in THINKING_LIMITS or model_name == FUSION_MODEL:
        return None
    return min(reported_max_output or DEFAULT_MAX_OUTPUT, UNTUNED_MAX_OUTPUT)


# Native PDF input (v3.12.0): approximate prompt tokens per page, by vendor
# prefix of the model ID. Measured 2026-10-27 on a dense 15-page typeset paper
# (per page: Gemini 3.8 Flash 525, GPT-6 Astra/6.1 Terra 1,518, Fable 5.1 2,565,
# Grok 4.7 2,858) and an 11-page handwritten scan (Gemini 532, Astra ~2,900).
# Gemini bills a fixed image rate per page; the others scale with page content.
# Fusion's panel includes Claude, so it takes the Claude figure.
PDF_TOKENS_PER_PAGE = {
    # Matched in order, so a model entry goes before its vendor prefix.
    # Gemini 4 Neon: 996 per typeset page (2026-11-20). Scanned pages not measured; taken
    # at the typeset figure, since Argon and 3.8 Flash billed a scan at most about their
    # typeset rate (564 vs 1,271; 532 vs 525).
    "google/gemini-4-neon": 1_000,
    "google/": 600,
    "anthropic/": 2_600,
    "x-ai/": 3_000,
    "openai/": 1_600,
    "meta/": 3_100,  # Meta route 3,088 per page; the Google Vertex route bills 786
    "openrouter/": 2_600,
}
PDF_TOKENS_PER_PAGE_DEFAULT = 2_000


def estimate_pdf_tokens(model_name: str, pages: int) -> int:
    """Prompt tokens a PDF of `pages` pages adds for this model (approximate)."""
    per_page = next(
        (t for prefix, t in PDF_TOKENS_PER_PAGE.items() if model_name.startswith(prefix)),
        PDF_TOKENS_PER_PAGE_DEFAULT,
    )
    return pages * per_page


def calculate_max_file_size(context_length: int, mode: str, model_name: str) -> int:
    """Calculate the maximum total file size in bytes based on model's context window.

    Uses generous limits - lets the API be the final arbiter if context overflows.
    There is no separate per-file limit: one file may use the whole budget.

    Args:
        context_length: Model's context window in tokens
        mode: Performance mode (fast/mid/think)
        model_name: The model name

    Returns:
        Maximum total bytes for all files together
    """
    # Reserve tokens for output
    output_reserve = DEFAULT_OUTPUT_TOKENS

    # Reserve tokens for reasoning/thinking if applicable
    thinking_budget_value = get_thinking_budget(model_name, mode)

    # Handle different thinking budget types
    if thinking_budget_value in ("effort_high", "effort_medium"):
        # OpenAI effort-based: use appropriate effort ratio
        effort_key = "high" if thinking_budget_value == "effort_high" else "medium"
        thinking_budget = int(output_reserve * EFFORT_RATIOS[effort_key])
    elif thinking_budget_value == "toggle_on":
        # Opus 4.8 / Grok 4.20: adaptive reasoning, use dynamic ratio
        thinking_budget = int(output_reserve * DYNAMIC_REASONING_RATIO)
    elif thinking_budget_value in ("effort_fable_high", "effort_fable_xhigh") + EFFORT_GEMINI:
        # effort_fable (Fable 5.x / Grok 4.6+ / GPT-6 Astra) and effort_gemini (Gemini 4
        # Neon / Carbon / Argon / 3.8 Flash / 3.1 Pro): effort honored; reasoning consumes output budget — dynamic ratio
        thinking_budget = int(output_reserve * DYNAMIC_REASONING_RATIO)
    elif thinking_budget_value is not None:
        thinking_budget = thinking_budget_value
    else:
        thinking_budget = 0

    # Calculate available tokens for input files
    # Be generous - let the API reject if truly too much
    available_tokens = context_length - output_reserve - thinking_budget

    # Ensure we have at least some capacity
    available_tokens = max(available_tokens, 10_000)  # Minimum 10k tokens

    # Convert tokens to bytes (approximately 4 bytes per token for code)
    return available_tokens * 4


def estimate_tokens(text: str) -> int:
    """Estimate tokens in text using character-based approximation.

    Args:
        text: The text to estimate tokens for

    Returns:
        Estimated number of tokens (rounded up)
    """
    # Check if text contains HTML/XML markers
    is_html = "<" in text and ">" in text

    # Use appropriate character-to-token ratio
    chars_per_token = CHARS_PER_TOKEN_HTML if is_html else CHARS_PER_TOKEN_REGULAR

    # Estimate tokens and apply buffer
    base_estimate = len(text) / chars_per_token
    buffered_estimate = base_estimate * TOKEN_ESTIMATION_BUFFER

    return int(buffered_estimate + 0.5)  # Round to nearest integer


def get_thinking_budget(model_name: str, mode: str) -> Optional[int]:
    """Get thinking tokens for a model based on mode.

    Args:
        model_name: The model name
        mode: Performance mode - "fast", "mid", or "think"

    Returns:
        Thinking token budget, a reasoning marker string ("effort_*", "toggle_on"), or None
    """
    # Get model's max thinking limit
    limit = THINKING_LIMITS.get(model_name)

    # Gemini 4 Neon / Carbon / Argon / 3.8 Flash / 3.1 Pro: an explicit effort in every mode, fast included
    if limit == "effort_gemini":
        return {"fast": "effort_gemini_low", "mid": "effort_gemini_medium"}.get(
            mode, "effort_gemini_high"
        )

    # Fast mode: no thinking
    if mode == "fast":
        return None

    if limit is None:
        # Unknown model - return None to disable thinking
        return None

    # OpenAI models use effort-based reasoning
    if limit == "effort":
        # Return different markers for mid vs think
        return "effort_medium" if mode == "mid" else "effort_high"

    # Fable 5.x / Grok 4.6+ / GPT-6 Astra: OpenRouter honors the native effort scale. Two tiers in
    # the productive band (mid=high, think=xhigh); higher levels reserved to avoid
    # overthinking and extra reasoning-token cost.
    if limit == "effort_fable":
        return "effort_fable_high" if mode == "mid" else "effort_fable_xhigh"

    # Claude Opus 4.8 / Grok 4.20: enable reasoning only (adaptive/automatic)
    # reasoning.effort and reasoning.max_tokens are ignored/unsupported
    if limit == "toggle":
        return "toggle_on"

    # Mid mode: moderate reasoning (50% of max)
    if mode == "mid":
        return limit // 2

    # Think mode: maximum reasoning budget
    if mode == "think":
        return limit

    # Unknown mode - default to fast
    return None


def calculate_reasoning_max_tokens(
    model_name: str,
    mode: str,
    thinking_budget: Optional[int],
    base_output_tokens: int,
) -> int:
    """Calculate appropriate max_tokens for a model in reasoning mode.

    Reasoning tokens consume the max_tokens budget for every tuned model.

    Args:
        model_name: The model name
        mode: Performance mode ("fast", "mid", "think")
        thinking_budget: The thinking budget value (marker string, int, or None)
        base_output_tokens: Base output tokens for non-reasoning responses

    Returns:
        Appropriate max_tokens value for the API call
    """
    # Fast mode or no thinking: use base output tokens
    if mode == "fast" or thinking_budget is None:
        return FAST_MAX_TOKENS.get(model_name, base_output_tokens)

    # Get model's reasoning behavior (default to from_output for unknown models)
    behavior = MODEL_REASONING_BEHAVIOR.get(model_name, REASONING_FROM_OUTPUT)
    model_max = MODEL_MAX_OUTPUT.get(model_name, DEFAULT_MAX_OUTPUT)

    if thinking_budget in ("effort_high", "effort_medium"):
        # OpenAI effort-based: reasoning tokens consume max_tokens budget
        # Formula from OpenRouter docs: max_tokens >= desired_output / (1 - effort_ratio)
        # high (80% reasoning): max_tokens >= 5 × desired_output
        # medium (50% reasoning): max_tokens >= 2 × desired_output
        effort_key = "high" if thinking_budget == "effort_high" else "medium"
        effort_ratio = EFFORT_RATIOS.get(effort_key, 0.50)

        # Calculate: desired_output / (1 - effort_ratio)
        # This ensures enough room for both reasoning AND the actual response
        calculated = int(base_output_tokens / (1 - effort_ratio))

        # Apply minimum recommended budget (OpenAI guidance: 25k+)
        # Cap at model max to avoid API errors
        return min(max(calculated, MIN_REASONING_BUDGET), model_max)

    elif thinking_budget == "toggle_on":
        # Opus 4.8 / Grok 4.20: adaptive/automatic reasoning — no budget knob
        # Reasoning counts toward max_tokens, so give generous headroom
        return int(model_max * DYNAMIC_REASONING_RATIO)

    elif thinking_budget in ("effort_fable_high", "effort_fable_xhigh") + EFFORT_GEMINI:
        # Fable 5.x / Grok 4.6+ / GPT-6 Astra / effort_gemini models: effort honored;
        # reasoning counts toward max_tokens. FULL_OUTPUT_REASONING models get the full
        # ceiling, the others 50% of it.
        if model_name in FULL_OUTPUT_REASONING:
            return model_max
        return int(model_max * DYNAMIC_REASONING_RATIO)

    elif isinstance(thinking_budget, int):
        # Explicit token budget
        if behavior == REASONING_FROM_OUTPUT:
            # Reasoning comes from max_tokens: need reasoning + response space
            # Cap at model max to avoid API errors
            return min(thinking_budget + base_output_tokens, model_max)
        else:
            # Dynamic or unknown: conservative allocation
            return thinking_budget + base_output_tokens

    # Fallback
    return base_output_tokens
