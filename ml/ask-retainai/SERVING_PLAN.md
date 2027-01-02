# Ask RetainAI — open-source LLM plan

## Honest status
Dataset expanded and fallback implemented. **No fine-tuning has
run yet** — it needs a Colab T4 session (never the production
VM/server, which stays lightweight). Gemini remains the live
primary model; if the Gemini key is turned off/removed or the
API fails, Ask now answers from the deterministic grounded
fallback instead of erroring.

## Files
- `build_dataset.py` — regenerates the dataset (seeded,
  synthetic platform knowledge only; no client data, no
  secrets, no Ask history — that requires explicit client
  consent first). Programmatic variations: 16 industries,
  entity/revenue/driver column names, English + Hinglish
  phrasings, values, workflows, tool actions (assign / launch
  saved mails / launch & approve playbooks), unseen-CSV
  missing-column refusals, empty-workspace, roles, mail,
  announcements, owner console, safety boundaries.
  Deduplicated by user+assistant pair.
- `train.jsonl` (3,043) / `eval.jsonl` (250) — chat-messages
  SFT. Note honestly: this is thousands of synthetic
  variations, not "huge" real data — quality comes from
  grounding at answer time, not dataset size alone.
- `colab_lora_finetune.ipynb` — LoRA fine-tune of
  **Qwen2.5-0.5B-Instruct** (primary target, chosen so the
  trained model can actually run on the t3.small) on Colab,
  merge + GGUF Q4 export plan, eval prompts. Optional
  Qwen2.5-1.5B only if measured host memory allows.
- `production/app/ask_fallback.py` — deterministic grounded
  fallback (live in production).

## Fallback chain (in order)
1. **Deterministic action intents** (assign top N, launch
   saved mails, launch/approve playbook, saved-mail status,
   Gmail status, file name, top-N list) — execute in code,
   exact counts, audited. No LLM involved.
2. **Gemini primary** — one platform key, live workspace
   context (`ask_context`) in the prompt.
3. **Local fine-tuned Qwen2.5-0.5B** — code path live,
   default OFF. `try_local_model()` in `ask_fallback.py` runs
   only when `ASK_LOCAL_MODEL_URL` is set (llama.cpp/Ollama
   OpenAI-compatible endpoint, model name env
   `ASK_LOCAL_MODEL_NAME`, default `ask-retainai-0.5b`).
   Turn it on only after Colab training produces weights AND
   host memory is measured. Not live today; do not claim
   otherwise. Any local-model failure falls through to step 4.
4. **Deterministic grounded fallback** (`ask_fallback.py`) —
   live now. Triggers when the Gemini key is missing/removed
   or every Gemini model call fails. Answers from live
   context only: overview numbers, high-risk, drivers,
   segments, playbooks, saved mails, assignments/stages,
   revenue at risk/saved, saveable/next-best-action, drift,
   platform how-to. Missing column/value = says so plainly,
   never invents. Covered by `tests/test_ask_fallback.py`
   (Gemini-off path tested in unit tests only; the live key
   was not touched).

## Hosting on the t3.small (memory budget, honest)
Production EC2 is a **t3.small**: 2 vCPU, 2 GiB RAM, already
running Postgres, Keycloak, API, 2 workers, Caddy/dashboard,
Valkey and Garage, with 2GB swap. A 3B model does not fit
usefully there. The 0.5B target is sized for it:

- Qwen2.5-0.5B Q4_K_M GGUF weights: ~400MB on disk/RAM.
- KV cache at 2048 context: roughly 100-200MB.
- llama.cpp server overhead: tens of MB.
- Total local-model footprint: roughly **0.5-0.7GB** — must be
  verified against measured free RAM (`free -m`,
  `docker stats`) before enabling; the existing stack has
  ballooned before (API ~1GB incident), so headroom is not
  guaranteed at all times. Cap context at 2048 and run one
  slot; Ask traffic is low and Gemini remains primary.
- Qwen2.5-1.5B Q4 (~1GB weights + KV) only if measurements
  show sustained headroom; otherwise skip it.

CPU latency expectations (2 vCPU, honest): 0.5B Q4 on CPU is
roughly 8-20 tokens/sec in llama.cpp-class serving, so a
~150-word answer takes roughly **10-30 seconds** including
prompt processing of the workspace context. That is usable as
a fallback when Gemini is off, not as the primary path —
which is exactly its place in the chain. Measure on the host
before quoting numbers to clients.

Measured snapshot 2 Jan 2027 evening: 1,905MB total,
1,036MB used, 868MB available. A 0.5-0.7GB model footprint
fits only tightly alongside the stack — re-measure under load
and consider trimming worker memory before enabling.

Deployment rule: no model container is deployed to EC2 until
weights exist and memory is measured. Code/config flag only
for now (`ASK_LOCAL_MODEL_URL`, default unset = off).

## Grounding contract (unseen data)
Every answer path receives the same live context: customers,
high-risk, revenue at risk/saved, saveable, drift, stages,
top drivers, segments, playbooks, saved mails, uploads, AI
schema. Answer only from that context; a column not in the
uploaded CSV means "not in your data", never a guessed value.
This is the RAG-style contract — structured live context
instead of document retrieval, because the "documents" are
the client's own uploaded CSV aggregates.

## Eval gate before any model switch
`eval.jsonl` (250) + notebook prompts must pass: grounded
numbers exact, unseen-column refusal, no email/key leakage,
tool intents correct, <150 words, Next action ending.
Compare side-by-side vs Gemini and vs the deterministic
fallback before routing real traffic to the fine-tuned model.

## Data rule
Future training data = platform docs + synthetic examples
only, unless a client explicitly consents to their Ask
history being used. Ask history is never shared across
organisations.
