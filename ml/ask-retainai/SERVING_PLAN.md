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
- `colab_lora_finetune.ipynb` — QLoRA (4-bit) fine-tune of
  Qwen2.5-3B-Instruct on Colab T4, with eval prompts.
- `production/app/ask_fallback.py` — deterministic grounded
  fallback (live in production).

## Fallback chain (in order)
1. **Deterministic action intents** (assign top N, launch
   saved mails, launch/approve playbook, saved-mail status,
   Gmail status, file name, top-N list) — execute in code,
   exact counts, audited. No LLM involved.
2. **Gemini primary** — one platform key, live workspace
   context (`ask_context`) in the prompt.
3. **Fine-tuned Qwen LoRA** — only when Colab training is done
   AND the adapter is hosted somewhere reachable. Not live
   today; do not claim otherwise.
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

## Hosting honesty
The production EC2 is a **t3.small** (2 vCPU, 2 GiB RAM). It
cannot serve a 3B model usefully — even 4-bit weights plus KV
cache would swap/thrash alongside Postgres, Keycloak and the
API, with multi-second-to-minute token latency. Options when
the adapter exists:
- **GPU host** (e.g. a small GPU instance or serverless GPU
  endpoint) running vLLM/llama.cpp behind the same `/ask`
  contract — real cost, only worth it if Gemini cost/limits
  bite or a client demands self-hosting.
- **CPU quantised (GGUF Q4) on a bigger instance** — possible
  for low traffic, still slow; benchmark before promising.
- **Offline/demo only** — adapter as interview proof of the
  full SFT→QLoRA→eval lifecycle.
Until one of these is actually running, step 3 is skipped and
the chain is Gemini → deterministic fallback, which is clean
and honest today.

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
