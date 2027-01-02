# Ask RetainAI — open-source LLM plan

## Honest status
Dataset + Colab notebook are ready. **No training has run yet** —
it needs a Colab T4 session (never the production VM, which stays
lightweight). Gemini remains the live primary model.

## Files
- `build_dataset.py` — regenerates the dataset (seeded, synthetic
  platform knowledge only; no client data, no secrets, no Ask
  history — that requires explicit client consent first).
- `train.jsonl` (272) / `eval.jsonl` (30) — chat-messages SFT:
  product logic, pages, workflows, roles, mail, announcements,
  owner console, tool execution (assign / launch saved mails /
  launch & approve playbooks), grounded answers from synthetic
  live context across industries, unseen-CSV refusal examples
  (never invent values), safety boundaries.
- `colab_lora_finetune.ipynb` — QLoRA (4-bit) fine-tune of
  Qwen2.5-3B-Instruct on Colab T4, with eval prompts.

## Serving plan
1. **Now (live):** Gemini primary via one platform key.
   Deterministic intents (assign, saved mails, playbooks, top-N,
   file name) execute in code before any LLM call — exact counts,
   audited.
2. **Grounding for unseen data:** every LLM answer receives the
   live workspace context (`ask_context`: customers, high-risk,
   revenue at risk/saved, saveable, drift, top drivers, segments,
   playbooks, saved mails, uploads, AI schema). The model must
   answer only from that context; missing column/value = say so,
   never invent. This is the RAG-style contract — structured live
   context instead of document retrieval, because the "documents"
   are the client's own uploaded CSV aggregates.
3. **Later (fallback/self-host):** fine-tuned adapter served
   behind the same `/ask` contract:
   - Option A: merge adapter, quantise (AWQ/GGUF), serve with
     vLLM/llama.cpp on a GPU host only if Gemini cost/limits bite.
   - Option B: keep adapter as offline/demo model for interviews.
   - Router: deterministic intents → Gemini → (on failure/quota)
     fine-tuned model with identical context + system prompt.
4. **Eval gate before any switch:** eval.jsonl + notebook prompts
   must pass: grounded numbers exact, unseen-column refusal,
   no email/key leakage, tool intents correct, <150 words,
   Next action ending. Compare side-by-side vs Gemini answers.
5. **Data rule:** future training data = platform docs + synthetic
   examples only, unless a client explicitly consents to their
   Ask history being used. Ask history is never shared across
   organisations.

## Why this helps the resume
Shows the full LLM lifecycle honestly: SFT dataset design,
QLoRA fine-tuning, grounding/RAG contract, eval design, and a
pragmatic serving router — without claiming a trained model that
does not exist yet.
