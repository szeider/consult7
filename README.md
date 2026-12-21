[![MseeP.ai Security Assessment Badge](https://mseep.net/pr/szeider-consult7-badge.png)](https://mseep.ai/app/szeider-consult7)

# Consult7 MCP Server

**Consult7** is a Model Context Protocol (MCP) server that enables AI agents to consult large context window models via [OpenRouter](https://openrouter.ai) for analyzing extensive file collections - entire codebases, document repositories, or mixed content that exceed the current agent's context limits.

## Why Consult7?

**Consult7** enables any MCP-compatible agent to offload file analysis to large context models (up to 2M tokens). Useful when:
- Agent's current context is full
- Task requires specialized model capabilities
- Need to analyze large codebases in a single query
- Want to compare results from different models

> "For Claude Code users, Consult7 is a game changer."

## How it works

**Consult7** collects files from the specific paths you provide (with optional wildcards in filenames), assembles them into a single context, and sends them to a large context window model along with your query. The result is directly fed back to the agent you are working with.

## Example Use Cases

### Quick codebase summary

* **Files:** `["/Users/john/project/src/*.py", "/Users/john/project/lib/*.py"]`
* **Query:** "Summarize the architecture and main components of this Python project"
* **Model:** `"google/gemini-3.8-flash"`
* **Mode:** `"fast"`

### Deep analysis with reasoning
* **Files:** `["/Users/john/webapp/src/*.py", "/Users/john/webapp/auth/*.py", "/Users/john/webapp/api/*.js"]`
* **Query:** "Analyze the authentication flow across this codebase. Think step by step about security vulnerabilities and suggest improvements"
* **Model:** `"anthropic/claude-opus-5.5"`
* **Mode:** `"think"`

### Generate a report saved to file
* **Files:** `["/Users/john/project/src/*.py", "/Users/john/project/tests/*.py"]`
* **Query:** "Generate a comprehensive code review report with architecture analysis, code quality assessment, and improvement recommendations"
* **Model:** `"google/gemini-4-neon"`
* **Mode:** `"think"`
* **Output File:** `"/Users/john/reports/code_review.md"`
* **Result:** Returns `"Result has been saved to /Users/john/reports/code_review.md"` plus a one-line metadata footer, instead of flooding the agent's context

## Featured: Gemini Models

Consult7 supports **Google's Gemini** family:
- **Gemini 4 Neon** (`google/gemini-4-neon`) - Flagship reasoning model, 1M context; `think` reasons long (minutes on hard questions)
- **Gemini 4 Carbon** (`google/gemini-4-carbon`) - Previous flagship, 1M context; cheaper per token, but slower in `think`
- **Gemini 4 Argon** (`google/gemini-4-argon`) - Previous flagship, 1M context; faster and cheaper per call in `think`
- **Gemini 3.8 Flash** (`google/gemini-3.8-flash`) - Fast and cheap, 1M context

**Quick mnemonics for power users:**
- **`gemt`** = Gemini 4 Neon + think (flagship reasoning)
- **`gemf`** = Gemini 3.8 Flash + fast (fast and cheap)
- **`gptt`** = GPT-6.3 Astra + think (latest GPT, effort xhigh)
- **`grot`** = Grok 4.7 + think (effort xhigh)
- **`oput`** = Claude Opus 5.5 + think (effort xhigh)
- **`fabt`** = Claude Fable 5.1 + think (deepest reasoning, effort xhigh; premium)
- **`ULTRA`** = Run GPTT, GROT, and FABT in parallel (3 frontier models)
- **`FUSE`** = Fusion: a frontier panel deliberates and a judge synthesizes, in one call

These mnemonics make it easy to reference model+mode combinations in your queries.

> **Note on Fable 5.1.** `anthropic/claude-fable-5.1` is Anthropic's most capable model but priced at a premium (2.5× Opus 5.5). It **does not replace Opus 5.5** as the everyday Claude choice for single calls. Since v3.11.0 it holds the Anthropic seat in the `ULTRA` panel (which is meant for hard questions anyway). For both models OpenRouter honors the effort scale, so `mid`/`think` map to `effort=high`/`effort=xhigh`.

## Featured: Fusion (multi-model analysis)

Consult7 supports OpenRouter's **Fusion** (`openrouter/fusion`) — a single call where a panel of frontier models (Opus, GPT, Gemini Pro) answers your query in parallel and a judge model synthesizes their responses into one answer. Reach for it on hard questions where multiple perspectives help and the cost of being wrong outweighs a few extra completions.

- **Context:** 128K — smaller than the 1M–2M single models, so it's best for hard questions on moderate input, not giant file bundles.
- **Mode → research depth:** `fast` / `mid` / `think` map the panel's web-search/fetch budget to `max_tool_calls` of 2 / 8 / 16.
- **Mnemonic:** `FUSE` = `openrouter/fusion`.

Trivial prompts answer directly (no panel); the panel fires only when the question warrants deliberation. Fusion is billed per panel run, so it costs more than a single-model call.

## Installation

### Claude Code

Simply run:

```bash
claude mcp add -s user consult7 uvx -- consult7 your-openrouter-api-key
```

### Claude Desktop

Add to your Claude Desktop configuration file:

```json
{
  "mcpServers": {
    "consult7": {
      "type": "stdio",
      "command": "uvx",
      "args": ["consult7", "your-openrouter-api-key"]
    }
  }
}
```

Replace `your-openrouter-api-key` with your actual OpenRouter API key.

No installation required - `uvx` automatically downloads and runs consult7 in an isolated environment.

## Command Line Options

```bash
uvx consult7 <api-key> [--test]
```

- `<api-key>`: Required. Your OpenRouter API key
- `--test`: Optional. Test the API connection

The model and mode are specified when calling the tool, not at startup.

## Supported Models

Consult7 supports **all 500+ models** available on OpenRouter. Below are the flagship models with optimized dynamic file size limits:

| Model | Context | Use Case |
|-------|---------|----------|
| `openai/gpt-6.3-astra` | 1M | Latest top-tier GPT, effort-based reasoning; premium price |
| `openai/gpt-6.1-terra` | 1M | Cheap GPT at an eighth of Astra's price; no ZDR |
| `google/gemini-4-neon` | 1M | **Flagship Gemini, effort-based reasoning (low/medium/high); 65,536 output tokens** |
| `google/gemini-4-carbon` | 1M | Previous Gemini flagship, cheaper per token |
| `google/gemini-4-argon` | 1M | Previous Gemini flagship, faster in `think` |
| `google/gemini-3.8-flash` | 1M | **Gemini 3.8 Flash, fast and cheap** |
| `anthropic/claude-fable-5.1` | 1M | Most capable; **premium price — reserved for hard problems** |
| `anthropic/claude-opus-5.5` | 1M | Best quality, effort-based reasoning |
| `anthropic/claude-sonnet-4.6` | 1M | Excellent reasoning, fast |
| `anthropic/claude-haiku-4.5` | 200k | Budget, very fast |
| `x-ai/grok-4.7` | 500k | Frontier Grok, effort-based reasoning |
| `x-ai/grok-4.20` | 2M | Automatic reasoning, huge context |
| `x-ai/grok-4.1-fast` | 2M | Largest context window |
| `meta/muse-wonder` | 1M | Meta Muse Wonder, effort-based reasoning; long thinking in `mid` and `think` |
| `openrouter/fusion` | 128k | Multi-model panel + judge (see Featured: Fusion) |

Superseded IDs still work with their tuned settings: `openai/gpt-6-astra`, `openai/gpt-5.6-sol`, `openai/gpt-5.5`, `x-ai/grok-4.6`, `anthropic/claude-fable-5`, `anthropic/claude-opus-4.8`, `google/gemini-3.1-pro-preview`.

**Quick mnemonics:**
- `gptt` = `openai/gpt-6.3-astra` + `think` (latest GPT, deep reasoning [effort xhigh]; premium)
- `gemt` = `google/gemini-4-neon` + `think` (Gemini 4 Neon, deep reasoning [effort high])
- `grot` = `x-ai/grok-4.7` + `think` (Grok 4.7, deep reasoning [effort xhigh]; 500K context — use `x-ai/grok-4.20` for bigger bundles)
- `oput` = `anthropic/claude-opus-5.5` + `think` (Claude Opus, deep reasoning [effort xhigh])
- `opuf` = `anthropic/claude-opus-5.5` + `fast` (Claude Opus, no effort sent; the model still reasons at its default)
- `fabt` = `anthropic/claude-fable-5.1` + `think` (Claude Fable, deepest reasoning [effort xhigh]; premium, hard problems only)
- `fabm` = `anthropic/claude-fable-5.1` + `mid` (Claude Fable, high-effort reasoning; premium)
- `gemf` = `google/gemini-3.8-flash` + `fast` (Gemini 3.8 Flash, fast and cheap)
- `ULTRA` = call GPTT, GROT, and FABT IN PARALLEL (3 frontier models for maximum insight)
- `FUSE` = `openrouter/fusion` (one call: a frontier panel deliberates, a judge synthesizes; mode sets web-research depth)

You can use any OpenRouter model ID (e.g., `deepseek/deepseek-r1-0528`). See the [full model list](https://openrouter.ai/models). File size limits are automatically calculated based on each model's context window.

## Performance Modes

- **`fast`**: No reasoning requested - quick answers, simple tasks. GPT-6.3 Astra, Grok 4.7 and Fable reason by design, so on them `fast` means their own default level (billed), shown in the footer as `reasoning: model default`. Gemini 4 Neon, 4 Carbon, 4 Argon, 3.8 Flash and 3.1 Pro get an explicit effort in every mode: `fast` = low, `mid` = medium, `think` = high
- **`mid`**: Moderate reasoning - code reviews, bug analysis
- **`think`**: Maximum reasoning - security audits, complex refactoring

**Incomplete answers:** reasoning counts toward a call's output budget, and a call is capped at 30 minutes. When one of the two limits is reached, consult7 returns what it has instead of an error. A partial answer ends with a `[TRUNCATED ...]` line that names the limit. The same line marks an answer that the provider itself ended early, for example through a content or recitation filter, and an answer whose stream broke (an upstream error or a lost connection after the first text arrived). A call that produced only reasoning starts with a `[NO ANSWER ...]` line, followed by the model's reasoning as it was streamed. With `output_file`, the confirmation line carries a warning. Such a call is billed and consult7 does not retry: split the task into smaller steps and call again.

## File Specification Rules

- **Absolute paths only**: `/Users/john/project/src/*.py`
- **Wildcards in filenames only**: `/Users/john/project/*.py` (not in directory paths)
- **Extension required with wildcards**: `*.py` not `*`
- **Mix files and patterns**: `["/path/src/*.py", "/path/README.md", "/path/tests/*_test.py"]`

**Common patterns:**
- All Python files: `/path/to/dir/*.py`
- Test files: `/path/to/tests/*_test.py` or `/path/to/tests/test_*.py`
- Multiple extensions: `["/path/*.js", "/path/*.ts"]`

**Automatically ignored:** `__pycache__`, `.env`, `secrets.py`, `.DS_Store`, `.git`, `node_modules`. Wildcards skip them; naming one explicitly is an error.

**Fail fast:** a relative or missing path, a directory, a wildcard that matches nothing, an explicitly named ignored file, a binary file (NUL bytes in the first 8 KB; `.pdf` excepted), or files over the model's size budget fail the whole call before anything is sent to the model (no cost). The error lists every problem.

**PDFs (since v3.13.0):** `.pdf` files are sent to the model as native documents through OpenRouter (the model sees the pages, including figures), next to the text files in the same call. Models that do not list file input on OpenRouter are rejected before the call. Typeset math and handwriting are read from the rendered page, not from the PDF text layer (verified on equations from a LaTeX paper and on a scanned handwritten submission). A page costs roughly 500 input tokens on Gemini (about 1,000 on Gemini 4 Neon), 1,500 on GPT and 2,500-3,000 on Claude and Grok, so for a long PDF on a premium model, convert it to text first (`pdftotext`) and send the `.txt`. PDFs have their own budget of about 24 MB of PDF files per call (32 MB once base64-encoded; scans run 1-2 MB per page); Anthropic models take at most 600 pages per request. PDFs are always forwarded natively, never through OpenRouter's OCR parsers, so no PDF leaves the chosen model's provider (this holds with `zdr` too).

**Size budget:** one total for all files together, no per-file limit: (model context − output reserve − reasoning reserve) × ~4 bytes per token, e.g. ~4 MB for 1M-context models, ~2 MB for Grok 4.7 (500K), ~8 MB for Grok 4.20 (2M). A second check on the estimated token count keeps a 10% safety margin. A size error states the budget and the total requested.

## Tool Parameters

The consultation tool accepts the following parameters:

- **files** (required): List of absolute file paths or patterns with wildcards in filenames only
- **query** (required): Your question or instruction for the LLM to process the files
- **model** (required): The LLM model to use (see Supported Models above)
- **mode** (required): Performance mode - `fast`, `mid`, or `think`
- **output_file** (optional): Absolute path to save the response to a file instead of returning it
  - The path is checked before the model is called, so a bad path costs nothing
  - If the file exists, it will be saved with `_updated` suffix (e.g., `report.md` → `report_updated.md`, then `report_updated_1.md`, ...)
  - When specified, returns `"Result has been saved to /path/to/file"` plus the metadata footer
  - Useful for generating reports, documentation, or analyses without flooding the agent's context
- **zdr** (optional): Enable Zero Data Retention routing (default: `false`)
  - When `true`, routes only to endpoints with ZDR policy (prompts not retained by provider)
  - ZDR available: GPT-6.3 Astra, Grok 4.7, Gemini 4 Neon, Carbon and Argon, Gemini 3.8 Flash, Gemini 3.1 Pro, Claude Opus 5.5 and 4.8, GPT-5, GPT-5.5, Grok 4.6
  - Not available: Claude Fable 5.1 and 5, GPT-6.1 Terra, GPT-5.6 Sol, Grok 4.20 (returns error)

## Usage Examples

### Via MCP in Claude Code

Claude Code will automatically use the tool with proper parameters:

```json
{
  "files": ["/Users/john/project/src/*.py"],
  "query": "Explain the main architecture",
  "model": "google/gemini-3.8-flash",
  "mode": "fast"
}
```

### Via Python API

```python
from consult7.consultation import consultation_impl

result = await consultation_impl(
    files=["/path/to/file.py"],
    query="Explain this code",
    model="google/gemini-3.8-flash",
    mode="fast",  # fast, mid, or think
    provider="openrouter",
    api_key="sk-or-v1-..."
)
```

## Testing

```bash
# Test OpenRouter connection
uvx consult7 sk-or-v1-your-api-key --test
```

## Uninstalling

To remove consult7 from Claude Code:

```bash
claude mcp remove consult7 -s user
```

## Version History

### v3.18.0
- **Claude Opus 5.5** (`anthropic/claude-opus-5.5`) replaces Opus 4.8 as the `oput`/`opuf` model: 1M context, $4/$20 per million tokens (Opus 4.8: $5/$25), PDF input, ZDR supported. Unlike Opus 4.8, OpenRouter passes its effort scale through, so it uses the same effort mapping as Fable: `fast` sends no effort (the model's default, high), `mid` sends `high`, `think` sends `xhigh`; output budget 128,000 tokens in `mid` and `think`, 64,000 in `fast`. Its reasoning cannot be switched off, so `opuf` reasons too.
- **Claude Opus 4.8** (`anthropic/claude-opus-4.8`) stays available with its tuned settings.

### v3.17.0
- **GPT-6.3 Astra** (`openai/gpt-6.3-astra`) replaces GPT-6 Astra as the `gptt` model, in the `ULTRA` panel and for `consult7 <key> --test`: 1M context, $8/$40 per million tokens ($16/$60 above 272K prompt tokens), PDF input, ZDR supported. Same effort mapping as GPT-6 Astra: `fast` sends no effort (the model's default, medium), `mid` sends `high`, `think` sends `xhigh`; output budget 128,000 tokens in `mid` and `think`. Its reasoning cannot be switched off. In our tests it reasoned 5 to 7 times less than GPT-6 Astra on the same counting question, at a lower price per token.
- **GPT-6 Astra** (`openai/gpt-6-astra`) stays available with its tuned settings.
- **Fixes**: Claude Haiku 4.5, Opus 4.5 and Opus 4.6 get their real output limits (64,000, 64,000 and 128,000 tokens), so `mid` and `think` leave room for the answer after the reasoning. Wildcards work in directories whose names contain `[` or `?`, a named pipe or device file is rejected before the call, a malformed PDF object stream no longer fails the call, and the 100th `_updated` file name is used.

### v3.16.1
- **Gemini 4 Neon** now uses the same effort mapping as the other Gemini models: `fast` = low, `mid` = medium, `think` = high, and an output budget of 65,536 tokens in every mode. In v3.16.0 `think` sent `xhigh` with a budget of 128,000 tokens, which OpenRouter accepts, but the provider stops at 65,536. On a 40K-token five-part review, `think` returned no answer in three of three runs: it spent all 65,536 output tokens on reasoning (about $1.08 per call). `mid` (effort high) answered the same review in about 5 minutes. A `[NO ANSWER]` or `[TRUNCATED]` line for Neon now states the true budget.

### v3.16.0
- **Gemini 4 Neon** (`google/gemini-4-neon`) is the new flagship Gemini and the `gemt` model: 1M context, $3/$15 per million tokens, PDF input (about 1,000 tokens per typeset page), ZDR supported. Unlike the other Gemini models it uses the same effort mapping as GPT-6 Astra and Fable: `fast` sends no effort (the model's default, about medium), `mid` sends `high`, `think` sends `xhigh`. Its reasoning cannot be switched off, and even its lowest effort still thinks. The output budget is 128,000 tokens in `mid` and `think` and 64,000 in `fast`. In our tests `think` took about 5 minutes on a hard counting question (about 35K reasoning tokens, $0.55), where Carbon at `think` took 7 minutes; Neon streamed its reasoning throughout, without the minutes of silence seen on Carbon.
- **Gemini 4 Carbon** stays available with its tuned settings as the cheaper Gemini ($2/$10).

### v3.15.0
- **Meta Muse Wonder** (`meta/muse-wonder`) added: 1M context, $4/$20 per million tokens, PDF input, ZDR supported. Reasoning cannot be switched off; `fast` sends no effort (the model's default, about medium), `mid` sends `high`, `think` sends `xhigh`. The output budget is 128,000 tokens in `mid` and `think` and 64,000 in `fast`. Under ZDR the model sends nothing until the answer starts, which took up to 6.5 minutes on a 45K-token task.
- **Models outside the tuned list get a larger output budget.** They now get the output limit that OpenRouter's model list reports, capped at 64,000 tokens (32,000 when the list reports none), instead of 8,000. The budget shrinks when the input needs the room, so an input that fit before still fits. Before, a model that reasons by default could spend all 8,000 tokens on reasoning and return no answer.

### v3.14.2
- **A stream that breaks returns what arrived.** When OpenRouter reports an error after the stream has started, or the connection drops, the partial answer comes back with a `[TRUNCATED]` line that names the error, and a call that had only reasoned so far returns the streamed reasoning under `[NO ANSWER]`. With `output_file` both are saved and the confirmation line carries the warning. Before, the call returned only the error. Seen on Gemini 4 Carbon: in our tests it often sent nothing for three to four minutes between its reasoning and its answer, and OpenRouter ended one stream with `Network connection lost` after 300 seconds without data from the provider. That call was not billed. consult7 does not retry: rerun the call or narrow the question.
- When nothing arrived before such an error, the message says so, and it suggests sending fewer PDFs only when PDFs were sent.
- The `mode` description states that the listed Gemini models get effort `low` in `fast`. The suggestions for an unknown model ID no longer include OpenRouter's `~` alias IDs.

### v3.14.1
- **An answer that the provider cuts off early is marked.** When a stream ends for a reason other than a normal stop, the partial answer now ends with a `[TRUNCATED]` line that names the reason, and with `output_file` the confirmation line carries the warning. Before, such an answer was returned as if it were complete. Seen on Gemini 3.8 Flash, where Google's recitation filter stopped an answer in the middle of a line (`finish_reason: error`, provider reason `RECITATION`). Found by a black-box test of v3.14.0.

### v3.14.0
- **Gemini 4 Carbon** (`google/gemini-4-carbon`) is the new flagship Gemini and the `gemt` model: 1M context, the same price as Argon ($2/$10 per million tokens), PDF input, ZDR supported. It uses the Gemini effort mapping (`fast` = low, `mid` = medium, `think` = high). In `think` it reasons several times longer than Argon: on a counting question in our tests, 18-28K reasoning tokens and 3.5-5.5 minutes, where Argon took about 5K and 1.5 minutes. It therefore gets a 65,536-token output budget in every mode (Argon and Flash: 32,768). **Gemini 4 Argon** stays available with its tuned settings as the faster and cheaper `think` option.
- **A call that runs out of output budget returns what it has.** Reasoning counts toward the output budget, and on a hard task a model can spend all of it thinking: two Fable 5.1 calls were billed more than $4 each and returned an empty response. Now an answer that was cut off comes back with a `[TRUNCATED]` marker that names the budget, and a call that wrote no answer text returns the model's streamed reasoning under a `[NO ANSWER]` marker. The same holds when the 30-minute cap is reached while the model is still reasoning. With `output_file`, the confirmation line warns that the file is incomplete.
- **Larger output budget for Claude Fable 5.x, GPT-6 Astra and GPT-6.1 Terra** in `mid` and `think`: 128K tokens instead of 64K.
- The "content too large for reasoning mode" error states the full output reservation, reasoning included.

### v3.13.1
- PDF budget stated up front: the tool description and the refusal now say about 24 MB of PDF files per call (the 32 MB limit is on the base64 payload) and that scans run 1-2 MB per page.
- A mid-stream upstream timeout error says it is transient and that consult7 does not retry, so a caller knows to rerun.
- The package and `consultation_impl` docstrings state that the MCP tool is the only supported interface; batch work is the calling agent's job (one tool call per item, `output_file` for the answers). `consult7.__version__` now reports the real version.

### v3.13.0
- **PDF input.** `.pdf` files in `files` go to the model as native documents (OpenRouter `file` content parts, native engine only, no OCR fallback). Mixed with text files in one call; page count and PDF count shown in the footer; token estimate per page by vendor; models without file input, oversized PDF payloads (32 MB base64) and more than 600 pages on Anthropic models fail before the call.
- **GPT-6.1 Terra** (`openai/gpt-6.1-terra`) added as the cheap GPT option: 1M context, $1/$5 per million tokens, effort-based reasoning (mid = high, think = xhigh), no ZDR. GPT-6 Astra stays the default GPT.

### v3.12.0
- **Gemini 4 Argon** (`google/gemini-4-argon`) is the flagship Gemini and the `gemt` model. **Gemini 3.8 Flash** (`google/gemini-3.8-flash`) replaces Gemini 3 Flash for `gemf`. Both support ZDR.
- **Gemini reasoning levels fixed.** Gemini 4 Argon, 3.8 Flash and 3.1 Pro reason even without a reasoning parameter, so the old mapping (`fast` sent nothing, `mid` sent effort low) made `mid` reason less than `fast` (about a third as much on 3.1 Pro). These models now get an explicit effort in every mode: `fast` = low, `mid` = medium, `think` = high.
- **Removed old Gemini models** from the tuned list: Gemini 3 Flash, 3.1 Flash Lite, 3 Pro (no longer on OpenRouter), 2.5 Pro and 2.5 Flash. They still run as unknown models, without reasoning parameters.
- `consult7 --help` prints usage instead of being taken as the API key. Works on Python 3.15 (dependencies relocked, unused `anthropic` dev dependency removed).

### v3.11.2
- **No per-file size limit.** The files share one total budget, so a single large file can use all of it (before, one file was capped at half the budget). Size errors report the total requested and the budget, and token errors mention the 10% safety margin.
- **Binary files fail fast** (NUL bytes in the first 8 KB) instead of being sent as garbage tokens.
- **Unknown model IDs:** when a model is not in OpenRouter's model list, errors say so, name the assumed 128K context, and suggest the closest listed IDs. Variant IDs such as `model:nitro` use the base model's context size.
- **Footer:** wall-clock `time`, the mode always shown (`[fast]` too), `zdr` shown when on. Both token estimates now use the same prompt text, and a rejected `fast` call no longer claims `reasoning disabled`.

### v3.11.1
- **Fail fast before any paid call.** A missing file in a list, a wildcard that matches nothing, an explicitly named ignored file (`.env`, `secrets.py`, ...), or files over the model's per-file or total size limit now fail the call with a clear error before anything is sent. Before, these were reported only inside the prompt (or dropped), and the paid call went through on partial input.
- **`output_file` is checked before the call.** A relative or unwritable path fails at no cost. If saving still fails after the call, the response is returned instead of being lost.
- **Errors set `isError=true`** in the MCP result, so clients and wrappers can detect failures without parsing text.
- Upstream error messages no longer include the OpenRouter account `user_id`.
- Footer: `1 file` (not `1 files`). On `fast`, models that always reason (GPT-6 Astra, Grok 4.7, Fable) show `reasoning: model default`.
- Shorter tool description (under 2,000 characters, file rules first). Claude Code truncated the old one before the file rules.

### v3.11.0
- **New ULTRA panel: GPTT + GROT + FABT** (3 models in parallel). Gemini 3.1 Pro leaves the panel (`gemt` and all Gemini models stay available); Opus 4.8 (`oput`/`opuf`) stays available but its ULTRA seat goes to Fable.
- **`gptt` → GPT-6 Astra** (`openai/gpt-6-astra`, 1M context, $10/$50 per M) — also the model used by `consult7 <key> --test`. Reasoning is mandatory on Astra, so `mid`/`think` now map to `effort=high`/`effort=xhigh` (GPT-5.6 Sol used `medium`/`high`). ZDR supported.
- **`grot` → Grok 4.7** (`x-ai/grok-4.7`, 500K context; grok 4.6 had been the default since v3.10.0). Same effort mapping (`high`/`xhigh`). ZDR supported.
- **`fabt`/`fabm` → Claude Fable 5.1** (`anthropic/claude-fable-5.1`, 1M context). Same effort mapping. ZDR not supported.
- Superseded IDs (`openai/gpt-5.6-sol`, `x-ai/grok-4.6`, `anthropic/claude-fable-5`) keep working with their previous settings.

### v3.9.0
- **New default GPT: GPT-5.6 Sol** (`openai/gpt-5.6-sol`) — the latest top-tier GPT, ~1M context / 128K output, effort-based reasoning (`mid` → `effort=medium`, `think` → `effort=high`). Replaces GPT-5.5 as the `gptt` default; GPT-5.5 stays available as a legacy model. ZDR is **not** supported on GPT-5.6 Sol (GPT-5.5 still is).
- **Grok 4.5 not added:** `x-ai/grok-4.5` is region-restricted on OpenRouter (returns a 403 "not available in your region") and could not be verified against the real API, so it was not integrated. Grok 4.20 remains the `grot` default.

### v3.8.0
- **Added Claude Fable 5** (`anthropic/claude-fable-5`) — Anthropic's most capable model, 1M context. Premium price (~2× Opus 4.8), so it's **reserved for specifically hard problems** and is **not** part of the `ULTRA` panel; it does not replace Opus 4.8 as the default Claude model. New mnemonics `fabt` (think) / `fabm` (mid). Unlike Opus 4.8 (adaptive thinking only), OpenRouter honors Fable's effort scale, so `mid`/`think` map to `effort=high`/`effort=xhigh` (`max` intentionally not exposed — it tends to overthink at ~2× token cost). ZDR not supported (Fable requires 30-day retention).
- **Response-length prompt tuned:** the system prompt now asks the model to match answer length to the task (thorough when the question needs depth, concise otherwise) instead of a blunt "be concise".

### v3.7.1
- Surface mid-stream API errors: when OpenRouter sends an error as a streaming data chunk (after the initial 200), the call now returns that error message instead of a misleading "No content received".

### v3.7.0
- Added **Fusion** (`openrouter/fusion`) — a multi-model panel plus a judge in one call; `mode` maps to web-research depth (`fast`/`mid`/`think` → `max_tool_calls` 2/8/16). New `FUSE` mnemonic.
- Upgraded Claude Opus 4.7 → **4.8** (1M context, adaptive thinking); `oput`/`opuf` now point to 4.8, and 4.7 is kept as a legacy ID.
- The response footer now reports the **call cost in USD** (from OpenRouter usage accounting), e.g. `cost: $0.0923`.

### v3.6.1
- Toggle-reasoning footer now distinguishes `mid` vs `think` for adaptive models (Opus, Grok)
- Friendlier error message when a model has no Zero Data Retention endpoint
- `output_file` return now includes the metadata footer so callers can verify what ran

### v3.6.0
- Upgraded models: GPT-5.5, Claude Opus 4.7, Grok 4.20
- Claude Opus 4.7 (1M context) uses adaptive thinking — `reasoning.enabled=true`
- Grok 4.20 (2M context) uses automatic reasoning — `reasoning.enabled=true`
- Updated mnemonics: `gptt` → GPT-5.5, `oput`/`opuf` → Claude Opus 4.7, `grot` → Grok 4.20
- Legacy model IDs still supported

### v3.5.0
- Upgraded GPT-5.2 → GPT-5.4 (~1M context)

### v3.4.0
- Upgraded models: Gemini 3.1 Pro, Claude Opus 4.6, Claude Sonnet 4.6, Grok 4.1 Fast
- Added new models: Claude Haiku 4.5, Gemini 3.1 Flash Lite
- Updated mnemonics: `gemt` → Gemini 3.1 Pro, `oput`/`opuf` → Claude Opus 4.6
- Legacy model IDs still supported

### v3.3.0
- Fixed GPT-5.2 thinking mode truncation issue (switched to streaming)
- Added `google/gemini-3-flash-preview` (Gemini 3 Flash, ultra fast)
- Updated `gemf` mnemonic to use Gemini 3 Flash
- Added `zdr` parameter for Zero Data Retention routing

### v3.2.0
- Updated to GPT-5.2 with effort-based reasoning

### v3.1.0
- Added `google/gemini-3-pro-preview` (1M context, flagship reasoning model)
- New mnemonics: `gemt` (Gemini 3 Pro), `grot` (Grok 4), `ULTRA` (parallel execution)

### v3.0.0
- Removed Google and OpenAI direct providers - now OpenRouter only
- Removed `|thinking` suffix - use `mode` parameter instead (now required)
- Clean `mode` parameter API: `fast`, `mid`, `think`
- Simplified CLI from `consult7 <provider> <key>` to `consult7 <key>`
- Better MCP integration with enum validation for modes
- Dynamic file size limits based on model context window

### v2.1.0
- Added `output_file` parameter to save responses to files

### v2.0.0
- New file list interface with simplified validation
- Reduced file size limits to realistic values

## License

MIT
