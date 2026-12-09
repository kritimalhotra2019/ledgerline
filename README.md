# Ledgerline

A small local service that turns an invoice email into a validated `Invoice`
object for an accounts payable (AP) coder. Inference runs on your own machine
through [Ollama](https://ollama.com). Week 1 build.

## Setup from a clean checkout

You need Python 3.11 or later, [uv](https://docs.astral.sh/uv/), and Ollama
with at least one chat model.

```bash
cd ledgerline
uv sync                    # creates .venv and installs the dependencies
cp .env.example .env
ollama list                # see which models are installed
```

Open `.env` and set `OLLAMA_MODEL` to one of the installed chat models. The
code has no default model. If your model has a thinking mode, set
`LEDGERLINE_THINK=false` for faster answers. All settings are described in
`.env.example`.

Without uv: `python -m venv .venv && source .venv/bin/activate && pip install . pytest`,
then run the commands below without the `uv run` prefix.

## Run the local service

```bash
uv run uvicorn ledgerline.app:app --port 8000
```

```bash
curl http://127.0.0.1:8000/health
# {"status":"ok"}

curl -X POST http://127.0.0.1:8000/ask -H 'Content-Type: application/json' \
  -d "$(jq -Rs '{email: ., email_id: "pine"}' samples/emails/05_pine_logistics_subtotal_mismatch.txt)"
```

| Endpoint | Behaviour |
|---|---|
| `GET /health` | Returns `{"status": "ok"}`. It never calls the model. |
| `POST /ask` | Body: `{"email": "<text>", "email_id": "<optional>"}`. Returns a schema-valid `Invoice` (HTTP 200). The headers `X-Ledgerline-Run-Id`, `X-Ledgerline-Model-Calls` and `X-Ledgerline-Stop-Reason` connect the response to the log. |

Error responses from `/ask`:

- `422`: no valid object within the call budget. The body has the raw responses and their validation errors.
- `502`: Ollama cannot be reached or returned an error.
- `503`: `OLLAMA_MODEL` is not set or not installed. The body lists the installed models.

## Process the five sample emails (one command)

```bash
uv run python scripts/run_samples.py
```

This command starts the service on a free local port, clears
`logs/latest.jsonl`, sends each email in `samples/emails/` to `POST /ask` over
HTTP, validates each returned object against the `Invoice` schema, and writes
one file per email in `runs/`. To use a service that is already running, add
`--base-url http://127.0.0.1:8000`.

## Tests

```bash
uv run pytest
```

The tests use a scripted fake model, so they do not need Ollama. They cover
the two endpoints, successful extraction, the Pine Logistics mismatch,
validation-error repair, and the call limit.

### Controlled test of the validation-failure path

With a schema-constrained model, a real validation failure is rare. This
script forces one with a fake model:

```bash
uv run python scripts/demo_validation_failure.py
```

It writes `logs/controlled_validation_failure.jsonl`. Those records have
`"controlled_test": true`, the model name `CONTROLLED-FAKE-MODEL`, and `null`
token counts and timings, because no model was called. They are kept apart
from `logs/latest.jsonl`, which holds real model calls only.

## Files

| Path | Purpose |
|---|---|
| `ledgerline/config.py` | Reads all settings from the environment. Holds the absolute limit of 3 model calls. |
| `ledgerline/schema.py` | The Pydantic `Invoice` and `LineItem` models. Structure only. |
| `ledgerline/checks.py` | Business checks in decimal arithmetic. Sets `needs_human_review` and `review_reason`. Never changes an amount. |
| `ledgerline/ollama_client.py` | Calls Ollama `/api/chat` and returns the text with Ollama's own token counts and duration. |
| `ledgerline/extractor.py` | The loop: call, validate, send errors back, stop. |
| `ledgerline/call_log.py` | Appends one JSON line per model call. |
| `ledgerline/app.py` | The FastAPI service with `/ask` and `/health`. |
| `prompts/extract_v1.md` | The extraction prompt. Loaded from this file on every request. |
| `samples/emails/` | Five synthetic invoice emails (see `samples/README.md`). |
| `scripts/run_samples.py` | The one-command sample run. |
| `scripts/demo_validation_failure.py` | The controlled validation-failure test. |
| `tests/` | Focused tests with a fake model. |
| `engagement/solution-brief.md` | One-page client brief. |
| `evals/cases.jsonl` | Empty. Evaluation cases come in a later week. |
| `logs/latest.jsonl` | One record per real model call. |
| `runs/` | One JSON output per sample email. |

## How one request works

1. `/ask` checks that `OLLAMA_MODEL` is installed (`GET /api/tags`).
2. The extractor sends the prompt and the email to the model. The `Invoice`
   JSON schema is given to Ollama as the output format.
3. The response is validated with Pydantic. Numbers are parsed as `Decimal`.
4. **Valid:** the business checks run, the result is returned, and the loop
   stops. **Invalid:** the failure is logged with the raw response, and the
   validation errors are sent back to the model for correction.
5. The loop ends when a valid object arrives or when the budget
   `min(LEDGERLINE_MAX_STEPS, 3)` is used.

### Log record (`logs/latest.jsonl`)

| Field | Meaning |
|---|---|
| `call_id`, `run_id`, `email_id`, `attempt` | Identifiers. `run_id` is one `/ask` request; `call_id` is `run_id-attempt`. |
| `model`, `prompt_version` | The model name and the prompt file name (`extract_v1`). |
| `input_tokens`, `output_tokens` | `prompt_eval_count` and `eval_count` from Ollama. `null` if Ollama gave none. |
| `latency_ms`, `model_duration_ms` | Time measured by the service around the call, and `total_duration` reported by Ollama. |
| `stop_reason` | `valid_object`, `budget_exhausted`, `model_error`, or `retry_after_validation_error` (the loop continued). |
| `model_done_reason` | Why Ollama stopped generating (`stop` or `length`). |
| `confidence`, `needs_human_review` | From the final object. `null` when the call did not produce a valid object. |
| `raw_response`, `validation_errors` | Present only on failed calls. |

## Architecture decision

**Chosen: one schema-constrained model call per attempt, Pydantic validation,
and deterministic business checks in code.**

- The model does the reading: it copies values from an unstructured email
  into a fixed structure. Ollama constrains the output to the JSON schema, so
  most responses are valid on the first call.
- Pydantic decides if the object is structurally valid. Only a structural
  failure causes a retry, and the retry carries the exact validation errors.
- Python code with `Decimal` does the arithmetic. The model is not asked to
  add numbers, and the result of the check does not depend on the model. An
  invoice with inconsistent arithmetic is a *valid object that needs human
  review*: the amounts stay as the supplier wrote them, and no retry is made
  to "balance" them. This is why the Pine Logistics flag is reliable.
- A fixed loop with a hard limit of three calls keeps cost and latency
  predictable and easy to read in the log.

**Rejected: let the model check and correct the arithmetic (one prompt that
extracts, verifies and re-asks until the numbers balance).** This approach
needs less code, but it has three faults for AP work: (1) language models make
arithmetic errors, so the check itself is unreliable; (2) a loop that retries
until the totals agree pushes the model to change the source amounts, which
hides the very error the coder must see; (3) the number of calls is not
predictable. A tool-calling agent framework was also considered and not used:
Week 1 has no tools to call, so a framework adds parts without benefit.

## Known limits

- Only the email text is read. Attachments (PDF, images) are out of scope.
- `confidence` is the model's own estimate. It is not calibrated.
- With the model used during development, the email with missing information
  still received a `subtotal` equal to the stated total, although the email
  states no subtotal. The invoice is flagged for review, but this is a good
  first case for `evals/cases.jsonl`.
