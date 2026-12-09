"""Business checks. They run AFTER schema validation and are separate from it.

The checks use decimal arithmetic. They never change an amount: they only set
needs_human_review and add text to review_reason. A failed check does not
cause another model call.
"""

from __future__ import annotations

from decimal import Decimal

from .schema import Invoice

HEADER_FIELDS = ("supplier_name", "invoice_number", "invoice_date", "currency", "subtotal", "tax", "total")


def _money(value: Decimal) -> str:
    return f"{value:,.2f}"


def find_review_reasons(invoice: Invoice, confidence_threshold: float) -> list[str]:
    """Return one sentence for each problem an AP coder must look at."""
    reasons: list[str] = []

    missing = [name for name in HEADER_FIELDS if getattr(invoice, name) is None]
    if missing:
        reasons.append(f"Missing in the email: {', '.join(missing)}.")
    if not invoice.line_items:
        reasons.append("No line items were found.")

    for number, item in enumerate(invoice.line_items, start=1):
        if item.line_total is None:
            reasons.append(f"Line {number} has no line total.")
        elif item.quantity is not None and item.unit_price is not None:
            expected = item.quantity * item.unit_price
            if expected != item.line_total:
                reasons.append(
                    f"Line {number}: quantity x unit price is {_money(expected)} "
                    f"but the stated line total is {_money(item.line_total)}."
                )

    line_totals = [item.line_total for item in invoice.line_items]
    if line_totals and all(value is not None for value in line_totals) and invoice.subtotal is not None:
        line_sum = sum(line_totals, Decimal("0"))
        if line_sum != invoice.subtotal:
            reasons.append(
                f"The line items sum to {_money(line_sum)} "
                f"but the stated subtotal is {_money(invoice.subtotal)}."
            )

    if invoice.subtotal is not None and invoice.tax is not None and invoice.total is not None:
        expected_total = invoice.subtotal + invoice.tax
        if expected_total != invoice.total:
            reasons.append(
                f"Subtotal plus tax is {_money(expected_total)} "
                f"but the stated total is {_money(invoice.total)}."
            )

    if invoice.confidence < confidence_threshold:
        reasons.append(
            f"Model confidence {invoice.confidence:.2f} is below the threshold {confidence_threshold:.2f}."
        )

    return reasons


def apply_business_checks(invoice: Invoice, confidence_threshold: float) -> Invoice:
    """Return a copy of the invoice with the review flag and reason set.

    All extracted amounts stay exactly as the model returned them.
    """
    reasons = find_review_reasons(invoice, confidence_threshold)
    model_reason = (invoice.review_reason or "").strip()
    if invoice.needs_human_review and model_reason:
        reasons.append(f"Model note: {model_reason}")

    needs_review = bool(reasons)
    return invoice.model_copy(
        update={
            "needs_human_review": needs_review,
            "review_reason": " ".join(reasons) if needs_review else None,
        }
    )
