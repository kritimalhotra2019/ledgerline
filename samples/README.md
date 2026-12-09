# Sample emails

All five emails are **synthetic**. The suppliers, people and amounts are invented,
and every address uses the reserved `.example` domain. Each file starts with an
`X-Ledgerline-Sample: SYNTHETIC TEST DATA` header line.

| File | Case | What it tests |
|---|---|---|
| `01_clean_invoice.txt` | Clean invoice (GBP) | All fields present, arithmetic consistent |
| `02_missing_information.txt` | Missing information (USD) | No invoice number, date, subtotal or tax; one line has no quantity or unit price |
| `03_different_format.txt` | Different format (EUR) | Forwarded email, pipe table, unusual labels, DD/MM/YYYY date |
| `04_bilingual_invoice.txt` | Bilingual Spanish/English (MXN) | Two languages on each line, thousands separators |
| `05_pine_logistics_subtotal_mismatch.txt` | Deliberate subtotal mismatch (USD) | Lines sum to 1,200.00, stated subtotal is 1,250.00 |
