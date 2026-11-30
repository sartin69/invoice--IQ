"""Stateless duplicate detection over a caller-supplied batch. Nothing is stored between calls."""
import re
from collections import defaultdict

from invoiceiq.models import Invoice


def _key(value: str | None) -> str | None:
    cleaned = re.sub(r"[^0-9a-z]", "", (value or "").casefold())
    return cleaned or None


def find_duplicates(invoices: list[Invoice]) -> list[dict]:
    """Group likely duplicates; indices refer to positions in the input list.

    exact:    same supplier and same invoice number (after case/punctuation normalisation).
    possible: same supplier, total and invoice date but different/missing numbers.
    Records missing the compared fields are never matched. This is a review aid, not a verdict.
    """
    exact: dict[tuple, list[int]] = defaultdict(list)
    possible: dict[tuple, list[int]] = defaultdict(list)
    for index, inv in enumerate(invoices):
        supplier, number = _key(inv.supplier_name), _key(inv.invoice_number)
        if supplier and number:
            exact[(supplier, number)].append(index)
        if supplier and inv.total_amount is not None and inv.invoice_date is not None:
            possible[(supplier, inv.total_amount, inv.invoice_date)].append(index)
    groups = [{"type": "exact", "indices": idx, "reason": "Same supplier and invoice number."} for idx in exact.values() if len(idx) > 1]
    seen_exact = [set(g["indices"]) for g in groups]
    for idx in possible.values():
        if len(idx) > 1 and not any(set(idx) <= s for s in seen_exact):
            groups.append({"type": "possible", "indices": idx, "reason": "Same supplier, total and invoice date; invoice numbers differ or are missing."})
    return sorted(groups, key=lambda g: g["indices"])
