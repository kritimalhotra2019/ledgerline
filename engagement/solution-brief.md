# Ledgerline: Solution Brief (Week 1)

## Problem

Supplier invoices arrive as emails in many formats and languages. An accounts
payable (AP) coder reads each email and types the supplier, invoice number,
date, currency, line items and totals into the accounting system. This work is
slow and repetitive, and typing errors and arithmetic errors in supplier
invoices can pass unnoticed.

## User

The **AP coder**. The coder stays responsible for every invoice. Ledgerline
prepares the data; the coder checks it, approves it and posts it.

## Workflow

1. The coder (or a mail rule) sends the text of an invoice email to `POST /ask`.
2. A local model, run by Ollama on the client's own machine, extracts the
   invoice into a fixed structure. No invoice data leaves the machine.
3. The service validates the structure. If it is invalid, the service sends the
   errors back to the model, with a maximum of three model calls.
4. The service checks the arithmetic with decimal numbers. It never changes an
   amount. If the numbers do not agree, or data is missing, or confidence is
   low, it sets `needs_human_review` and writes the reason.
5. The coder receives the structured invoice. Clean invoices need a short
   check. Flagged invoices show the reason, for example: "The line items sum to
   1,200.00 but the stated subtotal is 1,250.00."

## Success criteria

| Measure | Target for Week 1 | How it is measured |
|---|---|---|
| Schema-valid output | 5 of 5 sample emails | `scripts/run_samples.py` validates each response |
| Source amounts preserved | 100% of stated amounts unchanged | Compare `runs/*.json` with the emails |
| Arithmetic mismatches flagged | 100% (Pine Logistics case flagged with both figures) | Tests and the sample run |
| Missing data shown as `null`, not invented | 0 invented header values | Review of `runs/02_missing_information.json` |
| Model calls per email | Never more than 3 | Call-limit test and `logs/latest.jsonl` |
| Traceability | One log record per model call with tokens, latency and stop reason | `logs/latest.jsonl` |

Later weeks: field-level accuracy on a labelled set in `evals/cases.jsonl`, and
coder time per invoice compared with manual entry.

## Exclusions (not in this build)

1. **Posting invoices without approval.** Ledgerline never posts an invoice.
   A person approves every invoice.
2. **Paying invoices.** Ledgerline does not start, schedule or approve payments.
3. **Retrieval.** No supplier master data, purchase order or past-invoice
   lookup. The model sees only the one email.
4. **Accounting-system integrations.** No connection to an ERP or ledger. The
   output is JSON for the coder.
5. **Attachments.** PDF and image invoices are not read; only the email text.
6. **Public deployment.** The service runs on the local machine only.
